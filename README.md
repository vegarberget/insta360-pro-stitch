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
| `CHROMA_MEDIAN` | chroma-only median radius on each lens frame, kills high-ISO hot-pixel speckle (default 3; `0` disables) |
| `COLOR_MATCH` | overlap-driven per-lens colour/brightness balance between render and blend (default 1; `0` disables). Fixes the petal/ring seams caused by per-DNG auto-WB differences (dcraw `-a`); measures lens pairs over real shared rays, loop-consistent least squares, chroma damped 30% so scene light doesn't bias the fit |
| `KEEP_TMP` | keep the scratch directory after a run for debugging (`1` = keep) |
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

`GRADE=linear ./stitch_insta360.sh SHOOT out.tif` — **true 16-bit**: forces the
dcraw engine with `-4` (scene-linear, no display curve), so the six lens layers
enter nona/enblend carrying the full 12-bit sensor range. Grade the stitched
file afterwards in darktable's scene-referred pipeline. Measured on a winter
test set: after a +3 EV grading push, the linear lineage kept 40% more
gradation levels in dark sky than any 8-bit/display lineage (where banding
starts); enblend also rolled clean (true dither data seems kinder to its seam
statistics than 16-bit-wrapped 8-bit, which is measurably blob-prone).
`qc_pano.py` auto-detects linear renders (stretches the perceptual checks,
reports physically-dark nadir shadows as informational).

`DCRAW_WB` picks the dcraw white balance: `average` (default — whiteness
average, superb on snow/overcast/daylight), `camera` (as-shot EXIF tags), or
explicit 14.3 fixed-point multipliers (`DCRAW_WB="2048 1700 2048 1900"`).
Average-WB assumes a neutral subject — **night / Milky-Way frames should use
`camera`** (a black ground fools the average).

`AUTO_GRADE=1` (with `GRADE=linear`) also writes `<out>_graded.jpg`: a neutral
auto-grade of the linear master (white point p99.9, gamma `AUTO_GRADE_GAMMA`,
default 0.45) for instant viewing/sharing — no S-curve, so sky gradients stay
band-free. The 16-bit linear master is still kept for serious grading.

Milky Way recipe: `GRADE=linear DCRAW_WB=camera AUTO_GRADE=1 ./stitch_insta360.sh SHOOT milky.tif`
— then grade the master in darktable: exposure lift → denoise (scene-referred,
before tone) → Sigmoid → 16-bit export.

## Night sky & Milky Way

A 360° night panorama is where this pipeline earns its keep: the sky gradient
is exactly where 8-bit lineages band, and the six-lens blend is exactly where
bad data handling shows as seams.

**Shooting (Insta360 Pro):**
- Longest exposure, lowest ISO that stays above read noise — typically 8–15 s
  at ISO 1600–3200. RAW only, no in-camera enhancement.
- **Set white balance manually** (e.g. 4000 K — warm enough for the galactic
  core's dust, cool enough to keep airglow and the blue zenith natural).
  Never AWB: each lens sees a different sky/ground ratio, so six lenses get
  six different auto-WBs and the blend shows it as radial seams. A fixed K
  value applies identical multipliers to all six.
- The Pro triggers all shutters simultaneously, so stars don't ghost between
  lenses. Moonless night; keep some dim foreground (hut, airglow, light
  painting) so the nadir region has real features.
- Expect the sun rule reversed: light pollution domes and moonrise will clip
  just like the sun does in daytime — that is physics, QC reports them
  informationally.

**Stitching — keep everything in scene-linear:**

```
GRADE=linear DCRAW_WB=camera AUTO_GRADE=1 ./stitch_insta360.sh SHOOT milky.tif
```

- `GRADE=linear` — dcraw `-4`: the six layers enter nona/enblend carrying the
  untouched 12-bit sensor range, no display curve anywhere in the blend.
  Measured on a real set: after a +3 EV grading push the linear lineage holds
  ~40 gradation levels in dark sky where the 8-bit lineage had 28 — and the
  gap widens as scenes get darker (night is the extreme case). True 16-bit
  dither data also keeps enblend's seam annealing calm (the blob-prone
  pathology was 16-bit-wrapped-8-bit staircase data, not bit depth itself).
- `DCRAW_WB=camera` — honors your 4000 K tag. The default `average`
  (whiteness) is superb in daylight but assumes a neutral subject; a black
  ground at night fools it warm.
- `AUTO_GRADE=1` — writes `milky_graded.jpg`, a neutral share-file grade
  (white point p99.9, gamma `AUTO_GRADE_GAMMA`, no S-curve: S-curves quantize
  smooth sky gradients and would re-introduce the banding). Fine for preview;
  not the deliverable.

**Developing (darktable, on the linear master `milky.tif`):**
1. Exposure lift until the sky sits where you want it (start ~+2 EV).
2. **Denoise before any tone shaping**, in scene-referred mode — untouched
   linear data has clean noise statistics; this is the second payoff of
   deferring the display curve. (profiled/spectral denoise.)
