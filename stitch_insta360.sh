#!/bin/bash
# stitch_insta360.sh <dir with origin_0..5.dng> [out.jpg]
# Insta360 Pro DNG -> equirectangular, fully local (hugin CLI on ARM).
# Pipeline: darktable -> rotate -90 -> rig6 pto -> cpfind/autooptimiser (or
# OPT_PTO pinned calibration) -> vig_optimize (Hugin photometric vignetting —
# the fix for 6-fold dark "leaves", user-preferred) -> nona
# -> MODE=enblend (default: true seam-cutting) | MODE=blend (circular-masked
# feather blend + sky model, for pole-coverage-critical shots) -> GPano XMP.
# Requires python w/ cv2+numpy via env STITCHPY (default python3; any venv with cv2+numpy)
set -euo pipefail
DIR="${1:?usage: stitch_insta360.sh <dir-with-origin_N.dng> [out.jpg]}"
OUT="${2:-$DIR/pano.jpg}"
MODE="${MODE:-enblend}"          # enblend | blend
CFG="${DTCFG:-/tmp/dtconf}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RIG="${RIG:-$HERE/rig6.json}"
PY="${STITCHPY:-python3}"
if ! "$PY" -c 'import cv2' 2>/dev/null; then
  if [ -x "$HERE/.venv/bin/python" ]; then PY="$HERE/.venv/bin/python";
  else echo "ERROR: $PY lacks cv2 — install python-opencv or set STITCHPY to a python with cv2+numpy" >&2; exit 1; fi
fi
TMP="$(mktemp -d "${TMPDIR:-/tmp}/i360.XXXX")"   # respect TMPDIR: flatpak /tmp is a small tmpfs; launcher points scratch at disk
BPP="${BPP:-8}"                  # BPP=16 -> lossless 16-bit chain (set OUT to .tif; no JPEG step)
SRC="$TMP/src"
ENGINE="${ENGINE:-${RAW_ENGINE:-darktable}}"   # darktable | dcraw (libraw dcraw_emu); both ENGINE= and RAW_ENGINE= accepted
if [ "$ENGINE" = darktable ] && ! command -v darktable-cli >/dev/null 2>&1; then
  echo "NOTE: darktable-cli not found — falling back to dcraw/libraw engine" >&2
  ENGINE=dcraw
fi
mkdir -p "$SRC"
DEP=$([ "${BPP:-8}" = 16 ] && echo 16 || echo 8)
# GRADE=linear: true scene-linear 16-bit chain (dcraw -4). Grade the STITCHED
# file afterwards (darktable scene-referred). Display transforms (jpg, sRGB tif)
# are skipped on purpose — feeding -4 data through them would defeat the point.
GRADE="${GRADE:-}"
if [ -n "$GRADE" ]; then
  ENGINE=dcraw; BPP=16; DEP=16
  case "$OUT" in *.tif*) ;; *) echo "GRADE=linear: the OUTPUT file (2nd argument) must end in .tif — your input DNG folder is fine. Example: $0 /path/to/dngs /path/out/pano_linear.tif" >&2; exit 1 ;; esac
fi
# DCRAW_WB: white balance for the dcraw engine.
#   average (default) — whiteness average; superb on grey-ish scenes (snow,
#             overcast, daylight) but assumes a neutral subject: on night /
#             Milky-Way frames the black ground fools it — use camera.
#   camera  — as-shot EXIF tags.
#   "g r g b" — explicit 14.3 fixed-point multipliers, e.g. "2048 1700 2048 1900".
case "${DCRAW_WB:-average}" in
  average) WBFLAG="-a" ;;
  camera)  WBFLAG="-w" ;;
  *)       WBFLAG="-r ${DCRAW_WB}" ;;
esac
for i in 0 1 2 3 4 5; do
  if [ "$ENGINE" = dcraw ]; then
    # DCRAW_WB (see above): Insta360 Pro DNG as-shot WB tags proved unreliable
    # on the winter test set (default 50-level cast / -w 5 / -a 1), hence
    # average-whiteness default — but night scenes want camera or explicit.
    # -4: keep scene-linear 16-bit (no gamma curve) when GRADE is set.
    if [ -n "$GRADE" ]; then
      dcraw_emu $WBFLAG -4 -T -Z - "$DIR/origin_$i.dng" > "$TMP/raw$i.tif" 2>/dev/null
    else
      dcraw_emu $WBFLAG -T -Z - "$DIR/origin_$i.dng" > "$TMP/raw$i.tif" 2>/dev/null
    fi
  else
    darktable-cli "$DIR/origin_$i.dng" "$TMP/raw$i.tif" --apply-custom-presets false --core --configdir "$CFG" \
      --conf "plugins/imageio/format/tiff/bpp=$BPP" >/dev/null 2>&1
  fi
  # chroma-only median (kills high-ISO hot-pixel speckle; luma detail kept).
  # CHROMA_MEDIAN=0 disables. Radius in px on the 3000x4000 lens frame.
  CMCHAIN=""
  if [ "${CHROMA_MEDIAN:-3}" -gt 0 ] 2>/dev/null; then
    CMCHAIN="-colorspace YUV -channel G -median ${CHROMA_MEDIAN:-3} +channel -channel B -median ${CHROMA_MEDIAN:-3} +channel -colorspace sRGB"
  fi
  magick "$TMP/raw$i.tif" $CMCHAIN -rotate -90 -depth "$DEP" "$SRC/lens$i.tif"
