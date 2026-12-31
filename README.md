# klipper-eddy-tap-tools

Two small Klipper extras for **eddy-current probes** (BTT Eddy and others that use Klipper's `probe_eddy_current`):

| Module | Commands | What it does |
|---|---|---|
| `tap_mesh_fix` | `TAP_Z_REF`, `TAP_MESH_FIX` | Uses nozzle **taps** to set the real Z=0 and to correct the tilt/offset of a `rapid_scan` mesh |
| `plate_profiles` | `PLATE`, `PLATE_SAVE` | Keeps **one eddy calibration per build plate** (smooth PEI, textured PEI, ...) and switches between them |

🇮🇹 [Leggi in italiano](README_IT.md)

> ⚠️ These are third-party modules, not part of Klipper. They use Klipper internals (`bed_mesh`, eddy tap), so a Klipper update may break them. Test carefully, watch the first taps with a hand on the emergency stop.

Tested on: Klipper v0.13.0-642, BTT Eddy USB, CoreXY, PLA/PETG/ASA/TPU.

---

## Why

### tap_mesh_fix
An eddy probe measures the bed **without contact**. Its mesh captures the *shape* of the bed very well, but when the bed and the coil are hot the absolute height and the tilt can be off by a few hundredths of a millimeter (thermal drift, plate expansion, sheet thickness).

Klipper can already do a nozzle **tap** with an eddy probe (`PROBE METHOD=tap`): the nozzle touches the bed and the probe detects the contact. That measures the *real* nozzle-to-bed distance, but tapping a full mesh would be slow.

This module combines the two:

1. **`TAP_Z_REF`** – taps the bed several times at one point and sets Z=0 from the median (the approach described in Klipper's *Eddy_Probe.md → Homing correction macros*, with retries and outlier checks).
2. **`TAP_MESH_FIX`** – after a fast `rapid_scan` mesh, taps **5 points** (center + 4 corners of the active mesh area), computes the mesh-vs-tap error at each point and adds a smooth correction surface to the whole mesh:
   - **bilinear** on the 4 corners → fixes tilt and twist
   - a **dome/dish** term (zero on the edges) → makes the surface pass exactly through the center tap
   - outside the tapped rectangle only the clamped bilinear part is extended

   The result: the shape from the eddy scan, the height from real nozzle contact. If any error is larger than `max_error` the mesh is left untouched.

Safety features:
- **Allowed tap area** (`x_min`/`x_max`/`y_min`/`y_max`): if the probe coil is offset from the nozzle, it must stay above the bed during a tap or it will never detect the contact. Taps outside the area are refused, and the 5 points are pulled inside it.
- **Air-tap detection**: a tap that "succeeds" far from where the mesh says the bed is (`max_tap_dev`) is rejected and retried.
- **Retries** on rejected taps, optionally running a nozzle-cleaning macro (`clean_gcode`) after two failures in a row (plastic on the tip is the usual cause).
- `DRY=1` to see the correction without applying it.

### plate_profiles
Different spring-steel sheets read differently on an eddy probe: on my printer a smooth PEI sheet and a textured one were ~2200 Hz apart, about **0.3 mm** at the same nozzle height. One calibration does not fit all plates.

`plate_profiles` stores the plate-specific values (`reg_drive_current`, `calibrate`, `tap_threshold`, `calibration_temp`) in one small file per plate and loads the right one with a single command. `drift_calibration` stays global.

`SAVE_CONFIG` cannot be used for those options any more (Klipper refuses to overwrite values coming from an included file), so `PLATE_SAVE` replaces it for them and removes them from the pending `SAVE_CONFIG` changes.

---

## Install

On the Klipper host (Raspberry Pi etc.):

```bash
cd ~
git clone https://github.com/Alex89749/klipper-eddy-tap-tools.git
cd klipper-eddy-tap-tools
./install.sh            # or: ./install.sh /path/to/klipper
```

The script **links** the modules into `~/klipper/klippy/extras/` and adds them to Klipper's `.git/info/exclude`, so the Klipper repo stays "clean" for the update manager. Uninstall with `./install.sh -u`.

Optional, updates from Mainsail/Fluidd – add to `moonraker.conf`:

```ini
[update_manager klipper-eddy-tap-tools]
type: git_repo
path: ~/klipper-eddy-tap-tools
origin: https://github.com/Alex89749/klipper-eddy-tap-tools.git
primary_branch: main
managed_services: klipper
install_script: install.sh
```

Then add the config sections below and restart Klipper (`sudo systemctl restart klipper`).

---

## tap_mesh_fix – configuration

Requirements: a Klipper version with eddy tap support (`PROBE METHOD=tap` works), `tap_threshold` calibrated, axes homed, an active mesh.

```ini
[tap_mesh_fix]
y_max: 155          # see below: keep the probe coil over the bed!
#x_min:
#x_max:
#y_min:
#margin: 8          # mm inset from the mesh edges for the corner taps
#z_clear: 5         # Z height for moves between taps
#speed: 150         # mm/s XY travel
#max_error: 1.0     # mm, abort without touching the mesh above this
#settle: 0.6        # s pause after each move, before the tap
#retries: 4         # retries when a tap is rejected
#min_span: 40       # mm, smaller meshes get an offset-only correction
#max_tap_dev: 0.5   # mm, farther than this from the mesh = air tap
#clean_gcode:       # e.g. CLEAN_NOZZLE, run after two rejected taps
#ref_x:             # TAP_Z_REF default point (default: bed center)
#ref_y:
```

**Choosing the tap area:** the nozzle does the tap, but the *probe* detects it. Compute where the nozzle can go while the coil is still over the bed. Example: probe 41.7 mm behind the nozzle (`y_offset: 41.7`) on a bed that ends at Y 235 → the coil leaves the bed when the nozzle passes Y ≈ 193; with a safety margin `y_max: 155`.

### Commands

| Command | Description |
|---|---|
| `TAP_Z_REF [X=] [Y=] [SAMPLES=3] [MAX_RANGE=0.12]` | Taps `SAMPLES` times, checks they agree within `MAX_RANGE`, sets Z=0 at the median |
| `TAP_MESH_FIX [DRY=1]` | Taps 5 points and corrects the active mesh (`DRY=1`: report only) |

### Print start example

```gcode
G28
; heat bed, clean the nozzle (a clean tip is essential for reliable taps)
TAP_Z                                             ; macro around TAP_Z_REF
BED_MESH_CALIBRATE METHOD=rapid_scan ADAPTIVE=1
TAP_MESH_FIX
SET_GCODE_OFFSET Z=0.05                           ; your first-layer fine tuning
```

Set `[bed_mesh] zero_reference_position` to the same point used by `TAP_Z`. A complete example is in [`examples/tap_mesh_fix.cfg`](examples/tap_mesh_fix.cfg).

Example output:

```
TAP_MESH_FIX  point: tap / mesh / error (mm)
   115.0, 101.5: +0.115 / +0.081 / +0.034
    58.0,  48.0: +0.125 / +0.068 / +0.057
   172.0,  48.0: +0.160 / +0.149 / +0.011
   172.0, 155.0: +0.165 / +0.154 / +0.011
    58.0, 155.0: +0.008 / -0.049 / +0.057
Correction: corners +0.057 +0.011 +0.011 +0.057, center +0.034 (dome -0.000)
Residual at the 5 taps: max 0.000 mm, largest correction on the mesh 0.060 mm
Mesh corrected and active
```

Tips:
- Tap with the nozzle **clean and at ~150 °C**: hot enough to soften residue, cold enough not to ooze.
- If the first tap after a move fires too early, increase `settle` (2 s works well on a CoreXY with a slightly flexible toolhead mount).

---

## plate_profiles – configuration

```ini
# printer.cfg, BEFORE [probe_eddy_current btt_eddy]
[include plate_active.cfg]

[plate_profiles]
eddy: btt_eddy                 # your [probe_eddy_current] name
#folder: plates                # profiles: <config dir>/plates/<name>.cfg
#active_file: plate_active.cfg
```

Then **remove** `reg_drive_current`, `calibrate` and `tap_threshold` from `[probe_eddy_current btt_eddy]` (including the `SAVE_CONFIG` block at the end of `printer.cfg`) and `calibration_temp` from `[temperature_probe btt_eddy]`. Back up `printer.cfg` first.

### Creating profiles

For each plate:

```gcode
; mount the plate
PROBE_EDDY_CURRENT_CALIBRATE CHIP=btt_eddy   ; paper test, ACCEPT
PLATE_SAVE NAME=smooth_pei                   ; instead of SAVE_CONFIG
```

Tip: home on the plate that is currently calibrated, move to the bed center, *then* swap the plate and calibrate. Raise the idle timeout (`SET_IDLE_TIMEOUT TIMEOUT=3600`) so the motors stay enabled.

### Commands

| Command | Description |
|---|---|
| `PLATE` | Shows the active plate and the available profiles |
| `PLATE NAME=x [FORCE=1]` | Loads profile `x` and restarts Klipper. Refused while printing/paused, or if an unsaved calibration is pending (unless `FORCE=1`) |
| `PLATE_SAVE [NAME=x]` | Saves the pending eddy values to profile `x` (default: active), makes it active, restarts. An existing profile is backed up as `x.cfg.bak-<date>` |

Status for macros: `printer["plate_profiles"].active` and `.profiles`. Per-plate Z offset example:

```jinja
{% set ZOFF_PLATE = {"textured_pei": 0.06} %}
{% set ZOFF = ZOFF_PLATE.get(printer["plate_profiles"].active, 0.05) %}
SET_GCODE_OFFSET Z={ZOFF}
```

---

## License

GPLv3, like Klipper. See [LICENSE](LICENSE).
