"""Signed-distance-field (SDF) modeling: booleans, smooth blending, organic shapes.

Use this when you need things a polygon toolkit can't do easily:
  * real booleans (holes, cut-outs, engraving):     body - sdf.cylinder(0.1, 2)
  * smooth organic blends (characters, creatures):  head.union(neck, k=0.08)
  * hollow shells, rounded CSG, noisy rocks.

Every shape is a tiny expression tree that is compiled to Python/numpy code and
meshed with Surface Nets:   mesh = shape.mesh(res=96, material=MAT.skin)
`res` = cells along the longest side (64 = draft, 96 = good, 160 = fine).
numpy makes it ~50x faster (used automatically if installed).
"""
import math

from .core import Mesh, as_material, rot_matrix, _mv, noise3, _perm, v_sub, v_len

from .core import np

# ----------------------------------------------------------------------------
# code generation context
# ----------------------------------------------------------------------------


class _Ctx:
    def __init__(self):
        self.lines = []
        self.n = 0
        self.ext = {}

    def var(self):
        self.n += 1
        return 't%d' % self.n

    def emit(self, expr):
        v = self.var()
        self.lines.append('    %s = %s' % (v, expr))
        return v


def _f(x):
    return repr(float(x))


class SDF:
    """Base class. Combine with | (union), - (subtract), & (intersect)."""

    # ---- booleans ----
    def union(self, *others, k=0.0):
        """Union; k > 0 blends smoothly with a fillet of roughly size k."""
        if len(others) >= 5:
            return _UnionN([self] + list(others), k)
        out = self
        for o in others:
            out = _Op('union', out, o, k)
        return out

    def subtract(self, *others, k=0.0):
        """Cut the others out of this shape; k > 0 gives a smooth rounded cut."""
        out = self
        for o in others:
            out = _Op('subtract', out, o, k)
        return out

    def intersect(self, *others, k=0.0):
        out = self
        for o in others:
            out = _Op('intersect', out, o, k)
        return out

    def __or__(self, o): return self.union(o)
    def __sub__(self, o): return self.subtract(o)
    def __and__(self, o): return self.intersect(o)

    # ---- transforms ----
    def move(self, x=0.0, y=0.0, z=0.0):
        if isinstance(x, (list, tuple)):
            x, y, z = x
        return _Move(self, (x, y, z))

    def rotate(self, x=0.0, y=0.0, z=0.0):
        """Euler degrees (X, then Y, then Z) around the world origin."""
        if isinstance(x, (list, tuple)):
            x, y, z = x
        return _Rotate(self, (x, y, z))

    def scale(self, sx, sy=None, sz=None):
        if isinstance(sx, (list, tuple)):
            sx, sy, sz = sx
        if sy is None:
            sy = sz = sx
        return _Scale(self, (sx, sy, sz))

    def symmetric(self, axis='x'):
        """Mirror the +axis half onto the -axis side (model one side of a face/creature)."""
        return _Sym(self, 'xyz'.index(axis))

    def repeat(self, spacing, count):
        """Limited grid repetition, centered. spacing=(sx,sy,sz), count=(nx,ny,nz)."""
        return _Repeat(self, spacing, count)

    def shell(self, thickness):
        """Hollow it: keep a skin of the given thickness (cups, helmets, pipes)."""
        return _Unary(self, 'shell', thickness)

    def round(self, r):
        """Inflate by r (rounds every edge)."""
        return _Unary(self, 'round', r)

    def displace(self, amount=0.03, scale=6.0, seed=0, octaves=3):
        """Add fractal noise to the surface (rocks, bark, terrain, wrinkles)."""
        return _Displace(self, amount, scale, seed, octaves)

    # ---- evaluation ----
    def bounds(self):
        return self._bounds()

    def compile(self, backend='auto'):
        ctx = _Ctx()
        out = self._emit(ctx, 'x', 'y', 'z')
        src = 'def _sdf(x, y, z):\n' + '\n'.join(ctx.lines) + '\n    return %s\n' % out
        use_np = (backend == 'numpy') or (backend == 'auto' and np is not None)
        ns = dict(_NP_FUNCS if use_np else _PY_FUNCS)
        for name, node in ctx.ext.items():
            ns[name] = node._make(use_np)
        exec(src, ns)
        return ns['_sdf']

    def __call__(self, x, y, z):
        return self.compile('python')(x, y, z)

    def mesh(self, res=None, material=None, name=None, smooth=60, bounds=None, project=True):
        """Polygonize to a Mesh. res = cells along the longest side."""
        if res is None:
            res = 96 if np is not None else 48
        lo, hi = bounds if bounds is not None else self._bounds()
        size = max(hi[i] - lo[i] for i in range(3))
        pad = size * 0.04 + 1e-6
        lo = [lo[i] - pad for i in range(3)]
        hi = [hi[i] + pad for i in range(3)]
        if np is not None:
            verts, faces = _surface_nets_np(self.compile('numpy'), lo, hi, res, project)
        else:
            verts, faces = _surface_nets_py(self.compile('python'), lo, hi, res, project)
        m = Mesh(verts, faces, as_material(material), name, smooth_angle=smooth)
        return m

