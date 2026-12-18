"""Headless software renderer -> PNG.  The AI's "eyes".

render_views(model, 'preview.png') writes a 2x2 contact sheet:
    FRONT (looking at +Z face) | RIGHT (looking at +X face)
    TOP   (front edge at bottom) | 3/4 perspective with a ground grid
with the model's real size printed on it. Open the PNG, look, fix, repeat.
No GPU, no dependencies (numpy only speeds up outlines/downsampling).
"""
import math
import struct
import zlib

from .core import (Mesh, Group, triangulate_faces, corner_normals, srgb_to_linear,
                   v_sub, v_dot, v_cross, v_norm, v_len)

from .core import np
from .texture import sample

# ----------------------------------------------------------------------------
# PNG + tiny font
# ----------------------------------------------------------------------------


def write_png(path, width, height, rgb):
    """rgb: bytes/bytearray of length width*height*3."""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n')
        fh.write(chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)))
        fh.write(chunk(b'IDAT', zlib.compress(bytes(raw), 6)))
        fh.write(chunk(b'IEND', b''))


_FONT = {
    'A': '010101111101101', 'B': '110101110101110', 'C': '011100100100011', 'D': '110101101101110',
    'E': '111100110100111', 'F': '111100110100100', 'G': '011100101101011', 'H': '101101111101101',
    'I': '111010010010111', 'J': '001001001101010', 'K': '101101110101101', 'L': '100100100100111',
    'M': '101111111101101', 'N': '110101101101101', 'O': '010101101101010', 'P': '110101110100100',
    'Q': '010101101110011', 'R': '110101110101101', 'S': '011100010001110', 'T': '111010010010010',
    'U': '101101101101111', 'V': '101101101101010', 'W': '101101111111101', 'X': '101101010101101',
    'Y': '101101010010010', 'Z': '111001010100111', '0': '111101101101111', '1': '010110010010111',
    '2': '110001010100111', '3': '110001010001110', '4': '101101111001001', '5': '111100110001110',
    '6': '011100111101111', '7': '111001010010010', '8': '111101111101111', '9': '111101111001110',
    '.': '000000000000010', '-': '000000111000000', ':': '000010000010000', '/': '001001010100100',
    '=': '000111000111000', ' ': '000000000000000', '(': '010100100100010', ')': '010001001001010',
    '+': '000010111010000', '>': '100010001010100', '<': '001010100010001', '^': '010101000000000',
    ',': '000000000010100', '%': '101001010100101', '_': '000000000000111',
}


def draw_text(buf, W, H, x, y, text, color=(60, 60, 60), scale=2):
    for ch in text.upper():
        g = _FONT.get(ch, _FONT[' '])
        for r in range(5):
            for c in range(3):
                if g[r * 3 + c] == '1':
                    for dy in range(scale):
                        for dx in range(scale):
                            px, py = x + c * scale + dx, y + r * scale + dy
                            if 0 <= px < W and 0 <= py < H:
                                o = (py * W + px) * 3
                                buf[o:o + 3] = bytes(color)
        x += 4 * scale

# ----------------------------------------------------------------------------
# scene preparation
# ----------------------------------------------------------------------------


def _prepare(node):
    parts = node.parts() if not isinstance(node, Mesh) else [node]
    data = []
    for pid, m in enumerate(parts):
        if not m.faces:
            continue
        tris = triangulate_faces(m.verts, m.faces)
        cn = corner_normals(m, tris)
        mat = m.material
        if mat is None:
            col, met, rough, emi, op = (0.75, 0.75, 0.75), 0.0, 0.6, None, 1.0
        else:
            col, met, rough, op = mat.color, mat.metallic, mat.roughness, mat.opacity
            emi = (tuple(c * mat.emissive_strength for c in srgb_to_linear(mat.emissive)) if mat.emissive else None)
        data.append((m.verts, tris, cn, srgb_to_linear(col), met, rough, emi, op, pid + 1))
    return data


_L1 = v_norm((-0.45, 0.8, 0.6))   # key light: upper-left-front
_L2 = v_norm((0.7, 0.25, -0.2))   # fill from the right/back
_L3 = v_norm((0.1, -0.2, 0.9))    # soft front fill


def _shade(n, view_dir, col, met, rough, emi):
    # n: unit normal facing the camera; view_dir: unit vector from surface to camera
    d1 = max(0.0, v_dot(n, _L1))
    d2 = max(0.0, v_dot(n, _L2))
    d3 = max(0.0, v_dot(n, _L3))
    hemi = 0.5 + 0.5 * n[1]
    amb = 0.16 + 0.22 * hemi
    diff = d1 * 0.95 + d2 * 0.35 + d3 * 0.22 + amb
    hv = v_norm((_L1[0] + view_dir[0], _L1[1] + view_dir[1], _L1[2] + view_dir[2]))
    shin = 4.0 + (1.0 - rough) ** 2 * 120.0
    spec = (max(0.0, v_dot(n, hv)) ** shin) * (1.0 - rough) ** 1.5 * 1.4
    if d1 <= 0:
        spec = 0.0
    if met > 0:
        # cheap environment: brighter toward the sky
        env = 0.45 + 0.55 * hemi
        base = [c * (1 - met) * diff + c * met * (env * 0.9 + d1 * 0.5) for c in col]
        sc = [0.04 * (1 - met) + c * met for c in col]
    else:
        base = [c * diff for c in col]
        sc = (0.04, 0.04, 0.04)
        spec *= 4.0
    out = [base[i] + sc[i] * spec for i in range(3)]
    if emi:
        out = [out[i] + emi[i] for i in range(3)]
    return out


