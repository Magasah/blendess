# blendless: 3D modeling for AI agents

`blendless` is a small Python library (about 250 KB, standard library only; numpy and Pillow are optional) for
building and editing 3D models **in code**. It doesn't need Blender, a GPU or a display. It can:

- **Create** models: primitives, generators, SDF booleans and organic blending.
- **Import downloaded models**: GLB/glTF, OBJ+MTL, STL and PLY. FBX, DAE and BLEND load through Blender if it is installed.
- **Texture** them: photos or procedural PBR textures with normal maps and UVs.
- **Animate** them with keyframes.
- **Export** them for games: GLB with LODs, colliders and a manifest for Unity, Godot, Unreal or the web. OBJ and STL are also available.
- **Show you** the model: multi-view PNG, a zoom on any part, wireframe, animation frames, a turntable and a side-by-side check against a photo.
- **Build real places** from OpenStreetMap (`geo`).

If you are an AI agent (Claude Code, Codex, Cursor and others), read this file once.

## Two ways to work

**A. Live (MCP server, best).** The scene stays in memory. You send small code edits and get the picture back
in the same tool result, without writing or re-running scripts. It's registered in `.mcp.json`. You can also run
`claude mcp add blendless -- python -m blendless.mcp`. For Codex, add `[mcp_servers.blendless] command="python" args=["-m","blendless.mcp"]`.

| tool | use |
|---|---|
| `docs` | read this guide |
| `run_code {code}` | execute Python in the persistent workspace and assign `model`. It returns the output, the report and a 4-view image. |
| `view {focus, wire, views, animation, turntable}` | look again. Zoom on a part by name, see the triangles, view from `"az,el"` angles. |
| `load_model {path, fit}` | open a downloaded file. It returns the part tree, materials, textures and a preview. |
| `compare {photo, view}` | PHOTO, MODEL and OVERLAY with a 10% grid, for matching a reference photo |
| `export {path, game, engine}` | write .glb, .obj or .stl, or an engine package |

**B. Scripts.** Write `models/x.py` (assign `model`), then run `python -m blendless build models/x.py`, or
`python -m blendless watch models/x.py`, which rebuilds on every save. Open
`viewer.html?watch=models/x.glb` (served with `python -m http.server`) for a live 3D view that plays animations.

## The loop (always do this)

```
1. write   models/thing.py      (assign the final object to `model`)
2. build   python -m blendless build models/thing.py
           -> thing.glb + thing.png + a text report (sizes, floating parts, problems)
3. LOOK    open thing.png (4 views: FRONT, RIGHT, TOP, 3/4). Read the report.
4. fix     the proportions, gaps, overlaps or wrong rotations, then go back to 2
```

Never declare a model finished without looking at the PNG at least once. Most mistakes are obvious in the
picture: a part rotated the wrong way, a part floating, a part sunk into the floor, a part at the wrong scale.
The report catches some of them for you:

- `FLOATING`: the part touches nothing.
- `below the ground`: something goes under y=0.
- `INSIDE-OUT`: the faces point inward.

Other commands (anywhere a script is expected you can also pass a model file such as .glb, .obj or .stl):
```
python -m blendless new models/thing.py      # starter script
python -m blendless check models/thing.py    # report only, very fast
python -m blendless watch models/thing.py    # rebuild .glb/.png on every save
python -m blendless build x.py --focus handle --wire --views front,30:15   # zoom on a part, triangles, az:el view
python -m blendless inspect downloads/car.glb  # tree + materials + textures + report + preview of a downloaded model
python -m blendless render x.py --view 45:20 --size 900 --focus emblem      # one big shot
python -m blendless turntable x.py           # 8 angles around the model in one image
python -m blendless compare x.py photo.jpg --view 0:5                       # match a reference photo
python -m blendless convert in.fbx out.glb --fit 4.5 --drop                 # convert / normalize formats
python -m blendless game x.py --engine unity|godot|unreal|web               # engine package (LODs, collider, manifest)
python -m blendless build x.py --obj --stl   # also export OBJ/MTL(+PNG textures) and STL (3D printing)
python -m blendless docs                     # print this guide
```
When a model has small details, **zoom on them** with `--focus <part name>` or `view {focus}`. A full view
hides problems that are 2 cm across. Use `--wire` to check triangle density.
You can also run a script directly. End it with `show(model)` and run `python thing.py`.

