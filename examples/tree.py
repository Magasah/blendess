"""Stylized trees: tapered trunk along a curve, branches, noisy foliage clumps; scattered as a small grove."""
from blendless import *
import math
import random

bark = Material("bark", "#6b4a2f", roughness=0.95)
leaf = Material("foliage", "#4f9a3a", roughness=0.85)

def tree(seed=0, h=2.4):
    rnd = random.Random(seed)
    trunk_path = spline([(0, 0, 0), (0.05, h * 0.35, 0.02), (-0.05, h * 0.7, 0.04), (0.02, h, 0)], 6)
    trunk = tube(trunk_path, 0.13, 10, radii=lambda t: 0.13 * (1 - 0.65 * t)).mat(bark)
    parts = [trunk]
    for k in range(4):
        a = math.radians(k * 90 + rnd.uniform(-25, 25))
        y0 = h * rnd.uniform(0.45, 0.7)
        end = (math.cos(a) * 0.65, y0 + 0.5, math.sin(a) * 0.65)
        parts.append(tube(spline([(0, y0, 0), (end[0] * 0.5, y0 + 0.35, end[2] * 0.5), end], 5), 0.045, 8,
                          radii=lambda t: 0.045 * (1 - 0.6 * t)).mat(bark))
        parts.append(icosphere(rnd.uniform(0.38, 0.48), 2).displace(0.07, 2.5, seed + k).move(*end).mat(leaf))
    parts.append(icosphere(0.62, 2).displace(0.09, 2.0, seed + 9).scale(1, 0.85, 1).move(0, h + 0.15, 0).mat(leaf))
    return Group(*parts, name="tree%d" % seed)

trees = Group(*[tree(s, 2.0 + s * 0.25).rotate(0, s * 40, 0).move(x, 0, z)
                for s, (x, z) in enumerate([(0, 0), (2.2, -1.2), (-2.0, -1.0), (1.0, 1.8)])])
rocks = scatter(icosphere(0.15, 1).displace(0.04, 5).scale(1, 0.6, 1).mat(MAT.stone), 12, area=(7, 6), seed=2,
                min_dist=0.6, y=0.03)
ground = terrain(9, 8, height=0.12, res=40, scale=0.4, seed=1).move(0, -0.05, 0).mat(MAT.grass)
model = Group(ground, trees, rocks, name="grove")

if __name__ == "__main__":
    show(model)
