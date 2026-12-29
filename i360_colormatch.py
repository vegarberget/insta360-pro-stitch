#!/usr/bin/env python3
# Overlap-driven photometric balance: per-lens ERP tiles (st_N.tif) are
# normalised pairwise in their shared rays so blend boundaries stop showing
# as petal/ring colour steps (per-lens auto-WB, veiling flare and sensor
# offsets are CONSTANT errors that radial vignetting gain cannot remove).
# Usage: i360_colormatch.py final.pto /tmp/xxx/st_
import sys, re, numpy as np, cv2

pto, pre = sys.argv[1:3]
ins = []
for line in open(pto):
    if line.startswith('i '):
        f = lambda k, d=0.0: (float(m.group(1)) if (m := re.search(rf'\b{k}(-?[\d.]+)', line)) else d)
        ins.append((f('y'), f('p'), f('v', 150.0)))
assert len(ins) == 6, 'expected 6 inputs'

raw = [cv2.imread(f'{pre}{i:04d}.tif', -1)[:, :, :3] for i in range(6)]
alpha = [cv2.imread(f'{pre}{i:04d}.tif', -1)[:, :, 3:] for i in range(6)]  # feather mode renders RGBA
wht = 255.0 if raw[0].dtype == np.uint8 else 65535.0
imgs = [r.astype(np.float32) for r in raw]
h, w = imgs[0].shape[:2]
STR = 6
xs = np.arange(0, w, STR); ys = np.arange(0, h, STR)
lon, lat = np.broadcast_arrays((xs[None, :] + .5) / w * 2 * np.pi - np.pi,
                               np.pi / 2 - (ys[:, None] + .5) / h * np.pi)
V = np.stack([np.cos(lat) * np.sin(lon), -np.sin(lat), np.cos(lat) * np.cos(lon)], -1)

def axis(yaw, pitch, sgn):
    y, p = np.radians(yaw) * sgn, np.radians(pitch)
    return np.array([np.cos(p) * np.sin(y), -np.sin(p), np.cos(p) * np.cos(y)])

# yaw-sign calibration: each lens's valid-mask centroid azimuth must match its yaw
sgn = None
for s in (1, -1):
    ok = True
    for (y, p, v) in ins:
        ang = np.degrees(np.arccos(np.clip(V @ axis(y, p, s), -1, 1)))
        m = ang < v / 2 - 12
        if m.sum() < 100: ok = False; break
        az = np.degrees(np.arctan2(V[m, 0], V[m, 2]))
        c = np.arctan2(np.sin(np.radians(az)).mean(), np.cos(np.radians(az)).mean())
        if abs(((np.degrees(c) - y + 180) % 360) - 180) > 8: ok = False; break
    if ok: sgn = s; break
if sgn is None: raise SystemExit('axis calibration failed')
valid = [np.degrees(np.arccos(np.clip(V @ axis(y, p, sgn), -1, 1))) < v / 2 - 12
         for (y, p, v) in ins]

pairs = [(i, j) for i in range(6) for j in range(i + 1, 6)
         if abs(((ins[i][0] - ins[j][0] + 180) % 360) - 180) < 90]

# --- gains: ratio of unsaturated means over the overlap ---
lr = {}
for (i, j) in pairs:
    ov = valid[i] & valid[j]
    if ov.sum() < 400: continue
    A = imgs[i][::STR, ::STR][ov]; B = imgs[j][::STR, ::STR][ov]
    # robust window on LUMA (a warm window moving between lenses is real scene
    # content, not an error; only persistent across-the-board shifts are lens
    # offsets), then per-channel means over the surviving pixels
    la = A.mean(1); lb = B.mean(1)
    lo, hi = max(np.percentile(la, 15), np.percentile(lb, 15)), \
             min(np.percentile(la, 85), np.percentile(lb, 85))
    keep = (la > lo) & (la < hi) & (lb > lo) & (lb < hi)
    if keep.sum() < 200: continue
    ra, rb = A[keep].mean(0), B[keep].mean(0)
    l = np.log(ra / rb + 1e-9)
    lc = l.mean()                 # common-mode ~ luminance correction (keep)
    l = lc + (l - lc) * 0.3       # chroma deviations: dampen (window light bias)
    lr[(i, j)] = np.clip(l, -0.15, 0.15)

M = np.zeros((len(lr) + 1, 6)); rhs = np.zeros((len(lr) + 1, 3))
for r, ((i, j), l) in enumerate(sorted(lr.items())):
    M[r, j] = 1; M[r, i] = -1; rhs[r] = l
M[-1] = 1; rhs[-1] = 0
gx = np.linalg.lstsq(M, rhs, rcond=None)[0]

# --- offsets after gains (median difference, loop LSQ) ---
Mo = np.zeros((len(lr) + 1, 6)); rhso = np.zeros((len(lr) + 1, 3))
for r, (i, j) in enumerate(sorted(lr)):
    ov = valid[i] & valid[j]
    A = imgs[i][::STR, ::STR][ov] * np.exp(gx[i])
    B = imgs[j][::STR, ::STR][ov] * np.exp(gx[j])
    Mo[r, j] = 1; Mo[r, i] = -1; rhso[r] = np.median(B - A, 0)
Mo[-1] = 1
off = np.linalg.lstsq(Mo, rhso, rcond=None)[0]

for i in range(6):
    g = np.exp(np.clip(gx[i], np.log(0.5), np.log(2.0)))
    o = np.clip(off[i], -0.12 * wht, 0.12 * wht)
    print(f'lens{i}: gain={np.round(g,3).tolist()} off={np.round(o, 1).tolist()}')
    out = np.clip(imgs[i] * g + o, 0, wht).astype(raw[0].dtype)
    if alpha[i].shape[-1]:
        out = np.concatenate([out, alpha[i]], axis=2)   # keep feather masks intact
    cv2.imwrite(f'{pre}{i:04d}.tif', out)
print(f'colour-matched {len(lr)} pairs (yaw sign {sgn:+d})')
