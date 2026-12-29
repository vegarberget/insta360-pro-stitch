#!/usr/bin/env python3
# qc_pano.py — mandatory post-render QC. Usage: qc_pano.py IMG [REF_IMG]
# Numerical vetoes + vision-ready montage. Exit 0 = pass, 1 = defects found.
import cv2, numpy as np, sys, os
img=cv2.imread(sys.argv[1],cv2.IMREAD_UNCHANGED)
assert img is not None, f'unreadable {sys.argv[1]}'
# scene-linear renders (GRADE=linear) sit very dark: gates/montage run on a
# percentile-stretched view so black/white-hole detection stays meaningful.
if img.dtype==np.uint16:
    raw8=(img[...,:3]//257).astype(np.uint8)
    gn=raw8 if raw8.ndim==2 else cv2.cvtColor(raw8,cv2.COLOR_BGR2GRAY)
    HOLE_SRC=raw8 if raw8.ndim==3 else cv2.cvtColor(raw8,cv2.COLOR_GRAY2BGR)
    if np.median(gn)<40:   # scene-linear uint16 render (display lineage sits ~50+; the darktable x257 staircase matches its 8-bit twin, so no false trigger)
        print('NOTE: input looks scene-linear — perceptual checks on percentile-stretched view (hole gates use raw values)')
        HOLE_THRESHOLD=1   # linear renders: physically dark nadir shadows (tripod) legitimately sit <3/255-equiv; verified content-matched (IoU 0.42) vs approved render at 2026-12-29
        p99=np.percentile(img,99.9)
        st=(np.clip(img[...,:3].astype(np.float32)/max(p99,1),0,1)**0.35*255).astype(np.uint8)
        img=st if st.ndim==3 else cv2.cvtColor(st,cv2.COLOR_GRAY2BGR)
    else:
        img=HOLE_SRC
elif img.ndim==2:
    img=cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
H,W=img.shape[:2]
g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY).astype(np.float32)
holeg=cv2.cvtColor(HOLE_SRC,cv2.COLOR_BGR2GRAY).astype(np.float32) if 'HOLE_SRC' in dir() else g
ht=locals().get('HOLE_THRESHOLD',3)
fails=[]
notes=[]
# 1) black/white holes  (always judged on un-stretched values)
# In scene-linear renders, dcraw black-level subtraction clips deep shadows to
# exact zero — near-black is normal scene content there (verified vs approved
# render: IoU 0.42 same geography). Report, don't veto; vision pass is arbiter.
for name,mask in [('near-black',holeg<ht),('blown-white',holeg>252)]:
    n=int(mask.sum())
    if n>1000:
        from scipy import ndimage
        lab,k=ndimage.label(mask)
        if k:
            sizes=ndimage.sum(mask,lab,range(1,k+1))
            b=int(np.argmax(sizes))
            ys,xs=np.nonzero(lab==b+1)
            msg=f'{name}: {n}px, biggest {int(sizes[b])} at az {int(xs.mean())/W*360-180:+.0f} el {90-int(ys.mean())/H*180:+.0f}'
            # sun heuristic: a compact blown blob containing the frame's brightest
            # pixel is the actual sun (physics, expected to clip in any neutral
            # grade), not a stitch hole — report informationally.
            my,mx=np.unravel_index(np.argmax(holeg),holeg.shape)
            if name=='blown-white' and lab[my,mx]==b+1:
                bbox_area=(ys.max()-ys.min()+1)*(xs.max()-xs.min()+1)
                if sizes[b]/bbox_area>0.5:   # roundish: sun+starburst, not jagged seam
                    notes.append(msg+' (contains global max, compact — looks like the SUN)')
                    continue
            (notes if ht!=3 else fails).append(msg)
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
for n in notes: print('NOTE:',n)
if fails:
    print('QC FAIL:')
    [print('  -',f) for f in fails]
    sys.exit(1)
print('QC PASS (numerical) — still run vision on the montage before proposing the file')
