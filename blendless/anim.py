"""Keyframe (rigid) animation for Mesh/Group nodes, exported as glTF animations.

Covers most game-prop motion: spinning (fans, wheels, coins), bobbing, opening doors/lids/chests,
swinging (pendulums, signs), pulsing (scale), flags waving per segment, conveyor parts...
Skeletal (skinned) character animation is not generated here.
"""
import math

from .core import rot_matrix, _mv, v_add, v_sub


def _ease(t, kind):
    if kind == 'linear':
        return t
    if kind == 'in':
        return t * t
    if kind == 'out':
        return 1 - (1 - t) * (1 - t)
    return t * t * (3 - 2 * t)  # smooth


def _vec(v, default):
    if v is None:
        return tuple(default)
    if isinstance(v, (int, float)):
        return (float(v),) * 3
    return tuple(float(x) for x in v)


class Anim:
    def __init__(self, pivot, duration, loop, keys, name=None):
        self.pivot = tuple(pivot)
        self.duration = float(duration)
        self.loop = loop
        self.keys = keys  # list of (t, move3, rot3 deg, scale3) sorted by t
        self.name = name

    @staticmethod
    def make(pivot, duration, loop, rotate, move, scale, keys, easing, name):
        if keys:
            ks = []
            for t, d in keys:
                ks.append((float(t), _vec(d.get('move'), (0, 0, 0)), _vec(d.get('rotate'), (0, 0, 0)),
                           _vec(d.get('scale'), (1, 1, 1))))
            ks.sort(key=lambda k: k[0])
            duration = max(duration, ks[-1][0])
            raw = ks
            ease = easing if easing != 'smooth' else 'linear'
        else:
            end = (_vec(move, (0, 0, 0)), _vec(rotate, (0, 0, 0)), _vec(scale, (1, 1, 1)))
            start = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
            if loop == 'pingpong':
                raw = [(0.0,) + start, (duration / 2,) + end, (duration,) + start]
            else:
                raw = [(0.0,) + start, (float(duration),) + end]
            # continuous spins loop seamlessly only with linear timing
            spin = loop is True and rotate is not None and move is None and scale is None and \
                any(abs(abs(r) - 360) < 1e-6 or abs(r) % 360 < 1e-6 and r != 0 for r in _vec(rotate, (0, 0, 0)))
            ease = 'linear' if spin else easing
        # bake to dense samples so slerp never takes the short way round and easing is exact
        n = max(2, int(math.ceil(duration * 30)) + 1)
        n = min(n, 241)
        sam = []
        for i in range(n):
            t = duration * i / (n - 1)
            sam.append((t,) + _interp(raw, t, ease))
        return Anim(pivot, duration, loop, sam, name)

    def value(self, t):
        if self.loop and self.duration > 0:
            t = t % self.duration if t != self.duration else t
        t = max(0.0, min(self.duration, t))
        return _interp(self.keys, t, 'linear')

    def mapped(self, fn):
        p = self.pivot
        newp = tuple(fn(p))
        keys = []
        for (t, mv, rt, sc) in self.keys:
            q = tuple(fn(v_add(p, mv)))
            keys.append((t, v_sub(q, newp), rt, sc))
        return Anim(newp, self.duration, self.loop, keys, self.name)

    def matrix_apply(self, t):
        mv, rt, sc = self.value(t)
        R = rot_matrix(*rt)
        p = self.pivot

        def f(q):
            d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
            d = (d[0] * sc[0], d[1] * sc[1], d[2] * sc[2])
            r = _mv(R, d)
            return (p[0] + mv[0] + r[0], p[1] + mv[1] + r[1], p[2] + mv[2] + r[2])
        return f


def _interp(keys, t, ease):
    if t <= keys[0][0]:
        return keys[0][1:]
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            span = (b[0] - a[0]) or 1.0
            u = _ease((t - a[0]) / span, ease)
            return tuple(tuple(x + (y - x) * u for x, y in zip(va, vb)) for va, vb in zip(a[1:], b[1:]))
    return keys[-1][1:]


def euler_to_quat(rx, ry, rz):
    """XYZ-order Euler degrees (R = Rz*Ry*Rx) -> quaternion (x, y, z, w)."""
    hx, hy, hz = math.radians(rx) / 2, math.radians(ry) / 2, math.radians(rz) / 2
    cx, sx, cy, sy, cz, sz = math.cos(hx), math.sin(hx), math.cos(hy), math.sin(hy), math.cos(hz), math.sin(hz)
    # q = qz * qy * qx
    w = cz * cy * cx + sz * sy * sx
    x = cz * cy * sx - sz * sy * cx
    y = cz * sy * cx + sz * cy * sx
    z = sz * cy * cx - cz * sy * sx
    return (x, y, z, w)


def pose_at(node, t):
    """Bake every animation at time t into a static copy."""
    from .core import Group, Mesh
    if isinstance(node, Group):
        out = Group(*[pose_at(c, t) for c in node.children], name=node.name)
    else:
        out = node.copy()
        out.anim = None
    if node.anim is not None:
        f = node.anim.matrix_apply(t)
        a = out.anim
        out = out._map_points(f, flip=False)
        out.anim = None
    if isinstance(out, Group):
        out.anim = None
    return out


def has_anim(node):
    from .core import Group
    if getattr(node, 'anim', None) is not None:
        return True
    return isinstance(node, Group) and any(has_anim(c) for c in node.children)


def max_duration(node):
    from .core import Group
    d = node.anim.duration if getattr(node, 'anim', None) is not None else 0.0
    if isinstance(node, Group):
        for c in node.children:
            d = max(d, max_duration(c))
    return d