3. Sigmoid rather than Filmic for tone: gentler on gradients, less risk of
   re-banding the sky you just protected.
4. Subtle radial/vignette correction if desired — the photometric bake already
   equalized lens falloff, so heavy post vignetting will re-break seam match.
5. Export 16-bit TIFF as the master; convert to JPEG only as the final share
   step (JPEG's own quantization then happens once, after all decisions).

Zenith softness and nadir tripod smear remain geometric facts of the rig;
patch the nadir in post (darktable's reshop or a copy of the zenith) if the
composition needs it.

## Engine choice (measured on a real Insta360 Pro winter set)

| | darktable ≥5.6 (host) | dcraw/libraw `-a` |
|---|---|---|
| snow white balance | neutral cool (+1.6) | neutral (−0.3) |
| look | cool blue-shadow snow, protected highlights | slightly warm, harder sun clipping |
| portability | needs modern darktable (Debian trixie's 5.0.x renders this camera MONOCHROME — bug) | works anywhere libraw ≥0.21 exists |

Concretely: in sun-on-snow scenes the dcraw lineage hard-clips glint near the
nadir/tripod region (~1–2 % of pixels >252 in two measured runs, host and
sandbox identical) where darktable's filmic holds ~0.03 %. `qc_pano.py`'s
blown-white gate is calibrated on darktable lineage, so it will flag such
rolls — engine trait, not a stitching bug. Use the darktable engine where
available, or grade highlights from a `GRADE=linear` master.

`RAW_ENGINE=dcraw` automatically adds `-a` (average-whiteness WB): Insta360 Pro
DNG as-shot WB tags are wrong for libraw — default gives a ~50-level green cast.

## Flatpak

A self-contained desktop app (GUI + full pipeline, no host dependencies):
built from `flatpak/io.github.vegarberget.Insta360Stitch.json`, which forks
Flathub's proven `net.sourceforge.Hugin` recipe and adds LibRaw, a static
ImageMagick, Python 3.12 with numpy/opencv/scipy wheels, and the stitch
scripts + tkinter GUI.

```bash
# build & install (needs flatpak + flatpak-builder and the 26.08 runtime+SDK)
flatpak install -y flathub org.freedesktop.Platform//26.08 org.freedesktop.Sdk//26.08
cd flatpak && flatpak-builder --user --install --force-clean build io.github.vegarberget.Insta360Stitch.json
flatpak run io.github.vegarberget.Insta360Stitch          # GUI
# or make a shareable single-file bundle:
flatpak build-bundle repo insta360-stitch.flatpak io.github.vegarberget.Insta360Stitch
```

Sandbox specifics (all deliberate):
- **Output naming**: batch runs write a timeline-ready chain — selected
  shoots sorted oldest first by the timestamp embedded in the folder
  name (`PIC_YYYY_MM_DD_HH_MM_SS`; mtime only as fallback),
  named `pano-001.jpg`,
  `pano-002.jpg`, … Numbers are consumed only by successful stitches
  (no gaps for Kdenlive image sequences), the chain continues from the
  highest existing number across runs (nothing is ever overwritten),
  and failures drop a `pano-NNN.jpg.failed` marker instead of a frame.
- **Desktop theme follow**: at startup and live (3 s poll) the GUI reads the
  Omarchy-applied theme from `~/.local/state/omarchy/current/theme/colors.toml`
  and restyles itself — pills, accents, everything — via a dynamically
  registered ttkbootstrap theme. Falls back to Catppuccin Mocha when no
  Omarchy state exists (non-Omarchy machines).
- **GPano markers on every output**: equirectangular XMP is embedded in JPEG
  (APP1, pure python) and TIFF (exiv2 tag 700), so viewers/players recognize
  the pano without sidecars. Outputs carry no alpha channel.
- **Engine is dcraw/libraw** — darktable is too large for the sandbox; the
  script's auto-fallback covers it.
- **`--fine-mask` enblend** (via `ENBLEND_EXTRA`, set by the launcher): enblend
  4.2's coarse-mask annealer segfaults on aarch64/gcc-16 builds; fine-mask
  skips that path and searches seams at full resolution.
- **Choosing a blend mode**: `enblend` cuts crisp seams but (a) receives the
  lens rectangles with no circular mask, so clamp-amplified circle-edge pixels
  can win near the nadir, and (b) has no horizontal wrap, leaving a colour
  step at the ±180° seam (measured ~7× control, both modes of day, visible
  mainly in night scenes). `MODE=blend` (circular masks + feather) removes
  both: nadir arch 17→5.7, wrap step 112.8→0.8 on a night test. Near-field
  parallax at the nadir remains as a soft crossfade either way — scene
  geometry, not pipeline. Prefer `feather` for night / close-ground scenes.
- **Scratch goes to disk** (`TMPDIR` under the app cache): the sandbox `/tmp`
  is a 2.4 G tmpfs, too small for 8000×4000×6 blends.
- Validated end-to-end inside the sandbox: test2 set → 8000×4000 panorama,
  numerically matching a host dcraw-engine render.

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
