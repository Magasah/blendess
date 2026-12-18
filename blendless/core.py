"""Core geometry: Mesh, Group, Material, transforms, deformers, subdivision.

Conventions (same as glTF):
  * Y is up, -Z is "into the screen", +Z faces the viewer (front), units = meters.
  * Faces are polygons (tuples of vertex indices), counter-clockwise when seen
    from outside. Quads are preferred; export triangulates automatically.
  * Every operation returns a NEW object, so calls can be chained:
        leg = cylinder(0.03, 0.45).move(0.2, 0.225, 0.2).mat(wood)
"""
import math
import os
import random

# numpy is optional: everything works without it, numpy just makes SDF/render/export much faster.
# Set BLENDLESS_NO_NUMPY=1 to force the pure-Python path.
try:
    if os.environ.get('BLENDLESS_NO_NUMPY'):
        raise ImportError
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

# ----------------------------------------------------------------------------
# small vector helpers (tuples / lists of 3 floats)
# ----------------------------------------------------------------------------

def v_add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def v_sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def v_mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def v_dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def v_len(a): return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def v_norm(a):
    l = v_len(a)
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-12 else (0.0, 0.0, 0.0)
def v_lerp(a, b, t): return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)

AXES = {'x': 0, 'y': 1, 'z': 2}


def _axis(a):
    if isinstance(a, int):
        return a
    if a not in AXES:
        raise ValueError("axis must be 'x', 'y' or 'z', got %r" % (a,))
    return AXES[a]


def rot_matrix(rx=0.0, ry=0.0, rz=0.0):
    """3x3 rotation matrix from Euler angles in DEGREES, applied X, then Y, then Z."""
    ax, ay, az = math.radians(rx), math.radians(ry), math.radians(rz)
    cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    X = ((1, 0, 0), (0, cx, -sx), (0, sx, cx))
    Y = ((cy, 0, sy), (0, 1, 0), (-sy, 0, cy))
    Z = ((cz, -sz, 0), (sz, cz, 0), (0, 0, 1))
    return _mm(Z, _mm(Y, X))


def axis_angle_matrix(axis, deg):
    """3x3 rotation matrix around an arbitrary axis vector (degrees)."""
    x, y, z = v_norm(axis)
    a = math.radians(deg)
    c, s, t = math.cos(a), math.sin(a), 1 - math.cos(a)
    return ((t * x * x + c, t * x * y - s * z, t * x * z + s * y),
            (t * x * y + s * z, t * y * y + c, t * y * z - s * x),
            (t * x * z - s * y, t * y * z + s * x, t * z * z + c))


def _mm(A, B):
    return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _mv(M, p):
    return (M[0][0] * p[0] + M[0][1] * p[1] + M[0][2] * p[2],
            M[1][0] * p[0] + M[1][1] * p[1] + M[1][2] * p[2],
            M[2][0] * p[0] + M[2][1] * p[1] + M[2][2] * p[2])


def look_rotation(direction, up=(0, 1, 0)):
    """Rotation matrix that maps +Y onto `direction` (useful to orient cylinders)."""
    d = v_norm(direction)
    yv = (0.0, 1.0, 0.0)
    c = v_dot(yv, d)
    if c > 0.999999:
        return ((1, 0, 0), (0, 1, 0), (0, 0, 1))
    if c < -0.999999:
        return ((1, 0, 0), (0, -1, 0), (0, 0, -1))
    ax = v_cross(yv, d)
    return axis_angle_matrix(ax, math.degrees(math.acos(max(-1.0, min(1.0, c)))))

# ----------------------------------------------------------------------------
# colors & materials
# ----------------------------------------------------------------------------

NAMED_COLORS = {
    'white': '#f2f2f2', 'black': '#151515', 'gray': '#808080', 'grey': '#808080',
    'red': '#d42a2a', 'green': '#3fa34d', 'blue': '#2f6fd6', 'yellow': '#f2c51b',
    'orange': '#f07a1a', 'purple': '#8a3fd1', 'pink': '#f27fb2', 'brown': '#7a4a24',
    'cyan': '#2bc4d4', 'gold': '#d4a72c', 'silver': '#c0c4c8', 'wood': '#9a6535',
    'skin': '#e8b896', 'sand': '#d9c08c', 'grass': '#5e9e3a', 'stone': '#8d8a85',
}


def parse_color(c):
    """'#rgb' | '#rrggbb' | name | (r,g,b) in 0..1 or 0..255  ->  (r,g,b) sRGB 0..1."""
    if c is None:
        return (0.8, 0.8, 0.8)
    if isinstance(c, str):
        s = NAMED_COLORS.get(c.lower(), c).lstrip('#')
        if len(s) == 3:
            s = ''.join(ch * 2 for ch in s)
        if len(s) != 6:
            raise ValueError('bad color %r' % c)
        return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    c = tuple(float(x) for x in c)[:3]
    if max(c) > 1.0:
        c = tuple(x / 255.0 for x in c)
    return c


def _as_texture(t):
    if t is None:
        return None
    from .texture import Texture
    if isinstance(t, Texture):
        return t
    return Texture.load(t)