def _to_srgb8(c):
    out = []
    for v in c:
        v = v / (1.0 + 0.15 * v)  # gentle highlight compression
        v = 1.055 * (v ** (1 / 2.4)) - 0.055 if v > 0.0031308 else 12.92 * v
        out.append(max(0, min(255, int(v * 255 + 0.5))))
    return out

# ----------------------------------------------------------------------------
# camera
# ----------------------------------------------------------------------------


VIEWS = {
    # name: (direction from target to eye, up, perspective)
    'front': ((0, 0, 1), (0, 1, 0), False),
    'back': ((0, 0, -1), (0, 1, 0), False),
    'right': ((1, 0, 0), (0, 1, 0), False),
    'side': ((1, 0, 0), (0, 1, 0), False),
    'left': ((-1, 0, 0), (0, 1, 0), False),
    'top': ((0, 1, 0), (0, 0, -1), False),
    'bottom': ((0, -1, 0), (0, 0, 1), False),
    'iso': ((1.0, 0.75, 1.35), (0, 1, 0), True),
    'iso_back': ((-1.0, 0.75, -1.35), (0, 1, 0), True),
    'low': ((0.9, 0.25, 1.5), (0, 1, 0), True),
}


class _Cam:
    def __init__(self, view, center, radius):
        if isinstance(view, str):
            d, up, persp = VIEWS[view]
        elif len(view) == 2:  # (azimuth deg from +Z toward +X, elevation deg)
            az, el = math.radians(view[0]), math.radians(view[1])
            d, up, persp = (math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)), (0, 1, 0), True
        else:
            d, up, persp = view, (0, 1, 0), True
        if abs(v_norm(d)[1]) > 0.999:
            up = (0, 0, -1) if d[1] > 0 else (0, 0, 1)
        d = v_norm(d)
        self.persp = persp
        self.fwd = (-d[0], -d[1], -d[2])
        r = v_cross(self.fwd, up)
        if v_len(r) < 1e-6:
            r = (1, 0, 0)
        self.right = v_norm(r)
        self.up = v_cross(self.right, self.fwd)
        dist = radius * (5.5 if persp else 4.0) + 1e-6
        self.eye = (center[0] + d[0] * dist, center[1] + d[1] * dist, center[2] + d[2] * dist)
        self.f = 1.0

    def project(self, p):
        q = (p[0] - self.eye[0], p[1] - self.eye[1], p[2] - self.eye[2])
        x = q[0] * self.right[0] + q[1] * self.right[1] + q[2] * self.right[2]
        y = q[0] * self.up[0] + q[1] * self.up[1] + q[2] * self.up[2]
        z = q[0] * self.fwd[0] + q[1] * self.fwd[1] + q[2] * self.fwd[2]
        if self.persp:
            zz = max(z, 1e-6)
            return x / zz, y / zz, z
        return x, y, z

# ----------------------------------------------------------------------------
# rasterizer
# ----------------------------------------------------------------------------


