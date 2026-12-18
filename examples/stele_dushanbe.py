"""Stele with the State Emblem of Tajikistan (Independence Stele), Dushanbe - 45 m, built 2011.
Location: 38.573931 N, 68.780091 E (OSM node 4686812499), near Rudaki Ave 57, west end of the fountain
alley that runs east to the Ismoil Somoni monument.

Reconstructed from reference photos:
  mound with two grass terraces + red granite stair (faces the fountain alley, east)
  white marble tetrapylon pavilion: clustered columns, pointed arches with gold trim, lattice panels,
  corner turrets with gold finials, stepped attic + drum, tall white shaft with gold rings,
  gold cup capital and the gold State Emblem (crown, 7 stars, sun over mountains, book, wheat & cotton wreath).
Front (stairs) = +Z in this file; location_dushanbe.py turns it to face east.
"""
import math
from blendless import *

S = sdf

# ---------------------------------------------------------------- materials
marble = tex.material(tex.marble('#f4f2ec', '#b9b4ab', vein_amount=0.35), uv_scale=0.25, roughness=0.35, name='marble')
gold = Material('gold', '#e2b04a', metallic=1.0, roughness=0.22)
gold_dark = Material('gold_dark', '#b98a2e', metallic=1.0, roughness=0.35)
granite = tex.material(tex.granite('#8b3a2f'), uv_scale=0.8, roughness=0.4, name='red_granite')
granite_brown = tex.material(tex.granite('#6b3d2c', speckle=0.2), uv_scale=1.0, roughness=0.3, name='brown_granite')
grass = tex.material(tex.grass('#4f8f32'), uv_scale=0.4, roughness=0.95, name='lawn')
paving = tex.material(tex.paving('#cfc8bb', '#8d867b'), uv_scale=0.35, roughness=0.8, name='plaza_paving')
flowers = tex.material(tex.noise('#c2263a', '#f06a8a', scale=60, contrast=0.35), uv_scale=0.5, roughness=0.9, name='flowers')
bronze_panel = Material('lattice_back', '#3b2f22', roughness=0.6)
lamp_metal = Material('lamp_metal', '#2b2d30', metallic=0.8, roughness=0.4)
lamp_glow = Material('lamp_glow', '#fff3d0', emissive='#ffe2a0', emissive_strength=2.0)


def square(s, y):
    h = s / 2
    return [(-h, y, -h), (h, y, -h), (h, y, h), (-h, y, h)]


def pointed_arch(w, spring, apex, n=10):
    """2D outline points of a pointed (Persian) arch from the left spring point over the apex to the right."""
    dh = apex - spring
    R = (w * w / 4 + dh * dh) / w
    cx = -w / 2 + R
    a0, a1 = math.pi, math.atan2(dh, -cx)
    left = [(cx + R * math.cos(a0 + (a1 - a0) * k / n), spring + R * math.sin(a0 + (a1 - a0) * k / n)) for k in range(n + 1)]
    right = [(-x, y) for x, y in reversed(left[:-1])]
    return left + right


def arch_wall(W, H, aw, spring, apex, depth):
    """Wall slab (in XY, thickness along Z) with a pointed arch opening at the bottom center."""
    arch = pointed_arch(aw, spring, apex)
    outline = [(-W / 2, 0), (-aw / 2, 0)] + arch + [(aw / 2, 0), (W / 2, 0), (W / 2, H), (-W / 2, H)]
    return extrude(outline, depth)


def arch_trim(aw, spring, apex, z, r=0.1, grow=0.0):
    pts = [(-aw / 2 - grow, 0.0)] + pointed_arch(aw + 2 * grow, spring, apex + grow * 1.2) + [(aw / 2 + grow, 0.0)]
    return tube([(x, y, z) for x, y in pts], r, 8, caps=True)

