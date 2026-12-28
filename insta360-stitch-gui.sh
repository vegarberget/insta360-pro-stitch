#!/bin/bash
# insta360-stitch-gui.sh — zenity GUI for batch Insta360 Pro stitching.
# Pick a parent folder -> every subfolder with origin_0..5.dng is offered;
# tick the ones you want; each becomes one panorama in a separate output folder.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v zenity >/dev/null || { echo "zenity required (pacman -S zenity)"; exit 1; }
STITCH="${STITCH:-$HERE/stitch_insta360.sh}"

PARENT=$(zenity --file-selection --directory --title="Select parent folder containing shoot subfolders") || exit 0
[ -n "$PARENT" ] || exit 0

is_shoot(){ local d="$1"; for i in 0 1 2 3 4 5; do [ -f "$d/origin_$i.dng" ] || return 1; done; return 0; }

# collect candidates: DIRS parallel to LABELS
declare -a DIRS=() LABELS=()
add_cand(){ DIRS+=("$2"); LABELS+=("$1"); }
if is_shoot "$PARENT"; then add_cand "<this folder itself>" "$PARENT"; fi
while IFS= read -r d; do
  is_shoot "$d" && add_cand "${d#"$PARENT"/}" "$d"
done < <(find "$PARENT" -mindepth 1 -maxdepth 1 -type d | sort)
[ ${#DIRS[@]} -gt 0 ] || { zenity --error --text="No folders with origin_0..5.dng found under:
$PARENT"; exit 1; }

LISTROWS=""; for l in "${LABELS[@]}"; do LISTROWS+="$l"$'\n'; done
PROMPT="Shoots found (${#DIRS[@]}) — select with Ctrl/Shift-click, then OK"
SELECTED=$(printf '%s' "$LISTROWS" | zenity --list --multiple --separator='|' \
  --title="$PROMPT" --column="Folder (multi-select)" --width=680 --height=420) || exit 0
[ -n "$SELECTED" ] || exit 0

OUTDIR=$(zenity --file-selection --directory --title="Output folder (panoramas land here)" \
  --filename="$PARENT/panoramas_out/") || exit 0
[ -n "$OUTDIR" ] || exit 0
mkdir -p "$OUTDIR"

ENGINE=$(zenity --list --title="Raw engine" --column="Pick" --column="Note" \
  darktable "camera-tuned default look" dcraw "libraw, flatter neutral look" \
  --width=560 --height=200) || exit 0
MODE=$(zenity --list --title="Blend mode" --column="Pick" --column="Note" \
  enblend "seam-cutting, crispest (default)" blend "feathered, no seams, softer near field" \
  --width=600 --height=200) || exit 0
FMT=$(zenity --list --title="Output format" --column="Pick" --column="Note" \
  "jpg"   "JPEG quality 92 — small, with GPano viewer tags (RECOMMENDED)" \
  "tif8"  "TIFF 8-bit LZW — lossless, half the size" \
  "tif16" "TIFF 16-bit LZW — EXPERIMENTAL: 16-bit layers raise enblend blob risk" \
  --width=640 --height=230) || exit 0
case "${FMT:-jpg}" in
  tif16) EXT=tif; BPPV=16 ;;
  tif8)  EXT=tif; BPPV=8  ;;
  jpg)   EXT=jpg; BPPV=8  ;;
esac
NSEL=$(printf '%s' "$SELECTED" | awk -F'|' '{print NF}')
zenity --question --text="Stitch $NSEL shoot(s)?
Engine: ${ENGINE:-darktable}   Mode: ${MODE:-enblend}   Format: ${FMT:-tif16}
Output: $OUTDIR" || exit 0

ok=0; fail=0; failed=""
LOGDIR="$OUTDIR/.logs"; mkdir -p "$LOGDIR"
exec 3> >(zenity --progress --pulsate --title="Stitching" 2>/dev/null)
n=0
IFS='|' read -ra SELS <<< "$SELECTED"
NSEL=${#SELS[@]}
dir_for(){ local want="$1" i; for i in "${!LABELS[@]}"; do [ "${LABELS[$i]}" = "$want" ] && { echo "${DIRS[$i]}"; return; }; done; }
while IFS= read -r line; do
  [ -n "$line" ] || continue
  d="$(dir_for "$line")"; [ -n "$d" ] || continue
  name="$(basename "$d")"; [ "$d" = "$PARENT" ] && name="$(basename "$PARENT")"
  n=$((n+1))
  out="$OUTDIR/${name}.${EXT}"
  echo "#[$n/$NSEL] $name" >&3 2>/dev/null || true
  RAW_ENGINE="${ENGINE:-darktable}" MODE="${MODE:-enblend}" BPP="$BPPV" \
  OPT_PTO="${OPT_PTO:-$HERE/examples/insta360_pro.geometry.pto}" \
  bash "$STITCH" "$d" "$out" >"$LOGDIR/$name.log" 2>&1
  if [ $? -eq 0 ] && [ -f "$out" ]; then
    ok=$((ok+1))
  else
    fail=$((fail+1)); failed+="  $name (log: $LOGDIR/$name.log)\n"
  fi
  echo "$((n*100/NSEL))" >&3 2>/dev/null || true
done <<< "$SELECTED"
echo "100" >&3 2>/dev/null || true
exec 3>&- 2>/dev/null || true
zenity --info --title="Batch complete" --text="OK: $ok   Failed: $fail$( [ -n "$failed" ] && printf '\n\n%b' "$failed" )
Output: $OUTDIR" && xdg-open "$OUTDIR" 2>/dev/null || true