done
# circular masking (blend mode) happens after the photometric bake
python3 - "$RIG" "$TMP/base.pto" "$SRC" <<'EOF'
import json,sys
rig=json.load(open(sys.argv[1])); pto=sys.argv[2]; src=sys.argv[3]
L=["#hugin_ptoversion 2",
   'p f2 E0 R0 y0 v360 u100 n"TIFF_m" t8 w8000 h4000',
   "m g1 i0"]
for i,(y,p,r) in enumerate(rig['ypr']):
    L.append(f'i w3000 h4000 f2 v{rig["v_deg"]:.6f} Ra0 Rb0 Rc0 Rd0 Re0 Er1 Eb1 r{r} p{p} y{y} j0 a0 b0 c0 d0 e0 g0 t0 Va1 Vb0 Vc0 Vd0 n"{src}/lens{i}.tif"')
open(pto,'w').write("\n".join(L)+"\n")
EOF
# NOTE: cpfind/autooptimiser on featureless snow land in slightly different
# local minima each run (a few degrees of tilt). For repeatable orientation,
# pin a known-good optimized project (paths get rewritten):
#   OPT_PTO=examples/insta360_pro.geometry.pto stitch_insta360.sh ...
if [ -n "${OPT_PTO:-}" ]; then
  sed -e 's|n"[-/A-Za-z0-9._]*lens\([0-5]\)\.tif"|n"'"$SRC"'/lens\1.tif"|g' "$OPT_PTO" > "$TMP/opt.pto"
else
  cpfind --prealigned -o "$TMP/cp.pto" "$TMP/base.pto" 2>/dev/null
  cpclean -o "$TMP/cp.pto" "$TMP/cp.pto" 2>/dev/null
  autooptimiser -a -q -o "$TMP/opt.pto" "$TMP/cp.pto" 2>/dev/null
fi
# Hugin photometric optimization (per-lens vignetting; v-lines after i-lines —
# pto_var handles placement; images must carry Vb/Vc/Vd fields).
# The CLI fit has NO clamp: polys blow up x3-x9 (negative past) at the circle
# rim -> enblend cuts black half-circle holes. Bake the SAME fit clamped to
# [0.2,2.0]/mean into the sources, then zero the polys (Ea correction files
# are ignored by nona — baking is the reliable path).
# Photometric: default = pinned vignetting fit (phot_calib.pto next to this
# script — the user-verified look). Set REFIT_PHOT=1 to re-run vig_optimize
# (note: it samples random overlap points; each fit plateaus differently and
# the resulting look varies — that's why it is pinned).
if [ -n "${REFIT_PHOT:-}" ] || [ ! -f "$HERE/phot_calib.pto" ]; then
  pto_var --opt="Vb0,Vc0,Vd0,Vb1,Vc1,Vd1,Vb2,Vc2,Vd2,Vb3,Vc3,Vd3,Vb4,Vc4,Vd4,Vb5,Vc5,Vd5" \
          "$TMP/opt.pto" -o "$TMP/optv.pto" >/dev/null
  vig_optimize -p 15000 -s 1 -o "$TMP/optpv.pto" "$TMP/optv.pto" 2>/dev/null
else
  cp "$HERE/phot_calib.pto" "$TMP/optpv.pto"
fi
"$PY" "$HERE/i360_phot.py" "$TMP/optpv.pto" "$SRC" "$TMP/phot"
if [ "$MODE" = blend ]; then
  # enblend rejects circular-masked layers (degenerate geometry); the feather
  # blend needs them, applied to the photometric-baked sources.
  "$PY" "$HERE/i360_mask.py" "$TMP/phot" "$RIG" "$TMP/masked"
  FIN="$TMP/masked"
else
  FIN="$TMP/phot"
fi
sed -e "s|$SRC/|$FIN/|g" \
    -e 's|n"[-/A-Za-z0-9._]*lens\([0-5]\)\.tif"|n"'"$FIN"'/lens\1.tif"|g' \
    -e "s|Vb[-0-9.e+]* Vc[-0-9.e+]* Vd[-0-9.e+]*|Vb0 Vc0 Vd0|g" "$TMP/optpv.pto" > "$TMP/final.pto"