def _render_panel(data, view, W, H, bounds, label=None, grid=True, top_margin=0.0, fit=None, wire=False):
    lo, hi = fit or bounds
    center = tuple((lo[i] + hi[i]) / 2 for i in range(3))
    radius = max(1e-6, 0.5 * v_len(v_sub(hi, lo)))
    cam = _Cam(view, center, radius)
    # fit to panel
    if fit is not None:
        pts = [cam.project((a, b, c)) for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])]
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    elif isinstance(data, dict):  # numpy fast path
        x0, x1, y0, y1 = _np_extent(data, cam)
    else:
        pts = []
        for (V, tris, *_r) in data:
            pts.extend(cam.project(p) for p in V)
        if not pts:
            pts = [cam.project(center)]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    usable_h = H * (1.0 - top_margin)
    sc = min(W * 0.86 / max(x1 - x0, 1e-9), usable_h * 0.86 / max(y1 - y0, 1e-9))
    ox = W / 2 - (x0 + x1) / 2 * sc
    oy = H * top_margin + usable_h / 2 + (y0 + y1) / 2 * sc

    def to_screen(p):
        x, y, z = cam.project(p)
        return (ox + x * sc, oy - y * sc, z)

    if isinstance(data, dict):
        zbuf, cr, cg, cb, pbuf = _raster_np(data, cam, ox, oy, sc, W, H, wire)
        return _panel_extras(dict(W=W, H=H, z=zbuf, r=cr, g=cg, b=cb, pid=pbuf, to_screen=to_screen, cam=cam,
                                  radius=radius), view, cam, center, lo, hi, grid, H)

    N = W * H
    zbuf = [math.inf] * N
    cr = [0.0] * N
    cg = [0.0] * N
    cb = [0.0] * N
    pbuf = [0] * N

    def to_screen(p):
        x, y, z = cam.project(p)
        return (ox + x * sc, oy - y * sc, z)

    for (V, tris, cn, col, met, rough, emi, op, pid) in data:
        S = [to_screen(p) for p in V]
        for t, ns in zip(tris, cn):
            a, b, c = S[t[0]], S[t[1]], S[t[2]]
            area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(area) < 1e-12:
                continue
            minx = max(0, int(min(a[0], b[0], c[0])))
            maxx = min(W - 1, int(max(a[0], b[0], c[0])) + 1)
            miny = max(0, int(min(a[1], b[1], c[1])))
            maxy = min(H - 1, int(max(a[1], b[1], c[1])) + 1)
            if minx > maxx or miny > maxy:
                continue
            # shade corners (Gouraud). Facing: flip normal toward camera (two-sided)
            cols = []
            for k in range(3):
                n = ns[k]
                p = V[t[k]]
                if cam.persp:
                    vd = v_norm(v_sub(cam.eye, p))
                else:
                    vd = (-cam.fwd[0], -cam.fwd[1], -cam.fwd[2])
                if v_dot(n, vd) < 0:
                    n = (-n[0], -n[1], -n[2])
                cols.append(_shade(n, vd, col, met, rough, emi))
            inv = 1.0 / area
            # edge function coefficients: w = A*x + B*y + C
            A0, B0 = (b[1] - c[1]), (c[0] - b[0])
            A1, B1 = (c[1] - a[1]), (a[0] - c[0])
            C0 = b[0] * c[1] - c[0] * b[1]
            C1 = c[0] * a[1] - a[0] * c[1]
            za, zb, zc = a[2], b[2], c[2]
            ca, cbv, cc = cols
            for y in range(miny, maxy + 1):
                py = y + 0.5
                px = minx + 0.5
                w0 = (A0 * px + B0 * py + C0) * inv
                w1 = (A1 * px + B1 * py + C1) * inv
                dw0, dw1 = A0 * inv, A1 * inv
                row = y * W
                for x in range(minx, maxx + 1):
                    w2 = 1.0 - w0 - w1
                    if w0 >= -1e-9 and w1 >= -1e-9 and w2 >= -1e-9:
                        z = w0 * za + w1 * zb + w2 * zc
                        i = row + x
                        if z < zbuf[i]:
                            if op < 1.0 and zbuf[i] != math.inf:
                                cr[i] = cr[i] * (1 - op) + (w0 * ca[0] + w1 * cbv[0] + w2 * cc[0]) * op
                                cg[i] = cg[i] * (1 - op) + (w0 * ca[1] + w1 * cbv[1] + w2 * cc[1]) * op
                                cb[i] = cb[i] * (1 - op) + (w0 * ca[2] + w1 * cbv[2] + w2 * cc[2]) * op
                            else:
                                zbuf[i] = z
                                cr[i] = w0 * ca[0] + w1 * cbv[0] + w2 * cc[0]
                                cg[i] = w0 * ca[1] + w1 * cbv[1] + w2 * cc[1]
                                cb[i] = w0 * ca[2] + w1 * cbv[2] + w2 * cc[2]
                                pbuf[i] = pid
                    w0 += dw0
                    w1 += dw1
    return _panel_extras(dict(W=W, H=H, z=zbuf, r=cr, g=cg, b=cb, pid=pbuf, to_screen=to_screen, cam=cam,
                              radius=radius), view, cam, center, lo, hi, grid, H)


def _panel_extras(P, view, cam, center, lo, hi, grid, H):
    to_screen = P['to_screen']
    extra_lines = []
    # ground reference
    if grid and not cam.persp and view in ('front', 'back', 'right', 'side', 'left'):
        gy = to_screen((center[0], 0.0, center[2]))[1]
        if 0 <= gy < H:
            extra_lines.append(('hline', int(gy)))
    grid_info = None
    if grid and cam.persp:
        size = max(hi[0] - lo[0], hi[2] - lo[2], (hi[1] - lo[1]) * 0.5, 1e-6)
        step = 10 ** math.floor(math.log10(size / 2.0))
        if size / step > 12:
            step *= 5 if size / (step * 5) >= 2 else 2
        ext = size * 1.0
        nlines = int(ext / step) + 1
        segs = []
        cx = round(center[0] / step) * step
        cz = round(center[2] / step) * step
        for k in range(-nlines, nlines + 1):
            segs.append(((cx + k * step, 0.0, cz - nlines * step), (cx + k * step, 0.0, cz + nlines * step)))
            segs.append(((cx - nlines * step, 0.0, cz + k * step), (cx + nlines * step, 0.0, cz + k * step)))
        extra_lines.append(('segs', segs))
        grid_info = step
    P['lines'] = extra_lines
    P['grid_step'] = grid_info
    return P

# ----------------------------------------------------------------------------
# numpy fast path (vectorized shading + bucketed rasterization)
# ----------------------------------------------------------------------------


