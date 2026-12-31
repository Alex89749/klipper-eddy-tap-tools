# Correct an eddy-current (rapid_scan) bed mesh with a few nozzle taps.
#
# Copyright (C) 2026 klipper-eddy-tap-tools contributors
# This file may be distributed under the terms of the GNU GPLv3 license.
#
# An eddy probe mesh gives the *shape* of the bed very well, but when hot
# (thermal drift, plate expansion, sheet thickness) its absolute height and
# tilt can be off by a few hundredths of a mm. A nozzle "tap" measures the
# real nozzle-to-bed contact. TAP_MESH_FIX taps the bed at 5 points (center +
# 4 corners of the active mesh area), computes the mesh-vs-tap error and adds
# a smooth correction surface to every mesh point:
#   - bilinear on the 4 corners (tilt + twist)
#   - plus a dome/dish term that is zero on the edges and makes the surface
#     pass exactly through the center tap
# Outside the tapped rectangle only the (clamped) bilinear part is extended.
#
# Requirements: Klipper with eddy "tap" support (PROBE METHOD=tap), Z already
# referenced (e.g. with TAP_Z_REF) and an active mesh.
#
# [tap_mesh_fix]
# #margin: 8         # mm inset from the mesh edges for the corner taps
# #z_clear: 5        # Z height for moves between taps
# #speed: 150        # mm/s XY travel speed
# #max_error: 1.0    # mm, abort without touching the mesh above this error
# #settle: 0.6       # s pause after each move, before the tap
# #retries: 4        # retries when a tap is rejected
# #y_max:            # max nozzle Y allowed for a tap. If the probe coil is
# #                  # offset in Y, it must stay above the bed during a tap or
# #                  # it will never detect contact. Example: probe 41.7 mm
# #                  # behind the nozzle on a 235 mm bed -> y_max: 155
# #x_min / x_max / y_min:   # same idea for the other directions
# #min_span: 40      # mm, smaller meshes only get an offset correction
# #max_tap_dev: 0.5  # mm, a tap farther than this from where the mesh says
# #                  # the bed is, is an "air tap": rejected and retried
# #clean_gcode:      # optional G-code run after two rejected taps in a row
# #                  # (e.g. CLEAN_NOZZLE), plastic on the tip is the usual cause
# #ref_x / ref_y:    # default point for TAP_Z_REF (default: bed center)
import logging
from . import bed_mesh


