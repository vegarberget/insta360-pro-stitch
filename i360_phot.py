import cv2, numpy as np, re, sys, os, json
# i360_phot.py <vig_optimize.pto> <srcdir> <photdir> [w h pp_x pp_y circle_r rmax]
# Bakes Hugin's fitted Vb/Vc/Vd vignetting polys into the sources, CLAMPED so
# the diverging rim (polys blow up x3-x9 and go negative) can't produce black
# holes after enblend. Default geometry: Insta360 Pro 3000x4000 rotated, pp(1500,2000).
photpto,srcdir,outdir=sys.argv[1:4]
CLAMP=float(os.environ.get('VIG_CLAMP','2.0'))
FLOOR=float(os.environ.get('VIG_FLOOR','0.2'))
W,H,px,py,rc,rmax=[int(x) for x in (sys.argv[4:10] if len(sys.argv)>10 else [3000,4000,1500,2000,2060,2500])]
os.makedirs(outdir,exist_ok=True)
ilines=[l for l in open(photpto) if l.startswith('i ')]
ys,xs=np.mgrid[0:H,0:W]
rpix=np.sqrt((xs-float(px))**2+(ys-float(py))**2)
u=(rpix/rmax)**2
inside=rpix<=rc
for i,l in enumerate(ilines):
    vb,vc,vd=[float(x) for x in re.search(r'Vb([-0-9.e+]+) Vc([-0-9.e+]+) Vd([-0-9.e+]+)',l).groups()]
    d=1+vb*u+vc*u**2+vd*u**3
    corr=np.where(d>1e-3,1.0/np.maximum(d,1e-3),999.0)
    corr=np.clip(corr,FLOOR,CLAMP)
    if os.environ.get('VIG_NORM','mean')=='center':
        norm=float(corr[np.hypot(*np.meshgrid(np.arange(W)-px,np.arange(H)-py))<400].mean())
    else:
        norm=corr[inside].mean()
    corr=(corr/max(norm,1e-6)).astype(np.float32)
    src=None
    for cand in (f'{srcdir}/lens{i}.tif',f'{srcdir}/lens{i}.tiff'):
        if os.path.exists(cand): src=cand; break
    im=cv2.imread(src,cv2.IMREAD_UNCHANGED)
    if im is None: sys.exit(f'missing source for lens{i} in {srcdir}')
    mx=np.iinfo(im.dtype).max if im.dtype.kind=='u' else 1.0
    if im.ndim==2:
        print(f'WARNING lens{i}: source is grayscale {im.shape} — converting (darktable produced mono?)',file=sys.stderr)
        im=cv2.cvtColor(im,cv2.COLOR_GRAY2BGR) if im.dtype==np.uint8 else cv2.cvtColor((im/257).astype(np.uint8),cv2.COLOR_GRAY2BGR).astype(np.uint16)*257
    out=(im.astype(np.float32)*corr[...,None] if im.ndim==3 else im.astype(np.float32)*corr).clip(0,mx).astype(im.dtype)
    if not cv2.imwrite(f'{outdir}/lens{i}.tif',out): sys.exit(f'imwrite failed lens{i}')
print('baked clamped vignetting ->',outdir)
