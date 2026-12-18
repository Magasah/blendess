from blendless import *
items = [
  box(0.8,0.8,0.8).mat('red'),
  box(0.8,0.8,0.8, bevel=0.15).mat('orange'),
  sphere(0.45).mat(MAT.steel),
  icosphere(0.45, 3).displace(0.06, 3).mat(MAT.stone),
  cylinder(0.35, 0.9).mat('blue'),
  cone(0.4, 0.9).mat('yellow'),
  capsule(0.25, 0.9).mat('green'),
  torus(0.32, 0.1).mat(MAT.gold),
  lathe([(0,0),(0.3,0),(0.35,0.1),(0.2,0.5),(0.25,0.8),(0.22,0.8),(0.17,0.5),(0.3,0.1),(0,0.05)], 32).at(y=0).mat(MAT.glass),
  extrude(gear2d(14,0.42,0.07), 0.15, holes=[circle2d(0.12,24)]).mat(MAT.iron),
  tube(helix(0.25, 0.8, 3), 0.04).at(0,0,0).mat(MAT.copper),
  extrude(star2d(5,0.45,0.2),0.15).mat('purple'),
]
model = Group(*[it.at(x=(i%4)*1.2, y=0, z=-(i//4)*1.2).drop(0) for i,it in enumerate(items)])
