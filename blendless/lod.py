"""Polygon reduction (LODs) and simple colliders for game engines."""
from .core import Mesh, Group, np, triangulate_corners


def _simplify_mesh(m, target):
    fi, loc = triangulate_corners(m.verts, m.faces)
    T0 = len(fi)
    if T0 == 0 or target >= T0:
        return m.copy()
    tris = np.asarray([[m.faces[f][c] for c in t] for f, t in zip(fi, loc)], dtype=np.int64)
    uvs = np.asarray([[m.uvs[f][c] for c in t] for f, t in zip(fi, loc)], dtype=np.float64) if m.uvs is not None else None
    V = np.asarray(m.verts, dtype=np.float64)
    lo = V.min(0)
    diag = float(np.linalg.norm(V.max(0) - lo)) or 1.0

    def run(cell):
        key = np.floor((V - lo) / cell).astype(np.int64)
        _, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.reshape(-1)
        t = inv[tris]
        ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
        t = t[ok]
        srt = np.sort(t, axis=1)
        _, first = np.unique(srt, axis=0, return_index=True)
        keep = np.nonzero(ok)[0][np.sort(first)]
        return inv, keep
    lo_c, hi_c = diag * 1e-5, diag * 0.5
    best = None
    for _ in range(18):
        mid = (lo_c * hi_c) ** 0.5
        inv, keep = run(mid)
        if len(keep) > target:
            lo_c = mid
        else:
            hi_c = mid
            best = (inv, keep)
    if best is None:
        best = run(hi_c)
    inv, keep = best
    n = inv.max() + 1
    acc = np.zeros((n, 3))
    cnt = np.zeros(n)
    np.add.at(acc, inv, V)
    np.add.at(cnt, inv, 1)
    NV = acc / np.maximum(cnt, 1)[:, None]
    t = inv[tris[keep]]
    used = np.unique(t)
    remap = -np.ones(n, dtype=np.int64)
    remap[used] = np.arange(len(used))
    out = m.copy()
    out.verts = [tuple(p) for p in NV[used].tolist()]
    out.faces = [tuple(f) for f in remap[t].tolist()]
    out.uvs = [tuple(map(tuple, u)) for u in uvs[keep].tolist()] if uvs is not None else None
    return out


def simplify(node, ratio=0.5, target_tris=None):
    """Reduce triangles to about ratio * current (or target_tris in total). Needs numpy."""
    if np is None:
        raise RuntimeError('simplify() needs numpy')
    parts_total = node.tri_count() if hasattr(node, 'tri_count') else sum(p.tri_count() for p in node.parts())
    if target_tris is not None and parts_total:
        ratio = min(1.0, target_tris / parts_total)

    def rec(n):
        if isinstance(n, Group):
            g = Group(*[rec(c) for c in n.children], name=n.name)
            g.anim = n.anim
            return g
        return _simplify_mesh(n, max(4, int(n.tri_count() * ratio)))
    return rec(node)


def collider(node, kind='boxes', ratio=0.05):
    """Collision geometry: 'box' (one bbox), 'boxes' (bbox per part), 'mesh' (heavily simplified)."""
    from .prims import box
    if kind == 'box':
        lo, hi = node.bounds()
        return box(*(hi[i] - lo[i] for i in range(3))).at(*((lo[i] + hi[i]) / 2 for i in range(3))).named('collider')
    if kind == 'boxes':
        items = []
        for p in node.parts():
            lo, hi = p.bounds()
            sz = [max(hi[i] - lo[i], 1e-3) for i in range(3)]
            items.append(box(*sz).at(*((lo[i] + hi[i]) / 2 for i in range(3))))
        return Group(*items, name='collider')
    if kind == 'mesh':
        return simplify(node, ratio).named('collider')
    raise ValueError("kind must be 'box', 'boxes' or 'mesh'")
