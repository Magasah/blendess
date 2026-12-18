---
name: blendless
description: Create, import, texture, animate and export 3D models (GLB/OBJ/STL, Unity/Godot/Unreal packages) in code with the blendless Python library, no Blender needed. Use it for any 3D model, game asset, prop, character, building, vehicle, real-world location (OpenStreetMap), downloaded model editing, or 3D-printable part.
---

# 3D work with blendless

1. Read the guide with `python -m blendless docs` (or the MCP `docs` tool, or `blendless/AGENTS.md` in the repo).
2. If the `blendless` MCP tools are available, work live: `run_code` builds or edits `model` and returns an
   image, and `view {focus, wire}` zooms on details. If they aren't, write `models/<name>.py`, run
   `python -m blendless build models/<name>.py` and read the PNG.
3. Use real sizes in meters, with Y up and +Z as the front.
   - For a real object, look up its dimensions and photos first.
   - Match the proportions with `compare(model, photo, view=(az, el))`.
4. Downloaded models: use `load("file.glb")`, then `describe()`, then `.fit(real_size).drop()`, then edit.
5. Realism: use textured materials (`tex.material(tex.marble())` and others), bevels, detail parts and real
   proportions. Check small parts with `focus=`.
6. Games:
   - use `.animate(...)` for moving parts
   - export with `python -m blendless game models/<name>.py --engine unity|godot|unreal|web`, which writes LODs, a collider and a manifest
   - for real places, use `geo.city(lat, lon, radius)`
7. Fix everything the report lists under WARNINGS. Never finish without looking at the latest image.