# ----------------------------------------------------------------------------
# primitives
# ----------------------------------------------------------------------------


class _Prim(SDF):
    pass


class sphere(_Prim):
    """sphere(r, center=(0,0,0))"""

    def __init__(self, r=0.5, center=(0, 0, 0)):
        self.r, self.c = r, center

    def _emit(self, c, x, y, z):
        cx, cy, cz = self.c
        return c.emit('SQRT((%s-%s)*(%s-%s)+(%s-%s)*(%s-%s)+(%s-%s)*(%s-%s)) - %s' % (
            x, _f(cx), x, _f(cx), y, _f(cy), y, _f(cy), z, _f(cz), z, _f(cz), _f(self.r)))

    def _bounds(self):
        return [v - self.r for v in self.c], [v + self.r for v in self.c]


class box(_Prim):
    """box(w, h, d, radius=0, center=(0,0,0)) - radius rounds the edges."""

    def __init__(self, w=1.0, h=1.0, d=1.0, radius=0.0, center=(0, 0, 0)):
        self.h = (w / 2, h / 2, d / 2)
        self.r = min(radius, *self.h)
        self.c = center

    def _emit(self, c, x, y, z):
        q = [c.emit('ABS(%s-%s) - %s' % (v, _f(cc), _f(hh - self.r))) for v, cc, hh in zip((x, y, z), self.c, self.h)]
        return c.emit('SQRT(MAX(%s,0.0)**2 + MAX(%s,0.0)**2 + MAX(%s,0.0)**2) + MIN(MAX(%s, MAX(%s, %s)), 0.0) - %s' % (
            q[0], q[1], q[2], q[0], q[1], q[2], _f(self.r)))

    def _bounds(self):
        return [self.c[i] - self.h[i] for i in range(3)], [self.c[i] + self.h[i] for i in range(3)]


class cylinder(_Prim):
    """Vertical cylinder: cylinder(r, h, center=(0,0,0), radius=0 edge rounding)."""

    def __init__(self, r=0.5, h=1.0, center=(0, 0, 0), radius=0.0):
        self.r, self.hh, self.c, self.rr = r, h / 2, center, min(radius, r, h / 2)

    def _emit(self, c, x, y, z):
        cx, cy, cz = self.c
        dx = c.emit('SQRT((%s-%s)**2 + (%s-%s)**2) - %s' % (x, _f(cx), z, _f(cz), _f(self.r - self.rr)))
        dy = c.emit('ABS(%s-%s) - %s' % (y, _f(cy), _f(self.hh - self.rr)))
        return c.emit('MIN(MAX(%s,%s),0.0) + SQRT(MAX(%s,0.0)**2 + MAX(%s,0.0)**2) - %s' % (dx, dy, dx, dy, _f(self.rr)))

    def _bounds(self):
        cx, cy, cz = self.c
        return [cx - self.r, cy - self.hh, cz - self.r], [cx + self.r, cy + self.hh, cz + self.r]


class capsule(_Prim):
    """Rounded segment from a to b. r_b != None makes a tapered 'round cone' (limbs, horns, fingers)."""

    def __init__(self, a=(0, 0, 0), b=(0, 1, 0), r=0.1, r_b=None):
        self.a, self.b, self.r1 = tuple(a), tuple(b), r
        self.r2 = r if r_b is None else r_b

    def _emit(self, c, x, y, z):
        a, b = self.a, self.b
        ba = v_sub(b, a)
        l2 = sum(t * t for t in ba)
        if l2 < 1e-14:
            return sphere(max(self.r1, self.r2), a)._emit(c, x, y, z)
        pax = c.emit('%s-%s' % (x, _f(a[0])))
        pay = c.emit('%s-%s' % (y, _f(a[1])))
        paz = c.emit('%s-%s' % (z, _f(a[2])))
        if abs(self.r1 - self.r2) < 1e-12:
            h = c.emit('CLAMP((%s*%s+%s*%s+%s*%s)/%s, 0.0, 1.0)' % (pax, _f(ba[0]), pay, _f(ba[1]), paz, _f(ba[2]), _f(l2)))
            return c.emit('SQRT((%s-%s*%s)**2 + (%s-%s*%s)**2 + (%s-%s*%s)**2) - %s' % (
                pax, _f(ba[0]), h, pay, _f(ba[1]), h, paz, _f(ba[2]), h, _f(self.r1)))
        # iq's round cone
        rr = self.r1 - self.r2
        a2 = l2 - rr * rr
        il2 = 1.0 / l2
        yv = c.emit('%s*%s+%s*%s+%s*%s' % (pax, _f(ba[0]), pay, _f(ba[1]), paz, _f(ba[2])))
        zv = c.emit('%s-%s' % (yv, _f(l2)))
        x2 = c.emit('(%s*%s-%s*%s)**2 + (%s*%s-%s*%s)**2 + (%s*%s-%s*%s)**2' % (
            pax, _f(l2), _f(ba[0]), yv, pay, _f(l2), _f(ba[1]), yv, paz, _f(l2), _f(ba[2]), yv))
        y2 = c.emit('%s*%s*%s' % (yv, yv, _f(l2)))
        z2 = c.emit('%s*%s*%s' % (zv, zv, _f(l2)))
        k = _f((1 if rr > 0 else -1) * rr * rr)
        d1 = c.emit('SQRT(%s + %s)*%s - %s' % (x2, z2, _f(il2), _f(self.r2)))
        d2 = c.emit('SQRT(%s + %s)*%s - %s' % (x2, y2, _f(il2), _f(self.r1)))
        d3 = c.emit('(SQRT(MAX(%s*%s*%s, 0.0)) + %s*%s)*%s - %s' % (x2, _f(a2), _f(il2), yv, _f(rr), _f(il2), _f(self.r1)))
        c1 = c.emit('SIGN(%s)*%s*%s > %s*%s' % (zv, _f(a2), z2, k, x2))
        c2 = c.emit('SIGN(%s)*%s*%s < %s*%s' % (yv, _f(a2), y2, k, x2))
        return c.emit('WHERE(%s, %s, WHERE(%s, %s, %s))' % (c1, d1, c2, d2, d3))

    def _bounds(self):
        r = max(self.r1, self.r2)
        return [min(self.a[i], self.b[i]) - r for i in range(3)], [max(self.a[i], self.b[i]) + r for i in range(3)]