def _prepare_np(node):
    from .core import tri_normals_np
    parts = node.parts() if not isinstance(node, Mesh) else [node]
    Ps, Ns, C, MET, RO, EM, OP, PID, UV, TX = [], [], [], [], [], [], [], [], [], []
    texlist, texidx = [], {}
    for pid, m in enumerate(parts):
        if not m.faces:
            continue
        mt = m.material
        has_tex = mt is not None and mt.texture is not None
        if has_tex:
            tris, cn, uv = tri_normals_np(m, with_uv=True)
        else:
            tris, cn = tri_normals_np(m)
            uv = None
        if len(tris) == 0:
            continue
        if has_tex:
            k = id(mt.texture)
            if k not in texidx:
                texidx[k] = len(texlist)
                texlist.append(mt.texture.linear())
            UV.append(uv)
            TX.append(np.full(len(tris), texidx[k], dtype=np.int32))
        else:
            UV.append(np.zeros((len(tris), 3, 2)))
            TX.append(np.full(len(tris), -1, dtype=np.int32))
        V = np.asarray(m.verts, dtype=np.float64)
        T = len(tris)
        Ps.append(V[tris])
        Ns.append(cn)
        mat = m.material
        if mat is None:
            col, met, rough, emi, op = (0.75, 0.75, 0.75), 0.0, 0.6, (0, 0, 0), 1.0
        else:
            col, met, rough, op = mat.color, mat.metallic, mat.roughness, mat.opacity
            emi = (tuple(c * mat.emissive_strength for c in srgb_to_linear(mat.emissive)) if mat.emissive else (0, 0, 0))
        C.append(np.tile(np.array(srgb_to_linear(col)), (T, 1)))
        MET.append(np.full(T, met))
        RO.append(np.full(T, rough))
        EM.append(np.tile(np.array(emi, dtype=np.float64), (T, 1)))
        OP.append(np.full(T, op))
        PID.append(np.full(T, pid + 1, dtype=np.int32))
    if not Ps:
        z = np.zeros((0, 3, 3))
        return dict(P=z, N=z, C=np.zeros((0, 3)), MET=np.zeros(0), RO=np.zeros(0), EM=np.zeros((0, 3)),
                    OP=np.zeros(0), PID=np.zeros(0, dtype=np.int32), UV=np.zeros((0, 3, 2)),
                    TX=np.zeros(0, dtype=np.int32), TEX=[])
    return dict(P=np.concatenate(Ps), N=np.concatenate(Ns), C=np.concatenate(C), MET=np.concatenate(MET),
                RO=np.concatenate(RO), EM=np.concatenate(EM), OP=np.concatenate(OP), PID=np.concatenate(PID),
                UV=np.concatenate(UV), TX=np.concatenate(TX), TEX=texlist)


def _np_project(P, cam):
    q = P - np.array(cam.eye)
    x = q @ np.array(cam.right)
    y = q @ np.array(cam.up)
    z = q @ np.array(cam.fwd)
    if cam.persp:
        zz = np.maximum(z, 1e-6)
        return x / zz, y / zz, z
    return x, y, z


def _np_extent(data, cam):
    if len(data['P']) == 0:
        return -1, 1, -1, 1
    x, y, _ = _np_project(data['P'].reshape(-1, 3), cam)
    return float(x.min()), float(x.max()), float(y.min()), float(y.max())


def _shade_np(n, vd, col, met, rough, emi):
    L1, L2, L3 = (np.array(v) for v in (_L1, _L2, _L3))
    d1 = np.maximum(0.0, n @ L1)
    d2 = np.maximum(0.0, n @ L2)
    d3 = np.maximum(0.0, n @ L3)
    hemi = 0.5 + 0.5 * n[..., 1]
    amb = 0.16 + 0.22 * hemi
    diff = d1 * 0.95 + d2 * 0.35 + d3 * 0.22 + amb
    hv = L1 + vd
    hv = hv / np.maximum(np.linalg.norm(hv, axis=-1, keepdims=True), 1e-12)
    rough = rough[:, None]
    met = met[:, None]
    shin = 4.0 + (1.0 - rough) ** 2 * 120.0
    spec = np.maximum(0.0, (n * hv).sum(-1)) ** shin * (1.0 - rough) ** 1.5 * 1.4
    spec = np.where(d1 > 0, spec, 0.0)
    spec = np.where(met > 0, spec, spec * 4.0)
    env = 0.45 + 0.55 * hemi
    colc = col[:, None, :]
    m3 = met[..., None]
    base = colc * (1 - m3) * diff[..., None] + colc * m3 * (env * 0.9 + d1 * 0.5)[..., None]
    sc = 0.04 * (1 - m3) + colc * m3
    return base + sc * spec[..., None] + emi[:, None, :]


