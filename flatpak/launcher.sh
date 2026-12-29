#!/bin/bash
# launcher inside the flatpak sandbox — dcraw engine only (no darktable in sandbox)
export RAW_ENGINE=dcraw
# Wayland-only sessions (Hyprland etc.) have no $DISPLAY in the environment;
# the flatpak x11 socket is exposed as :0 inside the sandbox regardless
export DISPLAY="${DISPLAY:-:0}"
# sandbox /tmp is a ~2.4 G tmpfs and the pipeline needs more scratch for
# 8000x4000x6 blends; keep temporaries on the real disk under the app cache
export TMPDIR="${XDG_CACHE_HOME:-$HOME/.cache}/insta360-stitch/tmp"
mkdir -p "$TMPDIR"
# our enblend 4.2 build segfaults in the coarse-mask annealer on aarch64/gcc16;
# --fine-mask skips that code path (higher-quality seams, somewhat slower)
export ENBLEND_EXTRA="${ENBLEND_EXTRA:---fine-mask}"
exec python3 /app/share/insta360-stitch/insta360-stitch-gui.py "$@"
