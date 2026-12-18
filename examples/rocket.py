"""Retro rocket: lathe body, radial fins, porthole, emissive exhaust."""
from blendless import *

hull = Material("hull", "#e9edf2", metallic=0.3, roughness=0.35)
red = Material("red", "#d9342b", roughness=0.4)

body = lathe([(0, 0), (0.30, 0), (0.42, 0.4), (0.45, 1.0), (0.40, 1.6), (0.25, 2.1), (0.08, 2.4), (0, 2.45)], 48,
             smooth=180).mat(hull)
nose = lathe([(0.255, 2.08), (0.25, 2.1), (0.08, 2.4), (0, 2.46)], 48, smooth=180).mat(red)
band = cylinder(0.455, 0.12, 48).move(0, 0.95, 0).mat(red)
fin_shape = [(0, 0), (0.55, -0.25), (0.6, -0.15), (0.2, 0.7), (0, 0.8)]
fin = extrude(fin_shape, 0.05, axis='x').rotate(0, 90, 0).move(0.36, 0.2, 0).mat(red)
fins = fin.radial(3, axis='y')
window = Group(torus(0.13, 0.03, 32, 12).rotate(90, 0, 0).mat(MAT.steel),
               disk(0.13, 32).rotate(90, 0, 0).mat(Material("porthole", "#7fd3ff", roughness=0.05))).move(0, 1.45, 0.43)
nozzle = cylinder(0.2, 0.25, 32, r_top=0.28).move(0, -0.08, 0).mat(MAT.iron)
flame = lathe([(0, -0.9), (0.12, -0.5), (0.2, -0.2), (0.18, -0.05), (0, -0.05)], 24, smooth=180).mat(MAT.glow)

model = Group(body, nose, band, fins, window, nozzle, flame, name="rocket").drop(0)

if __name__ == "__main__":
    show(model)
