# AGENTS.md: blendless (3D modeling for AI agents)

This repository is **blendless**. It's a Python library and MCP server that lets AI agents build, import,
texture, animate and export 3D models without Blender.

**Read the full guide first:** [`blendless/AGENTS.md`](blendless/AGENTS.md). You can also get it from
`python -m blendless docs` or the MCP `docs` tool. It covers the whole API, the build, look and fix loop,
real-world sizes, recipes, textures, animation, game export, photo matching and OpenStreetMap locations.

Rules:
1. **If the `blendless` MCP tools are available** (`run_code`, `view`, `load_model`, `compare`, `export`), work live.
   The scene stays in memory and every call returns a rendered image.
2. Otherwise write `models/<name>.py` that assigns `model`. Then run `python -m blendless build models/<name>.py`
   and open the PNG.
3. Use meters, with Y up and +Z as the front. Use real-world sizes.
4. Zoom on small details with `focus=<part name>`. Fix everything the report lists under `WARNINGS`.
5. **Always look at the latest rendered image before you say a model is done.**

Development: the code is in `blendless/`, the smoke tests are `tests/*.py`, and the examples are in `examples/`.
After changing code, run `python -m blendless build tests/features.py` and `python tests/mcp_test.py`.