class torus(_Prim):
    """Torus lying in XZ: torus(R, r, center)."""

    def __init__(self, R=0.4, r=0.1, center=(0, 0, 0)):
        self.R, self.r, self.c = R, r, center

    def _emit(self, c, x, y, z):
        cx, cy, cz = self.c
        q = c.emit('SQRT((%s-%s)**2 + (%s-%s)**2) - %s' % (x, _f(cx), z, _f(cz), _f(self.R)))
        return c.emit('SQRT(%s**2 + (%s-%s)**2) - %s' % (q, y, _f(cy), _f(self.r)))

    def _bounds(self):
        R = self.R + self.r
        cx, cy, cz = self.c
        return [cx - R, cy - self.r, cz - R], [cx + R, cy + self.r, cz + R]


class ellipsoid(_Prim):
    """ellipsoid(rx, ry, rz, center) - eggs, bodies, heads, leaves."""

    def __init__(self, rx=0.5, ry=0.3, rz=0.4, center=(0, 0, 0)):
        self.r, self.c = (rx, ry, rz), center

    def _emit(self, c, x, y, z):
        px = ['(%s-%s)' % (v, _f(cc)) for v, cc in zip((x, y, z), self.c)]
        k0 = c.emit('SQRT(%s)' % '+'.join('(%s/%s)**2' % (p, _f(r)) for p, r in zip(px, self.r)))
        k1 = c.emit('SQRT(%s)' % '+'.join('(%s/%s)**2' % (p, _f(r * r)) for p, r in zip(px, self.r)))
        return c.emit('%s*(%s-1.0)/MAX(%s, 1e-9)' % (k0, k0, k1))

    def _bounds(self):
        return [self.c[i] - self.r[i] for i in range(3)], [self.c[i] + self.r[i] for i in range(3)]


class halfspace(_Prim):
    """Everything below a plane: points with dot(p, normal) < offset. Use to slice shapes flat."""

    def __init__(self, normal=(0, 1, 0), offset=0.0):
        l = v_len(normal)
        self.n, self.o = tuple(v / l for v in normal), offset

    def _emit(self, c, x, y, z):
        return c.emit('%s*%s+%s*%s+%s*%s-%s' % (x, _f(self.n[0]), y, _f(self.n[1]), z, _f(self.n[2]), _f(self.o)))

    def _bounds(self):
        return [-1e3] * 3, [1e3] * 3


