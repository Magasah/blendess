"""Small cottage: walls with window/door holes (extrude + holes), gable roof, chimney, fence."""
import math
from blendless import *

wall_mat = Material("plaster", "#efe6d2", roughness=0.9)
roof_mat = Material("roof", "#9c3b2e", roughness=0.8)
frame = Material("frame", "#f7f7f2", roughness=0.5)
W, D, H = 4.0, 3.0, 2.4          # footprint and wall height (meters)
t = 0.15                          # wall thickness

def wall(length, holes):
    """Wall in the XY plane (thickness along Z) with rectangular holes [(cx, cy, w, h)]."""
    outline = rect2d(length, H, cx=0, cy=H / 2)
    return extrude(outline, t, holes=[rect2d(w, h, cx=cx, cy=cy) for cx, cy, w, h in holes]).mat(wall_mat)

front = wall(W, [(-1.1, 1.3, 0.8, 0.9), (1.1, 1.3, 0.8, 0.9), (0, 1.0, 0.9, 2.0)]).move(0, 0, D / 2)
back = wall(W, [(0, 1.3, 1.2, 0.9)]).move(0, 0, -D / 2)
side = wall(D - t, [(0, 1.3, 0.8, 0.9)]).rotate(0, 90, 0)
walls = Group(front, back, side.move(W / 2 - t / 2, 0, 0), side.move(-W / 2 + t / 2, 0, 0), name="walls")

# gable end triangles + two roof slabs
gable = extrude([(-D / 2, 0), (D / 2, 0), (0, 1.3)], t, axis='x').mat(wall_mat)
gables = Group(gable.move(W / 2 - t / 2, H, 0), gable.move(-W / 2 + t / 2, H, 0))
slope = math.degrees(math.atan2(1.3, D / 2))
slab_len = math.hypot(1.3, D / 2) + 0.35
slab = box(W + 0.5, 0.08, slab_len).mat(roof_mat)
roof = Group(slab.rotate(slope, 0, 0).at(0, H + 0.68, D / 4 + 0.08),
             slab.rotate(-slope, 0, 0).at(0, H + 0.68, -D / 4 - 0.08), name="roof")
chimney = box(0.45, 1.3, 0.45).drop(H + 0.6).move(1.0, 0, -0.6).mat(MAT.brick)

# window frames + glass, door
def window(cx, cy, z, rot=0):
    f = Group(extrude(rect2d(0.9, 1.0), 0.06, holes=[rect2d(0.8, 0.9)]).mat(frame),
              box(0.8, 0.9, 0.02).mat(MAT.glass), box(0.04, 0.9, 0.05).mat(frame))
    return f.rotate(0, rot, 0).move(cx, cy, z)
windows = Group(window(-1.1, 1.3, D / 2 + 0.02), window(1.1, 1.3, D / 2 + 0.02),
                window(0, 1.3, -D / 2 - 0.02), window(W / 2 + 0.02, 1.3, 0, 90), window(-W / 2 - 0.02, 1.3, 0, 90))
door = Group(box(0.88, 1.98, 0.05).drop(0).move(0, 0, D / 2 - 0.02).mat(MAT.dark_wood),
             sphere(0.04).move(0.3, 1.0, D / 2 + 0.04).mat(MAT.gold), name="door")
step = box(1.3, 0.12, 0.5, bevel=0.02).drop(0).move(0, 0, D / 2 + 0.3).mat(MAT.concrete)

# picket fence in front
picket = Group(box(0.08, 0.7, 0.03).drop(0), extrude([(-0.04, 0), (0.04, 0), (0, 0.06)], 0.03).move(0, 0.7, 0)).mat(MAT.white)
fence = Group(picket.array(14, dx=0.2).at(x=-2.1), picket.array(14, dx=0.2).at(x=2.1),
              box(2.7, 0.05, 0.02).array(2, dy=0.3).at(-2.1, 0.45, -0.03),
              box(2.7, 0.05, 0.02).array(2, dy=0.3).at(2.1, 0.45, -0.03)).move(0, 0, D / 2 + 1.5)
ground = box(9, 0.05, 7).drop(-0.05).move(0, 0, 0.8).mat(MAT.grass)

model = Group(ground, walls, gables, roof, chimney, windows, door, step, fence, name="cottage")

if __name__ == "__main__":
    show(model)
