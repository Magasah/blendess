"""blendless - code-first 3D modeling made for AI agents (no Blender, no GPU).

    from blendless import *
    model = Group(box(1, 0.1, 1).drop(0.45).mat(MAT.wood), ...)
    show(model)          # -> model.glb + model.png (look at it!) + text report

Full guide: blendless.guide()  or  python -m blendless docs.  Y is up, units are meters, +Z is the front.
"""
import os
import sys

from .core import (Mesh, Group, Node, Material, MAT, merge, weld, compact, rot_matrix, look_rotation,
                   parse_color, noise3, fbm3, vertex_normals)
from .prims import (box, cube, sphere, icosphere, cylinder, cone, capsule, torus, plane, grid, disk, between,
                    lathe, extrude, sweep, tube, loft, parametric, heightfield, terrain,
                    circle2d, ellipse2d, ngon2d, rect2d, star2d, gear2d, round_corners,
                    spline, bezier, helix, circle_path, scatter)
from . import sdf
from .export import save, save_glb, save_obj, save_stl, export_game
from .render import render_views, render, turntable, render_frames, compare
from .check import report, mesh_issues
from . import texture as tex
from .texture import Texture
from .io import load, load_gltf, load_obj, load_stl, load_ply, describe
from .lod import simplify, collider
from . import geo

__version__ = '0.3.0'


def guide():
    """The full AI guide (AGENTS.md shipped inside the package)."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'AGENTS.md')
    return open(p, encoding='utf-8').read() if os.path.exists(p) else __doc__


def show(model, name=None, outdir=None, views=('front', 'right', 'top', 'iso'), size=420, formats=('glb',),
         quiet=False):
    """Export + preview + report in one call. Default name = the running script's name.
    Writes <name>.glb and <name>.png next to the script (or into outdir)."""
    if name is None:
        main = sys.modules.get('__main__')
        f = getattr(main, '__file__', None) or 'model.py'
        name = os.path.splitext(os.path.basename(f))[0]
        if outdir is None:
            outdir = os.path.dirname(os.path.abspath(f))
    outdir = outdir or '.'
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, name)
    written = []
    for fmt in formats:
        written.append(save(model, base + '.' + fmt))
    png = render_views(model, base + '.png', views=views, size=size, title=name)
    written.append(png)
    if not quiet:
        print(report(model))
        print('WROTE  ' + '  '.join(written))
    return written


import math  # noqa: E402  (handy inside model scripts)

__all__ = [n for n in dir() if not n.startswith('_') and n not in ('os', 'sys', 'core', 'prims', 'export', 'check', 'lod', 'anim', 'io', 'mcp')]
