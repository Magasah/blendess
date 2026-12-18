from blendless import *

# Chair legs at 4 corners
legs = Group(*[box(0.04, 0.45, 0.04).drop(0).move(x, 0, z) for x in (-0.2, 0.2) for z in (-0.2, 0.2)])
# Rod between two points (table brace, robot limb)
brace = between((-0.2, 0.15, 0.2), (0.2, 0.15, 0.2), r=0.012).mat(MAT.wood)
# Wall with window and door
wall = extrude(rect2d(4, 2.5, cy=1.25), 0.2, holes=[rect2d(1, 1.2, cx=-1, cy=1.4), rect2d(0.9, 2, cx=1, cy=1)])
# Round thing with a profile (bowl): out along the bottom, up the outside, then down the inside
bowl = lathe([(0, 0), (0.08, 0), (0.15, 0.06), (0.16, 0.08), (0.15, 0.08), (0.07, 0.015), (0, 0.015)], 48)
# Wheel spokes
spokes = between((0, 0, 0), (0.3, 0, 0), 0.01).radial(8, axis='z')
# Stairs
stairs = Group(*[box(1.0, 0.18, 0.28).drop(i * 0.18).move(0, 0, -i * 0.28) for i in range(10)])
# Spring
spring = tube(helix(0.05, 0.2, 8), 0.006)
# Pipe run with smooth bends
pipe = tube(spline([(0, 0, 0), (0, 1, 0), (0.5, 1.3, 0), (1.2, 1.3, 0.4)], 12), 0.05)
# Creature limb pair
arms = sdf.capsule((0.2, 1.0, 0), (0.45, 0.7, 0.1), 0.07, 0.05).symmetric('x')
# Engraved text-like groove / logo cut
plate = sdf.box(0.6, 0.05, 0.4, radius=0.01) - sdf.extrude(star2d(5, 0.12, 0.05), 0.04, center=(0, 0.025, 0), axis='y')
# Orient anything along a direction: model it along +Y, then
from blendless.core import look_rotation   # or simply use between() for cylinders

model = Group(legs, brace, wall.move(3,0,0), bowl.move(-1,0,0), spokes.move(-2,0.5,0), stairs.move(6,0,0), spring.move(-3,0,0),
              pipe.move(0,0,-2), arms.mesh(res=48).move(-4,0,0), plate.mesh(res=64).move(-5,0,0), name="recipes")