class extrude(_Prim):
    """2D polygon [(x, y), ...] extruded along Z by depth (centered). Doors, windows, logos, gears.
    axis='y' lays it flat: 2D (u, v) -> world (x=u, z=v)."""

    def __init__(self, shape, depth=0.1, center=(0, 0, 0), axis='z'):
        self.pts, self.d, self.c, self.axis = [tuple(p) for p in shape], depth, center, axis

    def _emit(self, c, x, y, z):
        if self.axis == 'y':
            px, py, pz = '(%s-%s)' % (x, _f(self.c[0])), '(%s-%s)' % (z, _f(self.c[2])), '(%s-%s)' % (y, _f(self.c[1]))
        else:
            px, py, pz = '(%s-%s)' % (x, _f(self.c[0])), '(%s-%s)' % (y, _f(self.c[1])), '(%s-%s)' % (z, _f(self.c[2]))
        P = self.pts
        n = len(P)
        d = c.emit('(%s-%s)**2 + (%s-%s)**2' % (px, _f(P[0][0]), py, _f(P[0][1])))
        s = c.emit('1.0 + 0.0*%s' % d)
        for i in range(n):
            vi, vj = P[i], P[i - 1]
            ex, ey = vj[0] - vi[0], vj[1] - vi[1]
            ee = ex * ex + ey * ey or 1e-12
            wx = c.emit('%s-%s' % (px, _f(vi[0])))
            wy = c.emit('%s-%s' % (py, _f(vi[1])))
            h = c.emit('CLAMP((%s*%s+%s*%s)/%s, 0.0, 1.0)' % (wx, _f(ex), wy, _f(ey), _f(ee)))
            d = c.emit('MIN(%s, (%s-%s*%s)**2 + (%s-%s*%s)**2)' % (d, wx, _f(ex), h, wy, _f(ey), h))
            c1 = c.emit('%s >= %s' % (py, _f(vi[1])))
            c2 = c.emit('%s < %s' % (py, _f(vj[1])))
            c3 = c.emit('%s*%s > %s*%s' % (_f(ex), wy, _f(ey), wx))
            flip = c.emit('OR(AND(%s, AND(%s, %s)), AND(NOT(%s), AND(NOT(%s), NOT(%s))))' % (c1, c2, c3, c1, c2, c3))
            s = c.emit('WHERE(%s, -%s, %s)' % (flip, s, s))
        d2 = c.emit('%s*SQRT(%s)' % (s, d))
        dz = c.emit('ABS(%s) - %s' % (pz, _f(self.d / 2)))
        return c.emit('MIN(MAX(%s,%s),0.0) + SQRT(MAX(%s,0.0)**2 + MAX(%s,0.0)**2)' % (d2, dz, d2, dz))

    def _bounds(self):
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts]
        cx, cy, cz = self.c
        if self.axis == 'y':
            return [cx + min(xs), cy - self.d / 2, cz + min(ys)], [cx + max(xs), cy + self.d / 2, cz + max(ys)]
        return [cx + min(xs), cy + min(ys), cz - self.d / 2], [cx + max(xs), cy + max(ys), cz + self.d / 2]

# ----------------------------------------------------------------------------
# operators
# ----------------------------------------------------------------------------


class _Op(SDF):
    def __init__(self, kind, a, b, k):
        self.kind, self.a, self.b, self.k = kind, a, b, float(k)

    def _emit(self, c, x, y, z):
        a = self.a._emit(c, x, y, z)
        b = self.b._emit(c, x, y, z)
        k = self.k
        if k <= 0:
            return c.emit({'union': 'MIN(%s,%s)', 'subtract': 'MAX(%s,-%s)', 'intersect': 'MAX(%s,%s)'}[self.kind] % (a, b))
        K = _f(k)
        if self.kind == 'union':
            h = c.emit('CLAMP(0.5+0.5*(%s-%s)/%s, 0.0, 1.0)' % (b, a, K))
            return c.emit('%s+(%s-%s)*%s - %s*%s*(1.0-%s)' % (b, a, b, h, K, h, h))
        if self.kind == 'subtract':
            h = c.emit('CLAMP(0.5-0.5*(%s+%s)/%s, 0.0, 1.0)' % (a, b, K))
            return c.emit('%s*(1.0-%s) - %s*%s + %s*%s*(1.0-%s)' % (a, h, b, h, K, h, h))
        h = c.emit('CLAMP(0.5-0.5*(%s-%s)/%s, 0.0, 1.0)' % (b, a, K))
        return c.emit('%s+(%s-%s)*%s + %s*%s*(1.0-%s)' % (b, a, b, h, K, h, h))

    def _bounds(self):
        la, ha = self.a._bounds()
        lb, hb = self.b._bounds()
        e = self.k * 0.3
        if self.kind == 'union':
            return [min(la[i], lb[i]) - e for i in range(3)], [max(ha[i], hb[i]) + e for i in range(3)]
        if self.kind == 'subtract':
            return list(la), list(ha)
        return [max(la[i], lb[i]) for i in range(3)], [min(ha[i], hb[i]) for i in range(3)]


def union(*shapes, k=0.0):
    """Union of many shapes; k > 0 = smooth blend. Many parts are evaluated only near their bounding boxes (fast)."""
    if len(shapes) >= 6:
        return _UnionN(list(shapes), k)
    return shapes[0].union(*shapes[1:], k=k)


