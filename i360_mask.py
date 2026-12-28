import cv2,numpy as np,math,json,os,sys
src,rigp,outp=sys.argv[1:4]
rig=json.load(open(rigp))
f=3000.0/math.radians(rig['v_deg'])
os.makedirs(outp,exist_ok=True)
h,wd=4000,3000
ys,xs=np.mgrid[0:h,0:wd]
rpix=np.hypot(xs-1500,ys-2000)
def Ry(a): c,s=math.cos(a),math.sin(a); return np.array([[c,0,s],[0,1,0],[-s,0,c]])
def Rx(a): c,s=math.cos(a),math.sin(a); return np.array([[1,0,0],[0,c,-s],[0,s,c]])
def Rz(a): c,s=math.cos(a),math.sin(a); return np.array([[c,-s,0],[s,c,0],[0,0,1]])
for i,(y,p,r) in enumerate(rig['ypr']):
    G=Rz(math.radians(r))@Rx(math.radians(p))@Ry(math.radians(y))
    ax=G@np.array([0.,0,1.])
    el_axis=abs(math.degrees(math.asin(np.clip(-ax[1],-1,1))))
    r_cut=f*math.radians(90.0+el_axis+2.0)
    a=np.clip((r_cut-rpix)/120.0,0,1)
    th=np.degrees(np.arcsin(np.clip(rpix/f,0,1)))
    bowl=np.maximum(1.0/np.maximum(1.0,np.exp(np.clip(th-55,0,37)*0.05)),0.06)  # fade rim hard from 55deg
    im=cv2.imread(f'{src}/lens{i}.tif',cv2.IMREAD_UNCHANGED)
    if im.ndim==2: im=cv2.merge([im,im,im])
    cv2.imwrite(f'{outp}/lens{i}.tif',np.dstack([im,((a*bowl)*65535).astype(np.uint16)]))
print('circle-masked sources ->',outp)