nona -o "$TMP/st_" "$TMP/final.pto"
# Overlap-driven photometric balance. vig-bundle: per-lens RADIAL gain
# solved from the tiles' shared rays (kills the dark lens-edge arches —
# vignetting lifts at high ISO/IR night). colormatch: residual per-lens
# CONSTANT colour/brightness offsets (dcraw -a auto-WB per DNG).
# Disable with VIG_BUNDLE=0 / COLOR_MATCH=0.
if [ "${VIG_BUNDLE:-1}" = 1 ]; then
  "$PY" "$HERE/i360_vigbundle.py" "$TMP/final.pto" "$TMP/st_" || \
    echo "WARNING: vig bundle failed, blending uncorrected" >&2
fi
if [ "${COLOR_MATCH:-1}" = 1 ]; then
  "$PY" "$HERE/i360_colormatch.py" "$TMP/final.pto" "$TMP/st_" || \
    echo "WARNING: colour match failed, blending uncorrected" >&2
fi
if [ "$MODE" = blend ]; then
  "$PY" "$HERE/i360_blend.py" "$TMP/st_" "$OUT"
else
  enblend ${ENBLEND_EXTRA:-} -o "$TMP/enb.tif" "$TMP"/st_*.tif 2>/dev/null
  # NOTE: enblend seam-finding is stochastic (annealing) — each run cuts seams
  # slightly differently; outputs vary at ~10 gray levels. Not a bug; re-run and
  # keep the best roll if one pass bothers you. multiband settings unchanged.
  if [[ "$OUT" == *.tif* ]]; then
    magick "$TMP/enb.tif" -alpha off -compress lzw -define tiff:predictor=2 "$OUT"  # lossless LZW TIFF (8- or 16-bit per BPP)
  else
    magick "$TMP/enb.tif" -alpha off -quality 92 "$TMP/out.jpg"   # real .jpg extension: magick infers format from it
    mv "$TMP/out.jpg" "$OUT"
  fi
fi
python3 - "$OUT" <<'XEOF'
import sys,struct
XMP=('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
 '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
 '<rdf:Description rdf:about="" xmlns:GPano="http://ns.google.com/photos/1.0/panorama/"'
 ' GPano:ProjectionType="equirectangular" GPano:UsePanoramaViewer="True"'
 ' GPano:FullPanoWidthPixels="8000" GPano:FullPanoHeightPixels="4000"'
 ' GPano:CroppedAreaLeftPixels="0" GPano:CroppedAreaTopPixels="0"'
 ' GPano:CroppedAreaWidthPixels="8000" GPano:CroppedAreaHeightPixels="4000"'
 ' GPano:PoseHeadingDegrees="0.0"/></rdf:RDF></x:xmpmeta>'+ '\n '*32 +'<?xpacket end="w"?>').encode()
URI=b'http://ns.adobe.com/xap/1.0/\x00'
p=sys.argv[1]; d=open(p,'rb').read()
if b'GPano' not in d[:200000] and d[:2]==b'\xff\xd8':
    app1=struct.pack('>H',2+len(URI)+len(XMP))+URI+XMP
    open(p,'wb').write(d[:2]+b'\xff\xe1'+app1+d[2:])
XEOF
# TIFF output: same GPano markers via exiv2 (the JPEG APP1 trick above is
# JPEG-only; TIFF carries XMP in tag 700)
case "$OUT" in
  *.tif*)
    if command -v exiv2 >/dev/null 2>&1; then
      exiv2 \
        -M"add Xmp.GPano.ProjectionType equirectangular" \
        -M"add Xmp.GPano.UsePanoramaViewer True" \
        -M"add Xmp.GPano.FullPanoWidthPixels 8000" \
        -M"add Xmp.GPano.FullPanoHeightPixels 4000" \
        -M"add Xmp.GPano.CroppedAreaLeftPixels 0" \
        -M"add Xmp.GPano.CroppedAreaTopPixels 0" \
        -M"add Xmp.GPano.CroppedAreaWidthPixels 8000" \
        -M"add Xmp.GPano.CroppedAreaHeightPixels 4000" \
        -M"add Xmp.GPano.PoseHeadingDegrees 0.0" "$OUT" >/dev/null 2>&1 || true
    fi ;;
esac
if [ -n "${AUTO_GRADE:-}" ]; then
  if [ -z "$GRADE" ]; then echo "AUTO_GRADE: input must be a scene-linear master (run with GRADE=linear)" >&2; exit 1; fi
  GRADED="${OUT%.tif}_graded.jpg"
  "$PY" "$HERE/grade_auto.py" "$OUT" "$GRADED" "${AUTO_GRADE_GAMMA:-0.45}"
fi
[ -n "${KEEP_TMP:-}" ] || rm -rf "$TMP"
echo "done ($MODE): $OUT"
