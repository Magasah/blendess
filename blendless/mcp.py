"""blendless MCP server (stdio, JSON-RPC 2.0, no dependencies).

Gives AI agents a LIVE 3D workspace: the scene stays in memory between calls, the agent sends small
code edits and gets the rendered picture back in the same tool result. No script files, no re-running.

Register (Claude Code):  claude mcp add blendless -- python -m blendless.mcp
           or .mcp.json:  {"mcpServers": {"blendless": {"command": "python", "args": ["-m", "blendless.mcp"]}}}
Codex (~/.codex/config.toml):
    [mcp_servers.blendless]
    command = "python"
    args = ["-m", "blendless.mcp"]
"""
import base64
import contextlib
import io
import json
import os
import sys
import tempfile
import traceback

PROTOCOL = '2025-06-18'

TOOLS = [
    {'name': 'run_code',
     'description': ('Execute Python in the persistent blendless workspace (`from blendless import *` is preloaded; '
                     'variables persist between calls). Build or edit the scene and assign the result to `model`. '
                     'Returns printed output, the geometry report and (render=true) a 4-view preview image. '
                     'Make small incremental edits, e.g. `model = model.add(box(1,1,1).drop())` or rebuild a part.'),
     'inputSchema': {'type': 'object', 'properties': {
         'code': {'type': 'string', 'description': 'Python code'},
         'render': {'type': 'boolean', 'description': 'return a preview of `model` (default true)'},
         'views': {'type': 'array', 'items': {'type': 'string'}, 'description': 'default front,right,top,iso'},
         'focus': {'type': 'string', 'description': 'part/group name to zoom on'}},
         'required': ['code']}},
    {'name': 'view',
     'description': ('Render the current scene (or any variable) as an image. Use focus to zoom on a small part, '
                     'wire to see triangles, views like "front", "iso", "top" or "az,el" degrees (e.g. "30,15"), '
                     'animation=true for an animation frame strip, turntable=true for 8 angles.'),
     'inputSchema': {'type': 'object', 'properties': {
         'target': {'type': 'string', 'description': 'expression to render, default `model`'},
         'views': {'type': 'array', 'items': {'type': 'string'}},
         'size': {'type': 'integer', 'description': 'pixels per view (default 380)'},
         'focus': {'type': 'string'}, 'wire': {'type': 'boolean'},
         'animation': {'type': 'boolean'}, 'turntable': {'type': 'boolean'}}}},
    {'name': 'load_model',
     'description': ('Load a downloaded/existing 3D file (glb, gltf, obj+mtl, stl, ply; fbx/dae/blend via Blender if '
                     'installed) into a workspace variable, with materials, textures and UVs. Returns its structure '
                     'and a preview. Then edit it with run_code (e.g. model.find("wheel"), .fit(4.5), .drop()).'),
     'inputSchema': {'type': 'object', 'properties': {
         'path': {'type': 'string'}, 'name': {'type': 'string', 'description': 'variable name, default model'},
         'fit': {'type': 'number', 'description': 'optional: scale so the largest side equals this (meters)'},
         'drop': {'type': 'boolean', 'description': 'stand it on y=0 (default true)'}},
         'required': ['path']}},
    {'name': 'describe',
     'description': 'Text tree of the scene: parts, materials, textures, sizes, plus the problem report.',
     'inputSchema': {'type': 'object', 'properties': {'target': {'type': 'string'}}}},
    {'name': 'compare',
     'description': ('Compare the model with a reference photo: PHOTO | MODEL | OVERLAY with a 10% grid. '
                     'Set view to the photo camera as "azimuth,elevation" degrees and iterate until it matches.'),
     'inputSchema': {'type': 'object', 'properties': {
         'photo': {'type': 'string'}, 'view': {'type': 'string', 'description': 'e.g. "front" or "20,10"'},
         'target': {'type': 'string'}, 'focus': {'type': 'string'}}, 'required': ['photo']}},
    {'name': 'export',
     'description': ('Save the model. path ending .glb/.obj/.stl, or game=true to write an engine-ready package '
                     '(GLB + LODs + collider + JSON manifest) into the folder `path`.'),
     'inputSchema': {'type': 'object', 'properties': {
         'path': {'type': 'string'}, 'target': {'type': 'string'},
         'game': {'type': 'boolean'}, 'engine': {'type': 'string', 'enum': ['unity', 'godot', 'unreal', 'web']},
         'name': {'type': 'string'}, 'lods': {'type': 'array', 'items': {'type': 'number'}},
         'collider': {'type': 'string', 'enum': ['box', 'boxes', 'mesh', 'none']}},
         'required': ['path']}},
    {'name': 'docs',
     'description': 'The full blendless API guide (AGENTS.md). Read it once before modeling.',
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'reset',
     'description': 'Clear the workspace (all variables).',
     'inputSchema': {'type': 'object', 'properties': {}}},
]


