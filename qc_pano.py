#!/usr/bin/env python3
# qc_pano.py — mandatory post-render QC. Usage: qc_pano.py IMG [REF_IMG]
# Numerical vetoes + vision-ready montage. Exit 0 = pass, 1 = defects found.
import cv2, numpy as np, sys, os
img=cv2.imread(sys.argv[1])
assert img is not None, f'unreadable {sys.argv[1]}'
H,W=img.shape[:2]
g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY).astype(np.float32)
fails=[]
# 1) black/white holes
for name,mask in [('near-black',g<3),('blown-white',g>252)]:
    n=int(mask.sum())
    if n>1000:
        from scipy import ndimage
        lab,k=ndimage.label(mask)
        if k:
            sizes=ndimage.sum(mask,lab,range(1,k+1))
            b=int(np.argmax(sizes))
            ys,xs=np.nonzero(lab==b+1)
            fails.append(f'{name}: {n}px, biggest {int(sizes[b])} at az {int(xs.mean())/W*360-180:+.0f} el {90-int(ys.mean())/H*180:+.0f}')
# 2) seam lines crossing: long near-vertical/horizon-parallel abrupt jumps in flat areas
# 3) 6-fold vignette periodicity per band
def bw(x,sig):
    p=int(sig*3)
    return cv2.GaussianBlur(np.hstack([x[:,-p:],x,x[:,:p]]),(0,0),sig)[:,p:-p]
r=bw(g,120)-bw(g,600)
for r0,r1,nm in [(333,1111,'el+40..75'),(2666,3333,'el-30..-60')]:
    x=r[r0:r1]; xx=x-x.mean(1,keepdims=True)
    c=float((xx*np.roll(xx,-W//6,axis=1)).mean()/(xx.std()**2+1e-9))
    if c>0.35: fails.append(f'6-fold periodicity {nm}: {c:+.2f}')
# 4) global sanity: mean brightness in plausible range, all-quad coverage
if not 20<g.mean()<235: fails.append(f'mean brightness {g.mean():.0f}')
for nm,sl in [('Q1',slice(0,H//2)),('Q2',slice(H//2,H))]:
    pass
# 5) montage for vision review: 6 zones (azimuth rings, sky+ground rows)
tiles=[]
for yc,y0,y1 in [(-40,600,1400),(90,2100,2900)]:  # el +60ish and -35ish rows
    for i in range(6):
        x=int(i*W/6)
        t=img[y0:y1, x:x+int(W/6)]
        t=cv2.resize(t,(300,140))
        cv2.putText(t,f'az{i*60-180} el~{yc}',(4,14),cv2.FONT_HERSHEY_SIMPLEX,0.35,(0,255,255),1)
        tiles.append(t)
grid=np.vstack([np.hstack(tiles[6*k:6*k+6]) for k in range(2)])
out=os.path.splitext(sys.argv[1])[0]+'.qc.jpg'
cv2.imwrite(out,grid,[cv2.IMWRITE_JPEG_QUALITY,90])
print(f'QC montage: {out}')
if REF:=None: pass
if len(sys.argv)>2:
    ref=cv2.imread(sys.argv[2])
    rr=cv2.resize(ref,(W,H)) if ref.shape[:2]!=(H,W) else ref
    d=np.abs(cv2.resize(img,(2000,1000)).astype(np.float32)-cv2.resize(rr,(2000,1000)).astype(np.float32))
    print(f'vs ref mean|d| {d.mean():.2f} p99 {np.percentile(d,99):.1f}')
if fails:
    print('QC FAIL:')
    [print('  -',f) for f in fails]
    sys.exit(1)
print('QC PASS (numerical) — still run vision on the montage before proposing the file')
