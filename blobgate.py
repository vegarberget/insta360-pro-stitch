#!/usr/bin/env python3
"""Soft-dark-blob gate for stitched panoramas.

Detects translucent blurry dark blobs (enblend vesica artifacts) that the
near-black gate misses: smooth (low local texture), meaningfully darker than
their immediate surround, medium-sized. Prints one line per suspect.
Exit 0 = clean, 1 = suspects found.

Usage: blobgate.py IMG.jpg|IMG.tif
Tuning env: BG_LEVELS(max delta), BG_MIN(min area px), BG_MAX(max area px)
"""
import sys, os, cv2, numpy as np

img = cv2.imread(sys.argv[1], cv2.IMREAD_UNCHANGED)
assert img is not None, f"unreadable {sys.argv[1]}"
if img.dtype == np.uint16:
    img = (img[..., :3] // 257).astype(np.uint8)
g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
g8 = g
g = g.astype(np.float32)
H, W = g.shape

# surround: wide Gaussian (blob is ~700px wide; median windows that size are unusable)
sur = cv2.GaussianBlur(g, (0, 0), 250, borderType=cv2.BORDER_REFLECT)
dark = (sur - g > 22) & (g < 140)

# low local texture: blob interiors are blur, trees/rocks are not
lap = cv2.Laplacian(g, cv2.CV_32F)
tex = np.sqrt(np.abs(cv2.blur(lap*lap, (31, 31))) - cv2.blur(np.abs(lap), (31, 31))**2)
lowtex = tex < 5.5

mask = (dark & lowtex).astype(np.uint8)
mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))

n, lab, stats, cen = cv2.connectedComponentsWithStats(mask, 8)
A_MIN = int(os.environ.get("BG_MIN", 8000))
A_MAX = int(os.environ.get("BG_MAX", 500000))
suspects = []
for i in range(1, n):
    a = stats[i, 4]
    if not (A_MIN <= a <= A_MAX):
        continue
    x, y = cen[i]
    az, el = x/W*360-180, 90-y/H*180
    depth = float((sur - g)[lab == i].mean())
    suspects.append((a, az, el, depth))

total = sum(a for a, *_ in suspects)
if suspects:
    for a, az, el, depth in sorted(suspects, reverse=True):
        print(f"BLOB area={a} az={az:+.0f} el={el:+.0f} depth={depth:.1f}")
    print(f"DIRTY total={total}")
    sys.exit(1)
print("CLEAN")
sys.exit(0)