def srgb_to_linear(c):
    return tuple((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


class Material:
    """PBR material. color is sRGB ('#rrggbb', name or tuple)."""
    _count = 0

    def __init__(self, name=None, color='#cccccc', metallic=0.0, roughness=0.6,
                 emissive=None, emissive_strength=1.0, opacity=1.0, texture=None, normal_map=None,
                 uv_scale=1.0, double_sided=False, normal_strength=1.0):
        """texture / normal_map: a Texture (blendless.tex.*) or an image path (png/jpg).
        uv_scale: texture repeats per meter for auto (box-projected) UVs.
        With a texture, `color` tints it (keep it white '#ffffff' for the pure image)."""
        Material._count += 1
        self.texture = _as_texture(texture)
        self.normal_map = _as_texture(normal_map)
        self.uv_scale = float(uv_scale)
        self.double_sided = bool(double_sided)
        self.normal_strength = float(normal_strength)
        self.name = name or 'mat%d' % Material._count
        self.color = parse_color(color)
        self.metallic = float(metallic)
        self.roughness = float(roughness)
        self.emissive = parse_color(emissive) if emissive is not None else None
        self.emissive_strength = float(emissive_strength)
        self.opacity = float(opacity)

    def __repr__(self):
        return 'Material(%r, color=%s)' % (self.name, '#%02x%02x%02x' % tuple(int(x * 255) for x in self.color))


_color_mats = {}


def as_material(m):
    """Accept a Material, a color string/tuple, or None."""
    if m is None or isinstance(m, Material):
        return m
    key = parse_color(m)
    if key not in _color_mats:
        _color_mats[key] = Material('c_%02x%02x%02x' % tuple(int(round(x * 255)) for x in key), color=key)
    return _color_mats[key]


# ready-made materials, use like  .mat(MAT.steel)
class MAT:
    white = Material('white', '#eeeeee', roughness=0.5)
    black = Material('black', '#1a1a1a', roughness=0.5)
    plastic = Material('plastic', '#d9d9d9', roughness=0.4)
    rubber = Material('rubber', '#222222', roughness=0.9)
    wood = Material('wood', '#9a6535', roughness=0.8)
    dark_wood = Material('dark_wood', '#5a3720', roughness=0.8)
    steel = Material('steel', '#b8bcc2', metallic=1.0, roughness=0.3)
    iron = Material('iron', '#6e6e70', metallic=1.0, roughness=0.6)
    gold = Material('gold', '#e8b84a', metallic=1.0, roughness=0.25)
    copper = Material('copper', '#c8754a', metallic=1.0, roughness=0.3)
    glass = Material('glass', '#bfe3f2', roughness=0.05, opacity=0.35)
    stone = Material('stone', '#8d8a85', roughness=0.95)
    brick = Material('brick', '#a0482e', roughness=0.9)
    concrete = Material('concrete', '#a7a49e', roughness=0.95)
    grass = Material('grass', '#5e9e3a', roughness=0.9)
    leaves = Material('leaves', '#3f7f2a', roughness=0.8)
    water = Material('water', '#3a8fd0', roughness=0.1, opacity=0.7)
    skin = Material('skin', '#e8b896', roughness=0.6)
    cloth_red = Material('cloth_red', '#b3262e', roughness=0.9)
    cloth_blue = Material('cloth_blue', '#2a4d9e', roughness=0.9)
    glow = Material('glow', '#fff2b0', emissive='#ffd966', emissive_strength=3.0)

# ----------------------------------------------------------------------------
# Node: shared transform API for Mesh and Group
# ----------------------------------------------------------------------------


class Node:
    name = None

    # subclasses implement: _map_points(fn, flip=False), parts(), copy()

    # ---------- transforms ----------
    def move(self, x=0.0, y=0.0, z=0.0):
        """Translate. move(1,0,0) or move((1,0,0))."""
        if isinstance(x, (list, tuple)):
            x, y, z = x
        return self._map_points(lambda p: (p[0] + x, p[1] + y, p[2] + z))

    def rotate(self, x=0.0, y=0.0, z=0.0, pivot=(0, 0, 0)):
        """Rotate by Euler angles in DEGREES (X, then Y, then Z) around `pivot`
        (default world origin; use pivot='center' for the bounding-box center)."""
        if isinstance(x, (list, tuple)):
            x, y, z = x
        M = rot_matrix(x, y, z)
        c = self._pivot(pivot)
        return self._map_points(lambda p: v_add(_mv(M, v_sub(p, c)), c))

    def rotate_axis(self, axis, degrees, pivot=(0, 0, 0)):
        """Rotate around an arbitrary axis vector."""
        M = axis_angle_matrix(axis, degrees)
        c = self._pivot(pivot)
        return self._map_points(lambda p: v_add(_mv(M, v_sub(p, c)), c))

    def scale(self, sx, sy=None, sz=None, pivot=(0, 0, 0)):
        """Scale uniformly scale(2) or per-axis scale(1,2,1). Negative values mirror."""
        if isinstance(sx, (list, tuple)):
            sx, sy, sz = sx
        if sy is None:
            sy = sz = sx
        c = self._pivot(pivot)
        flip = (sx * sy * sz) < 0
        return self._map_points(lambda p: (c[0] + (p[0] - c[0]) * sx, c[1] + (p[1] - c[1]) * sy,
                                           c[2] + (p[2] - c[2]) * sz), flip=flip)

    def mirror(self, axis='x', pivot=(0, 0, 0)):
        """Mirror across the plane perpendicular to axis (keeps normals correct)."""
        s = [1, 1, 1]
        s[_axis(axis)] = -1
        return self.scale(*s, pivot=pivot)

    def symmetrize(self, axis='x'):
        """Return Group(self, mirrored copy) - model one side, get both."""
        return Group(self, self.mirror(axis), name=self.name)

    def transform(self, fn):
        """Arbitrary point warp: fn(x, y, z) -> (x, y, z)."""
        return self._map_points(lambda p: tuple(fn(p[0], p[1], p[2])))

    warp = transform

    def _pivot(self, pivot):
        if isinstance(pivot, str):
            if pivot == 'center':
                return self.center()
            if pivot == 'bottom':
                lo, hi = self.bounds()
                return ((lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2)
            raise ValueError("pivot must be a point, 'center' or 'bottom'")
        return tuple(pivot)

    # ---------- placement helpers (very handy for AI layout) ----------
    def bounds(self):
        """((minx,miny,minz), (maxx,maxy,maxz)) axis-aligned bounding box."""
        lo = [math.inf] * 3
        hi = [-math.inf] * 3
        for m in self.parts():
            for p in m.verts:
                for i in range(3):
                    if p[i] < lo[i]: lo[i] = p[i]
                    if p[i] > hi[i]: hi[i] = p[i]
        if lo[0] == math.inf:
            return (0, 0, 0), (0, 0, 0)
        return tuple(lo), tuple(hi)

    def size(self):
        lo, hi = self.bounds()
        return (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])

    def center(self):
        lo, hi = self.bounds()
        return ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)

    def top(self):
        return self.bounds()[1][1]

    def at(self, x=None, y=None, z=None):
        """Move so the bounding-box CENTER lands on (x,y,z); None keeps that axis."""
        if isinstance(x, (list, tuple)):
            x, y, z = x
        c = self.center()
        return self.move(0 if x is None else x - c[0], 0 if y is None else y - c[1], 0 if z is None else z - c[2])

    def drop(self, y=0.0):
        """Move vertically so the bottom of the bounding box sits at height y."""
        return self.move(0, y - self.bounds()[0][1], 0)

    def place_on(self, other, dx=0.0, dz=0.0):
        """Center on top of `other` (bbox), bottom touching its top. Offsets in x/z."""
        lo, hi = other.bounds()
        c = ((lo[0] + hi[0]) / 2 + dx, None, (lo[2] + hi[2]) / 2 + dz)
        return self.at(c[0], None, c[2]).drop(hi[1])

    def fit(self, size, axis=None):
        """Uniformly scale (about bbox center) so the largest dimension (or given axis) == size."""
        s = self.size()
        cur = s[_axis(axis)] if axis is not None else max(s)
        if cur <= 0:
            return self.copy()
        return self.scale(size / cur, pivot='center')

    # ---------- deformers (work on Mesh and Group) ----------
    def twist(self, degrees, axis='y'):
        """Twist around `axis` (through bbox center): 0 deg at min end, `degrees` at max end."""
        a = _axis(axis)
        lo, hi = self.bounds()
        c = self.center()
        span = (hi[a] - lo[a]) or 1.0
        i, j = [k for k in range(3) if k != a]
        if a == 1:
            i, j = 2, 0

        def f(p):
            t = (p[a] - lo[a]) / span
            ang = math.radians(degrees * t)
            ca, sa = math.cos(ang), math.sin(ang)
            u, w = p[i] - c[i], p[j] - c[j]
            q = list(p)
            q[i] = c[i] + u * ca - w * sa
            q[j] = c[j] + u * sa + w * ca
            return tuple(q)
        return self._map_points(f)

    def taper(self, end_scale, axis='y', start_scale=1.0):
        """Scale cross-sections linearly from start_scale (min end) to end_scale (max end)."""
        a = _axis(axis)
        lo, hi = self.bounds()
        c = self.center()
        span = (hi[a] - lo[a]) or 1.0

        def f(p):
            t = (p[a] - lo[a]) / span
            s = start_scale + (end_scale - start_scale) * t
            return tuple(p[k] if k == a else c[k] + (p[k] - c[k]) * s for k in range(3))
        return self._map_points(f)

    def bend(self, degrees, axis='y', toward='x'):
        """Bend the object (long along `axis`) into an arc of `degrees`, curving toward +`toward`."""
        a, d = _axis(axis), _axis(toward)
        if abs(degrees) < 1e-9:
            return self.copy()
        lo, hi = self.bounds()
        c = self.center()
        L = (hi[a] - lo[a]) or 1.0
        theta = math.radians(degrees)
        R = L / theta

        def f(p):
            t = p[a] - lo[a]
            off = p[d] - c[d]
            phi = theta * t / L
            q = list(p)
            q[d] = c[d] + R - (R - off) * math.cos(phi)
            q[a] = lo[a] + (R - off) * math.sin(phi)
            return tuple(q)
        return self._map_points(f)

    # ---------- duplication ----------
    def array(self, count, dx=0.0, dy=0.0, dz=0.0):
        """`count` copies offset by (dx,dy,dz) each -> Group."""
        return Group(*[self.move(dx * k, dy * k, dz * k) for k in range(count)], name=self.name)

    def radial(self, count, axis='y', degrees=360.0, center=(0, 0, 0)):
        """`count` copies rotated around `axis` through `center` -> Group."""
        a = _axis(axis)
        step = degrees / count if abs(degrees - 360.0) < 1e-9 else degrees / max(1, count - 1)
        items = []
        for k in range(count):
            r = [0.0, 0.0, 0.0]
            r[a] = step * k
            items.append(self.rotate(*r, pivot=center))
        return Group(*items, name=self.name)

    def along(self, points, align=True):
        """Copies placed at each point of a path (list of xyz). With align=True each copy's
        +Y is pointed along the path direction."""
        items = []
        n = len(points)
        for k, p in enumerate(points):
            obj = self
            if align and n > 1:
                a = points[max(0, k - 1)]
                b = points[min(n - 1, k + 1)]
                M = look_rotation(v_sub(b, a))
                obj = obj._map_points(lambda q, M=M: _mv(M, q))
            items.append(obj.move(*p))
        return Group(*items, name=self.name)

    def animate(self, duration=2.0, loop=True, pivot='center', rotate=None, move=None, scale=None,
                keys=None, easing='smooth', name=None):
        """Attach a keyframe animation (exported to GLB, plays in Unity/Godot/three.js).
        Simple forms (value at the END of the clip, start is identity; loop='pingpong' goes back):
            .animate(4, rotate=(0, 360, 0))            # spin around Y forever
            .animate(1, move=(0, 0.2, 0), loop='pingpong')   # bob up and down
            .animate(0.6, rotate=(0, 0, -90), loop=False, pivot=(x, y, z))  # door/lever opening
        Full control:  keys=[(t, {'move': (x,y,z), 'rotate': (rx,ry,rz), 'scale': s}), ...]
        pivot: point the rotation/scale happens around ('center', 'bottom' or (x,y,z))."""
        from .anim import Anim
        o = self.copy()
        o.anim = Anim.make(self._pivot(pivot), duration, loop, rotate, move, scale, keys, easing, name)
        return o

    def pose(self, t):
        """Static copy of the model at time t seconds (bakes all animations) - for previews."""
        from .anim import pose_at
        return pose_at(self, t)

    def simplify(self, ratio=0.5, target_tris=None):
        """Fewer triangles (vertex clustering) - for LODs and lighter game assets."""
        from .lod import simplify
        return simplify(self, ratio, target_tris)

    def named(self, name):
        o = self.copy()
        o.name = name
        return o

    def stats(self):
        ps = self.parts()
        lo, hi = self.bounds()
        return {'parts': len(ps), 'verts': sum(len(m.verts) for m in ps),
                'tris': sum(m.tri_count() for m in ps),
                'size': tuple(round(h - l, 4) for l, h in zip(lo, hi)),
                'bounds': (tuple(round(v, 4) for v in lo), tuple(round(v, 4) for v in hi))}

    # convenience: export/render straight from an object
    def save(self, path, **kw):
        from . import export
        return export.save(self, path, **kw)

    def render(self, path='preview.png', **kw):
        from . import render
        return render.render_views(self, path, **kw)


# ----------------------------------------------------------------------------
# Mesh
# ----------------------------------------------------------------------------


class Mesh(Node):
    """Polygon mesh with ONE material.

    verts: list of (x,y,z); faces: list of tuples of indices (CCW from outside).
    smooth_angle: 0 = flat shading, 180 = fully smooth, e.g. 40 = auto-smooth.
    """

    def __init__(self, verts=None, faces=None, material=None, name=None, smooth_angle=0.0):
        self.verts = [tuple(float(c) for c in v) for v in (verts or [])]
        self.faces = [tuple(f) for f in (faces or [])]
        self.material = as_material(material)
        self.name = name
        self.smooth_angle = float(smooth_angle)
        self.uvs = None   # optional per-face-corner UVs: list (parallel to faces) of tuples of (u, v)
        self.anim = None

    def copy(self):
        m = Mesh.__new__(Mesh)
        m.verts = list(self.verts)
        m.faces = list(self.faces)
        m.material = self.material
        m.name = self.name
        m.smooth_angle = self.smooth_angle
        m.uvs = list(self.uvs) if self.uvs is not None else None
        m.anim = self.anim
        return m

    def parts(self):
        return [self]

    def tri_count(self):
        return sum(len(f) - 2 for f in self.faces)

    def __repr__(self):
        return 'Mesh(%s, %d verts, %d faces)' % (self.name or '-', len(self.verts), len(self.faces))

    def _map_points(self, fn, flip=False):
        m = self.copy()
        m.verts = [fn(p) for p in self.verts]
        if flip:
            m.faces = [tuple(reversed(f)) for f in m.faces]
            if m.uvs is not None:
                m.uvs = [tuple(reversed(u)) for u in m.uvs]
        if m.anim is not None:
            m.anim = m.anim.mapped(fn)
        return m

    # ---------- appearance ----------
    def mat(self, material):
        """Set material: a Material, '#hex', color name or (r,g,b)."""
        m = self.copy()
        m.material = as_material(material)
        return m

    color = mat

    def smooth(self, angle=180.0):
        """Smooth shading. angle<180 keeps edges sharper than `angle` degrees (auto-smooth)."""
        m = self.copy()
        m.smooth_angle = float(angle)
        return m

    def flat(self):
        return self.smooth(0.0)

    def flip(self):
        """Reverse face winding (turn inside out)."""
        m = self.copy()
        m.faces = [tuple(reversed(f)) for f in m.faces]
        if m.uvs is not None:
            m.uvs = [tuple(reversed(u)) for u in m.uvs]
        return m

    # ---------- UV mapping (textures) ----------
    def uv_box(self, scale=1.0):
        """Box/triplanar projection: each face takes UVs from its dominant axis (meters * scale).
        Good default for buildings, ground, stone, bricks, wood."""
        from .texture import uv_box
        return uv_box(self, scale)

    def uv_planar(self, axis='z', scale=None):
        """Project along axis. scale=None fits the bbox into 0..1 (put a photo/decal/logo on it)."""
        from .texture import uv_planar
        return uv_planar(self, axis, scale)

    def uv_cylinder(self, axis='y', v_scale=None):
        """Wrap around an axis (columns, bottles, trunks). u goes 0..1 around."""
        from .texture import uv_cylinder
        return uv_cylinder(self, axis, v_scale)

    def uv_sphere(self):
        from .texture import uv_sphere
        return uv_sphere(self)

    def uv_transform(self, su=1.0, sv=1.0, ou=0.0, ov=0.0, rotate=0.0):
        """Scale / offset / rotate existing UVs."""
        from .texture import uv_transform
        return uv_transform(self, su, sv, ou, ov, rotate)

    # ---------- combine ----------
    def __add__(self, other):
        """Merge geometry into one mesh (keeps left material)."""
        return merge(self, other, material=self.material, name=self.name)

    # ---------- topology ----------
    def weld(self, eps=1e-5):
        """Merge vertices closer than eps, drop degenerate faces."""
        return weld(self, eps)

    def triangulate(self):
        m = self.copy()
        fi, loc = triangulate_corners(self.verts, self.faces)
        m.faces = [tuple(self.faces[f][c] for c in t) for f, t in zip(fi, loc)]
        if self.uvs is not None:
            m.uvs = [tuple(self.uvs[f][c] for c in t) for f, t in zip(fi, loc)]
        return m

    def subdivide(self, levels=1, smooth=True):
        """Catmull-Clark subdivision (smooth=True) or plain split (smooth=False).
        Turns a coarse box cage into a smooth organic surface."""
        m = self
        for _ in range(levels):
            m = _catmull_clark(m, smooth)
        if smooth and m.smooth_angle < 1:
            m.smooth_angle = 180.0
        return m

    def displace(self, amount=0.05, scale=4.0, seed=0, octaves=3):
        """Push vertices along their normals by fractal noise (rocks, terrain, organic)."""
        normals = vertex_normals(self)
        m = self.copy()
        out = []
        for p, n in zip(self.verts, normals):
            h = fbm3(p[0] * scale, p[1] * scale, p[2] * scale, octaves=octaves, seed=seed)
            out.append(v_add(p, v_mul(n, h * amount)))
        m.verts = out
        return m

    def jitter(self, amount=0.01, seed=0):
        """Random small vertex offsets (low-poly / hand-made look)."""
        rnd = random.Random(seed)
        m = self.copy()
        m.verts = [(p[0] + rnd.uniform(-amount, amount), p[1] + rnd.uniform(-amount, amount),
                    p[2] + rnd.uniform(-amount, amount)) for p in self.verts]
        return m

    def inflate(self, amount):
        """Offset every vertex along its normal (fatten / shrink)."""
        normals = vertex_normals(self)
        m = self.copy()
        m.verts = [v_add(p, v_mul(n, amount)) for p, n in zip(self.verts, normals)]
        return m

    def cut(self, axis='y', keep='below', at=0.0):
        """Drop faces whose centroid is on the other side of a plane (open result).
        Simple and fast; for real watertight booleans use the sdf module."""
        a = _axis(axis)
        m = self.copy()
        keepf, keepu = [], []
        for k, f in enumerate(self.faces):
            cpos = sum(self.verts[i][a] for i in f) / len(f)
            if (cpos <= at) == (keep in ('below', 'neg', '-')):
                keepf.append(f)
                if self.uvs is not None:
                    keepu.append(self.uvs[k])
        m.faces = keepf
        m.uvs = keepu if self.uvs is not None else None
        return compact(m)


# ----------------------------------------------------------------------------
# Group
# ----------------------------------------------------------------------------


class Group(Node):
    """A named collection of Meshes / Groups (each part keeps its own material)."""

    def __init__(self, *children, name=None):
        flat = []
        for c in children:
            if c is None:
                continue
            if isinstance(c, (list, tuple)):
                flat.extend(x for x in c if x is not None)
            else:
                flat.append(c)
        for c in flat:
            if not isinstance(c, Node):
                raise TypeError('Group children must be Mesh/Group, got %r' % (c,))
        self.children = flat
        self.name = name
        self.anim = None

    def copy(self):
        g = Group(*[c.copy() for c in self.children], name=self.name)
        g.anim = self.anim
        return g

    def add(self, *items):
        """Return a new group with extra children."""
        return Group(*(self.children + list(items)), name=self.name)

    def __add__(self, other):
        return self.add(other)

    def parts(self):
        out = []
        for c in self.children:
            out.extend(c.parts())
        return out

    def _map_points(self, fn, flip=False):
        g = Group(*[c._map_points(fn, flip) for c in self.children], name=self.name)
        g.anim = self.anim.mapped(fn) if self.anim is not None else None
        return g

    def each(self, method, *args, **kw):
        """Call a Mesh method on every part, e.g. g.each('subdivide', 1)."""
        return Group(*[getattr(c, method)(*args, **kw) if isinstance(c, Mesh) else c.each(method, *args, **kw)
                       for c in self.children], name=self.name)

    def mat(self, material):
        return self.each('mat', material)

    color = mat

    def smooth(self, angle=180.0):
        return self.each('smooth', angle)

    def find(self, name):
        """First descendant (Mesh or Group) with this name, or None."""
        for c in self.children:
            if c.name == name:
                return c
            if isinstance(c, Group):
                r = c.find(name)
                if r is not None:
                    return r
        return None

    def merge_by_material(self, name=None):
        """One mesh per material (far fewer draw calls in game engines). Drops animations/hierarchy."""
        from collections import OrderedDict
        buckets = OrderedDict()
        for p in self.parts():
            buckets.setdefault(id(p.material), []).append(p)
        out = []
        for ps in buckets.values():
            m = merge(*ps, material=ps[0].material, name=(ps[0].material.name if ps[0].material else 'default'))
            # keep per-part shading: use the largest smooth angle only if all agree, else auto-smooth 40
            angs = {p.smooth_angle for p in ps}
            m.smooth_angle = angs.pop() if len(angs) == 1 else 40.0
            out.append(m)
        return Group(*out, name=name or self.name)

    def merged(self):
        """Collapse to a single Mesh (uses the first part's material)."""
        ps = self.parts()
        return merge(*ps, material=ps[0].material if ps else None, name=self.name)

    def tri_count(self):
        return sum(m.tri_count() for m in self.parts())

    def __repr__(self):
        return 'Group(%s, %d parts)' % (self.name or '-', len(self.parts()))


# ----------------------------------------------------------------------------
# mesh utilities
# ----------------------------------------------------------------------------


def merge(*meshes, material=None, name=None):
    verts, faces, uvs = [], [], []
    smooth = 0.0
    any_uv = False
    for m in meshes:
        for p in m.parts() if isinstance(m, Group) else [m]:
            off = len(verts)
            verts.extend(p.verts)
            faces.extend(tuple(i + off for i in f) for f in p.faces)
            smooth = max(smooth, p.smooth_angle)
            if p.uvs is not None:
                any_uv = True
                uvs.extend(p.uvs)
            else:
                sc = p.material.uv_scale if p.material is not None else 1.0
                uvs.extend(('auto', sc) for _ in p.faces)
    if material is None and meshes:
        material = meshes[0].parts()[0].material if meshes[0].parts() else None
    out = Mesh(verts, faces, material, name)
    out.smooth_angle = smooth
    if any_uv:
        from .texture import box_uv_for_face
        out.uvs = [box_uv_for_face(verts, f, u[1]) if (u and u[0] == 'auto') else u for u, f in zip(uvs, faces)]
    return out


def weld(mesh, eps=1e-5):
    inv = 1.0 / eps
    table = {}
    remap = []
    verts = []
    for p in mesh.verts:
        key = (round(p[0] * inv), round(p[1] * inv), round(p[2] * inv))
        idx = table.get(key)
        if idx is None:
            idx = len(verts)
            table[key] = idx
            verts.append(p)
        remap.append(idx)
    faces = []
    for f in mesh.faces:
        nf = []
        for i in f:
            j = remap[i]
            if not nf or nf[-1] != j:
                nf.append(j)
        while len(nf) > 1 and nf[0] == nf[-1]:
            nf.pop()
        if len(nf) >= 3 and len(set(nf)) == len(nf):
            faces.append(tuple(nf))
        elif len(nf) >= 3:
            # remove repeated (pinched) verts, keep if still a polygon
            seen, cl = set(), []
            for j in nf:
                if j not in seen:
                    seen.add(j)
                    cl.append(j)
            if len(cl) >= 3:
                faces.append(tuple(cl))
    m = mesh.copy()
    if mesh.uvs is not None:
        if len(faces) == len(mesh.faces) and all(len(a) == len(b) for a, b in zip(faces, mesh.faces)):
            m.uvs = list(mesh.uvs)
        else:
            m.uvs = None
    m.verts, m.faces = verts, faces
    return m


def compact(mesh):
    """Remove unused vertices."""
    used = sorted({i for f in mesh.faces for i in f})
    remap = {o: n for n, o in enumerate(used)}
    m = mesh.copy()
    m.verts = [mesh.verts[i] for i in used]
    m.faces = [tuple(remap[i] for i in f) for f in mesh.faces]
    return m


def face_normal(verts, f):
    """Newell normal (unnormalized length = 2*area)."""
    nx = ny = nz = 0.0
    n = len(f)
    for k in range(n):
        a = verts[f[k]]
        b = verts[f[(k + 1) % n]]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return (nx, ny, nz)


def vertex_normals(mesh):
    acc = [[0.0, 0.0, 0.0] for _ in mesh.verts]
    for f in mesh.faces:
        n = face_normal(mesh.verts, f)
        for i in f:
            a = acc[i]
            a[0] += n[0]; a[1] += n[1]; a[2] += n[2]
    return [v_norm(a) for a in acc]


def corner_normals(mesh, faces=None):
    """Per-face-corner normals honoring mesh.smooth_angle. Returns list (per face) of lists."""
    faces = faces if faces is not None else mesh.faces
    fn = [face_normal(mesh.verts, f) for f in faces]
    fnu = [v_norm(n) for n in fn]
    ang = mesh.smooth_angle
    if ang <= 0.5:
        return [[fnu[k]] * len(f) for k, f in enumerate(faces)]
    vf = [[] for _ in mesh.verts]
    for k, f in enumerate(faces):
        for i in f:
            vf[i].append(k)
    if ang >= 179.5:
        vn = []
        for lst in vf:
            s = [0.0, 0.0, 0.0]
            for k in lst:
                n = fn[k]
                s[0] += n[0]; s[1] += n[1]; s[2] += n[2]
            vn.append(v_norm(s))
        return [[vn[i] for i in f] for f in faces]
    cosl = math.cos(math.radians(ang))
    out = []
    for k, f in enumerate(faces):
        me = fnu[k]
        row = []
        for i in f:
            s = [0.0, 0.0, 0.0]
            for q in vf[i]:
                if q == k or v_dot(fnu[q], me) >= cosl:
                    n = fn[q]
                    s[0] += n[0]; s[1] += n[1]; s[2] += n[2]
            r = v_norm(s)
            row.append(r if r != (0.0, 0.0, 0.0) else me)
        out.append(row)
    return out


def tri_normals_np(mesh, with_uv=False):
    """numpy: (tris int (T,3), corner normals float (T,3,3)[, uvs (T,3,2) or None]) honoring smooth_angle.
    UVs: the mesh's own per-corner uvs, else auto box projection scaled by material.uv_scale."""
    fi, loc = triangulate_corners(mesh.verts, mesh.faces)
    tris = np.asarray([tuple(mesh.faces[f][c] for c in t) for f, t in zip(fi, loc)], dtype=np.int64).reshape(-1, 3)
    uv = None
    if with_uv:
        if mesh.uvs is not None:
            uv = np.asarray([[mesh.uvs[f][c] for c in t] for f, t in zip(fi, loc)], dtype=np.float64).reshape(-1, 3, 2)
        else:
            from .texture import box_uv_np
            sc = mesh.material.uv_scale if mesh.material is not None else 1.0
            uv = box_uv_np(np.asarray(mesh.verts, dtype=np.float64).reshape(-1, 3), tris, sc)
    res = _tri_normals_core(mesh, tris, uv)
    return res if with_uv else res[:2]


def _tri_normals_core(mesh, tris, uv):
    if len(tris) == 0:
        return tris, np.zeros((0, 3, 3)), (np.zeros((0, 3, 2)) if uv is not None else None)
    V = np.asarray(mesh.verts, dtype=np.float64)
    P = V[tris]
    fn = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(fn, axis=1, keepdims=True)
    keep = ln[:, 0] > 1e-20  # drop zero-area triangles (they have no normal)
    if not keep.all():
        tris, P, fn, ln = tris[keep], P[keep], fn[keep], ln[keep]
        if uv is not None:
            uv = uv[keep]
        if len(tris) == 0:
            return tris, np.zeros((0, 3, 3)), uv
    fnu = fn / np.maximum(ln, 1e-30)
    T = len(tris)
    ang = mesh.smooth_angle
    if ang <= 0.5:
        return tris, np.repeat(fnu[:, None, :], 3, axis=1), uv
    cv = tris.reshape(-1)
    cf = np.repeat(np.arange(T), 3)
    if ang >= 179.5:
        acc = np.zeros((len(V), 3))
        np.add.at(acc, cv, fn[cf])
        vn = acc / np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-30)
        return tris, vn[tris], uv
    cosl = math.cos(math.radians(ang))
    order = np.argsort(cv, kind='stable')
    sv, sf = cv[order], cf[order]
    acc = fn[sf].copy()
    n = len(sv)
    counts = np.bincount(sv)
    maxval = int(counts.max()) if len(counts) else 1
    for d in range(1, maxval):
        for sgn in (1, -1):
            if sgn > 0:
                i = np.arange(0, n - d)
                j = i + d
            else:
                i = np.arange(d, n)
                j = i - d
            same = sv[i] == sv[j]
            if not same.any():
                continue
            i, j = i[same], j[same]
            ok = (fnu[sf[i]] * fnu[sf[j]]).sum(1) >= cosl
            np.add.at(acc, i[ok], fn[sf[j[ok]]])
    out = np.empty_like(acc)
    out[order] = acc
    out = out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-30)
    bad = ~np.isfinite(out).all(1) | (np.abs(out).sum(1) < 1e-12)
    out[bad] = fnu[cf[bad]]
    return tris, out.reshape(T, 3, 3), uv


