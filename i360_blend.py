import cv2,numpy as np,sys
# usage: i360_blend.py <layers_prefix (nona output "p2_")> <out.jpg>
pre,outp=sys.argv[1:3]
H,W=4000,8000
ys,xs=np.mgrid[0:H,0:W]
el=90-ys/H*180.0
az=(xs/W*360-180)*np.pi/180.0
def blur_wrap(a,sig):
    pad=int(sig*3)
    return cv2.GaussianBlur(np.hstack([a[:,-pad:],a,a[:,:pad]]),(0,0),sig)[:,pad:-pad]
acc=np.zeros((H,W,3),np.float64); wsum=np.zeros((H,W),np.float64)
for i in range(6):
    im=cv2.imread(f'{pre}{i:04d}.tif',cv2.IMREAD_UNCHANGED)
    am=255.0 if im[...,3].dtype==np.uint8 else 65535.0
    a=im[...,3].astype(np.float64)/am
    a=np.clip(blur_wrap(a,220.0),0,1)
    g=(im[...,:3] if im.ndim==3 else np.stack([im]*3,-1)).astype(np.float64)
    acc+=g*a[...,None]; wsum+=a
img=np.where(wsum[...,None]>1e-4,acc/np.maximum(wsum,1e-4)[...,None],0)
gray=img.mean(2)
fitm=(el>18)&(el<45)&(gray>25)&(gray<105)
def fit_channel(c):
    rows_=[]
    for e0 in np.arange(18,45,2.5):
        m=fitm&(el>=e0)&(el<e0+2.5)
        if m.sum()<20000: continue
        X=np.stack([np.ones(m.sum()),np.cos(az[m]),np.sin(az[m])],1)
        co,*_=np.linalg.lstsq(X,np.log(img[m,c]+1e-6),rcond=None)
        rows_.append((e0+1.25,*co))
    R=np.array(rows_); A=np.stack([R[:,0],np.ones(len(R))],1)
    return [np.linalg.lstsq(A,R[:,j+1],rcond=None)[0] for j in range(3)]
K=[fit_channel(c) for c in range(3)]
def model_ch(kk,E,AZ):
    Ec=np.minimum(E,46.0)
    p=kk[0][0]*Ec+kk[0][1]; a1=kk[1][0]*Ec+kk[1][1]; b1=kk[2][0]*Ec+kk[2][1]
    damp=np.exp(-np.maximum(E-45.0,0)/12.0)
    return np.exp(p+damp*(a1*np.cos(AZ)+b1*np.sin(AZ)))
mod_fit=np.stack([model_ch(K[c],el,az) for c in range(3)],-1)
coolm=(el>45)&(el<70)&(gray<80)
if coolm.sum()>50000:
    shares_cool=np.array([img[...,c][coolm].mean() for c in range(3)]); shares_cool/=shares_cool.sum()
    share_fit=mod_fit/np.maximum(mod_fit.sum(2,keepdims=True),1e-6)
    wc=np.clip((el-40)/25.0,0,1)[...,None]
    lum=mod_fit.mean(2)
    mod=lum[...,None]*3*(share_fit*(1-wc)+shares_cool[None,None,:]*wc)
else:
    mod=mod_fit
feather=np.clip((el-15)/10.0,0,1)
keep=np.clip((gray-105)/30.0,0,1)
w=(feather*(1-keep))[...,None]
out=img*(1-w)+mod*w
rng=np.random.default_rng(7)
out=out+(rng.normal(0,0.6,(H,W,1)))*w
prof=[float(np.median(gray[(el>=e)&(el<e+5)&(gray>60)])) for e in (-50,-60,-70,-80)]
base=np.median(gray[(el>-30)&(el>-50)&(gray>60)])
lift=np.clip(base/np.maximum(np.array(prof),1),1.0,1.35)
rows=np.arange(H); elr=90-rows/H*180
lp=np.interp(-elr,[-50,-60,-70,-85],[lift[0],lift[1],lift[2],lift[2]*0.85],left=1.0,right=lift[2]*0.85)
ramp=np.clip((-elr-50)/20.0,0,1)*(elr<0)
lmap=(1.0+(np.where(elr<0,lp,1.0)-1.0)*ramp)[:,None]
lmap=1.0+(lmap-1.0)*(1-np.clip((gray-160)/60.0,0,1))
out=out*lmap[...,None]
u8=np.where(wsum[...,None]>1e-4,out,0).clip(0,255).astype(np.uint8)
cv2.imwrite(outp,u8,[cv2.IMWRITE_JPEG_QUALITY,92])
print('blended ->',outp)
