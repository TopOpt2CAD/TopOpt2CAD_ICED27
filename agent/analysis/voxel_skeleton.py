import numpy as np, networkx as nx
from skimage.morphology import skeletonize
from scipy import ndimage
from pathlib import Path
REPO = str(Path(__file__).resolve().parents[2]) + '/'  # repository root
d=np.load(REPO + r'benchmarks/01_l_bracket/stage0_input/voxels.npz')
occ=d['occupied']; sol=d['solid']
f=2
g=np.kron(occ.astype(np.uint8), np.ones((f,f,f),np.uint8)).astype(bool)
g=np.pad(g,1)
sk=skeletonize(g)
idx=np.argwhere(sk)
pitch=50.0/f
P=(idx-1+0.5)*pitch
G=nx.Graph()
s=set(map(tuple,idx))
for t in s:
    G.add_node(t)
    for dx in (-1,0,1):
        for dy in (-1,0,1):
            for dz in (-1,0,1):
                if (dx,dy,dz)==(0,0,0): continue
                u=(t[0]+dx,t[1]+dy,t[2]+dz)
                if u in s: G.add_edge(t,u)
def pos(t): return tuple(np.round((np.array(t)-1+0.5)*pitch).astype(int))
deg=dict(G.degree())
J=[t for t in G if deg[t]>=3]; E=[t for t in G if deg[t]==1]
# cluster junction voxels
JG=G.subgraph(J); clusters=list(nx.connected_components(JG))
cid={}
for i,c in enumerate(clusters):
    for t in c: cid[t]=i
cent=[np.mean([pos(t) for t in c],0) for c in clusters]
print('skel voxels',len(s),'junction clusters',len(clusters),'ends',len(E))
for i,c in enumerate(cent): print('J%d'%i, np.round(c).astype(int))
for e in E: print('end', pos(e))
# trace branches
H=G.copy(); H.remove_nodes_from(J)
for comp in nx.connected_components(H):
    comp=list(comp)
    # attachments
    att=set()
    for t in comp:
        for u in G[t]:
            if u in cid: att.add(cid[u])
    ends=[t for t in comp if deg[t]==1]
    pts=np.array([pos(t) for t in comp])
    print('branch n=%d att=%s ends=%s  bbox=%s..%s'%(len(comp),sorted(att),[pos(e) for e in ends],pts.min(0),pts.max(0)))