def _is_convex(pts2):
    n = len(pts2)
    sign = 0
    for k in range(n):
        a, b, c = pts2[k], pts2[(k + 1) % n], pts2[(k + 2) % n]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cr) > 1e-14:
            s = 1 if cr > 0 else -1
            if sign == 0:
                sign = s
            elif s != sign:
                return False
    return True


def _project2d(verts, f):
    n = face_normal(verts, f)
    ax = max(range(3), key=lambda i: abs(n[i]))
    i, j = [(1, 2), (2, 0), (0, 1)][ax]
    pts = [(verts[v][i], verts[v][j]) for v in f]
    if n[ax] < 0:
        pts = [(p[1], p[0]) for p in pts]
    return pts


def ear_clip(pts2):
    """Triangulate a simple CCW polygon given as 2D points. Returns index triples."""
    n = len(pts2)
    idx = list(range(n))
    area = sum(pts2[k][0] * pts2[(k + 1) % n][1] - pts2[(k + 1) % n][0] * pts2[k][1] for k in range(n))
    if area < 0:
        idx.reverse()
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        m = len(idx)
        found = False
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            a, b, c = pts2[i0], pts2[i1], pts2[i2]
            cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cr <= 1e-14:
                continue
            ok = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                p = pts2[j]
                if p == a or p == b or p == c:  # duplicated bridge vertices (holes)
                    continue
                d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
                d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
                if d1 >= 0 and d2 >= 0 and d3 >= 0:
                    ok = False
                    break
            if ok:
                tris.append((i0, i1, i2))
                idx.pop(k)
                found = True
                break
        if not found:  # degenerate: fall back to fan
            break
    for k in range(1, len(idx) - 1):
        tris.append((idx[0], idx[k], idx[k + 1]))
    return tris