## Conventions (memorize)

- **Y is up. Units are meters. +Z is the FRONT** (the FRONT view looks at the +Z face). +X is to the right.
- Primitives are **centered at the origin**. Use `.drop()` to put the bottom on the floor (y=0).
- **Every operation returns a NEW object.** Write `a = a.move(1, 0, 0)`; calling `a.move(...)` alone does nothing.
- Rotations are in **degrees**, Euler angles applied X, then Y, then Z, **around the world origin**. Use `pivot='center'` to rotate in place.
- `Mesh` = geometry with one material. `Group` = a list of Meshes and Groups (each part keeps its material).
  Every transform works on both.
- Build parts at the origin, then position them. For example: `box(...).drop(0.45).move(x, 0, z)`.

## Real-world sizes (use them, they make models look right)

| thing | size (m) | thing | size (m) |
|---|---|---|---|
| human height | 1.75 | door | 0.9 x 2.0 |
| chair seat height | 0.45 | table height | 0.75 |
| desk depth | 0.6-0.8 | bed | 1.6 x 2.0 x 0.5 |
| ceiling height | 2.5-2.8 | stair step | 0.18 rise, 0.28 run |
| car (sedan) | 4.5 x 1.8 x 1.45 | wheel diameter | 0.65 |
| mug | 0.08 dia x 0.1 | bottle | 0.07 dia x 0.25 |
| sword | 0.9-1.1 long | tree | 4-15 tall |
| window sill height | 0.9 | wall thickness | 0.15-0.3 |

## API reference

`from blendless import *` gives you everything below. The SDF tools are under `sdf.` as `sdf.sphere` and so on.

### Primitives (centered, Y-up). They return a `Mesh`.
| call | notes |
|---|---|
| `box(w, h, d, bevel=0, bevel_segments=3, segments=1)` | `bevel` rounds the edges (gives a realistic look) |
| `cube(size)` | |
| `sphere(r, segments=32, rings=16)` | UV sphere, smooth |
| `icosphere(r, detail=2)` | even triangles, good with `.displace()` (rocks, foliage) |
| `cylinder(r, h, segments=32, r_top=None, caps=True, height_segments=1)` | along Y; `r_top` makes a frustum |
| `cone(r, h, segments)` | base at -h/2, tip at +h/2 |
| `capsule(r, h)` | total height h |
| `torus(R, r, segments, tube_segments)` | lies flat in XZ, hole along Y |
| `plane(w, d, segments)`, `grid(w, d, sx, sz)`, `disk(r)` | flat in XZ, facing +Y |
| `between(a, b, r, r_b=None)` | **cylinder from point a to point b** (legs, rods, bones, cables) |

### Generators. These make the most detailed shapes.
| call | use for |
|---|---|
| `lathe([(radius, y), ...], segments=32, degrees=360)` | anything round: vases, bottles, lamps, columns, rocket bodies, chess pieces, wheels. Trace the profile bottom to top along the outside. For a hollow object, go over the rim and back down the inside. |
| `extrude(shape2d, depth, holes=[...], axis='z')` | signs, gears, walls with windows, flat logos, panels. `axis='z'`: the shape is in XY. `axis='y'`: the shape lies flat, 2D (u,v) -> (x,z). `axis='x'`: 2D (u,v) -> (z,y). |
| `sweep(profile2d, path3d, scales=None, twist=0, closed_path=False)` | frames, rails, handles, moldings, horns (with `scales`) |
| `tube(path3d, r, segments=12, radii=None)` | pipes, cables, vines, branches, wire, springs (with `helix`) |
| `loft([loop3d, loop3d, ...])` | hulls, fuselages, blades: cross-sections that have the same number of points |
| `parametric(fn(u,v)->xyz, u_res, v_res, u_closed, v_closed)` | mathematical surfaces |
| `heightfield(fn(x,z)->y, w, d, res)`, `terrain(w, d, height, res, scale, seed)` | ground, hills |
| `scatter(obj, count, area=(w,d), seed, min_dist, scale_range)` | forests, rocks, crowds -> Group |

