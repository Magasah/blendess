# CLAUDE.md

This repo is **blendless**, a code-first 3D modeling, import, texturing, animation and game-export library
for AI agents. Read [`blendless/AGENTS.md`](blendless/AGENTS.md) first, or run `python -m blendless docs`.
It covers the API, the build, look and fix loop, real-world sizes and recipes.

- **Live mode (preferred):** the `blendless` MCP server is registered in `.mcp.json`. Use `run_code` and `view`.
  The scene stays in memory and every call returns a picture.
- **Script mode:** write `models/<name>.py` (assign `model`), then run `python -m blendless build models/<name>.py`
  and open the PNG.
- Downloaded models: `python -m blendless inspect file.glb`, or `load("file.glb")` in code.
- Small details: zoom on them with `focus=<part name>`. Don't judge them from the full view.
- Real places: `geo.city(lat, lon)`. Matching photos: `compare(model, photo, view=(az, el))`.
- Games: `python -m blendless game models/<name>.py --engine unity|godot|unreal|web`.

Always look at the rendered image before you say a model is done.
