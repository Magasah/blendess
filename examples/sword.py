"""Fantasy sword: beveled blade (loft), curved guard (sweep), wrapped grip (helix tube), gem pommel."""
from blendless import *

steel = Material("blade", "#d7dde4", metallic=1.0, roughness=0.18)
gold = MAT.gold
leather = Material("leather", "#4a2a18", roughness=0.85)

def blade_section(y, w, t):
    # diamond cross-section (sharp edges, ridge in the middle) at height y
    return [(-w, y, 0), (0, y, -t), (w, y, 0), (0, y, t)]
blade = loft([blade_section(0.0, 0.045, 0.012), blade_section(0.6, 0.040, 0.010),
              blade_section(0.82, 0.022, 0.007), blade_section(0.9, 0.001, 0.002)], smooth=0).mat(steel)
guard = sweep(rect2d(0.03, 0.035, r=0.008), spline([(-0.17, 0.05, 0), (-0.08, 0.0, 0), (0.08, 0.0, 0), (0.17, 0.05, 0)], 10),
              smooth=60).mat(gold).move(0, -0.01, 0)
grip = cylinder(0.018, 0.2, 16).move(0, -0.12, 0).mat(leather)
wrap = tube(helix(0.02, 0.19, 7, 24), 0.004, 6).move(0, -0.215, 0).mat(Material("cord", "#2a170c", roughness=0.9))
pommel = Group(sphere(0.032, 24, 12).scale(1, 0.8, 1).move(0, -0.245, 0).mat(gold),
               icosphere(0.016, 1).scale(1, 1.3, 1).move(0, -0.245, 0.027).mat(Material("ruby", "#c4102b", roughness=0.05)))
model = Group(blade, guard, grip, wrap, pommel, name="sword").drop(0)

if __name__ == "__main__":
    show(model)
