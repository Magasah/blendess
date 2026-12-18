"""Toy car: rounded body + cabin, glass, wheels (tyre torus + rim), emissive lights."""
from blendless import *

paint = Material("paint", "#2f6fd6", metallic=0.4, roughness=0.3)
glass = Material("glass", "#1d2b3a", roughness=0.05)
L, Wd = 2.0, 0.95       # length (along x) and width (z)

body = box(L, 0.42, Wd, bevel=0.12).drop(0.18).mat(paint)
cabin = box(1.05, 0.38, Wd - 0.12, bevel=0.1).taper(0.75, axis='y').drop(0.55).move(-0.1, 0, 0).mat(paint)
windows = box(1.0, 0.28, Wd - 0.08, bevel=0.08).taper(0.75, axis='y').drop(0.6).move(-0.1, 0, 0).mat(glass)

def wheel():
    tyre = torus(0.17, 0.08, 32, 16).rotate(90, 0, 0).mat(MAT.rubber)
    rim = cylinder(0.13, 0.12, 24).rotate(90, 0, 0).mat(MAT.steel)
    hub = cylinder(0.04, 0.14, 12).rotate(90, 0, 0).mat(MAT.iron)
    return Group(tyre, rim, hub)
wheels = Group(*[wheel().move(x, 0.25, z) for x in (-0.62, 0.62) for z in (-0.44, 0.44)], name="wheels")

head = Material("headlight", "#ffffff", emissive="#fff4c2", emissive_strength=2)
tail = Material("taillight", "#ff2a2a", emissive="#ff2a2a", emissive_strength=1.5)
lights = Group(*[sphere(0.07, 16, 8).scale(0.5, 1, 1).move(L / 2 - 0.03, 0.42, z).mat(head) for z in (-0.3, 0.3)],
               *[box(0.03, 0.08, 0.18).move(-L / 2 + 0.005, 0.45, z).mat(tail) for z in (-0.3, 0.3)])
bumpers = Group(box(0.08, 0.1, Wd + 0.04, bevel=0.03).move(L / 2 - 0.02, 0.24, 0),
                box(0.08, 0.1, Wd + 0.04, bevel=0.03).move(-L / 2 + 0.02, 0.24, 0)).mat(MAT.black)
model = Group(body, cabin, windows, wheels, lights, bumpers, name="toy_car").drop(0)

if __name__ == "__main__":
    show(model)
