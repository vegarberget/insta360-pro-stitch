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
RIG="${RIG:-$HERE/rig6.json}"
PY="${STITCHPY:-python3}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d /tmp/i360.XXXX)"
BPP="${BPP:-8}"                  # BPP=16 -> lossless 16-bit chain (set OUT to .tif; no JPEG step)
mkdir -p "$TMP/src"
for i in 0 1 2 3 4 5; do
  darktable-cli "$DIR/origin_$i.dng" "$TMP/raw$i.tif" --apply-custom-presets false --core --configdir "$CFG" \
    --conf "plugins/imageio/format/tiff/bpp=$BPP" >/dev/null 2>&1
  magick "$TMP/raw$i.tif" -rotate -90 "$TMP/src/lens$i.tif"
done
SRC="$TMP/src"   # circular masking (blend mode) happens after the photometric bake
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
  sed "s|/tmp/stage/tif3/|$SRC/|g" "$OPT_PTO" > "$TMP/opt.pto"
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
    -e "s|Vb[-0-9.e+]* Vc[-0-9.e+]* Vd[-0-9.e+]*|Vb0 Vc0 Vd0|g" "$TMP/optpv.pto" > "$TMP/final.pto"
nona -o "$TMP/st_" "$TMP/final.pto"
if [ "$MODE" = blend ]; then
  "$PY" "$HERE/i360_blend.py" "$TMP/st_" "$OUT"
else
  enblend -o "$TMP/enb.tif" "$TMP"/st_*.tif 2>/dev/null
  # NOTE: enblend seam-finding is stochastic (annealing) — each run cuts seams
  # slightly differently; outputs vary at ~10 gray levels. Not a bug; re-run and
  # keep the best roll if one pass bothers you. multiband settings unchanged.
  if [[ "$OUT" == *.tif* ]]; then
    mv "$TMP/enb.tif" "$OUT"     # keep 16-bit lossless (use with BPP=16)
  else
    magick "$TMP/enb.tif" -quality 92 "$TMP/out.jpg"   # real .jpg extension: magick infers format from it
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
rm -rf "$TMP"
echo "done ($MODE): $OUT"