### 2D shapes (lists of (x, y)) and 3D curves (lists of (x, y, z))
`circle2d(r, n)`, `ellipse2d(rx, ry)`, `rect2d(w, h, r=0 corner radius, cx, cy)`, `ngon2d(sides, r)`,
`star2d(points, r_out, r_in)`, `gear2d(teeth, r, depth)`, `round_corners(pts, radius)`.

`spline(points, samples=8, closed=False)` is a smooth curve through the points.
`bezier(p0, p1, p2, p3, n)`, `helix(r, height, turns)` and `circle_path(r, n, y)` are also available.

### Transforms and placement (work on Mesh **and** Group)
| call | effect |
|---|---|
| `.move(x, y, z)` | translate |
| `.rotate(x, y, z, pivot=(0,0,0) or 'center' or 'bottom')` | degrees |
| `.rotate_axis(axis_vec, deg, pivot)` | |
| `.scale(s)` / `.scale(sx, sy, sz, pivot)` | |
| `.mirror('x')` | flips across the YZ plane, with correct normals |
| `.symmetrize('x')` | Group(self, mirrored copy). Model the right side and get both sides. |
| `.at(x, y, z)` | puts the **bbox center** at the point (None keeps that axis) |
| `.drop(y=0)` | puts the **bbox bottom** at height y |
| `.place_on(other, dx, dz)` | stands it centered on top of another object |
| `.fit(size, axis=None)` | scales uniformly so the largest side (or the given axis) equals `size` |
| `.bounds()`, `.size()`, `.center()`, `.top()`, `.stats()` | measure things and lay out by the numbers |
| `.array(n, dx, dy, dz)` | n copies in a row -> Group |
| `.radial(n, axis='y', degrees=360, center)` | copies around an axis (fins, petals, chair legs, spokes) |
| `.along(points3d, align=True)` | copies along a path (fence posts, chain links) |
| `.transform(fn)` / `.warp(fn)` | any point function `fn(x,y,z)->(x,y,z)` |
| `.named("name")` | names the part (it shows in the report and in the GLB) |

### Deformers (Mesh and Group). Subdivide first if the mesh is coarse.
`.twist(deg, axis='y')`, `.taper(end_scale, axis='y', start_scale=1)`, `.bend(deg, axis='y', toward='x')`.

