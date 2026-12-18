"""Cute round character built with SDF smooth unions. One SDF per material, meshed separately."""
from blendless import *
S = sdf

skin = Material("body", "#ffb347", roughness=0.55)
dark = Material("dark", "#2b2b33", roughness=0.3)
white = Material("eye_white", "#ffffff", roughness=0.3)
cheek = Material("cheek", "#ff7a7a", roughness=0.6)

# body: one blobby shape (model the +x side, mirror with symmetric)
torso = S.ellipsoid(0.32, 0.36, 0.28, center=(0, 0.42, 0))
head = S.sphere(0.30, (0, 0.92, 0.02))
ear = S.capsule((0.16, 1.12, 0), (0.24, 1.34, -0.02), 0.07, 0.035)
arm = S.capsule((0.26, 0.55, 0.02), (0.44, 0.36, 0.10), 0.075, 0.06)
leg = S.capsule((0.14, 0.22, 0.02), (0.16, 0.05, 0.06), 0.11, 0.10)
foot = S.ellipsoid(0.11, 0.06, 0.15, center=(0.16, 0.05, 0.08))
body = torso.union(head, k=0.10).union((ear | arm | leg | foot).symmetric('x'), k=0.06)
eye_hole = S.sphere(0.075, (0.11, 0.97, 0.27)).symmetric('x')
body = body.subtract(eye_hole, k=0.025)

eyes = S.sphere(0.068, (0.11, 0.97, 0.255)).symmetric('x')
pupils = S.sphere(0.035, (0.115, 0.975, 0.31)).symmetric('x')
cheeks = S.ellipsoid(0.05, 0.03, 0.02, center=(0.19, 0.86, 0.25)).symmetric('x')
mouth = S.torus(0.05, 0.012).rotate(90, 0, 0).intersect(S.box(0.2, 0.06, 0.1, center=(0, -0.03, 0))).move(0, 0.86, 0.315)
belly = S.ellipsoid(0.19, 0.21, 0.08, center=(0, 0.40, 0.205))

model = Group(
    body.mesh(res=120, material=skin, name="body"),
    eyes.mesh(res=60, material=white, name="eyes"),
    pupils.mesh(res=50, material=dark, name="pupils"),
    cheeks.mesh(res=50, material=cheek, name="cheeks"),
    mouth.mesh(res=60, material=dark, name="mouth"),
    belly.mesh(res=80, material=Material("belly", "#ffe1b0"), name="belly"),
    name="buddy",
).drop(0)

if __name__ == "__main__":
    show(model)