class _UnionN(SDF):
    """(Smooth) union of many children with bounding-box culling: each child is evaluated only for points
    inside its padded bbox. Exact where it matters: a skipped child is at least `pad` > k away."""

    def __init__(self, children, k):
        self.ch = []
        for c in children:  # flatten nested unions with the same k
            if isinstance(c, _UnionN) and abs(c.k - k) < 1e-12:
                self.ch.extend(c.ch)
            else:
                self.ch.append(c)
        self.k = float(k)

    def _bounds(self):
        bs = [c._bounds() for c in self.ch]
        e = self.k * 0.3
        return [min(b[0][i] for b in bs) - e for i in range(3)], [max(b[1][i] for b in bs) + e for i in range(3)]

    def _emit(self, c, x, y, z):
        name = 'UN%d' % (len(c.ext) + 1)
        c.ext[name] = self
        return c.emit('%s(%s, %s, %s)' % (name, x, y, z))

    def _make(self, use_np):
        k = self.k
        lo_all, hi_all = self._bounds()
        diag = math.sqrt(sum((hi_all[i] - lo_all[i]) ** 2 for i in range(3)))
        pad = 2.0 * k + 0.02 * diag + 1e-6
        items = []
        for ch in self.ch:
            lo, hi = ch._bounds()
            items.append((ch.compile('numpy' if use_np else 'python'), [l - pad for l in lo], [h + pad for h in hi]))

        def smin(a, b):
            if k <= 0:
                return np.minimum(a, b) if use_np else min(a, b)
            if use_np:
                h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
            else:
                h = min(1.0, max(0.0, 0.5 + 0.5 * (b - a) / k))
            return b + (a - b) * h - k * h * (1.0 - h)

        if use_np:
            def f(x, y, z):
                X, Y, Z = np.broadcast_arrays(x, y, z)
                shp = X.shape
                X, Y, Z = X.ravel(), Y.ravel(), Z.ravel()
                d = np.full(X.shape, np.inf)
                fb = np.full(X.shape, np.inf)
                for fn, lo, hi in items:
                    dx = np.maximum(np.maximum(lo[0] - X, X - hi[0]), 0.0)
                    dy = np.maximum(np.maximum(lo[1] - Y, Y - hi[1]), 0.0)
                    dz = np.maximum(np.maximum(lo[2] - Z, Z - hi[2]), 0.0)
                    bd = np.sqrt(dx * dx + dy * dy + dz * dz)
                    fb = np.minimum(fb, bd + pad)
                    m = bd <= 0.0
                    if not m.any():
                        continue
                    v = np.broadcast_to(fn(X[m], Y[m], Z[m]), (int(m.sum()),))
                    cur = d[m]
                    d[m] = np.where(np.isinf(cur), v, smin(np.where(np.isinf(cur), v, cur), v))
                d = np.where(np.isinf(d), fb, d)
                return d.reshape(shp)
            return f

        def g(x, y, z):
            d = None
            fb = math.inf
            for fn, lo, hi in items:
                if lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and lo[2] <= z <= hi[2]:
                    v = fn(x, y, z)
                    d = v if d is None else smin(d, v)
                else:
                    dx = max(lo[0] - x, x - hi[0], 0.0)
                    dy = max(lo[1] - y, y - hi[1], 0.0)
                    dz = max(lo[2] - z, z - hi[2], 0.0)
                    fb = min(fb, math.sqrt(dx * dx + dy * dy + dz * dz) + pad)
            return d if d is not None else fb
        return g


def intersect(*shapes, k=0.0):
    return shapes[0].intersect(*shapes[1:], k=k)


class _Move(SDF):
    def __init__(self, s, t):
        self.s, self.t = s, t

    def _emit(self, c, x, y, z):
        nx = c.emit('%s-%s' % (x, _f(self.t[0])))
        ny = c.emit('%s-%s' % (y, _f(self.t[1])))
        nz = c.emit('%s-%s' % (z, _f(self.t[2])))
        return self.s._emit(c, nx, ny, nz)

    def _bounds(self):
        lo, hi = self.s._bounds()
        return [lo[i] + self.t[i] for i in range(3)], [hi[i] + self.t[i] for i in range(3)]


def _corners(lo, hi):
    return [(a, b, c) for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])]


class _Rotate(SDF):
    def __init__(self, s, r):
        self.s, self.r = s, r
        self.M = rot_matrix(*r)

    def _emit(self, c, x, y, z):
        M = self.M  # inverse = transpose
        nv = []
        for i in range(3):
            nv.append(c.emit('%s*%s+%s*%s+%s*%s' % (x, _f(M[0][i]), y, _f(M[1][i]), z, _f(M[2][i]))))
        return self.s._emit(c, *nv)

    def _bounds(self):
        lo, hi = self.s._bounds()
        pts = [_mv(self.M, p) for p in _corners(lo, hi)]
        return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


class _Scale(SDF):
    def __init__(self, s, k):
        self.s, self.k = s, k

    def _emit(self, c, x, y, z):
        nv = [c.emit('%s/%s' % (v, _f(k))) for v, k in zip((x, y, z), self.k)]
        d = self.s._emit(c, *nv)
        return c.emit('%s*%s' % (d, _f(min(abs(k) for k in self.k))))

    def _bounds(self):
        lo, hi = self.s._bounds()
        pts = [tuple(p[i] * self.k[i] for i in range(3)) for p in _corners(lo, hi)]
        return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


class _Sym(SDF):
    def __init__(self, s, a):
        self.s, self.a = s, a

    def _emit(self, c, x, y, z):
        v = [x, y, z]
        v[self.a] = c.emit('ABS(%s)' % v[self.a])
        return self.s._emit(c, *v)

    def _bounds(self):
        lo, hi = self.s._bounds()
        lo, hi = list(lo), list(hi)
        m = max(abs(lo[self.a]), abs(hi[self.a]))
        lo[self.a], hi[self.a] = -m, m
        return lo, hi


