"""Command line:

  python -m blendless build model.py [-o out.glb] [--png out.png] [--obj] [--stl] [--views front,right,top,iso]
  python -m blendless check model.py          # report only (fast, no files)
  python -m blendless render model.py --view iso --size 900 [-o beauty.png]
  python -m blendless new my_model.py         # create a starter script
  python -m blendless docs                    # print the AI guide (AGENTS.md)
  python -m blendless setup                   # connect to every installed AI tool (MCP + skill)
  python -m blendless init [folder]           # add the guide to one project

A model script is plain Python that assigns the final object to a variable named `model`
(`from blendless import *` is pre-imported for you).
"""
import argparse
import os
import runpy
import sys
import time

TEMPLATE = '''from blendless import *

# Y is up, meters, +Z = front. Every op returns a new object, chain freely.
wood = Material("wood", "#9a6535", roughness=0.8)

top = box(1.2, 0.05, 0.7, bevel=0.01).drop(0.72).mat(wood)
legs = Group(*[box(0.06, 0.72, 0.06).drop(0).move(x, 0, z).mat(wood)
               for x in (-0.55, 0.55) for z in (-0.3, 0.3)])

model = Group(top, legs, name="table")

if __name__ == "__main__":
    show(model)
'''


def _views(v):
    out = []
    for x in v.split(';') if ';' in v else v.split(','):
        out.append(x)
    return out


def _parse_views(v):
    """'front,iso' or 'front;30:15' (az:el) -> tuple."""
    out = []
    for x in v.replace(';', ',').split(','):
        x = x.strip()
        if ':' in x:
            az, el = x.split(':')
            out.append((float(az), float(el)))
        elif x:
            out.append(x)
    return tuple(out)


def _load(path):
    import blendless
    if not path.lower().endswith('.py'):
        return blendless.load(path)   # a model file: glb / gltf / obj / stl / ply / fbx...
    here = os.path.dirname(os.path.abspath(path))
    if here not in sys.path:
        sys.path.insert(0, here)
    g = {k: getattr(blendless, k) for k in blendless.__all__}
    g['__name__'] = '__blendless__'
    ns = runpy.run_path(path, init_globals=g, run_name='__blendless__')
    for key in ('model', 'scene', 'MODEL'):
        if key in ns:
            return ns[key]
    raise SystemExit('ERROR: %s must assign the final object to a variable named `model`' % path)


def _build(blendless, a, model, base, t0, t1):
    outs = [blendless.save(model, a.out or base + '.glb')]
    if a.obj:
        outs.append(blendless.save(model, base + '.obj'))
    if a.stl:
        outs.append(blendless.save(model, base + '.stl'))
    t2 = time.time()
    if not a.no_render:
        outs.append(blendless.render_views(model, a.png or base + '.png', views=_parse_views(a.views), size=a.size,
                                           title=os.path.basename(base), focus=a.focus, wire=a.wire))
        from blendless.anim import has_anim
        if has_anim(model):
            outs.append(blendless.render_frames(model, base + '_anim.png'))
    t3 = time.time()
    print(blendless.report(model))
    print('WROTE  ' + '  '.join(outs))
    print('TIME   build %.2fs  export %.2fs  render %.2fs' % (t1 - t0, t2 - t1, t3 - t2))