# ---------------------------------------------------------------- mound, stairs, plaza
plaza = extrude(circle2d(34, 72), 0.06, axis='y').drop(0).mat(paving).named('plaza')
tier1 = loft([square(36, 0.0), square(26, 1.8)], smooth=0).mat(grass).named('terrace1')
tier2 = loft([square(22, 1.8), square(17, 3.6)], smooth=0).mat(grass).named('terrace2')
terrace_ring = Group(*[box(26, 0.12, 2.0).move(0, 1.86, s * 12.0) for s in (-1, 1)],
                     *[box(2.0, 0.12, 22).move(s * 12.0, 1.86, 0) for s in (-1, 1)]).mat(paving).named('terrace_walk')
flowerbeds = Group(*[box(9.0, 0.25, 1.2).move(x, 1.9, 12.0) for x in (-8.0, 8.0)],
                   *[box(22, 0.25, 1.2).move(0, 1.9, -12.0)],
                   *[box(1.2, 0.25, 22).move(s * 12.0, 1.9, 0) for s in (-1, 1)]).mat(flowers).named('flowerbeds')
curb1 = Group(*[box(26.4, 0.35, 0.4).move(0, 1.9, s * 13.0) for s in (-1, 1)],
              *[box(0.4, 0.35, 26.4).move(s * 13.0, 1.9, 0) for s in (-1, 1)]).mat(granite).named('curb_low')
curb2 = Group(*[box(17.6, 0.5, 0.5).move(0, 3.75, s * 8.6) for s in (-1, 1)],
              *[box(0.5, 0.5, 17.6).move(s * 8.6, 3.75, 0) for s in (-1, 1)]).mat(granite).named('curb_top')
platform = box(17, 0.3, 17).drop(3.6).mat(granite).named('platform')

STEPS, RISE = 20, 3.9 / 20
z_bottom, z_top = 18.6, 8.5
run = (z_bottom - z_top) / STEPS
stairs = Group(*[box(7.6, RISE * (i + 1), z_bottom - i * run - z_top).drop(0).move(0, 0, (z_bottom - i * run + z_top) / 2)
                 for i in range(STEPS)]).mat(granite).named('stairs')
cheek = extrude([(z_bottom + 0.2, 0), (z_bottom + 0.2, 1.0), (z_top, 4.5), (z_top, 0)], 0.7, axis='x').mat(granite_brown)
cheeks = Group(cheek.move(4.15, 0, 0), cheek.move(-4.15, 0, 0)).named('stair_walls')
posts = Group(*[Group(box(1.0, 1.1, 1.0, bevel=0.05).drop(0).move(x, 0, z_bottom + 0.3).mat(granite_brown),
                      sphere(0.42, 24, 12).drop(1.1).move(x, 0, z_bottom + 0.3).mat(granite_brown))
                for x in (-4.15, 4.15)],
              *[sphere(0.32, 20, 10).drop(4.4).move(x, 0, z_top + 0.2).mat(granite_brown) for x in (-4.15, 4.15)]).named('stair_balls')

# ---------------------------------------------------------------- pavilion (tetrapylon)
Y0 = 3.9                    # platform top
podium = box(12.4, 0.8, 12.4, bevel=0.03).drop(Y0).mat(granite).named('podium')
P0 = Y0 + 0.8               # 4.7: floor of the pavilion
C, WALL_H, AW, SPRING, APEX = 5.0, 9.0, 3.8, 4.6, 7.2
walls = []
for k in range(4):
    w = arch_wall(2 * C, WALL_H, AW, SPRING, APEX, 1.2).move(0, 0, C - 0.6)
    trims = Group(arch_trim(AW, SPRING, APEX, C + 0.02, 0.11).mat(gold),
                  arch_trim(AW, SPRING, APEX, C + 0.02, 0.07, grow=0.45).mat(gold_dark))
    # lattice above the arch
    lat_y0, lat_y1 = APEX + 0.35, WALL_H - 0.45
    lattice = Group(box(3.6, lat_y1 - lat_y0, 0.1).move(0, (lat_y0 + lat_y1) / 2, C + 0.02).mat(bronze_panel),
                    *[box(0.32, 0.32, 0.08).rotate(0, 0, 45).move(-1.5 + i * 0.5, lat_y0 + 0.2 + j * 0.42, C + 0.08).mat(gold)
                      for i in range(7) for j in range(max(1, int((lat_y1 - lat_y0 - 0.2) / 0.42)))])
    side = Group(w.mat(marble), trims, lattice)
    walls.append(side.rotate(0, 90 * k, 0))
