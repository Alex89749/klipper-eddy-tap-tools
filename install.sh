#!/bin/bash
# Install klipper-eddy-tap-tools: links the modules into Klipper's extras.
# Usage: ./install.sh [path/to/klipper]   (default: ~/klipper)
# Uninstall: ./install.sh -u [path/to/klipper]
set -e

UNINSTALL=0
if [ "$1" = "-u" ]; then UNINSTALL=1; shift; fi
KLIPPER_PATH="${1:-$HOME/klipper}"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/extras"
EXTRAS="$KLIPPER_PATH/klippy/extras"
MODULES="tap_mesh_fix.py plate_profiles.py"

if [ ! -d "$EXTRAS" ]; then
    echo "Klipper extras folder not found: $EXTRAS" >&2
    echo "Pass the Klipper path: ./install.sh /path/to/klipper" >&2
    exit 1
fi

EXCLUDE="$KLIPPER_PATH/.git/info/exclude"
for m in $MODULES; do
    if [ "$UNINSTALL" = 1 ]; then
        if [ -L "$EXTRAS/$m" ]; then rm "$EXTRAS/$m"; echo "removed $m"; fi
        continue
    fi
    if [ -e "$EXTRAS/$m" ] && [ ! -L "$EXTRAS/$m" ]; then
        echo "$EXTRAS/$m exists and is not a link: left untouched" >&2
        continue
    fi
    ln -sfn "$SRC_DIR/$m" "$EXTRAS/$m"
    echo "linked $m"
    # keep Klipper's git tree clean (Moonraker update manager)
    if [ -f "$EXCLUDE" ] && ! grep -qx "klippy/extras/$m" "$EXCLUDE"; then
        echo "klippy/extras/$m" >> "$EXCLUDE"
    fi
done

echo
echo "Done. Add the config sections (see README) and restart Klipper:"
echo "  sudo systemctl restart klipper"
