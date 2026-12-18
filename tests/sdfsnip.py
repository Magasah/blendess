from blendless import *
S = sdf
shape = S.box(1, 0.5, 0.7, radius=0.05) - S.cylinder(0.15, 2).rotate(90, 0, 0)   # hole through Z
blob  = S.sphere(0.3).union(S.capsule((0,0,0), (0,0.6,0), 0.12), k=0.08)        # smooth blend
mesh  = shape.mesh(res=96, material=MAT.steel)                                   # -> Mesh
model = Group(mesh, blob.mesh(res=48))
