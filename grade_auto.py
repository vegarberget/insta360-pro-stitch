#!/usr/bin/env python3
"""Auto-grade a scene-linear panorama (GRADE=linear output) into a display
JPEG — a neutral, scene-adaptive share file, not an artistic grade.

Curve: normalize to the p99.9 highlight, apply a gamma-style transfer
(default 0.45, ~ between sRGB 1/2.2 and a filmic toe lift). Deliberately
NO contrast S-curve: S-curves quantize smooth sky gradients and re-introduce
the banding the linear chain exists to avoid. For creative grading, open the
16-bit linear master in darktable instead.

Usage: grade_auto.py LINEAR_IN.TIF OUT.jpg [GAMMA=0.45] [WHITE_PERCENTILE=99.9]
"""
import sys
import cv2
import numpy as np

def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    gamma = float(sys.argv[3]) if len(sys.argv) > 3 else 0.45
    wpct = float(sys.argv[4]) if len(sys.argv) > 4 else 99.9
    img = cv2.imread(src, cv2.IMREAD_UNCHANGED)
    assert img is not None, f"unreadable {src}"
    if img.dtype != np.uint16:
        sys.exit(f"{src} is {img.dtype}, expected uint16 (GRADE=linear output)")
    x = img[..., :3].astype(np.float32)
    white = float(np.percentile(x, wpct))
    assert white > 0, "image is all black"
    v = np.clip(x / white, 0.0, 1.0) ** gamma * 255.0
    cv2.imwrite(dst, v.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])
    print(f"auto-graded: {dst} (white p{wpct}={white:.0f}, gamma {gamma})")

if __name__ == "__main__":
    main()