class _Repeat(SDF):
    def __init__(self, s, spacing, count):
        self.s, self.sp, self.n = s, tuple(spacing), tuple(int(n) for n in count)

    def _emit(self, c, x, y, z):
        v = [x, y, z]
        for i in range(3):
            n, s = self.n[i], self.sp[i]
            if n > 1 and s > 0:
                o = (n - 1) * s / 2
                t = c.emit('%s+%s' % (v[i], _f(o)))
                idx = c.emit('CLAMP(ROUND(%s/%s), 0.0, %s)' % (t, _f(s), _f(n - 1)))
                v[i] = c.emit('%s-%s*%s' % (t, idx, _f(s)))
        return self.s._emit(c, *v)

    def _bounds(self):
        lo, hi = self.s._bounds()
        lo, hi = list(lo), list(hi)
        for i in range(3):
            if self.n[i] > 1:
                o = (self.n[i] - 1) * self.sp[i] / 2
                lo[i] -= o
                hi[i] += o
        return lo, hi


class _Unary(SDF):
    def __init__(self, s, kind, v):
        self.s, self.kind, self.v = s, kind, v

    def _emit(self, c, x, y, z):
        d = self.s._emit(c, x, y, z)
        if self.kind == 'shell':
            return c.emit('ABS(%s) - %s' % (d, _f(self.v / 2)))
        return c.emit('%s - %s' % (d, _f(self.v)))

    def _bounds(self):
        lo, hi = self.s._bounds()
        e = self.v if self.kind == 'round' else self.v / 2
        return [l - e for l in lo], [h + e for h in hi]


class _Displace(SDF):
    def __init__(self, s, amount, scale, seed, octaves):
        self.s, self.a, self.sc, self.seed, self.oct = s, amount, scale, seed, octaves

    def _emit(self, c, x, y, z):
        d = self.s._emit(c, x, y, z)
        terms = []
        amp, f, norm = 1.0, 1.0, 0.0
        for o in range(self.oct):
            terms.append('%s*NOISE(%s*%s, %s*%s, %s*%s, %d)' % (_f(amp), x, _f(self.sc * f), y, _f(self.sc * f), z,
                                                                _f(self.sc * f), self.seed + o * 17))
            norm += amp
            amp *= 0.5
            f *= 2.0
        return c.emit('%s + %s*(%s)' % (d, _f(self.a / norm * 1.6), '+'.join(terms)))

    def _bounds(self):
        lo, hi = self.s._bounds()
        e = abs(self.a) * 1.7
        return [l - e for l in lo], [h + e for h in hi]

# ----------------------------------------------------------------------------
# backends
# ----------------------------------------------------------------------------


def _py_where(c, a, b): return a if c else b


_PY_FUNCS = {
    'SQRT': lambda v: math.sqrt(v) if v > 0 else 0.0, 'ABS': abs, 'MAX': max, 'MIN': min,
    'CLAMP': lambda v, a, b: a if v < a else (b if v > b else v), 'ROUND': round,
    'SIN': math.sin, 'COS': math.cos, 'WHERE': _py_where, 'SIGN': lambda v: (v > 0) - (v < 0),
    'AND': lambda a, b: a and b, 'OR': lambda a, b: a or b, 'NOT': lambda a: not a,
    'NOISE': lambda x, y, z, s: noise3(x, y, z, s),
}

if np is not None:
    _np_perm_cache = {}

    def _np_noise3(x, y, z, seed=0):
        p = _np_perm_cache.get(seed)
        if p is None:
            p = np.array(_perm(seed), dtype=np.int64)
            _np_perm_cache[seed] = p
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        z = np.asarray(z, dtype=np.float64)
        fx, fy, fz = np.floor(x), np.floor(y), np.floor(z)
        X, Y, Z = fx.astype(np.int64) & 255, fy.astype(np.int64) & 255, fz.astype(np.int64) & 255
        x, y, z = x - fx, y - fy, z - fz

        def fade(t): return t * t * t * (t * (t * 6 - 15) + 10)
        u, v, w = fade(x), fade(y), fade(z)

        def grad(h, x, y, z):
            h = h & 15
            uu = np.where(h < 8, x, y)
            vv = np.where(h < 4, y, np.where((h == 12) | (h == 14), x, z))
            return np.where(h & 1, -uu, uu) + np.where(h & 2, -vv, vv)
        A = p[X] + Y; AA = p[A] + Z; AB = p[A + 1] + Z
        B = p[X + 1] + Y; BA = p[B] + Z; BB = p[B + 1] + Z

        def lerp(t, a, b): return a + t * (b - a)
        return lerp(w, lerp(v, lerp(u, grad(p[AA], x, y, z), grad(p[BA], x - 1, y, z)),
                            lerp(u, grad(p[AB], x, y - 1, z), grad(p[BB], x - 1, y - 1, z))),
                    lerp(v, lerp(u, grad(p[AA + 1], x, y, z - 1), grad(p[BA + 1], x - 1, y, z - 1)),
                         lerp(u, grad(p[AB + 1], x, y - 1, z - 1), grad(p[BB + 1], x - 1, y - 1, z - 1))))

    _NP_FUNCS = {
        'SQRT': lambda v: np.sqrt(np.maximum(v, 0.0)), 'ABS': np.abs, 'MAX': np.maximum, 'MIN': np.minimum,
        'CLAMP': np.clip, 'ROUND': np.round, 'SIN': np.sin, 'COS': np.cos, 'WHERE': np.where, 'SIGN': np.sign,
        'AND': np.logical_and, 'OR': np.logical_or, 'NOT': np.logical_not, 'NOISE': _np_noise3,
    }