walls = Group(*walls, name='arch_walls').move(0, P0, 0)

COL_H = 8.2


def column():
    base = lathe([(0, 0), (0.62, 0), (0.62, 0.22), (0.54, 0.3), (0.56, 0.42), (0.47, 0.52), (0, 0.52)], 24).mat(gold)
    shaft = lathe([(0.45, 0.5), (0.43, COL_H - 0.85)], 24, smooth=180).uv_cylinder(v_scale=0.25).mat(marble)
    cap = lathe([(0, COL_H - 0.9), (0.46, COL_H - 0.9), (0.5, COL_H - 0.7), (0.47, COL_H - 0.6), (0.6, COL_H - 0.3),
                 (0.68, COL_H - 0.12), (0.68, COL_H), (0, COL_H)], 24).mat(gold)
    return Group(base, shaft, cap, name='column')
col = column()
cols = []
for sx in (-1, 1):
    for sz in (-1, 1):
        for (dx, dz) in ((C + 0.3, C + 0.3), (C - 0.85, C + 0.45), (C + 0.45, C - 0.85)):
            cols.append(col.move(sx * dx, P0, sz * dz))
columns = Group(*cols, name='columns')

E0 = P0 + COL_H             # 12.9 entablature
entab = Group(box(12.8, 1.3, 12.8).drop(E0).mat(marble),
              box(12.9, 0.22, 12.9).drop(E0 + 0.35).mat(gold),
              box(13.4, 0.32, 13.4, bevel=0.04).drop(E0 + 1.3).mat(marble),
              *[box(0.18, 0.22, 0.12).drop(E0 + 1.05).move(-6.2 + i * 0.4, 0, 6.42).rotate(0, 90 * k, 0).mat(gold)
                for k in range(4) for i in range(32)], name='entablature')
A0 = E0 + 1.62              # 14.52 roof of the entablature
attic = Group(box(10.2, 1.4, 10.2).drop(A0).mat(marble),
              box(10.3, 0.18, 10.3).drop(A0 + 1.0).mat(gold),
              box(8.2, 1.2, 8.2).drop(A0 + 1.4).mat(marble),
              box(8.3, 0.16, 8.3).drop(A0 + 2.3).mat(gold), name='attic')
# small pointed niches on the attic
niche = extrude(pointed_arch(0.55, 0.45, 0.85), 0.06).mat(gold_dark)
attic = attic.add(Group(*[niche.move(-3.0 + i * 1.2, A0 + 1.62, 4.12).rotate(0, 90 * k, 0) for k in range(4) for i in range(6)]))


def turret():
    body = arch_wall(1.4, 2.0, 0.7, 0.9, 1.45, 1.4).mat(marble)
    body = Group(body, body.rotate(0, 90, 0))
    cap = Group(box(1.6, 0.18, 1.6).drop(2.0).mat(gold),
                cone(1.05, 0.9, 4).rotate(0, 45, 0).drop(2.18).mat(marble),
                sphere(0.16, 16, 8).drop(3.05).mat(gold),
                cone(0.07, 0.5, 8).drop(3.33).mat(gold))
    return Group(body, cap, name='turret')
tur = turret()
turrets = Group(*[tur.move(sx * 5.6, A0, sz * 5.6) for sx in (-1, 1) for sz in (-1, 1)], name='turrets')

