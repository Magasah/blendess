"""Primitives, generators (lathe / extrude / sweep / loft / heightfield) and 2D/curve helpers.

All primitives are CENTERED at the origin unless the docstring says otherwise.
Y is up. Use .drop() to stand an object on the ground (y=0).
"""
import math
import random

from .core import (Mesh, Group, weld, v_add, v_sub, v_mul, v_dot, v_len, v_norm, v_cross,
                   face_normal, ear_clip, look_rotation, _mv, fbm3)

# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------


def _orient_outward(mesh):
    """Flip all faces if the (closed) mesh has negative signed volume."""
    vol = 0.0
    V = mesh.verts
    for f in mesh.faces:
        a = V[f[0]]
        for k in range(1, len(f) - 1):
            b, c = V[f[k]], V[f[k + 1]]
            vol += v_dot(a, v_cross(b, c))
    if vol < 0:
        mesh.faces = [tuple(reversed(f)) for f in mesh.faces]
    return mesh


def _signed_area(pts):
    n = len(pts)
    return 0.5 * sum(pts[k][0] * pts[(k + 1) % n][1] - pts[(k + 1) % n][0] * pts[k][1] for k in range(n))

# ----------------------------------------------------------------------------
# basic solids
# ----------------------------------------------------------------------------


def box(w=1.0, h=1.0, d=1.0, bevel=0.0, bevel_segments=3, segments=1, name=None, material=None):
    """Box of width w (x), height h (y), depth d (z), centered.
    bevel > 0 rounds all edges with that radius (real rounded box).
    segments > 1 subdivides faces (useful before .displace / .bend)."""
    hx, hy, hz = w / 2.0, h / 2.0, d / 2.0
    r = max(0.0, min(bevel, hx, hy, hz))
    if r <= 1e-9 and segments <= 1:
        V = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
             (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        F = [(4, 5, 6, 7), (1, 0, 3, 2), (0, 4, 7, 3), (5, 1, 2, 6), (3, 7, 6, 2), (0, 1, 5, 4)]
        return Mesh(V, F, material, name)

    def coords(H):
        inner = H - r
        k = max(1, int(bevel_segments)) if r > 1e-9 else 0
        band = [-(inner + r * math.tan(math.radians(45.0 * i / k))) for i in range(k, 0, -1)] if k else []
        mid = [-inner + 2 * inner * s / segments for s in range(segments + 1)]
        if k == 0:
            mid = [-H + 2 * H * s / segments for s in range(segments + 1)]
        return band + mid + [-c for c in reversed(band)]

    cs = [coords(hx), coords(hy), coords(hz)]
    H = (hx, hy, hz)
    V, F = [], []
    for ax in range(3):
        u, v = [(1, 2), (2, 0), (0, 1)][ax]
        for sgn in (-1, 1):
            base = len(V)
            us, vs = cs[u], cs[v]
            for a in us:
                for b in vs:
                    p = [0.0, 0.0, 0.0]
                    p[ax] = sgn * H[ax]
                    p[u] = a
                    p[v] = b
                    V.append(tuple(p))
            nv = len(vs)
            for i in range(len(us) - 1):
                for j in range(nv - 1):
                    q = (base + i * nv + j, base + (i + 1) * nv + j, base + (i + 1) * nv + j + 1, base + i * nv + j + 1)
                    F.append(q if sgn > 0 else tuple(reversed(q)))
    if r > 1e-9:
        inner = (hx - r, hy - r, hz - r)
        out = []
        for p in V:
            q = tuple(max(-inner[i], min(inner[i], p[i])) for i in range(3))
            dvec = v_sub(p, q)
            l = v_len(dvec)
            out.append(v_add(q, v_mul(dvec, r / l)) if l > 1e-12 else p)
        V = out
    m = weld(Mesh(V, F, material, name), min(w, h, d) * 1e-5 + 1e-9)
    if r > 1e-9:
        m.smooth_angle = 50.0
    return m


def cube(size=1.0, **kw):
    return box(size, size, size, **kw)


def sphere(r=0.5, segments=32, rings=16, name=None, material=None):
    """UV sphere (smooth shaded)."""
    V = [(0.0, r, 0.0)]
    for i in range(1, rings):
        phi = math.pi * i / rings
        y, rr = r * math.cos(phi), r * math.sin(phi)
        for j in range(segments):
            th = 2 * math.pi * j / segments
            V.append((rr * math.sin(th), y, rr * math.cos(th)))
    V.append((0.0, -r, 0.0))
    F = []
    S = segments
    for j in range(S):
        F.append((0, 1 + j, 1 + (j + 1) % S))
    for i in range(rings - 2):
        a, b = 1 + i * S, 1 + (i + 1) * S
        for j in range(S):
            j2 = (j + 1) % S
            F.append((a + j, b + j, b + j2, a + j2))
    last = len(V) - 1
    a = 1 + (rings - 2) * S
    for j in range(S):
        F.append((a + j, last, a + (j + 1) % S))
    return Mesh(V, F, material, name, smooth_angle=180)


def icosphere(r=0.5, detail=2, name=None, material=None):
    """Geodesic sphere made of triangles (even detail everywhere, great for .displace)."""
    t = (1 + 5 ** 0.5) / 2
    V = [v_norm(p) for p in [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
                             (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]]
    F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
         (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5),
         (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    for _ in range(detail):
        cache = {}

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                cache[key] = len(V)
                V.append(v_norm(v_mul(v_add(V[a], V[b]), 0.5)))
            return cache[key]
        nf = []
        for a, b, c in F:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        F = nf
    return Mesh([v_mul(p, r) for p in V], F, material, name, smooth_angle=180)


def cylinder(r=0.5, h=1.0, segments=32, r_top=None, caps=True, height_segments=1, name=None, material=None):
    """Cylinder along Y, centered (y from -h/2 to h/2). r_top != r makes a truncated cone."""
    rt = r if r_top is None else r_top
    prof = []
    if caps and r > 1e-9:
        prof.append((0.0, -h / 2))
    for k in range(height_segments + 1):
        t = k / height_segments
        prof.append((r + (rt - r) * t, -h / 2 + h * t))
    if caps and rt > 1e-9:
        prof.append((0.0, h / 2))
    m = lathe(prof, segments, name=name, material=material, smooth=40)
    return m


def cone(r=0.5, h=1.0, segments=32, **kw):
    """Cone along Y, base at -h/2, tip at +h/2."""
    return cylinder(r, h, segments, r_top=0.0, **kw)


def capsule(r=0.25, h=1.0, segments=24, name=None, material=None):
    """Pill shape along Y, total height h (>= 2r), centered."""
    h = max(h, 2 * r)
    k = max(4, segments // 4)
    prof = []
    for i in range(k + 1):
        a = -math.pi / 2 + (math.pi / 2) * i / k
        prof.append((r * math.cos(a), -h / 2 + r + r * math.sin(a)))
    for i in range(k + 1):
        a = (math.pi / 2) * i / k
        prof.append((r * math.cos(a), h / 2 - r + r * math.sin(a)))
    return lathe(prof, segments, name=name, material=material, smooth=180)


def torus(R=0.4, r=0.1, segments=32, tube_segments=16, name=None, material=None):
    """Donut lying flat in the XZ plane (hole along Y). R = ring radius, r = tube radius."""
    V, F = [], []
    for i in range(segments):
        th = 2 * math.pi * i / segments
        for j in range(tube_segments):
            ph = 2 * math.pi * j / tube_segments
            rr = R + r * math.cos(ph)
            V.append((rr * math.sin(th), r * math.sin(ph), rr * math.cos(th)))
    T = tube_segments
    for i in range(segments):
        i2 = (i + 1) % segments
        for j in range(T):
            j2 = (j + 1) % T
            F.append((i * T + j, i2 * T + j, i2 * T + j2, i * T + j2))
    return _orient_outward(Mesh(V, F, material, name, smooth_angle=180))


def plane(w=1.0, d=1.0, segments=1, name=None, material=None):
    """Flat rectangle in XZ facing +Y (floor, ground, table top)."""
    return grid(w, d, segments, segments, name=name, material=material)


def grid(w=1.0, d=1.0, sx=10, sz=10, name=None, material=None):
    V = []
    for i in range(sx + 1):
        for j in range(sz + 1):
            V.append((-w / 2 + w * i / sx, 0.0, -d / 2 + d * j / sz))
    F = []
    n = sz + 1
    for i in range(sx):
        for j in range(sz):
            F.append((i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j))
    return Mesh(V, F, material, name)


def disk(r=0.5, segments=32, name=None, material=None):
    """Flat circle in XZ facing +Y."""
    V = [(r * math.sin(2 * math.pi * k / segments), 0.0, r * math.cos(2 * math.pi * k / segments)) for k in range(segments)]
    return Mesh(V, [tuple(range(segments))], material, name)


def between(a, b, r=0.02, segments=12, r_b=None, caps=True, name=None, material=None):
    """Cylinder (rod / bone / strut / leg) from point a to point b. r_b = radius at b."""
    d = v_sub(b, a)
    L = v_len(d)
    c = cylinder(r, L, segments, r_top=r_b, caps=caps, name=name, material=material).move(0, L / 2, 0)
    M = look_rotation(d)
    return c._map_points(lambda p: v_add(_mv(M, p), a))

# ----------------------------------------------------------------------------
# generators
# ----------------------------------------------------------------------------


def lathe(profile, segments=32, degrees=360.0, smooth=40, name=None, material=None):
    """Revolve a 2D profile [(radius, y), ...] around the Y axis.
    Trace the profile bottom->top along the OUTSIDE (normals face outward).
    For hollow objects (cup, vase) continue over the rim and back down the inside.
    Points with radius 0 close the shape on the axis. Great for vases, bottles,
    chess pieces, lamps, wheels, columns."""
    full = abs(degrees - 360.0) < 1e-9
    cols = segments if full else segments + 1
    V, F = [], []
    for (rad, y) in profile:
        for j in range(cols):
            th = math.radians(degrees) * j / segments
            V.append((rad * math.sin(th), y, rad * math.cos(th)))
    for i in range(len(profile) - 1):
        for j in range(segments):
            j2 = (j + 1) % cols if full else j + 1
            F.append((i * cols + j, i * cols + j2, (i + 1) * cols + j2, (i + 1) * cols + j))
    eps = 1e-7 + 1e-6 * max([abs(p[0]) for p in profile] + [abs(p[1]) for p in profile] + [1e-9])
    m = weld(Mesh(V, F, material, name), eps)
    m.smooth_angle = smooth
    return m


def extrude(shape, depth=0.1, holes=None, axis='z', name=None, material=None):
    """Extrude a 2D polygon [(x, y), ...] into a slab of thickness `depth`, centered.
    holes: list of 2D polygons cut through the slab (windows, gear bore, letters).
    axis='z' (default): shape in XY plane, thickness along Z  (signs, gears seen from the front)
    axis='y': shape lies flat, 2D (u, v) -> world (x=u, z=v), thickness along Y (floor plans)
    axis='x': 2D (u, v) -> world (z=u, y=v), thickness along X."""
    outer = list(shape)
    if _signed_area(outer) < 0:
        outer.reverse()
    hs = []
    for h in holes or []:
        h = list(h)
        if _signed_area(h) > 0:
            h.reverse()
        hs.append(h)
    loops = [outer] + hs
    V, F = [], []
    z0, z1 = -depth / 2, depth / 2
    loop_idx = []
    for lp in loops:
        n = len(lp)
        base = len(V)
        for (x, y) in lp:
            V.append((x, y, z0))
        for (x, y) in lp:
            V.append((x, y, z1))
        loop_idx.append((base, n))
        for k in range(n):
            k2 = (k + 1) % n
            F.append((base + k, base + k2, base + n + k2, base + n + k))
    if not hs:
        bo, n = loop_idx[0]
        F.append(tuple(bo + n + k for k in range(n)))
        F.append(tuple(bo + k for k in reversed(range(n))))
    else:
        merged = _bridge_holes(outer, hs)  # list of (loop_no, k)
        pts = [loops[l][k] for (l, k) in merged]
        for t in ear_clip(pts):
            ids = [merged[i] for i in t]
            top = tuple(loop_idx[l][0] + loop_idx[l][1] + k for (l, k) in ids)
            bot = tuple(loop_idx[l][0] + k for (l, k) in ids)
            F.append(top)
            F.append(tuple(reversed(bot)))
    m = Mesh(V, F, material, name)
    if axis == 'y':
        m = m.rotate(-90, 0, 0).mirror('z')
    elif axis == 'x':
        m = m.rotate(0, 90, 0).mirror('z')
    return m


def _seg_intersect(p1, p2, p3, p4):
    def cr(a, b, c): return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2, d3, d4 = cr(p3, p4, p1), cr(p3, p4, p2), cr(p1, p2, p3), cr(p1, p2, p4)
    return ((d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12)) and \
           ((d3 > 1e-12 and d4 < -1e-12) or (d3 < -1e-12 and d4 > 1e-12))


def _bridge_holes(outer, holes):
    """Merge holes into the outer loop with bridge edges. Returns [(loop, index)]."""
    loops = [outer] + holes
    poly = [(0, k) for k in range(len(outer))]
    order = sorted(range(1, len(loops)), key=lambda h: -max(p[0] for p in loops[h]))
    for h in order:
        hp = loops[h]
        mi = max(range(len(hp)), key=lambda k: hp[k][0])
        M = hp[mi]
        edges = []
        for li, lp in enumerate(loops):
            for k in range(len(lp)):
                edges.append((lp[k], lp[(k + 1) % len(lp)]))
        best, bestd = None, math.inf
        for pi, (l, k) in enumerate(poly):
            P = loops[l][k]
            d = (P[0] - M[0]) ** 2 + (P[1] - M[1]) ** 2
            if d >= bestd:
                continue
            if any(_seg_intersect(M, P, a, b) for a, b in edges):
                continue
            best, bestd = pi, d
        if best is None:
            best = 0
        hole_seq = [(h, (mi + s) % len(hp)) for s in range(len(hp) + 1)]
        poly = poly[:best + 1] + hole_seq + [poly[best]] + poly[best + 1:]
    return poly


def sweep(profile, path, closed_path=False, scales=None, twist=0.0, caps=True, smooth=60,
          name=None, material=None):
    """Sweep a closed 2D profile [(u, v), ...] along a 3D path [(x,y,z), ...].
    scales: optional list (one per path point) or function t->scale for tapering (horns, tentacles).
    twist: total degrees of profile rotation along the path. Use for pipes, rails, frames, handles."""
    n = len(path)
    if n < 2:
        raise ValueError('path needs >= 2 points')
    P = [tuple(p) for p in path]
    T = []
    for i in range(n):
        if closed_path:
            a, b = P[(i - 1) % n], P[(i + 1) % n]
        else:
            a, b = P[max(0, i - 1)], P[min(n - 1, i + 1)]
        T.append(v_norm(v_sub(b, a)))
    t0 = T[0]
    ref = (0.0, 1.0, 0.0) if abs(t0[1]) < 0.9 else (1.0, 0.0, 0.0)
    N = v_norm(v_cross(v_cross(t0, ref), t0))
    if N == (0.0, 0.0, 0.0):
        N = (1.0, 0.0, 0.0)
    frames = []
    for i in range(n):
        if i > 0:
            N = v_sub(N, v_mul(T[i], v_dot(N, T[i])))
            N = v_norm(N)
        B = v_cross(T[i], N)
        frames.append((N, B))
    prof = list(profile)
    if _signed_area(prof) < 0:
        prof.reverse()
    m_ = len(prof)
    V, F = [], []
    for i in range(n):
        t = i / (n - 1) if n > 1 else 0
        if scales is None:
            s = 1.0
        elif callable(scales):
            s = scales(t)
        else:
            s = scales[i]
        ang = math.radians(twist * t)
        ca, sa = math.cos(ang), math.sin(ang)
        Nn, Bn = frames[i]
        for (u, v) in prof:
            uu, vv = (u * ca - v * sa) * s, (u * sa + v * ca) * s
            V.append(v_add(P[i], v_add(v_mul(Nn, uu), v_mul(Bn, vv))))
    rings = n if closed_path else n - 1
    for i in range(rings):
        i2 = (i + 1) % n
        for k in range(m_):
            k2 = (k + 1) % m_
            F.append((i * m_ + k, i * m_ + k2, i2 * m_ + k2, i2 * m_ + k))
    if caps and not closed_path:
        F.append(tuple(reversed(range(m_))))
        F.append(tuple((n - 1) * m_ + k for k in range(m_)))
    m = Mesh(V, F, material, name, smooth_angle=smooth)
    # orientation: compare first side face normal with outward direction
    f = F[0]
    fn = face_normal(V, f)
    c = sum(V[i][0] for i in f) / 4, sum(V[i][1] for i in f) / 4, sum(V[i][2] for i in f) / 4
    if v_dot(fn, v_sub(c, P[0])) < 0:
        m.faces = [tuple(reversed(x)) for x in m.faces]
    return weld(m, 1e-7) if any(abs(s) < 1e-9 for s in ([] if scales is None or callable(scales) else scales)) else m


def tube(path, r=0.05, segments=12, closed_path=False, radii=None, caps=True, name=None, material=None):
    """Round pipe/wire/vine along a 3D path. radii: optional per-point radius list or fn t->r."""
    prof = circle2d(1.0, segments)
    if radii is None:
        sc = [r] * len(path)
    elif callable(radii):
        sc = lambda t: radii(t)  # noqa
    else:
        sc = list(radii)
    return sweep(prof, path, closed_path, scales=sc, caps=caps, smooth=180, name=name, material=material)


def loft(sections, caps=True, closed=False, smooth=60, name=None, material=None):
    """Skin a list of 3D loops (each the same number of points) into a surface.
    Example: boat hulls, airplane fuselages, bottles with non-round sections."""
    m_ = len(sections[0])
    for s in sections:
        if len(s) != m_:
            raise ValueError('all loft sections need the same number of points')
    V = [tuple(p) for s in sections for p in s]
    n = len(sections)
    F = []
    for i in range(n - 1 + (1 if closed else 0)):
        i2 = (i + 1) % n
        for k in range(m_):
            k2 = (k + 1) % m_
            F.append((i * m_ + k, i * m_ + k2, i2 * m_ + k2, i2 * m_ + k))
    if caps and not closed:
        F.append(tuple(reversed(range(m_))))
        F.append(tuple((n - 1) * m_ + k for k in range(m_)))
    return _orient_outward(weld(Mesh(V, F, material, name, smooth_angle=smooth), 1e-8))


def parametric(fn, u_res=32, v_res=32, u_closed=False, v_closed=False, smooth=180, name=None, material=None):
    """Surface from fn(u, v) -> (x, y, z) with u, v in [0, 1]."""
    nu = u_res if u_closed else u_res + 1
    nv = v_res if v_closed else v_res + 1
    V = [tuple(fn(i / u_res, j / v_res)) for i in range(nu) for j in range(nv)]
    F = []
    for i in range(u_res):
        i2 = (i + 1) % nu
        for j in range(v_res):
            j2 = (j + 1) % nv
            F.append((i * nv + j, i * nv + j2, i2 * nv + j2, i2 * nv + j))
    return weld(Mesh(V, F, material, name, smooth_angle=smooth), 1e-8)


def heightfield(fn, w=10.0, d=10.0, res=64, name=None, material=None):
    """Terrain-like surface: y = fn(x, z) over a w x d area centered at the origin."""
    g = grid(w, d, res, res, name=name, material=material)
    g.verts = [(x, fn(x, z), z) for (x, _, z) in g.verts]
    g.smooth_angle = 180
    return g


def terrain(w=10.0, d=10.0, height=1.5, res=64, scale=0.25, seed=0, name=None, material=None):
    """Noise-based hills. scale = feature frequency (smaller = broader hills)."""
    return heightfield(lambda x, z: height * 0.5 * (fbm3(x * scale, 0.37, z * scale, octaves=5, seed=seed) + 0.3),
                       w, d, res, name, material)

# ----------------------------------------------------------------------------
# 2D shapes (lists of (x, y)) for extrude / sweep / lathe
# ----------------------------------------------------------------------------


def circle2d(r=0.5, n=32, cx=0.0, cy=0.0):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def ellipse2d(rx=0.5, ry=0.3, n=32):
    return [(rx * math.cos(2 * math.pi * k / n), ry * math.sin(2 * math.pi * k / n)) for k in range(n)]


def ngon2d(sides=6, r=0.5, rotation=0.0):
    return [(r * math.cos(math.radians(rotation) + 2 * math.pi * k / sides),
             r * math.sin(math.radians(rotation) + 2 * math.pi * k / sides)) for k in range(sides)]


def rect2d(w=1.0, h=1.0, r=0.0, n=6, cx=0.0, cy=0.0):
    """Rectangle, optionally with rounded corners of radius r."""
    if r <= 0:
        return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]
    r = min(r, w / 2, h / 2)
    pts = []
    for (ox, oy, a0) in [(w / 2 - r, -h / 2 + r, -90), (w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180)]:
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append((cx + ox + r * math.cos(a), cy + oy + r * math.sin(a)))
    return pts


def star2d(points=5, r_out=0.5, r_in=0.2):
    return [((r_out if k % 2 == 0 else r_in) * math.cos(math.pi / 2 + math.pi * k / points),
             (r_out if k % 2 == 0 else r_in) * math.sin(math.pi / 2 + math.pi * k / points)) for k in range(points * 2)]


def gear2d(teeth=12, r=0.5, depth=0.08, n_per_tooth=8):
    """Gear outline (pair with holes=[circle2d(bore)] in extrude)."""
    pts = []
    N = teeth * n_per_tooth
    for k in range(N):
        a = 2 * math.pi * k / N
        ph = (k % n_per_tooth) / n_per_tooth
        tooth = 1.0 if 0.15 < ph < 0.55 else (0.0 if ph > 0.65 or ph < 0.05 else 0.5)
        rr = r - depth + depth * tooth
        pts.append((rr * math.cos(a), rr * math.sin(a)))
    return pts


def round_corners(pts, radius=0.05, n=4):
    """Fillet every corner of a 2D polygon."""
    out = []
    m = len(pts)
    for k in range(m):
        p0, p1, p2 = pts[k - 1], pts[k], pts[(k + 1) % m]
        d1 = (p0[0] - p1[0], p0[1] - p1[1])
        d2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*d1), math.hypot(*d2)
        rr = min(radius, l1 / 2, l2 / 2)
        if rr <= 1e-9:
            out.append(p1)
            continue
        a = (p1[0] + d1[0] / l1 * rr, p1[1] + d1[1] / l1 * rr)
        b = (p1[0] + d2[0] / l2 * rr, p1[1] + d2[1] / l2 * rr)
        for i in range(n + 1):  # quadratic bezier a -> p1 -> b
            t = i / n
            out.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * p1[0] + t * t * b[0],
                        (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * p1[1] + t * t * b[1]))
    return out

# ----------------------------------------------------------------------------
# 3D curves (lists of (x, y, z)) for sweep / tube / along
# ----------------------------------------------------------------------------


def spline(points, samples=8, closed=False):
    """Smooth Catmull-Rom curve passing THROUGH the control points."""
    P = [tuple(p) for p in points]
    n = len(P)
    if n < 2:
        return P
    out = []
    segs = n if closed else n - 1
    for i in range(segs):
        p0 = P[(i - 1) % n] if closed else P[max(0, i - 1)]
        p1 = P[i]
        p2 = P[(i + 1) % n]
        p3 = P[(i + 2) % n] if closed else P[min(n - 1, i + 2)]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[c] + (-p0[c] + p2[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2 +
                                    (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3) for c in range(3)))
    if not closed:
        out.append(P[-1])
    return out


def bezier(p0, p1, p2, p3, n=16):
    """Cubic Bezier curve from p0 to p3 with handles p1, p2."""
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        out.append(tuple(a * p0[k] + b * p1[k] + c * p2[k] + d * p3[k] for k in range(3)))
    return out


def helix(r=0.5, height=1.0, turns=3.0, n_per_turn=32):
    """Spiral around Y from y=0 to y=height (springs, screws, staircases)."""
    N = max(2, int(turns * n_per_turn))
    return [(r * math.cos(2 * math.pi * turns * k / N), height * k / N, r * math.sin(2 * math.pi * turns * k / N))
            for k in range(N + 1)]


def circle_path(r=1.0, n=48, y=0.0):
    """Closed horizontal circle (use with closed_path=True)."""
    return [(r * math.cos(2 * math.pi * k / n), y, r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def scatter(obj, count, area=(10, 10), seed=0, scale_range=(0.8, 1.2), rotate_y=True, min_dist=0.0, y=0.0):
    """Random copies of obj over a w x d area on the ground (forests, rocks, crowds) -> Group."""
    rnd = random.Random(seed)
    items, pts = [], []
    tries = 0
    while len(items) < count and tries < count * 50:
        tries += 1
        x = rnd.uniform(-area[0] / 2, area[0] / 2)
        z = rnd.uniform(-area[1] / 2, area[1] / 2)
        if min_dist > 0 and any((x - a) ** 2 + (z - b) ** 2 < min_dist ** 2 for a, b in pts):
            continue
        pts.append((x, z))
        s = rnd.uniform(*scale_range)
        o = obj.scale(s)
        if rotate_y:
            o = o.rotate(0, rnd.uniform(0, 360), 0)
        items.append(o.move(x, y, z))
    return Group(*items, name=getattr(obj, 'name', None))
