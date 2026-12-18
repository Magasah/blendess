# blendless: "Blender for AI agents"

AI agents (Claude Code, Codex, Cursor, Gemini CLI, Claude Desktop, Windsurf…) use blendless to **build,
import, texture, animate and export 3D models in code**, and to **see** the result as rendered images.
No Blender and no GPU are needed. It's pure Python, about 300 KB.

![gallery](gallery.png)

## Install (2 commands)

```bash
pip install git+https://github.com/Magasah/blendess.git
python -m blendless setup
```

`setup` connects blendless to every AI tool installed on the computer:

| tool | what it does |
|---|---|
| Claude Code | registers the MCP server (user scope) and copies the `blendless` skill |
| Claude Desktop, Cursor, Gemini CLI, Windsurf | adds the MCP server to their config |
| Codex | adds `[mcp_servers.blendless]` to `~/.codex/config.toml` |

Existing configs are backed up as `*.bak`. Use `--dry-run` to preview, `--only codex,cursor` to pick tools
and `--remove` to undo. Then restart the AI app and ask, for example, *"make a medieval chest with an opening lid for Unity"*.

Other options:
- `python -m blendless init path/to/project` adds the guide (`BLENDLESS.md` plus a pointer in `AGENTS.md` and `CLAUDE.md`) to one project.
- Clone this repo and open it in Claude Code or Codex. `.mcp.json`, `CLAUDE.md` and `AGENTS.md` are picked up automatically.
- Add it by hand to any MCP client: command `python`, args `["-m", "blendless.mcp"]`.

## What an agent can do

| | |
|---|---|
| **Live workspace (MCP)** | `run_code` keeps the scene in memory, so you edit it in small steps and **get the picture back in every call**. Also available: `view` (zoom on a part, wireframe, `az,el` angles, animation frames, turntable), `load_model`, `compare`, `export`, `docs` |
| **Create** | primitives, lathe, extrude with holes, sweep/tube, loft, SDF booleans and smooth blending (characters, emblems, ornaments), deformers, subdivision |
| **Import downloaded models** | GLB/glTF, OBJ+MTL, STL, PLY with materials, textures and UVs. FBX, DAE and BLEND load through Blender if it's installed. Inspect, rescale, edit, re-export |
| **Textures** | photos plus procedural seamless PBR (marble, granite, bricks, paving, wood, window facades, grass, asphalt…) with normal maps and UV projections |
| **Animation** | spin, bob, open and keyframes. Exported to GLB, plays in Unity, Godot and three.js |
| **Games** | `blendless game x.py --engine unity\|godot\|unreal\|web` writes GLB + LODs + collider + merged-by-material meshes + JSON manifest |
| **Real places** | `geo.city(lat, lon)`: buildings, roads, paths, parks, water and trees from OpenStreetMap |
| **Match a photo** | `compare(model, photo, view=(az, el))` gives PHOTO \| MODEL \| OVERLAY with a grid |

The agent guide with the full API is in [`blendless/AGENTS.md`](blendless/AGENTS.md), or run `python -m blendless docs`.

## CLI

```bash
blendless build model.py            # .glb + 4-view .png + report (warns about floating parts, below-ground, inside-out)
blendless watch model.py            # rebuild on every save; open viewer.html?watch=model.glb for live 3D
blendless inspect downloaded.glb    # tree, materials, textures, preview
blendless render model.py --view 45:20 --focus handle --wire
blendless compare model.py photo.jpg --view 0:5
blendless convert in.fbx out.glb --fit 4.5 --drop
blendless game model.py --engine godot
```

## Examples
In `examples/`:
- **the Independence Stele with the State Emblem of Tajikistan** (Dushanbe, 45 m), rebuilt from photos and checked with `compare`
- **a real 600×600 m game location** around it from OpenStreetMap
- a house, a character, a rocket, trees, a car and a sword

Build any of them:

```bash
blendless build examples/stele_dushanbe.py
blendless game examples/location_dushanbe.py --engine unity
```

To look at a model in 3D, run `python -m http.server 8765` in the repo folder and open http://localhost:8765/viewer.html.

## Limits
- Animation is rigid (per object). Skinned character rigs aren't generated, and rigs from downloaded files aren't kept on re-export.
- UVs come from projections (box, planar, cylinder, sphere). There's no unwrapping or baking.
- The preview renderer is simple. Real PBR (normal maps, metal) shows up in the engine or the viewer.
- Draco- or meshopt-compressed GLBs must be decompressed first.

Map data (c) OpenStreetMap contributors, ODbL. Credit it if you ship `geo` scenes.

---

## По-русски

**blendless** — это «Blender для ИИ». Нейросети строят 3D-модели кодом, открывают скачанные модели,
накладывают текстуры, делают анимации, экспортируют в Unity, Godot или Unreal и **сами видят результат** на
картинках.

Установка:

```bash
pip install git+https://github.com/Magasah/blendess.git
python -m blendless setup
```

`setup` подключит движок ко всем установленным ИИ: Claude Code, Claude Desktop, Codex, Cursor, Gemini, Windsurf.
После этого перезапусти приложение и пиши обычными словами: *«сделай сундук с открывающейся крышкой для Unity»*,
*«загрузи downloads/car.glb, перекрась кузов и сделай LOD»*, *«сделай игровую локацию вокруг этой точки на карте»*.

Лицензия MIT.
