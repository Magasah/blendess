from blendless import *
S = sdf
# mechanical: block with holes, rounded cut, engraved star
part = S.box(1, 0.5, 0.7, radius=0.05) - S.cylinder(0.15, 1).rotate(90,0,0) - S.cylinder(0.08,1).move(0.35,0,0.2)
part = part.subtract(S.extrude(star2d(5,0.15,0.07), 0.1, center=(-0.3,0.25,0.2), axis='y'))
m1 = part.mesh(res=96, material=MAT.steel).drop(0).move(-1.5,0,0)
# organic: blob creature
body = S.ellipsoid(0.35,0.3,0.3).union(S.sphere(0.2,(0,0.38,0.1)), k=0.12)
leg = S.capsule((0.15,-0.1,0.1),(0.25,-0.4,0.15),0.08,0.05)
arm = S.capsule((0.3,0.05,0),(0.5,0.2,0.1),0.06,0.04)
eye = S.sphere(0.05,(0.08,0.45,0.27))
crea = body.union(leg.symmetric('x'), arm.symmetric('x'), k=0.06).subtract(eye.symmetric('x'), k=0.02)
m2 = crea.mesh(res=110, material='#7cc26a').drop(0)
# cup via shell + halfspace
cup = S.cylinder(0.3,0.6,radius=0.05).shell(0.04).intersect(S.halfspace((0,1,0),0.25)) | S.torus(0.15,0.035).rotate(90,0,0).move(0.33,0,0)
m3 = cup.mesh(res=100, material=MAT.white).drop(0).move(1.5,0,0)
rock = S.sphere(0.4).displace(0.08, 3.0, seed=3).mesh(res=80, material=MAT.stone).drop(0).move(3,0,0)
model = Group(m1, m2, m3, rock)