def _raster_np(data, cam, ox, oy, sc, W, H, wire=False):
    P = data['P']
    zbuf = np.full(W * H, np.inf)
    rgb = np.zeros((W * H, 3))
    pbuf = np.zeros(W * H, dtype=np.int32)
    T = len(P)
    if T == 0:
        return zbuf, rgb[:, 0], rgb[:, 1], rgb[:, 2], pbuf
    flat = P.reshape(-1, 3)
    x, y, z = _np_project(flat, cam)
    SX = (ox + x * sc).reshape(T, 3)
    SY = (oy - y * sc).reshape(T, 3)
    SZ = z.reshape(T, 3)
    # shading per corner
    N = data['N']
    if cam.persp:
        vd = np.array(cam.eye) - P
        vd = vd / np.maximum(np.linalg.norm(vd, axis=-1, keepdims=True), 1e-12)
    else:
        vd = np.broadcast_to(-np.array(cam.fwd), P.shape)
    facing = (N * vd).sum(-1) < 0
    N = np.where(facing[..., None], -N, N)
    COL = _shade_np(N, vd, data['C'], data['MET'], data['RO'], data['EM'])  # (T,3,3)
    ax, ay, bx, by, cx, cy = SX[:, 0], SY[:, 0], SX[:, 1], SY[:, 1], SX[:, 2], SY[:, 2]
    area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    minx = np.clip(np.floor(SX.min(1)), 0, W - 1).astype(np.int64)
    maxx = np.clip(np.floor(SX.max(1)) + 1, 0, W - 1).astype(np.int64)
    miny = np.clip(np.floor(SY.min(1)), 0, H - 1).astype(np.int64)
    maxy = np.clip(np.floor(SY.max(1)) + 1, 0, H - 1).astype(np.int64)
    ok = (np.abs(area) > 1e-12) & (SX.max(1) >= 0) & (SX.min(1) < W) & (SY.max(1) >= 0) & (SY.min(1) < H) & (SZ.min(1) > 0 if cam.persp else True)
    OPA = data['OP']
    sel = np.nonzero(ok)[0]
    if len(sel) == 0:
        return zbuf, rgb[:, 0], rgb[:, 1], rgb[:, 2], pbuf
    # --- vectorized scanline: one entry per (triangle, row), then per covered pixel ---
    nrows = (maxy[sel] - miny[sel] + 1)
    R = int(nrows.sum())
    row_tri = np.repeat(sel, nrows)
    starts = np.cumsum(nrows) - nrows
    yy = miny[row_tri] + (np.arange(R) - np.repeat(starts, nrows))
    yc = yy + 0.5
    xl = np.full(R, np.inf)
    xr = np.full(R, -np.inf)
    for p_, q_ in ((0, 1), (1, 2), (2, 0)):
        x0, y0 = SX[row_tri, p_], SY[row_tri, p_]
        x1, y1 = SX[row_tri, q_], SY[row_tri, q_]
        dy_ = y1 - y0
        inside = (yc >= np.minimum(y0, y1)) & (yc <= np.maximum(y0, y1)) & (np.abs(dy_) > 1e-12)
        xe = x0 + (yc - y0) * (x1 - x0) / np.where(inside, dy_, 1.0)
        xl = np.where(inside, np.minimum(xl, xe), xl)
        xr = np.where(inside, np.maximum(xr, xe), xr)
    valid = np.isfinite(xl) & np.isfinite(xr)
    lo_x = np.where(valid, np.ceil(xl - 0.5), 1)
    hi_x = np.where(valid, np.floor(xr - 0.5), 0)
    lo_x = np.clip(lo_x, 0, W - 1).astype(np.int64)
    hi_x = np.clip(hi_x, -1, W - 1).astype(np.int64)
    cnt = np.maximum(0, hi_x - lo_x + 1)
    cnt = np.where(valid, cnt, 0)
    Fn = int(cnt.sum())
    if Fn == 0:
        return zbuf, rgb[:, 0], rgb[:, 1], rgb[:, 2], pbuf
    frow = np.repeat(np.arange(R), cnt)
    fst = np.cumsum(cnt) - cnt
    px = lo_x[frow] + (np.arange(Fn) - np.repeat(fst, cnt))
    py = yy[frow]
    tri = row_tri[frow]
    fx, fy = px + 0.5, py + 0.5
    inv = 1.0 / area[tri]
    a0 = ((by[tri] - cy[tri]) * fx + (cx[tri] - bx[tri]) * fy + (bx[tri] * cy[tri] - cx[tri] * by[tri])) * inv
    a1 = ((cy[tri] - ay[tri]) * fx + (ax[tri] - cx[tri]) * fy + (cx[tri] * ay[tri] - ax[tri] * cy[tri])) * inv
    a0 = np.clip(a0, 0.0, 1.0)
    a1 = np.clip(a1, 0.0, 1.0 - a0)
    a2 = 1.0 - a0 - a1
    fz = a0 * SZ[tri, 0] + a1 * SZ[tri, 1] + a2 * SZ[tri, 2]
    fi = py * W + px
    fp = data['PID'][tri]
    fo = OPA[tri]
    opq = fo >= 1.0
    TXA = data.get('TX')
    UVA = data.get('UV')
    texs = data.get('TEX') or []
    if wire:
        el = [np.hypot(SX[:, b_] - SX[:, a_], SY[:, b_] - SY[:, a_]) for a_, b_ in ((1, 2), (2, 0), (0, 1))]

    def color_of(idx):
        t_ = tri[idx]
        b0, b1, b2 = a0[idx][:, None], a1[idx][:, None], a2[idx][:, None]
        c = b0 * COL[t_, 0] + b1 * COL[t_, 1] + b2 * COL[t_, 2]
        if texs:
            tid = TXA[t_]
            for k_, lin in enumerate(texs):
                mk = tid == k_
                if mk.any():
                    uvv = b0[mk] * UVA[t_[mk], 0] + b1[mk] * UVA[t_[mk], 1] + b2[mk] * UVA[t_[mk], 2]
                    tc = sample(lin, uvv)
                    c[mk] = c[mk] * tc[:, :3]
        if wire:
            ar = np.abs(area[t_])
            d = np.minimum(np.minimum(a0[idx] * ar / np.maximum(el[0][t_], 1e-9), a1[idx] * ar / np.maximum(el[1][t_], 1e-9)),
                           a2[idx] * ar / np.maximum(el[2][t_], 1e-9))
            e = (d < 1.2)[:, None]
            c = np.where(e, c * 0.25 + np.array([0.0, 0.02, 0.06]), c)
        return c
    for pass_opaque in (True, False):
        msk = opq if pass_opaque else ~opq
        if not msk.any():
            continue
        src = np.nonzero(msk)[0]
        i_, z_, p_, o_ = fi[msk], fz[msk], fp[msk], fo[msk]
        if not pass_opaque:
            front = z_ < zbuf[i_]
            src, i_, z_, p_, o_ = src[front], i_[front], z_[front], p_[front], o_[front]
            if len(i_) == 0:
                continue
        order = np.lexsort((z_, i_))
        i_s = i_[order]
        first = np.ones(len(i_s), dtype=bool)
        first[1:] = i_s[1:] != i_s[:-1]
        sel = order[first]
        ii = i_[sel]
        csel = color_of(src[sel])
        c_ = None
        if pass_opaque:
            zbuf[ii] = z_[sel]
            rgb[ii] = csel
            pbuf[ii] = p_[sel]
        else:
            o = o_[sel][:, None]
            bgp = ~np.isfinite(zbuf[ii])
            rgb[ii] = np.where(bgp[:, None], csel, rgb[ii] * (1 - o) + csel * o)
            zbuf[ii] = np.where(bgp, z_[sel], zbuf[ii])
            pbuf[ii] = np.where(bgp, p_[sel], pbuf[ii])
    return zbuf, rgb[:, 0], rgb[:, 1], rgb[:, 2], pbuf