class Workspace:
    """Local, single-user workspace. exec/eval are intentional: this server runs the calling agent's own
    modeling code on the user's machine (same trust level as the agent's shell). Never expose it remotely."""

    def __init__(self):
        self.reset()
        self.tmp = tempfile.mkdtemp(prefix='blendless_mcp_')

    def reset(self):
        import blendless
        self.ns = {k: getattr(blendless, k) for k in blendless.__all__}
        self.ns['__name__'] = '__blendless_mcp__'

    def get(self, expr):
        return eval(expr or 'model', self.ns)

    def png(self, fn, *a, **kw):
        p = os.path.join(self.tmp, 'img.png')
        fn(*a, path=p, **kw)
        with open(p, 'rb') as fh:
            return base64.b64encode(fh.read()).decode('ascii')


def _views(v):
    out = []
    for x in v or ['front', 'right', 'top', 'iso']:
        if isinstance(x, str) and ',' in x:
            out.append(tuple(float(t) for t in x.split(',')))
        else:
            out.append(x)
    return tuple(out)


def _img(b64):
    return {'type': 'image', 'data': b64, 'mimeType': 'image/png'}


def _txt(t):
    return {'type': 'text', 'text': t}


def call(ws, name, a):
    import blendless as B
    if name == 'docs':
        return [_txt(B.guide())]
    if name == 'reset':
        ws.reset()
        return [_txt('workspace cleared')]
    if name == 'run_code':
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(a['code'], '<run_code>', 'exec'), ws.ns)
        out = [_txt((buf.getvalue()[-4000:] or '(no output)'))]
        m = ws.ns.get('model')
        if m is not None and hasattr(m, 'parts'):
            out.append(_txt(B.report(m)))
            if a.get('render', True):
                out.append(_img(ws.png(B.render_views, m, views=_views(a.get('views')), size=360, focus=a.get('focus'))))
        return out
    if name == 'view':
        m = ws.get(a.get('target'))
        size = int(a.get('size') or 380)
        if a.get('animation'):
            return [_img(ws.png(B.render_frames, m, frames=8, size=min(size, 300)))]
        if a.get('turntable'):
            return [_img(ws.png(B.turntable, m, frames=8, size=min(size, 260), focus=a.get('focus')))]
        return [_img(ws.png(B.render_views, m, views=_views(a.get('views')), size=size, focus=a.get('focus'),
                            wire=bool(a.get('wire'))))]
    if name == 'load_model':
        m = B.load(a['path'])
        if a.get('fit'):
            m = m.fit(float(a['fit']))
        if a.get('drop', True):
            m = m.drop()
        ws.ns[a.get('name') or 'model'] = m
        return [_txt(B.describe(m)), _txt(B.report(m)), _img(ws.png(B.render_views, m, size=360))]
    if name == 'describe':
        m = ws.get(a.get('target'))
        return [_txt(B.describe(m) + '\n\n' + B.report(m))]
    if name == 'compare':
        m = ws.get(a.get('target'))
        v = _views([a.get('view') or 'iso'])[0]
        return [_img(ws.png(B.compare, m, a['photo'], view=v, size=420, focus=a.get('focus')))]
    if name == 'export':
        m = ws.get(a.get('target'))
        if a.get('game'):
            col = a.get('collider', 'boxes')
            files = B.export_game(m, a['path'], a.get('name') or 'asset', lods=tuple(a.get('lods') or (1.0, 0.5, 0.2)),
                                  collider=None if col == 'none' else col, engine=a.get('engine') or 'unity')
        else:
            files = [B.save(m, a['path'])]
        return [_txt('wrote:\n' + '\n'.join(os.path.abspath(f) for f in files))]
    raise ValueError('unknown tool %s' % name)


def serve(inp=None, out=None):
    inp = inp or sys.stdin
    out = out or sys.stdout
    real_stdout = sys.stdout
    sys.stdout = sys.stderr  # never let stray prints corrupt the protocol stream
    ws = Workspace()

    def send(obj):
        out.write(json.dumps(obj) + '\n')
        out.flush()
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        mid = msg.get('id')
        method = msg.get('method')
        if mid is None:
            continue  # notification
        try:
            if method == 'initialize':
                pv = (msg.get('params') or {}).get('protocolVersion') or PROTOCOL
                res = {'protocolVersion': pv, 'capabilities': {'tools': {}},
                       'serverInfo': {'name': 'blendless', 'version': '0.3.0'},
                       'instructions': 'Live 3D modeling. Call docs once, then run_code / view / load_model. '
                                       'Always look at the returned image before saying a model is done.'}
            elif method == 'tools/list':
                res = {'tools': TOOLS}
            elif method == 'tools/call':
                p = msg.get('params') or {}
                try:
                    res = {'content': call(ws, p.get('name'), p.get('arguments') or {}), 'isError': False}
                except Exception:
                    res = {'content': [_txt(traceback.format_exc()[-3000:])], 'isError': True}
            elif method == 'ping':
                res = {}
            else:
                send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'method not found'}})
                continue
            send({'jsonrpc': '2.0', 'id': mid, 'result': res})
        except Exception as e:
            send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32603, 'message': str(e)}})
    sys.stdout = real_stdout


def main():
    if hasattr(sys.stdin, 'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8')
        sys.stdout.reconfigure(encoding='utf-8')
    serve(sys.stdin, sys.stdout)


if __name__ == '__main__':
    main()