class TapMeshFix:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.margin = config.getfloat('margin', 8., minval=0.)
        self.z_clear = config.getfloat('z_clear', 5., above=1.)
        self.speed = config.getfloat('speed', 150., above=0.)
        self.max_error = config.getfloat('max_error', 1.0, above=0.)
        self.min_span = config.getfloat('min_span', 40., above=0.)
        self.x_min = config.getfloat('x_min', None)
        self.x_max = config.getfloat('x_max', None)
        self.y_min = config.getfloat('y_min', None)
        self.y_max = config.getfloat('y_max', None)
        self.settle = config.getfloat('settle', 0.6, minval=0.)
        self.retries = config.getint('retries', 4, minval=0)
        self.max_tap_dev = config.getfloat('max_tap_dev', 0.5, above=0.)
        self.clean_gcode = config.get('clean_gcode', '').strip()
        self.ref_x = config.getfloat('ref_x', None)
        self.ref_y = config.getfloat('ref_y', None)
        self.gcode = self.printer.lookup_object('gcode')
        self.gcode.register_command('TAP_Z_REF', self.cmd_TAP_Z_REF,
                                    desc=self.cmd_TAP_Z_REF_help)
        self.gcode.register_command('TAP_MESH_FIX', self.cmd_TAP_MESH_FIX,
                                    desc=self.cmd_TAP_MESH_FIX_help)

    def _check_xy(self, gcmd, x, y):
        bad = ((self.x_min is not None and x < self.x_min - 0.001)
               or (self.x_max is not None and x > self.x_max + 0.001)
               or (self.y_min is not None and y < self.y_min - 0.001)
               or (self.y_max is not None and y > self.y_max + 0.001))
        if bad:
            raise gcmd.error("Tap refused at %.1f,%.1f: outside the allowed "
                             "tap area (x_min/x_max/y_min/y_max), the probe "
                             "would be off the bed" % (x, y))

    # One reliable tap at x,y: move, settle, tap, retry if rejected.
    # Any other error (not a rejected tap) stops everything.
    def _tap(self, gcmd, x, y, expect=None):
        self._check_xy(gcmd, x, y)
        toolhead = self.printer.lookup_object('toolhead')
        prb = self.printer.lookup_object('probe')
        reactor = self.printer.get_reactor()
        for attempt in range(self.retries + 1):
            pos = toolhead.get_position()
            if pos[2] < self.z_clear:
                toolhead.manual_move([None, None, self.z_clear], 10.)
            toolhead.manual_move([x, y, None], self.speed)
            toolhead.manual_move([None, None, self.z_clear], 10.)
            toolhead.dwell(self.settle)
            toolhead.wait_moves()
            try:
                self.gcode.run_script_from_command("PROBE METHOD=tap")
                z = prb.get_status(reactor.monotonic())['last_probe_position'][2]
                if expect is not None and abs(z - expect) > self.max_tap_dev:
                    # "successful" tap far from the bed: triggered in the air
                    raise self.printer.command_error(
                        "Unable to detect tap: air tap (z %.3f, bed expected "
                        "at %.3f)" % (z, expect))
            except self.printer.command_error as e:
                if (("Unable to detect tap" not in str(e)
                     and "triggered prior to movement" not in str(e))
                        or attempt >= self.retries):
                    raise
                gcmd.respond_info("Tap rejected at %.0f,%.0f: retry (%d/%d)"
                                  " - %s" % (x, y, attempt + 1, self.retries,
                                             str(e)[:80]))
                # two rejections in a row usually mean plastic on the tip
                if attempt % 2 == 1 and self.clean_gcode:
                    gcmd.respond_info("Cleaning the nozzle: %s"
                                      % self.clean_gcode)
                    self.gcode.run_script_from_command(self.clean_gcode)
                continue
            # contact strength, useful to choose tap_threshold when hot
            info = getattr(getattr(prb, 'eddy_tap', None), 'get_last_tap_info',
                           lambda: None)()
            if info is not None:
                c = info[2]
                gcmd.respond_info("tap %.0f,%.0f: z %+.3f, contact %.0f, "
                                  "overshoot %.3f"
                                  % (x, y, z, c[2] - c[3], info[1]))
            return z

    def _default_ref(self):
        if self.ref_x is not None and self.ref_y is not None:
            return self.ref_x, self.ref_y
        toolhead = self.printer.lookup_object('toolhead')
        st = toolhead.get_status(self.printer.get_reactor().monotonic())
        lo, hi = st['axis_minimum'], st['axis_maximum']
        return (lo[0] + hi[0]) / 2., (lo[1] + hi[1]) / 2.

    cmd_TAP_Z_REF_help = "Set Z=0 from the median of several nozzle taps"

    def cmd_TAP_Z_REF(self, gcmd):
        dx, dy = self._default_ref()
        x = gcmd.get_float('X', dx)
        y = gcmd.get_float('Y', dy)
        n = gcmd.get_int('SAMPLES', 3, minval=1, maxval=9)
        max_range = gcmd.get_float('MAX_RANGE', 0.12, above=0.)
        # Z already referenced by the eddy probe: the bed is around 0
        zs = [self._tap(gcmd, x, y, expect=0.) for _ in range(n)]
        if max(zs) - min(zs) > max_range:
            raise gcmd.error("TAP_Z_REF: taps too far apart (%s)"
                             % ", ".join("%.3f" % z for z in zs))
        med = sorted(zs)[n // 2]
        toolhead = self.printer.lookup_object('toolhead')
        toolhead.wait_moves()
        z = toolhead.get_position()[2] - med
        self.gcode.run_script_from_command(
            "SET_KINEMATIC_POSITION Z=%.6f" % (z,))
        gcmd.respond_info("TAP_Z_REF: taps %s -> Z correction %+.3f"
                          % (", ".join("%.3f" % v for v in zs), med))

    def _points(self, params):
        x0, x1 = params['min_x'], params['max_x']
        y0, y1 = params['min_y'], params['max_y']
        m = self.margin
        # keep the taps inside the allowed area
        if self.x_min is not None:
            x0 = max(x0, self.x_min - m)
        if self.x_max is not None:
            x1 = min(x1, self.x_max + m)
        if self.y_min is not None:
            y0 = max(y0, self.y_min - m)
        if self.y_max is not None:
            y1 = min(y1, self.y_max + m)
        xa, xb = min(x0 + m, (x0 + x1) / 2.), max(x1 - m, (x0 + x1) / 2.)
        ya, yb = min(y0 + m, (y0 + y1) / 2.), max(y1 - m, (y0 + y1) / 2.)
        cx, cy = (x0 + x1) / 2., (y0 + y1) / 2.
        return [(cx, cy), (xa, ya), (xb, ya), (xb, yb), (xa, yb)]

    cmd_TAP_MESH_FIX_help = ("Correct the active mesh with nozzle taps "
                             "(center + 4 corners)")

    def cmd_TAP_MESH_FIX(self, gcmd):
        bm = self.printer.lookup_object('bed_mesh')
        z_mesh = bm.get_mesh()
        if z_mesh is None:
            raise gcmd.error("TAP_MESH_FIX: no active mesh")
        toolhead = self.printer.lookup_object('toolhead')
        if 'xyz' not in toolhead.get_status(
                self.printer.get_reactor().monotonic())['homed_axes']:
            raise gcmd.error("TAP_MESH_FIX: home all axes first")
        params = dict(z_mesh.get_mesh_params())
        if (self.y_max is not None
                and params['min_y'] + 2. * self.margin > self.y_max):
            gcmd.respond_info("TAP_MESH_FIX: mesh area is outside the "
                              "allowed tap area, mesh left unchanged")
            return
        points = self._points(params)
        span_x = params['max_x'] - params['min_x']
        span_y = params['max_y'] - params['min_y']
        dry = gcmd.get_int('DRY', 0)
        # tap every point (raw toolhead / nozzle coordinates)
        data = []
        for (x, y) in points:
            mz = z_mesh.calc_z(x, y)
            bed_z = self._tap(gcmd, x, y, expect=mz)
            data.append((x, y, bed_z, mz, bed_z - mz))
        toolhead.manual_move([None, None, self.z_clear], 10.)
        toolhead.wait_moves()
        msg = ["TAP_MESH_FIX  point: tap / mesh / error (mm)"]
        for x, y, tz, mz, e in data:
            msg.append("  %6.1f,%6.1f: %+.3f / %+.3f / %+.3f"
                       % (x, y, tz, mz, e))
        worst = max(abs(d[4]) for d in data)
        if worst > self.max_error:
            msg.append("Error %.3f > max_error %.2f: mesh NOT modified"
                       % (worst, self.max_error))
            gcmd.respond_info("\n".join(msg))
            raise gcmd.error("TAP_MESH_FIX: error too large")
        tap_dx = max(p[0] for p in points) - min(p[0] for p in points)
        tap_dy = max(p[1] for p in points) - min(p[1] for p in points)
        cx, cy, _, _, ec = data[0]
        xa, ya = data[1][0], data[1][1]
        xb, yb = data[2][0], data[3][1]
        e00, e10, e11, e01 = [d[4] for d in data[1:5]]
        small = (min(tap_dx, tap_dy) < self.min_span - 2. * self.margin
                 or xb - xa < 1. or yb - ya < 1.)

        def bil(u, v):
            u = max(-.5, min(1.5, u))
            v = max(-.5, min(1.5, v))
            return (e00 * (1 - u) * (1 - v) + e10 * u * (1 - v)
                    + e11 * u * v + e01 * (1 - u) * v)
        if small:
            def corr(x, y):
                return ec
            msg.append("Small mesh: offset-only correction %+.3f" % ec)
        else:
            uc, vc = (cx - xa) / (xb - xa), (cy - ya) / (yb - ya)
            sc, tc = 2. * uc - 1., 2. * vc - 1.
            w = (1. - sc * sc) * (1. - tc * tc)
            k = (ec - bil(uc, vc)) / w if w > .2 else 0.

            def corr(x, y):
                u, v = (x - xa) / (xb - xa), (y - ya) / (yb - ya)
                s_ = max(-1., min(1., 2. * u - 1.))
                t_ = max(-1., min(1., 2. * v - 1.))
                return bil(u, v) + k * (1. - s_ * s_) * (1. - t_ * t_)
            msg.append("Correction: corners %+.3f %+.3f %+.3f %+.3f, "
                       "center %+.3f (dome %+.3f)"
                       % (e00, e10, e11, e01, corr(cx, cy), k))
        res_err = [d[4] - corr(d[0], d[1]) for d in data]
        old = z_mesh.get_probed_matrix()
        xc, yc = params['x_count'], params['y_count']
        dx = span_x / (xc - 1)
        dy = span_y / (yc - 1)
        grid = [[corr(params['min_x'] + i * dx, params['min_y'] + j * dy)
                 for i in range(len(row))] for j, row in enumerate(old)]
        cmax = max(abs(c) for r in grid for c in r)
        msg.append("Residual at the 5 taps: max %.3f mm, largest correction "
                   "on the mesh %.3f mm" % (max(abs(r) for r in res_err), cmax))
        if cmax > self.max_error:
            msg.append("Correction above max_error %.2f: mesh NOT modified"
                       % self.max_error)
            gcmd.respond_info("\n".join(msg))
            raise gcmd.error("TAP_MESH_FIX: correction too large")
        if dry:
            msg.append("DRY=1: mesh not modified")
            gcmd.respond_info("\n".join(msg))
            return
        new = [[z + grid[j][i] for i, z in enumerate(row)]
               for j, row in enumerate(old)]
        new_mesh = bed_mesh.ZMesh(params, z_mesh.get_profile_name())
        new_mesh.build_mesh(new)
        bm.set_mesh(new_mesh)
        msg.append("Mesh corrected and active")
        logging.info("\n".join(msg))
        gcmd.respond_info("\n".join(msg))


def load_config(config):
    return TapMeshFix(config)
