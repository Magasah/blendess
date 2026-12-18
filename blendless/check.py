"""Text report for AI agents: sizes, part layout and geometry problems."""
from .core import Mesh, Group, face_normal, v_dot, v_cross


def _part_name(m, i):
    return m.name or 'part%d' % i


def mesh_issues(m):
    """-> dict with open/non-manifold/flipped edge counts, inside-out flag, degenerate faces."""
    edges = {}
    degenerate = 0
    for f in m.faces:
        n = face_normal(m.verts, f)
        if (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) < 1e-24:
            degenerate += 1
        k = len(f)
        for i in range(k):
            a, b = f[i], f[(i + 1) % k]
            edges.setdefault((a, b), 0)
            edges[(a, b)] += 1
    open_e = nonman = flipped = 0
    seen = set()
    for (a, b), c in edges.items():
        key = (a, b) if a < b else (b, a)
        if key in seen:
            continue
        seen.add(key)
        fwd = edges.get((a, b), 0)
        back = edges.get((b, a), 0)
        tot = fwd + back
        if tot == 1:
            open_e += 1
        elif tot > 2:
            nonman += 1
        elif fwd == 2 or back == 2:
            flipped += 1
    vol = 0.0
    V = m.verts
    for f in m.faces:
        a = V[f[0]]
        for i in range(1, len(f) - 1):
            vol += v_dot(a, v_cross(V[f[i]], V[f[i + 1]]))
    vol /= 6.0
    return {'open_edges': open_e, 'nonmanifold_edges': nonman, 'flipped_edges': flipped,
            'degenerate_faces': degenerate, 'volume': vol,
            'inside_out': open_e == 0 and nonman == 0 and vol < 0}


def _boxes_touch(a, b, tol):
    return all(a[0][i] - tol <= b[1][i] and b[0][i] - tol <= a[1][i] for i in range(3))


def report(node, max_parts=40):
    """Human/AI readable report string."""
    parts = node.parts() if not isinstance(node, Mesh) else [node]
    lo, hi = node.bounds()
    size = [hi[i] - lo[i] for i in range(3)]
    scene = max(size) or 1.0
    tol = scene * 0.01
    lines = []
    tris = sum(p.tri_count() for p in parts)
    lines.append('MODEL  parts=%d  tris=%d  verts=%d' % (len(parts), tris, sum(len(p.verts) for p in parts)))
    lines.append('SIZE   W(x)=%.3f  H(y)=%.3f  D(z)=%.3f  m' % tuple(size))
    lines.append('BOUNDS min=(%.3f, %.3f, %.3f)  max=(%.3f, %.3f, %.3f)' % (tuple(lo) + tuple(hi)))
    warn = []
    if lo[1] < -tol:
        warn.append('model goes below the ground: min y = %.3f (use .drop() to stand it on y=0)' % lo[1])
    elif lo[1] > tol:
        warn.append('model floats above the ground: min y = %.3f (use .drop())' % lo[1])
    if max(size) > 3000:
        warn.append('very large (%.0f m) - units are meters' % max(size))
    if 0 < max(size) < 0.005:
        warn.append('very small (%.4f m) - units are meters' % max(size))
    boxes = [p.bounds() for p in parts]
    lines.append('PARTS')
    for i, p in enumerate(parts):
        b = boxes[i]
        iss = mesh_issues(p)
        flags = []
        if iss['inside_out']:
            flags.append('INSIDE-OUT (use .flip())')
        if iss['flipped_edges']:
            flags.append('%d edges with inconsistent winding' % iss['flipped_edges'])
        if iss['nonmanifold_edges']:
            flags.append('%d non-manifold edges' % iss['nonmanifold_edges'])
        if iss['open_edges']:
            flags.append('open (%d boundary edges)' % iss['open_edges'])
        if iss['degenerate_faces']:
            flags.append('%d degenerate faces' % iss['degenerate_faces'])
        if len(parts) > 1:
            touching = any(_boxes_touch(b, boxes[j], tol) for j in range(len(parts)) if j != i)
            grounded = b[0][1] <= lo[1] + tol
            if not touching and not grounded:
                flags.append('FLOATING - touches no other part')
                warn.append('part "%s" floats in the air, not touching anything' % _part_name(p, i))
        if iss['inside_out']:
            warn.append('part "%s" is inside-out' % _part_name(p, i))
        if i < max_parts:
            mat = p.material.name if p.material else '-'
            lines.append('  %-18s mat=%-10s tris=%-6d size=(%.3f, %.3f, %.3f) center=(%.3f, %.3f, %.3f)%s' % (
                _part_name(p, i)[:18], mat[:10], p.tri_count(),
                b[1][0] - b[0][0], b[1][1] - b[0][1], b[1][2] - b[0][2],
                (b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, (b[0][2] + b[1][2]) / 2,
                ('  [' + '; '.join(flags) + ']') if flags else ''))
    if len(parts) > max_parts:
        lines.append('  ... %d more parts' % (len(parts) - max_parts))
    if tris > 300000:
        warn.append('heavy model (%d tris) - lower res/segments for games and the web' % tris)
    lines.append('WARNINGS' if warn else 'WARNINGS none')
    for w in warn:
        lines.append('  - ' + w)
    return '\n'.join(lines)