D0 = A0 + 2.6               # 17.12 drum
drum = Group(cylinder(3.0, 1.0, 48).drop(D0).uv_cylinder().mat(marble),
             torus(3.0, 0.1, 48, 8).move(0, D0 + 0.05, 0).mat(gold),
             torus(3.0, 0.1, 48, 8).move(0, D0 + 0.95, 0).mat(gold),
             cylinder(2.2, 0.9, 48).drop(D0 + 1.0).mat(gold_dark),
             Group(*[box(0.18, 0.75, 0.25).move(2.22, D0 + 1.45, 0).rotate(0, 360 / 36 * i, 0) for i in range(36)]).mat(gold),
             cylinder(1.45, 1.3, 40).drop(D0 + 1.9).uv_cylinder().mat(marble),
             torus(1.45, 0.08, 40, 8).move(0, D0 + 2.0, 0).mat(gold),
             torus(1.45, 0.08, 40, 8).move(0, D0 + 3.1, 0).mat(gold),
             lathe([(1.5, D0 + 3.2), (1.5, D0 + 3.35), (1.25, D0 + 3.55), (1.08, D0 + 3.9), (1.02, D0 + 4.1), (0, D0 + 4.1)], 40).mat(gold),
             name='drum')

S0, S1 = D0 + 4.1, 38.0     # shaft 21.2 -> 38.0
shaft = lathe([(1.0, S0), (0.88, S1)], 48, smooth=180).uv_cylinder(v_scale=0.12).mat(marble).named('shaft')
rings = Group(*[torus(0.99 - 0.12 * (y - S0) / (S1 - S0), 0.06, 48, 8).move(0, y, 0) for y in (S0 + 0.6, S0 + 1.0, S1 - 0.5)]).mat(gold)
capital = lathe([(0.9, S1), (1.0, S1 + 0.25), (0.93, S1 + 0.45), (1.12, S1 + 0.8), (1.0, S1 + 1.0), (1.3, S1 + 1.6),
                 (1.6, S1 + 2.3), (1.82, S1 + 2.85), (1.86, S1 + 3.05), (1.6, S1 + 3.15), (0, S1 + 3.15)], 48, smooth=50).mat(gold)
cap_rings = Group(torus(1.0, 0.07, 48, 8).move(0, S1 + 0.25, 0), torus(1.05, 0.06, 48, 8).move(0, S1 + 0.95, 0)).mat(gold_dark)
spire = Group(shaft, rings, capital, cap_rings, name='column_shaft')

# ---------------------------------------------------------------- the State Emblem (SDF casting, gold)
R_W = 1.95                  # wreath radius


def arc_pt(deg, r=R_W):
    a = math.radians(deg)
    return (r * math.sin(a), -r * math.cos(a), 0.0)   # deg 0 = bottom, +90 = right, 180 = top


parts = []
# wreath stems (two halves, open at the top)
for side in (1, -1):
    for d in range(10, 150, 10):
        a, b = arc_pt(side * d), arc_pt(side * (d + 10))
        parts.append(S.capsule(a, b, 0.13))
# wheat ears on the right half
for d in range(25, 155, 13):
    for off in (-0.16, 0.16):
        base = arc_pt(d, R_W + off)
        t = (math.cos(math.radians(d)), math.sin(math.radians(d)))           # tangent direction (counter-clockwise)
        tip = (base[0] + t[0] * 0.55 + off * 0.4, base[1] + t[1] * 0.55, 0.0)
        parts.append(S.capsule(base, tip, 0.12, 0.05))
# cotton bolls + leaves on the left half
for d in range(25, 155, 16):
    c = arc_pt(-d, R_W + 0.05)
    for (dx, dy) in ((0.0, 0.0), (0.14, 0.1), (-0.12, 0.1)):
        parts.append(S.sphere(0.15, (c[0] + dx, c[1] + dy, 0.02)))
    leaf_tip = arc_pt(-d - 8, R_W + 0.42)
    parts.append(S.capsule(c, leaf_tip, 0.08, 0.03))