def _finish_panel(P, ss, bg_top, bg_bot, outline=True):
    """Background, ground lines, outlines, downsample -> bytearray RGB (W/ss x H/ss)."""
    W, H = P['W'], P['H']
    zb = P['z']
    radius = P['radius']
    out_w, out_h = W // ss, H // ss
    # line overlay (only on background or in front of geometry)
    line_px = {}
    for kind, val in P['lines']:
        if kind == 'hline':
            for x in range(W):
                for t in range(ss):
                    yy = val + t - ss // 2
                    if 0 <= yy < H:
                        line_px[yy * W + x] = (0.35, 0.35, 0.38, None)
        else:
            for a, b in val:
                sa, sb = P['to_screen'](a), P['to_screen'](b)
                n = int(max(abs(sb[0] - sa[0]), abs(sb[1] - sa[1]))) + 1
                for k in range(n + 1):
                    t = k / n
                    x = int(sa[0] + (sb[0] - sa[0]) * t)
                    y = int(sa[1] + (sb[1] - sa[1]) * t)
                    z = sa[2] + (sb[2] - sa[2]) * t
                    for dx in range(max(1, ss // 2)):
                        xx = x + dx
                        if 0 <= xx < W and 0 <= y < H:
                            line_px[y * W + xx] = (0.55, 0.57, 0.6, z)
    if np is not None:
        Z = np.array(zb, dtype=np.float64).reshape(H, W)
        R = np.array(P['r']).reshape(H, W)
        G = np.array(P['g']).reshape(H, W)
        B = np.array(P['b']).reshape(H, W)
        PID = np.array(P['pid']).reshape(H, W)
        bgmask = ~np.isfinite(Z)
        tvals = np.linspace(0, 1, H)[:, None]
        bg = [(bg_top[i] + (bg_bot[i] - bg_top[i]) * tvals) * np.ones((1, W)) for i in range(3)]
        img = np.stack([R, G, B], axis=-1)
        # to sRGB
        img = img / (1.0 + 0.15 * img)
        img = np.where(img > 0.0031308, 1.055 * np.power(np.maximum(img, 0), 1 / 2.4) - 0.055, 12.92 * img)
        img = np.clip(img, 0, 1)
        bgimg = np.stack(bg, axis=-1)
        img = np.where(bgmask[..., None], bgimg, img)
        for idx, (lr, lg, lbv, lz) in line_px.items():
            y, x = divmod(idx, W)
            if lz is None:
                if bgmask[y, x]:
                    img[y, x] = (lr, lg, lbv)
            elif lz < Z[y, x]:
                img[y, x] = img[y, x] * 0.45 + np.array((lr, lg, lbv)) * 0.55 if not bgmask[y, x] else (lr, lg, lbv)
        if outline:
            Zf = np.where(bgmask, 1e30, Z)
            thr = radius * 0.04
            edge = np.zeros((H, W), dtype=bool)
            for dy, dx in ((0, 1), (1, 0)):
                a = Zf[:H - dy, :W - dx]
                b = Zf[dy:, dx:]
                pa = PID[:H - dy, :W - dx]
                pb = PID[dy:, dx:]
                e = (np.abs(a - b) > thr) | (pa != pb)
                edge[:H - dy, :W - dx] |= e
                edge[dy:, dx:] |= e
            img = np.where(edge[..., None], img * 0.35 + 0.02, img)
        img = img.reshape(out_h, ss, out_w, ss, 3).mean(axis=(1, 3))
        return bytearray((img * 255 + 0.5).clip(0, 255).astype(np.uint8).tobytes())
    # pure python path (no outlines)
    out = bytearray(out_w * out_h * 3)
    for oy in range(out_h):
        t = oy / max(1, out_h - 1)
        bgc = [bg_top[i] + (bg_bot[i] - bg_top[i]) * t for i in range(3)]
        for ox in range(out_w):
            acc = [0.0, 0.0, 0.0]
            for sy in range(ss):
                for sx in range(ss):
                    i = (oy * ss + sy) * W + ox * ss + sx
                    if zb[i] == math.inf:
                        lp = line_px.get(i)
                        c = lp[:3] if lp else bgc
                        c = list(c)
                    else:
                        c = [v / 255.0 for v in _to_srgb8((P['r'][i], P['g'][i], P['b'][i]))]
                    acc[0] += c[0]; acc[1] += c[1]; acc[2] += c[2]
            k = ss * ss
            o = (oy * out_w + ox) * 3
            out[o:o + 3] = bytes(max(0, min(255, int(v / k * 255 + 0.5))) for v in acc)
    return out


def _fmt(v):
    if abs(v) >= 10:
        return '%.1f' % v
    if abs(v) >= 1:
        return '%.2f' % v
    return '%.3f' % v

# ----------------------------------------------------------------------------
# public API
# ----------------------------------------------------------------------------


def _focus_bounds(node, focus):
    """focus: part/group name (exact or substring), a Node, or ((x0,y0,z0),(x1,y1,z1)) -> padded bbox."""
    if focus is None:
        return None
    if isinstance(focus, str):
        target = None
        if hasattr(node, 'find'):
            target = node.find(focus)
        if target is None:
            cands = [p for p in node.parts() if p.name and focus.lower() in p.name.lower()]
            if not cands:
                raise ValueError('focus: no part named %r' % focus)
            target = Group(*cands)
        lo, hi = target.bounds()
    elif hasattr(focus, 'bounds'):
        lo, hi = focus.bounds()
    else:
        lo, hi = focus
    pad = max(hi[i] - lo[i] for i in range(3)) * 0.08 + 1e-4
    return tuple(l - pad for l in lo), tuple(h + pad for h in hi)


def _panel(node, data, view, size, ss, outline, fit=None, wire=False, grid=True, top_margin=0.0,
           bg=((0.93, 0.94, 0.96), (0.80, 0.82, 0.86))):
    P = _render_panel(data, view, size * ss, size * ss, node.bounds(), grid=grid, top_margin=top_margin, fit=fit, wire=wire)
    return P, _finish_panel(P, ss, bg[0], bg[1], outline)


def _sheet(panels, size, cols, footer_text=None):
    rows = (len(panels) + cols - 1) // cols
    footer = 30 if footer_text else 0
    W = size * cols + (cols - 1) * 2
    H = size * rows + (rows - 1) * 2 + footer
    sheet = bytearray(bytes((70, 72, 78)) * (W * H))
    for k, px in enumerate(panels):
        r, c = divmod(k, cols)
        x0, y0 = c * (size + 2), r * (size + 2)
        for y in range(size):
            o = ((y0 + y) * W + x0) * 3
            sheet[o:o + size * 3] = px[y * size * 3:(y + 1) * size * 3]
    if footer_text:
        draw_text(sheet, W, H, 8, H - footer + 8, footer_text, (235, 235, 240), 2)
    return sheet, W, H


_NAMES = {'front': 'FRONT (+Z)', 'right': 'RIGHT (+X)', 'side': 'RIGHT (+X)', 'left': 'LEFT (-X)', 'back': 'BACK (-Z)',
          'top': 'TOP (FRONT DOWN)', 'bottom': 'BOTTOM', 'iso': '3/4 VIEW', 'iso_back': '3/4 BACK', 'low': 'LOW ANGLE'}


def _label(v):
    if isinstance(v, str):
        lab = _NAMES.get(v, v.upper())
        lab += {'front': '  X> Y^', 'back': '  -X> Y^', 'right': '  -Z> Y^', 'side': '  -Z> Y^', 'top': '  X> -Z^'}.get(v, '')
        return lab
    if len(v) == 2:
        return 'AZ %d EL %d' % (v[0], v[1])
    return 'DIR %.1f %.1f %.1f' % tuple(v)


def render_views(node, path='preview.png', views=('front', 'right', 'top', 'iso'), size=420, ss=2,
                 outline=True, cols=2, title=None, focus=None, wire=False):
    """Contact sheet of several views with labels and dimensions. Returns path.
    focus: zoom on a part by name (or a Node / bbox) - for checking small details.
    wire: draw triangle edges (see topology / density)."""
    data = _prepare_np(node) if np is not None else _prepare(node)
    lo, hi = node.bounds()
    fit = _focus_bounds(node, focus)
    panels = []
    for v in views:
        P, px = _panel(node, data, v, size, ss, outline, fit, wire, grid=True, top_margin=0.08)
        lab = _label(v)
        if P['grid_step']:
            lab += '  GRID %sM' % _fmt(P['grid_step'])
        if fit is not None:
            lab += '  ZOOM'
        draw_text(px, size, size, 8, 8, lab, (40, 40, 48), 2)
        panels.append(px)
    st = node.stats() if hasattr(node, 'stats') else {}
    sz = tuple(hi[i] - lo[i] for i in range(3))
    txt = 'SIZE W %s  H %s  D %s M   Y %s..%s   PARTS %d  TRIS %d' % (
        _fmt(sz[0]), _fmt(sz[1]), _fmt(sz[2]), _fmt(lo[1]), _fmt(hi[1]), st.get('parts', 0), st.get('tris', 0))
    if fit is not None:
        fs = tuple(fit[1][i] - fit[0][i] for i in range(3))
        txt = 'FOCUS %s  %s x %s x %s   ' % (str(focus)[:20] if isinstance(focus, str) else 'BOX', _fmt(fs[0]), _fmt(fs[1]), _fmt(fs[2])) + txt
    if title:
        txt = title.upper()[:24] + '  ' + txt
    sheet, W, H = _sheet(panels, size, cols, txt)
    write_png(path, W, H, sheet)
    return path


def render(node, path='render.png', view='iso', size=900, ss=2, outline=False, focus=None, wire=False):
    """Single beauty view. view = 'iso' | 'front' | 'low' | ... | (azimuth, elevation) | (dx, dy, dz)."""
    data = _prepare_np(node) if np is not None else _prepare(node)
    P, px = _panel(node, data, view, size, ss, outline, _focus_bounds(node, focus), wire, grid=True,
                   bg=((0.95, 0.95, 0.97), (0.78, 0.8, 0.85)))
    write_png(path, size, size, px)
    return path


def turntable(node, path='turntable.png', frames=8, size=260, elevation=25, focus=None):
    """One sheet with the model seen from `frames` angles all around (check every side at once)."""
    data = _prepare_np(node) if np is not None else _prepare(node)
    fit = _focus_bounds(node, focus)
    panels = []
    for k in range(frames):
        az = 360.0 * k / frames
        P, px = _panel(node, data, (az, elevation), size, 2, True, fit, False)
        draw_text(px, size, size, 6, 6, 'AZ %d' % az, (40, 40, 48), 2)
        panels.append(px)
    sheet, W, H = _sheet(panels, size, min(4, frames))
    write_png(path, W, H, sheet)
    return path


def render_frames(node, path='frames.png', frames=8, view='iso', size=260, duration=None):
    """Animation check: the model posed at evenly spaced times in one sheet."""
    from .anim import max_duration
    dur = duration or max_duration(node) or 1.0
    panels = []
    lo, hi = node.bounds()
    for k in range(frames):
        t = dur * k / frames
        posed = node.pose(t)
        data = _prepare_np(posed) if np is not None else _prepare(posed)
        P = _render_panel(data, view, size * 2, size * 2, (lo, hi), grid=True, fit=(lo, hi))
        px = _finish_panel(P, 2, (0.93, 0.94, 0.96), (0.80, 0.82, 0.86), True)
        draw_text(px, size, size, 6, 6, 'T %.2fS' % t, (40, 40, 48), 2)
        panels.append(px)
    sheet, W, H = _sheet(panels, size, min(4, frames), 'ANIMATION %.2fS  %d FRAMES' % (dur, frames))
    write_png(path, W, H, sheet)
    return path


def compare(node, photo, path='compare.png', view='iso', size=480, focus=None):
    """Side by side: REFERENCE PHOTO | MODEL | OVERLAY (50/50 + 10% grid) to match a model to a photo.
    Pick `view` = (azimuth, elevation) that matches the photo's camera; adjust until the overlay lines up."""
    from .texture import load_image, _resize
    ph = load_image(photo)[:, :, :3]
    h, w = ph.shape[:2]
    s = size / max(h, w)
    ph = _resize(ph, max(1, int(w * s)), max(1, int(h * s)))
    sq = np.full((size, size, 3), 235, np.uint8)
    oy, ox = (size - ph.shape[0]) // 2, (size - ph.shape[1]) // 2
    sq[oy:oy + ph.shape[0], ox:ox + ph.shape[1]] = ph
    data = _prepare_np(node)
    P, px = _panel(node, data, view, size, 2, True, _focus_bounds(node, focus), False, grid=False,
                   bg=((0.92, 0.92, 0.92), (0.92, 0.92, 0.92)))
    mod = np.frombuffer(bytes(px), np.uint8).reshape(size, size, 3)
    ov = (sq.astype(np.float32) * 0.5 + mod.astype(np.float32) * 0.5).astype(np.uint8)
    for arr in (sq, mod, ov):
        pass
    panels = []
    for k, arr in enumerate((sq, mod, ov)):
        a = arr.copy()
        for g in range(1, 10):
            q = g * size // 10
            a[q, :, :] = (a[q, :, :] * 0.6 + np.array([255, 60, 60]) * 0.4).astype(np.uint8)
            a[:, q, :] = (a[:, q, :] * 0.6 + np.array([255, 60, 60]) * 0.4).astype(np.uint8)
        b = bytearray(a.tobytes())
        draw_text(b, size, size, 6, 6, ('PHOTO', 'MODEL ' + _label(view), 'OVERLAY')[k], (20, 20, 20), 2)
        panels.append(b)
    sheet, W, H = _sheet(panels, size, 3, 'COMPARE  GRID = 10%  ADJUST VIEW / PROPORTIONS UNTIL THE OVERLAY MATCHES')
    write_png(path, W, H, sheet)
    return path