def _tri_local(verts, f):
    """Local corner index triples for one polygon."""
    n = len(f)
    if n == 3:
        return [(0, 1, 2)]
    if n == 4:
        a, b, c, d = (verts[i] for i in f)
        if v_len(v_sub(a, c)) <= v_len(v_sub(b, d)):
            return [(0, 1, 2), (0, 2, 3)]
        return [(0, 1, 3), (1, 2, 3)]
    if n > 4:
        pts = _project2d(verts, f)
        if _is_convex(pts):
            return [(0, k, k + 1) for k in range(1, n - 1)]
        return ear_clip(pts)
    return []


def triangulate_corners(verts, faces):
    """-> (face_index list, local corner triples list), one entry per triangle."""
    fi, loc = [], []
    for k, f in enumerate(faces):
        for t in _tri_local(verts, f):
            fi.append(k)
            loc.append(t)
    return fi, loc


def triangulate_faces(verts, faces):
    out = []
    for f in faces:
        for t in _tri_local(verts, f):
            out.append((f[t[0]], f[t[1]], f[t[2]]))
    return out


def _catmull_clark(mesh, smooth=True):
    V = mesh.verts
    F = mesh.faces
    fpts = []
    for f in F:
        s = [0.0, 0.0, 0.0]
        for i in f:
            p = V[i]
            s[0] += p[0]; s[1] += p[1]; s[2] += p[2]
        k = len(f)
        fpts.append((s[0] / k, s[1] / k, s[2] / k))
    edges = {}
    for fi, f in enumerate(F):
        n = len(f)
        for k in range(n):
            a, b = f[k], f[(k + 1) % n]
            key = (a, b) if a < b else (b, a)
            edges.setdefault(key, []).append(fi)
    nV = len(V)
    new_verts = []
    if not smooth:
        new_verts = list(V)
    else:
        vfaces = [[] for _ in V]
        vedges = [[] for _ in V]
        for fi, f in enumerate(F):
            for i in f:
                vfaces[i].append(fi)
        for key, fl in edges.items():
            vedges[key[0]].append(key)
            vedges[key[1]].append(key)
        for i, p in enumerate(V):
            bnd = [e for e in vedges[i] if len(edges[e]) == 1]
            if bnd:
                if len(bnd) == 2:
                    o1 = V[bnd[0][0] if bnd[0][1] == i else bnd[0][1]]
                    o2 = V[bnd[1][0] if bnd[1][1] == i else bnd[1][1]]
                    new_verts.append(v_add(v_mul(p, 0.75), v_mul(v_add(o1, o2), 0.125)))
                else:
                    new_verts.append(p)
                continue
            n = len(vfaces[i])
            if n == 0:
                new_verts.append(p)
                continue
            Fa = [0.0, 0.0, 0.0]
            for fi in vfaces[i]:
                Fa = [Fa[0] + fpts[fi][0], Fa[1] + fpts[fi][1], Fa[2] + fpts[fi][2]]
            Fa = v_mul(Fa, 1.0 / n)
            Ra = [0.0, 0.0, 0.0]
            for e in vedges[i]:
                mid = v_mul(v_add(V[e[0]], V[e[1]]), 0.5)
                Ra = [Ra[0] + mid[0], Ra[1] + mid[1], Ra[2] + mid[2]]
            Ra = v_mul(Ra, 1.0 / len(vedges[i]))
            new_verts.append(v_mul(v_add(v_add(Fa, v_mul(Ra, 2.0)), v_mul(p, n - 3.0)), 1.0 / n))
    eidx = {}
    for key, fl in edges.items():
        a, b = V[key[0]], V[key[1]]
        if smooth and len(fl) == 2:
            p = v_mul(v_add(v_add(a, b), v_add(fpts[fl[0]], fpts[fl[1]])), 0.25)
        else:
            p = v_mul(v_add(a, b), 0.5)
        eidx[key] = len(new_verts)
        new_verts.append(p)
    fbase = len(new_verts)
    new_verts.extend(fpts)
    faces = []
    for fi, f in enumerate(F):
        n = len(f)
        fp = fbase + fi
        for k in range(n):
            a, b, c = f[(k - 1) % n], f[k], f[(k + 1) % n]
            e_prev = eidx[(a, b) if a < b else (b, a)]
            e_next = eidx[(b, c) if b < c else (c, b)]
            faces.append((b, e_next, fp, e_prev))
    m = mesh.copy()
    m.verts = new_verts
    m.faces = faces
    m.uvs = None  # re-project after subdividing (e.g. .uv_box())
    return m

