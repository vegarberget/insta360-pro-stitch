# insta360-pro-stitch

Stitch six Insta360 Pro **DNG** frames into a full equirectangular 360°
panorama — 100 % locally on Linux (including ARM), no cloud, no Insta360
Studio. Built and tuned on a 6-lens Insta360 Pro shooting winter scenes;
the pipeline is Hugin CLI + enblend + darktable-cli.

```
DNG ──darktable──► TIFF ──rotate──► fisheye ──cpfind/autooptimiser──► poses
    ──vig_optimize──► photometric vignetting fit ──bake──► corrected sources
    ──nona──► layers ──enblend──► equirect ──GPano XMP──► viewable everywhere
```

## Requirements

- `darktable` (CLI, with working config dir; `DTCFG` env)
- `hugin-tools`: `cpfind cpclean autooptimiser pto_var vig_optimize nona`
- `enblend` (hugin-enblend / enblend)
- ImageMagick (`magick`)
- Python 3 with `numpy` + `opencv` (baking/QC; any venv, point `STITCHPY` at it)

## Usage

```bash
# basic: dir must contain origin_0.dng … origin_5.dng
./stitch_insta360.sh /path/to/shootdir pano.jpg

# reproducible orientation (recommended after your first good stitch):
OPT_PTO=examples/insta360_pro.geometry.pto ./stitch_insta360.sh shootdir pano.jpg

# feather-blend mode (circular masks, no seam cutting; better poles,
# softer near-field transitions):
MODE=blend ./stitch_insta360.sh shootdir pano.jpg

# lossless output:
BPP=16 ./stitch_insta360.sh shootdir pano.tif
```

QC any render before you trust it:

```bash
python3 qc_pano.py pano.jpg [reference.jpg]   # exit 1 = defects vetoed
```

## Tuning knobs

| env | meaning |
|---|---|
| `OPT_PTO` | pinned optimized project (stable geometry) |
| `REFIT_PHOT=1` | re-run `vig_optimize` instead of the pinned vignette fit |
| `VIG_CLAMP` | bake gain ceiling (default 2.0; see trade-off below) |
| `VIG_FLOOR` | bake gain floor (default 0.2; 0.35 avoids blend holes) |
| `MODE` | `enblend` (default) or `blend` |
| `RIG` | rig definition JSON |
| `DTCFG` | darktable config dir |
| `BPP` | export bit depth (8/16) |
| `STITCHPY` | python with cv2+numpy |

## `rig6.json`

Lens yaw/pitch/roll for the Insta360 Pro derived from a feature-matched
solve (`f_px` 1198 @ 3000×4000 rotated frames). Your unit may sit a few
tenths of a degree off; re-solve with `cpfind`/`autooptimiser` if seams
show at the horizon.

## Hard-won caveats (read before filing issues :)

1. **Enblend seam search is stochastic** (annealing). Successive runs vary
   ~10 gray levels and occasionally place a seam (or a crossfade) right over
   an object. Re-roll and keep the best; `qc_pano.py` helps you score rolls.
2. **Never optimize a single metric over a roll lottery without vetoes.**
   A stronger vignette clamp removes the 6-fold "leaves" but can make
   enblend undershoot to black vesica blobs where two dark rims meet;
   always gate on near-black/white blob count too.
3. **Translucent shapes with rainbow edges in crossfade zones = lens flare**
   ghosting (flare is pinned per-lens and moves with viewpoint). Geometry
   cannot fix it; seam placement can hide it; prevention is at shoot time.
4. **Near-field parallax** (objects < ~2 m): lenses are 60° apart, so close
   twigs/tripod shift by degrees between views. Feather blend shows it as
   soft double images; hard seams show a single kink. No stitcher escapes it.
5. **`darktable-cli` 16-bit export may be bit-depth theatre**: if 16-bit
   output equals 8-bit × 257, no extra data exists — check before shipping
   huge TIFFs.
6. Giant-sigma OpenCV blurs OOM (11 GB, silently SIGKILLed); use
   separable `scipy.ndimage.gaussian_filter1d` for wrap-around azimuth
   filtering.
7. The bundled `phot_calib.pto` is the pinned vignette fit from the sample
   scene. Different lighting/lenses → set `REFIT_PHOT=1` and re-pin.

## Files

| file | role |
|---|---|
| `stitch_insta360.sh` | the pipeline |
| `i360_phot.py` | clamped photometric vignette bake (VIG_CLAMP/FLOOR/NORM) |
| `i360_mask.py` | circular masks inside lens FOV for blend mode |
| `i360_blend.py` | feather blender + horizon sky model |
| `qc_pano.py` | numerical vetoes + vision montage for every render |
| `rig6.json` | Insta360 Pro rig definition |
| `phot_calib.pto` | pinned vignette fit (scene sample) |
| `examples/` | pinned geometry + fitted-calib examples |

## Engine choice (measured on a real Insta360 Pro winter set)

| | darktable ≥5.6 (host) | dcraw/libraw `-a` |
|---|---|---|
| snow white balance | neutral cool (+1.6) | neutral (−0.3) |
| look | cool blue-shadow snow, protected highlights | slightly warm, harder sun clipping |
| portability | needs modern darktable (Debian trixie's 5.0.x renders this camera MONOCHROME — bug) | works anywhere libraw ≥0.21 exists |

`RAW_ENGINE=dcraw` automatically adds `-a` (average-whiteness WB): Insta360 Pro
DNG as-shot WB tags are wrong for libraw — default gives a ~50-level green cast.

## Container

```bash
podman build -t insta360-stitch .
podman run --rm -v "$SHOOT:/in:ro" -v "$OUTDIR:/out" insta360-stitch   # pano.jpg lands in $OUTDIR
# tune via -e: OUT=/out/pano.tif RAW_ENGINE=dcraw MODE=blend BPP=16
```
Verified host-vs-container output parity (mean within 0.1 level). The container
defaults to `RAW_ENGINE=dcraw` because of the trixie darktable mono bug above.
A zenity GUI for batch folders (`insta360-stitch-gui.sh`) is provided for desktop use.

## License

MIT — see LICENSE.
