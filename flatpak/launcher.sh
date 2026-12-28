#!/bin/bash
# launcher inside the flatpak sandbox — dcraw engine only (no darktable in sandbox)
export RAW_ENGINE=dcraw
exec python3 /app/share/insta360-stitch/insta360-stitch-gui.py "$@"