### Mesh-only operations
| call | effect |
|---|---|
| `.mat(material)` / `.color("#hex")` | sets the material (a `Material`, a hex string, a color name or an rgb tuple) |
| `.smooth(angle=180)` / `.flat()` | shading. `smooth(40)` is auto-smooth: curves are smooth and corners stay sharp. |
| `.subdivide(levels=1, smooth=True)` | Catmull-Clark. Turns a box cage into an organic shape (`smooth=False` only splits faces). |
| `.displace(amount, scale, seed, octaves)` | noise along the normals (rocks, bark, terrain, damage) |
| `.inflate(d)`, `.jitter(amount)` | inflate along the normals, or add random offsets for a hand-made look |
| `.flip()`, `.weld(eps)`, `.triangulate()` | fixes and topology |
| `.cut(axis, keep='below'/'above', at)` | drops the faces on one side of a plane. The result is open. |
| `a + b` | merges the geometry into one mesh (keeps a's material) |

Group-only: `.add(...)`, `.find(name)`, `.each('method', *args)`, `.merged()`, `.parts()`.

### Materials
```python
Material(name, color="#rrggbb", metallic=0, roughness=0.6, emissive=None, emissive_strength=1, opacity=1)
MAT.wood MAT.dark_wood MAT.steel MAT.iron MAT.gold MAT.copper MAT.glass MAT.plastic MAT.rubber
MAT.stone MAT.brick MAT.concrete MAT.grass MAT.leaves MAT.water MAT.skin MAT.white MAT.black
MAT.cloth_red MAT.cloth_blue MAT.glow
```
Colors also accept names: `red green blue yellow orange purple pink brown cyan gold silver wood skin sand grass stone white black gray`.
For lights, screens and flames, use `emissive`.

### SDF modeling: booleans and organic shapes (`sdf.`)
Use SDF when you need **holes, cut-outs, engraving, smooth blending or creatures**. Build an expression and
then call `.mesh()`.
```python
S = sdf
shape = S.box(1, 0.5, 0.7, radius=0.05) - S.cylinder(0.15, 2).rotate(90, 0, 0)   # hole through Z
blob  = S.sphere(0.3).union(S.capsule((0,0,0), (0,0.6,0), 0.12), k=0.08)        # smooth blend
mesh  = shape.mesh(res=96, material=MAT.steel)                                   # -> Mesh
```
| primitives | |
|---|---|
| `S.sphere(r, center)` | |
| `S.box(w, h, d, radius=0, center)` | rounded box |
| `S.cylinder(r, h, center, radius=0)` | vertical |
| `S.capsule(a, b, r, r_b=None)` | segment. `r_b` makes it tapered: **limbs, fingers, horns, tails** |
| `S.ellipsoid(rx, ry, rz, center)` | heads, bodies, eggs, leaves |
| `S.torus(R, r, center)` | in XZ |
| `S.extrude(shape2d, depth, center, axis='z' or 'y')` | doors and windows to subtract, logos |
| `S.halfspace(normal, offset)` | keeps everything below a plane (slice flat) |

| operations | |
|---|---|
| `a \| b`, `a - b`, `a & b` | union, subtract, intersect (sharp) |
| `a.union(b, c, k=0.05)`, `a.subtract(b, k=)`, `a.intersect(b, k=)` | **smooth** versions; k is the size of the fillet |
| `.move()`, `.rotate()`, `.scale()` | as with meshes |
| `.symmetric('x')` | mirrors the +x half onto -x. Model one side of a face or creature. |
| `.shell(thickness)` | hollows it (cups, helmets, pots) |
| `.round(r)` | inflates and rounds the edges |
| `.repeat(spacing, count)` | grid of copies (studs, bolts, windows) |
| `.displace(amount, scale, seed)` | noise (rocks, bark) |
| `.mesh(res=96, material, name, smooth=60)` | `res` is the number of cells along the longest side: 64 is a draft or game asset, 96 is good, 140+ is fine detail. Cost grows with res^3. `sdf.union(*many_parts, k=)` evaluates each part only near its bounding box, so emblems and ornaments made of 100+ parts stay fast. |

**Multi-material SDF:** make one SDF per material (skin, eyes, clothes), mesh each one and put them in a `Group`.
See `examples/character.py`.

### Output
`show(model)` writes `<script>.glb` and `<script>.png` and prints the report. You can also call
`save(model, "x.glb" | "x.obj" | "x.stl")`, `render_views(model, "x.png", views=(...), size=420)`,
`render(model, "beauty.png", view="iso" | "front" | "low" | (dx,dy,dz), size=900)`, `turntable(model, "t_%02d.png", frames=8)`,
`report(model)` and `load_obj(path)`.
The views are `front back right left top bottom iso iso_back low`.

### Downloaded / existing models (`load`)
```python
car = load("downloads/sedan.glb")      # also .gltf .obj(+mtl) .stl .ply; .fbx .dae .blend via Blender if installed
print(describe(car))                   # part tree, tris, sizes, materials, textures, file animations/skins, unit hints
car = car.fit(4.6).drop()              # wrong units are common: fit to the real size (meters) and stand on y=0
wheel = car.find("wheel_FL")           # parts keep their names; substring search also works in focus=
car = car.add(box(0.3, 0.05, 1.8).drop(1.45).mat(MAT.black))   # edit and add parts
save(car, "out/sedan_edited.glb")
```
Imported parts keep their materials, textures and UVs, and the world transforms are baked in. Animations and
skins that come with a downloaded file are listed by `describe()`, but they're not kept when you edit and re-export.
Export the original file if you need its rig. Draco- or meshopt-compressed GLBs must be decompressed first
(the error message tells you how).

### Textures and UVs (`tex.*`)
```python
brick  = tex.material(tex.bricks(), uv_scale=1/0.6)     # color + auto normal map; uv_scale = repeats per meter
wall   = box(4, 3, 0.25).drop().mat(brick)              # no UVs needed: auto box projection in world meters
column = cylinder(0.3, 4).uv_cylinder().mat(tex.material(tex.marble(), roughness=0.3))
sign   = plane(2, 1).rotate(90, 0, 0).uv_planar('z').mat(Material("sign", "#ffffff", texture="photo.jpg"))
flag   = plane(1.5, 1).rotate(90, 0, 0).uv_planar('z').mat(Material("flag", "#fff", texture=tex.stripes(("#cc0000", "#ffffff", "#006600"), (2, 3, 2)), double_sided=True))
```
- Procedural textures (seamless, need numpy):
  - surfaces: `bricks`, `tiles`, `paving`, `wood`, `marble`, `granite`, `concrete`, `plaster`
  - ground: `asphalt`, `grass`, `sand`, `water`
  - other: `metal`, `roof_tiles`, `facade` (windows), `noise`, `checker`, `gradient`, `stripes`
- Photos and downloaded textures: `tex.image("file.jpg")`, `Texture.load(path).crop(x0, y0, x1, y1)`, `.tint(color)` and `.normal(strength)`.
- UV projections:
  - `.uv_box(scale)` for architecture
  - `.uv_planar(axis)`, which fits a 0..1 image onto a face: decals, logos, signs, paintings
  - `.uv_cylinder()` for columns, bottles and trunks
  - `.uv_sphere()`
  - `.uv_transform(su, sv, ou, ov, rotate)`
- With a texture, `color` tints it. Use `#ffffff` to get the image as it is.

### Animation (exported to GLB, plays in Unity, Godot, three.js and viewer.html)
```python
fan  = blades.animate(2, rotate=(0, 360, 0), pivot=(0, 2.3, 0))       # spin forever
bob  = coin.animate(1, move=(0, 0.3, 0), loop='pingpong')            # up and down
door = door.animate(0.8, rotate=(0, -100, 0), loop=False, pivot=hinge_point)   # open once
any_ = obj.animate(keys=[(0, {'rotate': (0, 0, 0)}), (0.5, {'rotate': (0, 0, 20), 'scale': 1.1}), (1, {'rotate': (0, 0, 0)})])
```
Animated nodes become glTF nodes with their own pivot, and all clips are combined into one looping take.
Check the motion with `render_frames(model, "anim.png")`. `build` writes `<name>_anim.png` automatically, and
MCP `view {animation:true}` does the same. `model.pose(t)` gives a static copy at time t. Animation is rigid
(per object). Skinned character skeletons aren't generated.

### Game engines (`export_game`)
```python
export_game(model, "build/chest", name="chest", engine="unity", lods=(1, 0.5, 0.2), collider="boxes")
```
This writes:
- `chest.glb`: merged into one mesh per material, so there are few draw calls
- `chest_LOD0..n.glb`
- `chest_collider.glb`, where `collider` is `'box'`, `'boxes'` or `'mesh'`
- `chest.json`: a manifest with size, triangles per LOD, materials and import notes for the engine

The pivot is at the bottom center. The same is available as `python -m blendless game x.py --engine godot`.
For Godot the collision node is named `-col`, so it's imported as collision automatically. Unity imports GLB with
the glTFast package, or use `obj=True` because Unity imports OBJ natively. Use `simplify(model, 0.3)` to get
lighter models. Budgets: about 5-20k triangles for a prop, 50-150k for a hero object and up to about 300k for
a whole location.

### Matching a photo (make it look like the real thing)
1. Collect facts: real height and width from the web or a map, the main materials and the number of repeats
   (columns, windows, steps).
2. Block out to those sizes, then use `compare(model, "ref.jpg", view=(az, el))`, which gives PHOTO, MODEL and
   OVERLAY with a 10% grid. Pick the `view` that matches the photo's camera: front is `(0, 5)`, a 3/4 view from
   the right is `(35, 10)`.
3. Measure ratios on the grid, such as the ratio of width to height of each block, and fix the biggest
   mismatch first. Repeat until the overlay agrees. Then add the details, zoomed in with `focus=`.
   `examples/stele_dushanbe.py` was built this way.

### Real places (`geo`, OpenStreetMap)
```python
lat, lon = geo.geocode("Dushanbe, Rudaki 57")        # or coordinates copied from any map
city = geo.city(lat, lon, radius=300, exclude=[(0, 0, 36)])   # buildings (facade textures), roads, paths,
model = Group(city, my_monument.rotate(0, 90, 0))              # parks, water, trees; keep a hole for your hero model
```
Origin = (lat, lon). +X is east and -Z is north. Building heights come from the OSM `height` or `levels` tags, with
estimates where they're missing. Data is fetched once and cached in `.osm_cache/`. Credit
"(c) OpenStreetMap contributors" in your game. `geo.to_xz(lat, lon, lat0, lon0)` places any other landmark.
See `examples/location_dushanbe.py`.

## How to make GOOD models (strategy)

1. **Block out first.** Start with boxes and cylinders at real-world sizes and check the proportions in the PNG. Add detail after that.
2. **Decompose.** Name each part: body, legs, handle and so on. Write a small function for anything that repeats (`def leg(): ...`).
3. **Parts must touch.** Make them overlap by 1-5 mm rather than leave gaps. Use `.drop()`, `.place_on()`, `.top()` and `.bounds()`
   to compute positions from other parts instead of guessing numbers.
4. **Silhouette and proportion matter most.** Then add bevels: `box(..., bevel=0.01)` looks manufactured, while sharp boxes look like placeholders.
5. **Pick the right tool:**
   - hard-surface and furniture: `box(bevel)`, `cylinder` and `extrude`
   - turned objects: `lathe`
   - pipes and handles: `tube` and `sweep`
   - characters, creatures and food: `sdf` with smooth unions
   - rocks and terrain: `icosphere().displace()` and `terrain`
   - holes: `extrude(holes=)` or SDF subtract
6. **Use color to separate parts.** Use 3-6 materials with clear contrast, and use metallic for metal.
7. **Detail pass:** add trims, handles, bolts (`.radial`, `.array`), seams (thin boxes) and emissive lights.
8. **Budget:** a game prop should stay under 20k triangles and a hero object under 150k. Lower `segments` or the SDF `res` to save triangles.
9. **Check every view:** FRONT for symmetry, RIGHT for depth, TOP for layout and 3/4 for the overall look.

## Recipes

```python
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
```

## Pitfalls

- Forgetting to assign the result: `m.move(1, 0, 0)` on its own does nothing.
- Rotating around the origin when you meant "in place". Use `rotate(..., pivot='center')`, or rotate first and position after.
- `bevel` can't exceed half of the smallest dimension (it's clamped).
- `lathe` profiles must use radius >= 0. List the points in order along the outline.
- The `extrude` axis mapping changes with `axis=`. Check the TOP and FRONT views.
- High SDF `res` is slow. Iterate at `res=64` and raise it for the final build.
- Thin SDF features (under about 2 cells) disappear. Increase `res` or thicken the feature.
- Transparent materials (`opacity<1`) are approximate in the preview but correct in the GLB.
