#!/usr/bin/env python3
# Per-lens radial vignetting bundle: solves scene(ray) x lens_gain_i(theta)
# from the 6 ERP tiles' mutual overlaps (dark-arch / "two edges side by side"
# mitigation standard in multi-fisheye rigs). Gain = smooth radial poly per
# lens, mean-normalized so global exposure is untouched.
# Usage: i360_vigbundle.py final.pto /tmp/xxx/st_   (VIG_BUNDLE_MAX=4.0)
import sys, re, math, numpy as np, cv2

pto, pre = sys.argv[1:3]
VMAX = float(__import__('os').environ.get('VIG_BUNDLE_MAX', '4.0'))
ins = []
for line in open(pto):
    if line.startswith('i '):
        f = lambda k, d=0.0: (float(m.group(1)) if (m := re.search(rf'\b{k}(-?[\d.]+)', line)) else d)
        ins.append((f('y'), f('p'), f('v', 150.0)))
assert len(ins) == 6, 'expected 6 inputs'
raw = []
for i in range(6):
    im = cv2.imread(f'{pre}{i:04d}.tif', cv2.IMREAD_UNCHANGED)
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.ndim == 3 and im.shape[2] == 1:
        im = cv2.cvtColor(im[:, :, 0], cv2.COLOR_GRAY2BGR)
    raw.append(im)
alpha = [im[:, :, 3:] if im.shape[2] == 4 else None for im in raw]
wht = 255.0 if raw[0].dtype == np.uint8 else (255.0 if raw[0].max() <= 300 else 65535.0)
imgs = [im[:, :, :3].astype(np.float32) for im in raw]
h, w = imgs[0].shape[:2]

def axes(sgn):
    out = []
    for (y, p, v) in ins:
        yr, pr = math.radians(y) * sgn, math.radians(p)
        out.append(np.array([math.cos(pr) * math.sin(yr), -math.sin(pr), math.cos(pr) * math.cos(yr)]))
    return out

# full-res ray grid (separable)
lon = (np.arange(w)[None, :] + .5) / w * 2 * np.pi - np.pi
lat = np.pi / 2 - (np.arange(h)[:, None] + .5) / h * np.pi
Vx = np.cos(lat) * np.sin(lon); Vy = -np.sin(lat) * np.ones_like(Vx); Vz = np.cos(lat) * np.cos(lon)
cl = np.clip

# yaw-sign calibration on subsample (cheap, same rule as colormatch)
STR = 6
sv = np.stack([Vx[::STR, ::STR], Vy[::STR, ::STR], Vz[::STR, ::STR]], -1)
sgn = None
for s in (1, -1):
    ok = True
    for A, (y, p, v) in zip(axes(s), ins):
        ang = np.degrees(np.arccos(cl(sv @ A, -1, 1)))
        m = ang < v / 2 - 12
        if m.sum() < 100: ok = False; break
        az = np.degrees(np.arctan2(sv[m, 0], sv[m, 2]))
        c = np.arctan2(np.sin(np.radians(az)).mean(), np.cos(np.radians(az)).mean())
        if abs(((np.degrees(c) - y + 180) % 360) - 180) > 8: ok = False; break
    if ok: sgn = s; break
if sgn is None: raise SystemExit('axis calibration failed')

AX = axes(sgn)
TH = []          # per-lens theta map, full res
VALID = []       # per-lens usable region (inside circle minus rim guard)
for A, (y, p, v) in zip(AX, ins):
    th = np.degrees(np.arccos(cl(Vx * A[0] + Vy * A[1] + Vz * A[2], -1, 1)))
    TH.append(th)
    VALID.append(th < v / 2 - 6)
NB, RMAX = 16, 72.0
edges = np.linspace(0, RMAX, NB + 1)
noise = 0.02 * wht
# per-pixel count of lenses covering it (for identifiability: a lens can only
# be measured where at least one OTHER lens sees the same ray)
COV = np.zeros((h, w), np.uint8)
for m in VALID:
    COV += m

g = [np.ones((3, NB + 1)) for _ in range(6)]   # per-channel, per-theta gain nodes
for it in range(4):
    # scene estimate: mean of gain-corrected lenses over covering rays
    acc = np.zeros((h, w, 3), np.float32); wsum = np.zeros((h, w), np.float32)
    for i in range(6):
        gi = np.stack([np.interp(TH[i], edges, g[i][c]) for c in range(3)], -1)
        m = VALID[i]
        acc[m] += imgs[i][m] * gi[m]; wsum[m] += 1.0
    S = np.where(wsum[..., None] > 1e-3, acc / np.maximum(wsum[..., None], 1e-3), np.nan).astype(np.float32)
    lum = np.nanmean(S, 2)
    # refit each lens's per-channel radial gain from S/img ratio, measured
    # ONLY where a second lens exists; cubic log-fit extrapolates beyond
    for i in range(6):
        imlum = imgs[i].mean(2)
        # scale-adaptive noise floor (absolute 6%-of-white killed all dark
        # ground/rim pixels in night scenes — exactly where vignette lives)
        floor = np.percentile(imlum[VALID[i]], 3)
        base = VALID[i] & (COV >= 2) & np.isfinite(lum) & (imlum > floor) & (imlum < 0.97 * wht)
        bx = []
        bg = np.zeros((3, NB + 1))
        have = np.zeros(NB + 1, bool)
        for b in range(NB + 1):
            m = base & (TH[i] >= edges[max(b - 1, 0)]) & (TH[i] < edges[min(b + 1, NB)])
            if m.sum() < max(300, 0.0005 * w * h): continue
            for c in range(3):
                r = S[m, c] / np.maximum(imgs[i][m, c], 1.0)
                r = r[np.isfinite(r)]
                bg[c, b] = np.median(r) if r.size > m.sum() * 0.5 else np.nan
            bx.append(edges[b]); have[b] = True
        if have.sum() >= 4:
            for c in range(3):
                ok = have & np.isfinite(bg[c])
                if ok.sum() < 4: continue
                p = np.polyfit(np.array(bx)[ok], np.log(bg[c][ok]), 3)
                fit = np.exp(np.polyval(p, edges))
                if np.all(np.isfinite(fit)): g[i][c] = fit
    # normalize: centre gains -> 1 per channel, all lenses
    for i in range(6):
        g[i] = np.clip(g[i] / g[i][:, :1], 1.0 / VMAX, VMAX)

for i in range(6):
    gi = np.stack([np.interp(TH[i], edges, g[i][c]) for c in range(3)], -1)
    gi = np.nan_to_num(gi, nan=1.0)   # never let a failed fit paint tiles
    out = np.clip(imgs[i] * gi, 0, wht).astype(raw[0].dtype)
    if alpha[i] is not None: out = np.concatenate([out, alpha[i]], axis=2)
    cv2.imwrite(f'{pre}{i:04d}.tif', out)
    print(f'lens{i}: R@72={g[i][2][-1]:.2f} G@72={g[i][1][-1]:.2f} B@72={g[i][0][-1]:.2f}')
print(f'vig-bundled {it + 1} iters RGB (yaw sign {sgn:+d})')
