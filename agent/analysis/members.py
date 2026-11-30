import numpy as np, json
from scipy.spatial import cKDTree
from pathlib import Path
REPO = str(Path(__file__).resolve().parents[2]) + '/'  # repository root
d=np.load(REPO + r'benchmarks/01_l_bracket/stage2_mat/mat.npz')
V=d['vertices']; R=d['radii']
# nodes from voxel skeleton junction clusters (front half), mirrored for back
N={'L':(79,38,679),'BL':(688,38,88),'B13':(888,88,12),'BR':(1371,38,96),'C':(975,258,979),
   'R':(1912,162,712),'W':(962,500,1596)}
members=[('col','L',None),('bld','L','BL'),('bc1','BL','B13'),('bc2','B13','BR'),('tie','B13',None),
         ('rd','BR','R'),('ev','R',None),('al','C','BL'),('ar','C','BR'),('tl','C','L'),('tr','C','R'),
         ('wl','C','W'),('wt','W',None)]
ends={'col':(40,150,1975),'tie':(888,500,12),'ev':(1950,238,1025),'wt':(975,500,1975)}
tree=cKDTree(V)
out={}
for name,a,b in members:
    A=np.array(N[a],float); B=np.array(N[b] if b else ends[name],float)
    L=np.linalg.norm(B-A); t=(B-A)/L
    # MA points within the slab between A and B, inside a cylinder
    rel=V-A; s=rel@t; perp=rel-np.outer(s,t); dist=np.linalg.norm(perp,axis=1)
    sel=(s>0.2*L)&(s<0.8*L)&(dist<160)
    if name in ('tie',): sel=(s>0.15*L)&(s<0.95*L)&(dist<80)
    P=V[sel]; r=R[sel]
    if len(P)<10: print(name,'few pts',len(P)); continue
    # station analysis
    st=[]
    for f in np.linspace(0.25,0.75,5) if name!='tie' else np.linspace(0.2,0.9,5):
        m=sel&(np.abs(s-f*L)<40)
        Q=V[m]; 
        if len(Q)<6: continue
        c=Q.mean(0); q=Q-c; q=q-np.outer(q@t,t)
        w,U=np.linalg.eigh(q.T@q)
        W=U[:,2]; 
        ext=np.percentile(q@W,95)-np.percentile(q@W,5)
        nrm=np.cross(t,W); nrm/=np.linalg.norm(nrm)
        st.append(dict(f=round(float(f),2),c=np.round(c).tolist(),W=np.round(W,2).tolist(),n=np.round(nrm,2).tolist(),
                       width=round(float(ext)),r=round(float(R[m].mean()),1),npt=int(m.sum())))
    out[name]=dict(a=a,b=b,A=A.tolist(),B=B.tolist(),len=round(L),r_mean=round(float(r.mean()),1),stations=st)
    print(name,a,b,'L=%d'%L,'r=%.1f'%r.mean())
    for x in st: print('   ',x)
json.dump(dict(nodes=N,ends=ends,members=out),open(REPO + 'agent/analysis/members.json','w'),indent=1)