# ribbon wrapping the bottom
parts.append(S.torus(R_W, 0.2).rotate(90, 0, 0).intersect(S.box(2.0, 1.0, 1.0, center=(0, -R_W, 0))))
# book (open, on the bottom)
parts.append(S.box(1.5, 0.34, 0.6, radius=0.05, center=(0, -R_W - 0.05, 0)))
parts.append(S.box(1.36, 0.12, 0.5, radius=0.03, center=(0, -R_W + 0.16, 0)))
# mountains + rising sun
mountains = [(-1.25, -0.55), (-0.7, 0.05), (-0.35, -0.2), (0.0, 0.35), (0.35, -0.2), (0.7, 0.05), (1.25, -0.55)]
parts.append(S.extrude(mountains, 0.3, center=(0, -0.95, 0.16)))
sun = []
for i in range(41):
    a = math.pi * i / 40
    r = 1.2 if i % 2 == 0 else 1.0
    sun.append((r * math.cos(a), r * math.sin(a)))
parts.append(S.extrude(sun, 0.18, center=(0, -1.15, -0.06)))
# crown: band + three domed arches
crown = [(-0.95, 0.0), (0.95, 0.0), (0.95, 0.28), (0.8, 0.36), (0.7, 0.72), (0.5, 0.46), (0.28, 0.56), (0.0, 1.1),
         (-0.28, 0.56), (-0.5, 0.46), (-0.7, 0.72), (-0.8, 0.36), (-0.95, 0.28)]
parts.append(S.extrude(crown, 0.34, center=(0, -0.12, 0.2)))
parts.append(S.box(1.95, 0.16, 0.42, radius=0.04, center=(0, -0.08, 0.2)))
parts.append(S.sphere(0.12, (0.0, 1.0, 0.2)))
parts.append(S.sphere(0.08, (0.7, 0.62, 0.2)))
parts.append(S.sphere(0.08, (-0.7, 0.62, 0.2)))
# seven stars on an arc above the crown, joined by a thin arc bar
for i in range(7):
    a = math.radians(-60 + 20 * i)
    cx, cy = 1.35 * math.sin(a), 0.55 + 1.35 * math.cos(a) - 0.25
    parts.append(S.extrude(star2d(5, 0.2, 0.085), 0.12, center=(cx, cy, 0.05)))
for i in range(6):
    a0, a1 = math.radians(-60 + 20 * i), math.radians(-40 + 20 * i)
    parts.append(S.capsule((1.35 * math.sin(a0), 0.3 + 1.35 * math.cos(a0), -0.02),
                           (1.35 * math.sin(a1), 0.3 + 1.35 * math.cos(a1), -0.02), 0.035))
emblem_sdf = S.union(*parts, k=0.04)
EMB_Y = S1 + 3.15 + R_W + 0.24          # book rests on the capital
emblem = emblem_sdf.mesh(res=170, material=gold, name='emblem').move(0, EMB_Y, 0)

pavilion = Group(podium, walls, columns, entab, attic, turrets, drum, name='pavilion')
# photo comparison (blendless compare): the real pavilion is ~15% slimmer relative to the 45 m height
pavilion = pavilion.scale(0.85, 1.0, 0.85)
mound = Group(plaza, tier1, tier2, terrace_ring, flowerbeds, curb1, curb2, platform, stairs, cheeks, posts, name='mound')


def street_lamp():
    return Group(cylinder(0.12, 0.6, 12).drop(0).mat(lamp_metal),
                 cylinder(0.07, 5.4, 10).drop(0.6).mat(lamp_metal),
                 box(0.5, 0.7, 0.5, bevel=0.04).drop(6.0).mat(lamp_glow),
                 cone(0.45, 0.4, 4).rotate(0, 45, 0).drop(6.7).mat(lamp_metal), name='lamp')
lamp = street_lamp()
lamps = Group(*[lamp.move(29 * math.sin(math.radians(a)), 0, 29 * math.cos(math.radians(a))) for a in range(22, 360, 45)],
              name='lamps')

model = Group(mound, pavilion, spire, emblem, lamps, name='stele_dushanbe')

if __name__ == '__main__':
    show(model)