else:
    _NP_FUNCS = _PY_FUNCS

# ----------------------------------------------------------------------------
# Surface Nets meshing
# ----------------------------------------------------------------------------

_CORNERS = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (0, 0, 1), (1, 0, 1), (0, 1, 1), (1, 1, 1)]
_EDGES = [(a, b) for a in range(8) for b in range(a + 1, 8)
          if sum(abs(_CORNERS[a][i] - _CORNERS[b][i]) for i in range(3)) == 1]


def _surface_nets_np(f, lo, hi, res, project):
    lo = np.array(lo, dtype=np.float64)
    hi = np.array(hi, dtype=np.float64)
    size = hi - lo
    h = size.max() / res
    n = np.maximum(np.ceil(size / h).astype(int) + 1, 3)
    xs = lo[0] + np.arange(n[0]) * h
    ys = lo[1] + np.arange(n[1]) * h
    zs = lo[2] + np.arange(n[2]) * h
    vals = np.empty((n[0], n[1], n[2]), dtype=np.float64)
    Y, Z = np.meshgrid(ys, zs, indexing='ij')
    chunk = max(1, int(2_000_000 // (n[1] * n[2])))
    for i0 in range(0, n[0], chunk):
        i1 = min(n[0], i0 + chunk)
        X3 = np.broadcast_to(xs[i0:i1, None, None], (i1 - i0, n[1], n[2]))
        Y3 = np.broadcast_to(Y[None], (i1 - i0, n[1], n[2]))
        Z3 = np.broadcast_to(Z[None], (i1 - i0, n[1], n[2]))
        vals[i0:i1] = np.broadcast_to(f(X3, Y3, Z3), (i1 - i0, n[1], n[2]))
    inside = vals < 0
    cs = tuple(m - 1 for m in n)

    def sl(o):
        return (slice(o[0], o[0] + cs[0]), slice(o[1], o[1] + cs[1]), slice(o[2], o[2] + cs[2]))
    cnt_in = np.zeros(cs, dtype=np.int8)
    for o in _CORNERS:
        cnt_in += inside[sl(o)]
    active = (cnt_in > 0) & (cnt_in < 8)
    nact = int(active.sum())
    if nact == 0:
        return [], []
    cell_id = np.full(cs, -1, dtype=np.int64)
    cell_id[active] = np.arange(nact)
    ai, aj, ak = np.nonzero(active)
    acc = np.zeros((nact, 3))
    cnt = np.zeros(nact)
    for a, b in _EDGES:
        oa, ob = _CORNERS[a], _CORNERS[b]
        va = vals[sl(oa)][active]
        vb = vals[sl(ob)][active]
        cross = (va < 0) != (vb < 0)
        den = np.where(cross, va - vb, 1.0)
        t = np.where(cross, va / den, 0.0)
        for d in range(3):
            pos = (np.array([ai, aj, ak][d]) + oa[d] + t * (ob[d] - oa[d]))
            acc[:, d] += np.where(cross, pos, 0.0)
        cnt += cross
    cnt = np.maximum(cnt, 1)
    verts = lo + (acc / cnt[:, None]) * h
    faces = []
    # x edges
    for axis in range(3):
        a0 = [slice(None)] * 3
        a1 = [slice(None)] * 3
        a0[axis] = slice(0, n[axis] - 1)
        a1[axis] = slice(1, n[axis])
        e = inside[tuple(a0)] != inside[tuple(a1)]
        lowin = inside[tuple(a0)]
        o1, o2 = [d for d in range(3) if d != axis]
        if axis == 1:
            o1, o2 = 2, 0
        # interior only
        m = np.zeros_like(e)
        sel = [slice(None)] * 3
        sel[o1] = slice(1, n[o1] - 1)
        sel[o2] = slice(1, n[o2] - 1)
        m[tuple(sel)] = True
        e &= m
        I = np.nonzero(e)
        if len(I[0]) == 0:
            continue
        li = lowin[I]

        def cid(d1, d2):
            idx = [I[0].copy(), I[1].copy(), I[2].copy()]
            idx[o1] = idx[o1] - d1
            idx[o2] = idx[o2] - d2
            return cell_id[idx[0], idx[1], idx[2]]
        qa, qb, qc, qd = cid(1, 1), cid(0, 1), cid(0, 0), cid(1, 0)
        q = np.stack([qa, qb, qc, qd], axis=1)
        q[~li] = q[~li][:, ::-1]
        faces.append(q)
    F = np.concatenate(faces) if faces else np.zeros((0, 4), dtype=np.int64)
    F = F[(F >= 0).all(axis=1)]
    if project:
        for _ in range(2):
            ev = 1e-4 * h + h * 0.05
            px, py, pz = verts[:, 0], verts[:, 1], verts[:, 2]
            d0 = np.broadcast_to(f(px, py, pz), px.shape)
            gx = (f(px + ev, py, pz) - f(px - ev, py, pz)) / (2 * ev)
            gy = (f(px, py + ev, pz) - f(px, py - ev, pz)) / (2 * ev)
            gz = (f(px, py, pz + ev) - f(px, py, pz - ev)) / (2 * ev)
            g = np.stack([gx, gy, gz], axis=1)
            g2 = np.maximum((g * g).sum(axis=1), 1e-12)
            step = -(d0 / g2)[:, None] * g
            sl_ = np.linalg.norm(step, axis=1)
            lim = np.minimum(1.0, (0.5 * h) / np.maximum(sl_, 1e-12))
            verts = verts + step * lim[:, None]
    return [tuple(v) for v in verts.tolist()], [tuple(q) for q in F.tolist()]


def _surface_nets_py(f, lo, hi, res, project):
    size = [hi[i] - lo[i] for i in range(3)]
    h = max(size) / res
    n = [max(3, int(math.ceil(s / h)) + 1) for s in size]
    nx, ny, nz = n
    vals = [None] * (nx * ny * nz)

    def ix(i, j, k): return (i * ny + j) * nz + k
    B = 4  # block culling: skip evaluation far away from the surface
    for bi in range(0, nx, B):
        for bj in range(0, ny, B):
            for bk in range(0, nz, B):
                ie, je, ke = min(nx, bi + B + 1), min(ny, bj + B + 1), min(nz, bk + B + 1)
                cx = lo[0] + (bi + ie - 1) / 2 * h
                cy = lo[1] + (bj + je - 1) / 2 * h
                cz = lo[2] + (bk + ke - 1) / 2 * h
                dc = f(cx, cy, cz)
                far = abs(dc) > B * h * 1.5
                for i in range(bi, ie):
                    for j in range(bj, je):
                        for k in range(bk, ke):
                            q = ix(i, j, k)
                            if far:
                                if vals[q] is None:
                                    vals[q] = dc
                            else:
                                vals[q] = f(lo[0] + i * h, lo[1] + j * h, lo[2] + k * h)
    cell = {}
    verts = []
    for i in range(nx - 1):
        for j in range(ny - 1):
            for k in range(nz - 1):
                cv = [vals[ix(i + o[0], j + o[1], k + o[2])] for o in _CORNERS]
                ins = sum(1 for v in cv if v < 0)
                if ins == 0 or ins == 8:
                    continue
                sx = sy = sz = 0.0
                c = 0
                for a, b in _EDGES:
                    va, vb = cv[a], cv[b]
                    if (va < 0) != (vb < 0):
                        t = va / (va - vb)
                        oa, ob = _CORNERS[a], _CORNERS[b]
                        sx += oa[0] + t * (ob[0] - oa[0])
                        sy += oa[1] + t * (ob[1] - oa[1])
                        sz += oa[2] + t * (ob[2] - oa[2])
                        c += 1
                cell[(i, j, k)] = len(verts)
                verts.append((lo[0] + (i + sx / c) * h, lo[1] + (j + sy / c) * h, lo[2] + (k + sz / c) * h))
    faces = []
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                v0 = vals[ix(i, j, k)] < 0
                for axis, (di, dj, dk) in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1))):
                    i2, j2, k2 = i + di, j + dj, k + dk
                    if i2 >= nx or j2 >= ny or k2 >= nz:
                        continue
                    if (vals[ix(i2, j2, k2)] < 0) == v0:
                        continue
                    if axis == 0:
                        if not (1 <= j <= ny - 2 and 1 <= k <= nz - 2): continue
                        q = [(i, j - 1, k - 1), (i, j, k - 1), (i, j, k), (i, j - 1, k)]
                    elif axis == 1:
                        if not (1 <= i <= nx - 2 and 1 <= k <= nz - 2): continue
                        q = [(i - 1, j, k - 1), (i - 1, j, k), (i, j, k), (i, j, k - 1)]
                    else:
                        if not (1 <= i <= nx - 2 and 1 <= j <= ny - 2): continue
                        q = [(i - 1, j - 1, k), (i, j - 1, k), (i, j, k), (i - 1, j, k)]
                    try:
                        ids = [cell[c] for c in q]
                    except KeyError:
                        continue
                    faces.append(tuple(ids) if v0 else tuple(reversed(ids)))
    if project:
        ev = h * 0.05
        out = []
        for (x, y, z) in verts:
            for _ in range(2):
                d = f(x, y, z)
                gx = (f(x + ev, y, z) - f(x - ev, y, z)) / (2 * ev)
                gy = (f(x, y + ev, z) - f(x, y - ev, z)) / (2 * ev)
                gz = (f(x, y, z + ev) - f(x, y, z - ev)) / (2 * ev)
                g2 = max(gx * gx + gy * gy + gz * gz, 1e-12)
                sx, sy, sz = -d * gx / g2, -d * gy / g2, -d * gz / g2
                l = math.sqrt(sx * sx + sy * sy + sz * sz)
                lim = min(1.0, 0.5 * h / max(l, 1e-12))
                x, y, z = x + sx * lim, y + sy * lim, z + sz * lim
            out.append((x, y, z))
        verts = out
    return verts, faces