# ----------------------------------------------------------------------------
# noise (improved Perlin) - deterministic, seedable
# ----------------------------------------------------------------------------

_perm_cache = {}


def _perm(seed):
    p = _perm_cache.get(seed)
    if p is None:
        r = list(range(256))
        random.Random(seed).shuffle(r)
        p = r + r
        _perm_cache[seed] = p
    return p


def _fade(t): return t * t * t * (t * (t * 6 - 15) + 10)


def _grad(h, x, y, z):
    h &= 15
    u = x if h < 8 else y
    v = y if h < 4 else (x if h in (12, 14) else z)
    return (u if (h & 1) == 0 else -u) + (v if (h & 2) == 0 else -v)


def noise3(x, y, z, seed=0):
    """Perlin noise in roughly [-1, 1]."""
    p = _perm(seed)
    X, Y, Z = int(math.floor(x)) & 255, int(math.floor(y)) & 255, int(math.floor(z)) & 255
    x -= math.floor(x); y -= math.floor(y); z -= math.floor(z)
    u, v, w = _fade(x), _fade(y), _fade(z)
    A = p[X] + Y; AA = p[A] + Z; AB = p[A + 1] + Z
    B = p[X + 1] + Y; BA = p[B] + Z; BB = p[B + 1] + Z

    def lerp(t, a, b): return a + t * (b - a)
    return lerp(w, lerp(v, lerp(u, _grad(p[AA], x, y, z), _grad(p[BA], x - 1, y, z)),
                        lerp(u, _grad(p[AB], x, y - 1, z), _grad(p[BB], x - 1, y - 1, z))),
                lerp(v, lerp(u, _grad(p[AA + 1], x, y, z - 1), _grad(p[BA + 1], x - 1, y, z - 1)),
                     lerp(u, _grad(p[AB + 1], x, y - 1, z - 1), _grad(p[BB + 1], x - 1, y - 1, z - 1))))


def fbm3(x, y, z, octaves=4, seed=0, lacunarity=2.0, gain=0.5):
    """Fractal noise (sum of octaves), roughly [-1, 1]."""
    s, a, f, norm = 0.0, 1.0, 1.0, 0.0
    for o in range(octaves):
        s += a * noise3(x * f, y * f, z * f, seed + o * 17)
        norm += a
        a *= gain
        f *= lacunarity
    return s / norm * 1.6