def main(argv=None):
    import blendless
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['setup']:       # connect to Claude Code / Desktop, Codex, Cursor, Gemini, Windsurf
        from blendless.setup_ai import main as setup_main
        return setup_main(argv[1:])
    if argv[:1] == ['init']:        # add the guide to one project
        from blendless.setup_ai import init_project
        folder, done = init_project(argv[1] if len(argv) > 1 else '.')
        print('blendless guide added to %s: %s' % (folder, ', '.join(done)))
        return
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog='blendless', description='Code-first 3D modeling for AI agents')
    sub = ap.add_subparsers(dest='cmd')

    def common(p):
        p.add_argument('script', help='model script .py OR a model file (.glb .gltf .obj .stl .ply .fbx)')
        p.add_argument('--views', default='front,right,top,iso', help="e.g. 'front,iso' or 'front,30:15' (az:el)")
        p.add_argument('--size', type=int, default=420, help='pixels per view')
        p.add_argument('--focus', help='zoom on a part/group name')
        p.add_argument('--wire', action='store_true', help='draw triangle edges')
    b = sub.add_parser('build', help='script/model -> .glb + preview .png (+ _anim.png) + report')
    common(b)
    b.add_argument('-o', '--out', help='output model path (.glb/.obj/.stl), default <script>.glb')
    b.add_argument('--png', help='preview path, default <script>.png')
    b.add_argument('--obj', action='store_true', help='also write .obj/.mtl/.png textures')
    b.add_argument('--stl', action='store_true', help='also write .stl')
    b.add_argument('--no-render', action='store_true')
    w = sub.add_parser('watch', help='rebuild .glb/.png every time the script is saved (live loop)')
    common(w)
    w.add_argument('-o', '--out')
    w.add_argument('--png')
    w.add_argument('--obj', action='store_true')
    w.add_argument('--stl', action='store_true')
    w.add_argument('--no-render', action='store_true')
    ins = sub.add_parser('inspect', help='describe a model/script: tree, materials, textures, report + preview')
    common(ins)
    ins.add_argument('--png')
    c = sub.add_parser('check', help='report only')
    c.add_argument('script')
    r = sub.add_parser('render', help='single large view')
    r.add_argument('script')
    r.add_argument('--view', default='iso', help="name or az:el")
    r.add_argument('--size', type=int, default=900)
    r.add_argument('--focus')
    r.add_argument('--wire', action='store_true')
    r.add_argument('-o', '--out')
    t = sub.add_parser('turntable', help='8 angles around the model in one image')
    t.add_argument('script')
    t.add_argument('--focus')
    t.add_argument('-o', '--out')
    cv = sub.add_parser('convert', help='convert between formats: in.(glb|obj|stl|ply|fbx) out.(glb|obj|stl)')
    cv.add_argument('src')
    cv.add_argument('dst')
    cv.add_argument('--fit', type=float, help='scale so the largest side = this many meters')
    cv.add_argument('--drop', action='store_true', help='stand on y=0')
    gm = sub.add_parser('game', help='engine-ready package: GLB + LODs + collider + manifest')
    gm.add_argument('script')
    gm.add_argument('--engine', default='unity', choices=['unity', 'godot', 'unreal', 'web'])
    gm.add_argument('--out', help='output folder, default <script>_game')
    gm.add_argument('--lods', default='1,0.5,0.2')
    gm.add_argument('--collider', default='boxes', choices=['box', 'boxes', 'mesh', 'none'])
    gm.add_argument('--max-tris', type=int)
    gm.add_argument('--obj', action='store_true')
    cmp_ = sub.add_parser('compare', help='PHOTO | MODEL | OVERLAY sheet to match a reference photo')
    cmp_.add_argument('script')
    cmp_.add_argument('photo')
    cmp_.add_argument('--view', default='iso', help="name or az:el matching the photo camera")
    cmp_.add_argument('--focus')
    cmp_.add_argument('-o', '--out')
    n = sub.add_parser('new', help='create a starter model script')
    n.add_argument('path')
    sub.add_parser('docs', help='print the AI guide')
    sub.add_parser('mcp', help='run the MCP server (stdio) for live AI sessions')
    sub.add_parser('setup', help='connect blendless to Claude Code/Desktop, Codex, Cursor, Gemini, Windsurf (--dry-run, --remove, --only)')
    sub.add_parser('init', help='add the blendless guide (BLENDLESS.md + AGENTS.md/CLAUDE.md pointer) to a project folder')
    a = ap.parse_args(argv)

    if a.cmd == 'docs':
        print(blendless.guide())
        return
    if a.cmd == 'mcp':
        from blendless.mcp import serve
        serve()
        return
    if a.cmd == 'new':
        if os.path.exists(a.path):
            raise SystemExit('ERROR: %s already exists' % a.path)
        with open(a.path, 'w', encoding='utf-8') as fh:
            fh.write(TEMPLATE)
        print('created', a.path, '-> run: python -m blendless build', a.path)
        return
    if a.cmd is None:
        ap.print_help()
        return
    if a.cmd == 'convert':
        m = _load(a.src)
        if a.fit:
            m = m.fit(a.fit)
        if a.drop:
            m = m.drop()
        print(blendless.describe(m))
        print('WROTE', blendless.save(m, a.dst))
        return
    if a.cmd == 'watch':
        print('watching %s (Ctrl+C to stop) - open viewer.html?watch=<glb> for live 3D' % a.script)
        last = None
        base = os.path.splitext(a.script)[0]
        while True:
            try:
                mt = os.path.getmtime(a.script)
                if mt != last:
                    last = mt
                    t0 = time.time()
                    try:
                        model = _load(a.script)
                        _build(blendless, a, model, base, t0, time.time())
                    except BaseException as e:  # keep watching on errors
                        if isinstance(e, KeyboardInterrupt):
                            raise
                        import traceback
                        traceback.print_exc()
                    print('--- waiting for changes ---', flush=True)
                time.sleep(0.5)
            except KeyboardInterrupt:
                return
    t0 = time.time()
    model = _load(a.script)
    t1 = time.time()
    base = os.path.splitext(a.script)[0]
    if a.cmd == 'check':
        print(blendless.report(model))
        print('built in %.2fs' % (t1 - t0))
        return
    if a.cmd == 'inspect':
        print(blendless.describe(model))
        print(blendless.report(model))
        out = a.png or base + '_inspect.png'
        blendless.render_views(model, out, views=_parse_views(a.views), size=a.size, focus=a.focus, wire=a.wire,
                               title=os.path.basename(base))
        print('WROTE', out)
        return
    if a.cmd == 'render':
        v = _parse_views(a.view)[0]
        out = a.out or base + '_render.png'
        blendless.render(model, out, view=v, size=a.size, focus=a.focus, wire=a.wire)
        print('WROTE', out)
        return
    if a.cmd == 'turntable':
        out = a.out or base + '_turntable.png'
        blendless.turntable(model, out, focus=a.focus)
        print('WROTE', out)
        return
    if a.cmd == 'compare':
        out = a.out or base + '_compare.png'
        blendless.compare(model, a.photo, out, view=_parse_views(a.view)[0], focus=a.focus)
        print('WROTE', out)
        return
    if a.cmd == 'game':
        files = blendless.export_game(model, a.out or base + '_game', os.path.basename(base),
                                      lods=tuple(float(x) for x in a.lods.split(',')),
                                      collider=None if a.collider == 'none' else a.collider, engine=a.engine,
                                      max_tris=a.max_tris, obj=a.obj)
        print(blendless.report(model))
        print('WROTE\n  ' + '\n  '.join(files))
        return
    _build(blendless, a, model, base, t0, t1)


if __name__ == '__main__':
    main()
