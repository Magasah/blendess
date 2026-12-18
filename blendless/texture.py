"""Textures: load photos/images, generate procedural PBR textures, UV projections.

    from blendless import tex
    brick = tex.material(tex.bricks(), uv_scale=1.0)        # Material with color + normal map
    wall  = box(4, 3, 0.2).mat(brick)                         # auto box-UVs in meters
    sign  = plane(2, 1).rotate(90, 0, 0).uv_planar('z').mat(Material(texture="photo.jpg", color="#ffffff"))

UV convention: v goes UP in the image (v=0 bottom row, v=1 top row). Auto UVs (no explicit uv_*)
are box-projected in world meters * material.uv_scale, so textures tile at real-world size.
Procedural generators need numpy. Image loading uses Pillow if installed (PNG works without it).
"""
import math
import os
import struct
import zlib
import io

from .core import np, v_sub, v_cross, face_normal

# ----------------------------------------------------------------------------
# image IO
# ----------------------------------------------------------------------------


def _png_decode(data):
    """Minimal PNG decoder (8-bit gray/rgb/rgba/palette, non-interlaced) -> numpy (H,W,C)."""
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    i = 8
    idat = b''
    plte = None
    trns = None
    while i < len(data):
        ln, = struct.unpack('>I', data[i:i + 4])
        t = data[i + 4:i + 8]
        d = data[i + 8:i + 8 + ln]
        if t == b'IHDR':
            W, H, bd, ct, _, _, il = struct.unpack('>IIBBBBB', d)
        elif t == b'PLTE':
            plte = d
        elif t == b'tRNS':
            trns = d
        elif t == b'IDAT':
            idat += d
        i += 12 + ln
    if bd != 8 or il != 0:
        raise ValueError('PNG: only 8-bit non-interlaced supported without Pillow (pip install pillow)')
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = W * ch
    out = np.zeros((H, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    pos = 0
    for y in range(H):
        ft = raw[pos]
        line = np.frombuffer(raw[pos + 1:pos + 1 + stride], dtype=np.uint8).astype(np.int32)
        pos += 1 + stride
        if ft == 0:
            cur = line
        elif ft == 2:
            cur = (line + prev) & 255
        else:
            cur = np.zeros(stride, dtype=np.int32)
            for x in range(stride):
                a = cur[x - ch] if x >= ch else 0
                b = prev[x]
                c = prev[x - ch] if x >= ch else 0
                if ft == 1:
                    p = a
                elif ft == 3:
                    p = (a + b) >> 1
                else:
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                    p = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[x] = (line[x] + p) & 255
        out[y] = cur
        prev = cur
    img = out.reshape(H, W, ch)
    if ct == 3:
        pal = np.frombuffer(plte, dtype=np.uint8).reshape(-1, 3)
        img = pal[img[:, :, 0]]
    elif ct == 0:
        img = np.repeat(img, 3, axis=2)
    elif ct == 4:
        img = np.concatenate([np.repeat(img[:, :, :1], 3, axis=2), img[:, :, 1:]], axis=2)
    return img


def png_bytes(arr):
    """numpy uint8 (H,W,3|4) -> PNG bytes."""
    H, W, C = arr.shape
    ct = 2 if C == 3 else 6
    raw = b''.join(b'\x00' + arr[y].tobytes() for y in range(H))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, ct, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def load_image(src):
    """Path or bytes -> numpy uint8 (H,W,3|4)."""
    data = src if isinstance(src, (bytes, bytearray)) else open(src, 'rb').read()
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im = im.convert('RGBA' if ('A' in im.getbands() or im.mode == 'P') else 'RGB')
        return np.asarray(im, dtype=np.uint8).copy()
    except ImportError:
        if data[:8] == b'\x89PNG\r\n\x1a\n':
            return _png_decode(data)
        raise ValueError('JPEG/other formats need Pillow:  pip install pillow')


def _resize(arr, w, h):
    try:
        from PIL import Image
        return np.asarray(Image.fromarray(arr).resize((w, h), Image.LANCZOS), dtype=np.uint8)
    except ImportError:
        ys = (np.arange(h) * arr.shape[0] / h).astype(int)
        xs = (np.arange(w) * arr.shape[1] / w).astype(int)
        return arr[ys][:, xs]

# ----------------------------------------------------------------------------
# Texture
# ----------------------------------------------------------------------------


class Texture:
    """An image (numpy uint8 HxWx3/4, sRGB). height: optional float map used for normal maps."""
    _n = 0

    def __init__(self, pixels, name=None, height=None, srgb=True):
        Texture._n += 1
        self.pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
        if self.pixels.ndim == 2:
            self.pixels = np.repeat(self.pixels[:, :, None], 3, axis=2)
        self.name = name or 'tex%d' % Texture._n
        self.height = height
        self.srgb = srgb
        self._png = None
        self._lin = None

    @staticmethod
    def load(path, name=None, max_size=2048):
        """Load png/jpg/webp/... (photo, downloaded texture)."""
        arr = load_image(path)
        h, w = arr.shape[:2]
        if max(h, w) > max_size:
            s = max_size / max(h, w)
            arr = _resize(arr, int(w * s), int(h * s))
        return Texture(arr, name or os.path.splitext(os.path.basename(str(path)))[0])

    @property
    def size(self):
        return self.pixels.shape[1], self.pixels.shape[0]

    def png(self):
        if self._png is None:
            self._png = png_bytes(self.pixels)
        return self._png

    def save(self, path):
        with open(path, 'wb') as fh:
            fh.write(self.png())
        return path

    def crop(self, x0, y0, x1, y1):
        """Pixel crop (cut the useful region out of a photo)."""
        return Texture(self.pixels[y0:y1, x0:x1], self.name + '_crop')

    def resized(self, w, h=None):
        h = h or int(round(w * self.pixels.shape[0] / self.pixels.shape[1]))
        return Texture(_resize(self.pixels, w, h), self.name)

    def tint(self, color):
        from .core import parse_color
        c = np.array(parse_color(color))
        px = self.pixels.astype(np.float32)
        px[:, :, :3] *= c
        return Texture(px.clip(0, 255).astype(np.uint8), self.name + '_t', self.height)

    def normal(self, strength=2.0):
        """Normal map (tangent space, OpenGL/glTF convention) from the height map or luminance."""
        h = self.height
        if h is None:
            h = self.pixels[:, :, :3].astype(np.float32).mean(axis=2) / 255.0
        h = np.asarray(h, dtype=np.float32)
        dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength * 8
        dy = (np.roll(h, 1, axis=0) - np.roll(h, -1, axis=0)) * 0.5 * strength * 8
        n = np.stack([-dx, -dy, np.ones_like(h)], axis=2)
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        return Texture(((n * 0.5 + 0.5) * 255).astype(np.uint8), self.name + '_n', srgb=False)

    def linear(self, max_size=512):
        """float32 linear RGB (+alpha) for the preview renderer (cached, downsized)."""
        if self._lin is None:
            px = self.pixels
            h, w = px.shape[:2]
            if max(h, w) > max_size:
                s = max_size / max(h, w)
                px = _resize(px, max(1, int(w * s)), max(1, int(h * s)))
            f = px.astype(np.float32) / 255.0
            if self.srgb:
                f[:, :, :3] = np.where(f[:, :, :3] <= 0.04045, f[:, :, :3] / 12.92, ((f[:, :, :3] + 0.055) / 1.055) ** 2.4)
            self._lin = f
        return self._lin

    def __repr__(self):
        return 'Texture(%s, %dx%d)' % (self.name, self.size[0], self.size[1])


def sample(lin, uv):
    """Bilinear repeat-sampling of a linear float image at uv (N,2), v up. -> (N, C)."""
    H, W = lin.shape[:2]
    x = (uv[:, 0] % 1.0) * W - 0.5
    y = ((1.0 - uv[:, 1]) % 1.0) * H - 0.5
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0)[:, None]
    fy = (y - y0)[:, None]
    x0m, x1m = x0 % W, (x0 + 1) % W
    y0m, y1m = y0 % H, (y0 + 1) % H
    a = lin[y0m, x0m] * (1 - fx) + lin[y0m, x1m] * fx
    b = lin[y1m, x0m] * (1 - fx) + lin[y1m, x1m] * fx
    return a * (1 - fy) + b * fy

# ----------------------------------------------------------------------------
# procedural textures (seamless / tileable)
# ----------------------------------------------------------------------------


def _noise(size, scale, seed=0, octaves=4):
    """Tileable fractal noise in [0,1], shape (size,size)."""
    from .sdf import _np_noise3
    t = np.linspace(0, 2 * np.pi, size, endpoint=False)
    u, v = np.meshgrid(t, t)
    # torus mapping -> seamless
    out = np.zeros((size, size))
    amp, f, norm = 1.0, 1.0, 0.0
    for o in range(octaves):
        r = scale * f / (2 * np.pi)
        x = np.cos(u) * r
        y = np.sin(u) * r
        z = np.cos(v) * r + 50.0
        w = np.sin(v) * r
        out += amp * _np_noise3(x + w * 0.7, y + 13.1 * (o + 1), z + w * 0.3, seed + o)
        norm += amp
        amp *= 0.5
        f *= 2
    out = out / norm
    return np.clip(out * 0.9 + 0.5, 0, 1)


def _c(color):
    from .core import parse_color
    return np.array(parse_color(color), dtype=np.float32)


def _mk(rgb, name, height=None):
    return Texture((np.clip(rgb, 0, 1) * 255).astype(np.uint8), name, height)


def noise(color='#888888', color2=None, size=512, scale=8, seed=0, contrast=0.25, name='noise'):
    """Generic organic noise (concrete, plaster, dirt, sand). color2 = second color to blend toward."""
    n = _noise(size, scale, seed)
    c1 = _c(color)
    c2 = _c(color2) if color2 else c1 * (1 - contrast * 2)
    rgb = c1[None, None] * (1 - n[..., None]) + c2[None, None] * n[..., None]
    rgb *= (1 - contrast * 0.5 + contrast * _noise(size, scale * 6, seed + 9)[..., None])
    return _mk(rgb, name, n)


def concrete(color='#a7a49e', size=512, seed=0):
    return noise(color, None, size, 6, seed, 0.18, 'concrete')


def plaster(color='#efe6d2', size=512, seed=0):
    return noise(color, None, size, 10, seed, 0.08, 'plaster')


def sand(color='#d9c08c', size=512, seed=0):
    return noise(color, None, size, 40, seed, 0.2, 'sand')


def asphalt(color='#3a3b3e', size=512, seed=0):
    t = noise(color, None, size, 60, seed, 0.35, 'asphalt')
    return t


def grass(color='#4f8f32', size=512, seed=0):
    n1 = _noise(size, 30, seed)
    n2 = _noise(size, 4, seed + 3)
    c = _c(color)
    rgb = c[None, None] * (0.65 + 0.5 * n1[..., None]) * (0.85 + 0.3 * n2[..., None])
    rgb[..., 0] *= 0.9 + 0.2 * n2
    return _mk(rgb, 'grass', n1)


def bricks(color='#a0482e', mortar='#d8d0c4', size=512, rows=8, cols=4, gap=0.06, seed=0, variation=0.15):
    """Running-bond bricks. One tile = `rows` courses (use uv_scale to set real size:
    real bricks are ~0.065 m tall, so rows=8 -> tile ~0.6 m -> uv_scale = 1/0.6)."""
    y, x = np.mgrid[0:size, 0:size] / size
    r = np.floor(y * rows)
    xo = x * cols + (r % 2) * 0.5
    c = np.floor(xo)
    fx, fy = xo - c, y * rows - r
    m = (fx < gap * rows / cols) | (fy < gap * 2)
    rnd = np.random.RandomState(seed)
    var = rnd.uniform(1 - variation, 1 + variation, (rows + 1, cols + 2))
    v = var[r.astype(int) % (rows + 1), c.astype(int) % (cols + 2)]
    n = _noise(size, 24, seed)
    rgb = _c(color)[None, None] * (v * (0.85 + 0.3 * n))[..., None]
    rgb[m] = _c(mortar) * (0.9 + 0.15 * n[m])[..., None]
    h = np.where(m, 0.0, 1.0) * (0.9 + 0.1 * n)
    return _mk(rgb, 'bricks', h)


def tiles(color='#e8e4dc', grout='#9a958c', size=512, n=4, gap=0.03, seed=0, variation=0.06):
    """Square tiles / paving slabs. n tiles per texture side."""
    y, x = np.mgrid[0:size, 0:size] / size * n
    fx, fy = x - np.floor(x), y - np.floor(y)
    m = (fx < gap * n / 2) | (fy < gap * n / 2) | (fx > 1 - gap * n / 2) | (fy > 1 - gap * n / 2)
    rnd = np.random.RandomState(seed)
    var = rnd.uniform(1 - variation, 1 + variation, (n + 1, n + 1))
    v = var[np.floor(y).astype(int), np.floor(x).astype(int)]
    nz = _noise(size, 16, seed)
    rgb = _c(color)[None, None] * (v * (0.92 + 0.12 * nz))[..., None]
    rgb[m] = _c(grout)
    return _mk(rgb, 'tiles', np.where(m, 0.0, 1.0))


def paving(color='#b9b3a8', grout='#7d776d', size=512, seed=0):
    """Offset rectangular paving stones (plazas, sidewalks)."""
    y, x = np.mgrid[0:size, 0:size] / size
    rows = 6
    r = np.floor(y * rows)
    xo = x * 3 + (r % 2) * 0.5
    fx, fy = xo - np.floor(xo), y * rows - r
    m = (fx < 0.025) | (fy < 0.05)
    rnd = np.random.RandomState(seed)
    var = rnd.uniform(0.88, 1.1, (rows + 1, 5))
    v = var[r.astype(int) % (rows + 1), np.floor(xo).astype(int) % 5]
    nz = _noise(size, 30, seed)
    rgb = _c(color)[None, None] * (v * (0.9 + 0.15 * nz))[..., None]
    rgb[m] = _c(grout)
    return _mk(rgb, 'paving', np.where(m, 0.0, 1.0))


def wood(color='#9a6535', color2='#6b3f1d', size=512, rings=14, seed=0):
    """Wood grain (planks: tile along u)."""
    y, x = np.mgrid[0:size, 0:size] / size
    n = _noise(size, 6, seed)
    g = np.sin((y * rings + n * 3.0) * 2 * np.pi) * 0.5 + 0.5
    g = g ** 2.5
    fine = _noise(size, 80, seed + 2)
    t = (g * 0.7 + fine * 0.3)[..., None]
    rgb = _c(color)[None, None] * (1 - t) + _c(color2)[None, None] * t
    return _mk(rgb, 'wood', g)


def marble(color='#f2f0eb', vein='#8f8a84', size=512, seed=0, vein_amount=0.5):
    """White marble with soft veins (monuments, palaces, floors)."""
    y, x = np.mgrid[0:size, 0:size] / size
    n = _noise(size, 5, seed, 6)
    v = np.abs(np.sin((x * 3 + y * 2 + n * 4.0) * np.pi))
    v = (1 - v) ** 8 * vein_amount
    rgb = _c(color)[None, None] * (0.95 + 0.05 * _noise(size, 20, seed + 1)[..., None])
    rgb = rgb * (1 - v[..., None]) + _c(vein)[None, None] * v[..., None]
    return _mk(rgb, 'marble', 1 - v)


def granite(color='#8e3b32', size=512, seed=0, speckle=0.35):
    """Speckled granite (red granite steps, plinths, counter tops)."""
    rnd = np.random.RandomState(seed)
    sp = rnd.rand(size, size)
    n = _noise(size, 12, seed)
    rgb = _c(color)[None, None] * (0.85 + 0.25 * n[..., None])
    dark = sp < speckle * 0.5
    light = sp > 1 - speckle * 0.25
    rgb[dark] *= 0.45
    rgb[light] = rgb[light] * 0.4 + 0.6 * np.array([0.85, 0.82, 0.8])
    return _mk(rgb, 'granite', n)


def metal(color='#b8bcc2', size=256, seed=0, brushed=True):
    y, x = np.mgrid[0:size, 0:size] / size
    rnd = np.random.RandomState(seed)
    streak = np.repeat(rnd.rand(size, 1), size, axis=1) if brushed else _noise(size, 30, seed)
    rgb = _c(color)[None, None] * (0.9 + 0.1 * streak[..., None])
    return _mk(rgb, 'metal', streak)


def roof_tiles(color='#9c3b2e', size=512, rows=10, seed=0):
    y, x = np.mgrid[0:size, 0:size] / size
    r = np.floor(y * rows)
    xo = x * 8 + (r % 2) * 0.5
    fx, fy = xo - np.floor(xo), y * rows - r
    shape = np.sqrt(np.clip(1 - ((fx - 0.5) * 2) ** 2, 0, 1)) * (1 - fy) ** 0.5
    n = _noise(size, 20, seed)
    rgb = _c(color)[None, None] * (0.55 + 0.5 * shape[..., None]) * (0.9 + 0.15 * n[..., None])
    return _mk(rgb, 'roof_tiles', shape)


def facade(wall='#d8cfc0', window='#5b7a96', frame='#f2efe8', size=512, floors=4, bays=4, seed=0,
           window_w=0.5, window_h=0.55):
    """Building facade with a grid of windows. One tile = `floors` storeys x `bays` window bays.
    With uv_box(scale) choose scale = 1 / (floors * 3.2 m) so one storey is ~3.2 m."""
    y, x = np.mgrid[0:size, 0:size] / size
    fy, fx = (y * floors) % 1.0, (x * bays) % 1.0
    win = (np.abs(fx - 0.5) < window_w / 2) & (np.abs(fy - 0.45) < window_h / 2)
    frm = (np.abs(fx - 0.5) < window_w / 2 + 0.04) & (np.abs(fy - 0.45) < window_h / 2 + 0.04) & ~win
    n = _noise(size, 12, seed)
    rgb = _c(wall)[None, None] * (0.92 + 0.12 * n[..., None])
    rnd = np.random.RandomState(seed)
    lit = rnd.rand(floors + 1, bays + 1)
    li = lit[(y * floors).astype(int) % (floors + 1), (x * bays).astype(int) % (bays + 1)]
    wcol = _c(window)[None, None] * (0.7 + 0.5 * li[..., None]) * (0.75 + 0.35 * (1 - fy[..., None]))
    rgb = np.where(win[..., None], wcol, rgb)
    rgb = np.where(frm[..., None], _c(frame)[None, None], rgb)
    h = np.where(win, 0.0, np.where(frm, 1.0, 0.7))
    return _mk(rgb, 'facade', h)


def water(color='#3a7fb0', size=256, seed=0):
    n = _noise(size, 10, seed)
    rgb = _c(color)[None, None] * (0.8 + 0.35 * n[..., None])
    return _mk(rgb, 'water', n)


def checker(c1='#ffffff', c2='#333333', size=256, n=8):
    y, x = np.mgrid[0:size, 0:size] * n // size
    m = ((x + y) % 2 == 0)[..., None]
    return _mk(np.where(m, _c(c1), _c(c2)), 'checker')


def gradient(top='#87b5e8', bottom='#ffffff', size=256):
    t = np.linspace(1, 0, size)[:, None, None]
    rgb = _c(top) * t + _c(bottom) * (1 - t)
    return _mk(np.repeat(rgb, size, axis=1), 'gradient')


def stripes(colors=('#cc0000', '#ffffff', '#006600'), weights=None, size=256, vertical=False, name='stripes'):
    """Horizontal (or vertical) color bands - flags, awnings, ribbons. First color is the TOP band."""
    w = np.array(weights or [1] * len(colors), dtype=float)
    edges = np.cumsum(w) / w.sum()
    t = (np.arange(size) + 0.5) / size
    idx = np.searchsorted(edges, t)
    rgb = np.stack([_c(c) for c in colors])[idx]
    img = np.repeat(rgb[:, None, :], size, axis=1)
    if vertical:
        img = img.transpose(1, 0, 2)
    return _mk(img, name)


def image(path, max_size=2048):
    """Texture from a photo / downloaded image file (png, jpg, webp)."""
    return Texture.load(path, max_size=max_size)


def material(texture, uv_scale=1.0, roughness=0.8, metallic=0.0, normal_strength=1.5, name=None, color='#ffffff',
             normal=True, double_sided=False):
    """Textured PBR material with an auto normal map (bumpy, realistic look in engines)."""
    from .core import Material
    if not isinstance(texture, Texture):
        texture = Texture.load(texture)
    nm = texture.normal(normal_strength) if normal else None
    return Material(name or texture.name, color, metallic, roughness, texture=texture, normal_map=nm,
                    uv_scale=uv_scale, double_sided=double_sided)

# ----------------------------------------------------------------------------
# UV projections
# ----------------------------------------------------------------------------


def _box_uv(p, n, s):
    ax = max(range(3), key=lambda i: abs(n[i]))
    if ax == 0:
        return (-p[2] * s if n[0] > 0 else p[2] * s, p[1] * s)
    if ax == 1:
        return (p[0] * s, -p[2] * s if n[1] > 0 else p[2] * s)
    return (p[0] * s if n[2] > 0 else -p[0] * s, p[1] * s)


def box_uv_for_face(verts, f, scale):
    n = face_normal(verts, f)
    return tuple(_box_uv(verts[i], n, scale) for i in f)


def box_uv_np(V, tris, scale):
    P = V[tris]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ax = np.argmax(np.abs(n), axis=1)
    sg = np.sign(n[np.arange(len(n)), ax])
    sg[sg == 0] = 1
    u = np.where(ax[:, None] == 0, -P[..., 2] * sg[:, None],
                 np.where(ax[:, None] == 1, P[..., 0], P[..., 0] * sg[:, None]))
    v = np.where(ax[:, None] == 0, P[..., 1], np.where(ax[:, None] == 1, -P[..., 2] * sg[:, None], P[..., 1]))
    return np.stack([u, v], axis=-1) * scale


def uv_box(mesh, scale=1.0):
    m = mesh.copy()
    m.uvs = [box_uv_for_face(mesh.verts, f, scale) for f in mesh.faces]
    return m


_PLANE = {'z': (0, 1, 1), 'x': (2, 1, -1), 'y': (0, 2, -1)}  # (u axis, v axis, sign applied to the u/v)


def uv_planar(mesh, axis='z', scale=None):
    a = {'x': 0, 'y': 1, 'z': 2}[axis]
    if a == 2:
        fu, fv = (lambda p: p[0]), (lambda p: p[1])
    elif a == 0:
        fu, fv = (lambda p: -p[2]), (lambda p: p[1])
    else:
        fu, fv = (lambda p: p[0]), (lambda p: -p[2])
    us = [fu(p) for p in mesh.verts]
    vs = [fv(p) for p in mesh.verts]
    if scale is None:
        u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
        su, sv = 1.0 / ((u1 - u0) or 1), 1.0 / ((v1 - v0) or 1)
    else:
        u0 = v0 = 0.0
        su = sv = scale
    m = mesh.copy()
    m.uvs = [tuple(((us[i] - u0) * su, (vs[i] - v0) * sv) for i in f) for f in mesh.faces]
    return m


def _fix_seam(uvf):
    us = [u for u, v in uvf]
    if max(us) - min(us) > 0.5:
        uvf = tuple(((u + 1.0) if u < 0.5 else u, v) for u, v in uvf)
    return uvf


def uv_cylinder(mesh, axis='y', v_scale=None):
    a = {'x': 0, 'y': 1, 'z': 2}[axis]
    i, j = [k for k in range(3) if k != a]
    c = mesh.center()
    lo, hi = mesh.bounds()
    hspan = (hi[a] - lo[a]) or 1.0

    def uv(p):
        u = (math.atan2(p[i] - c[i], p[j] - c[j]) / (2 * math.pi)) % 1.0
        v = (p[a] - lo[a]) * (v_scale if v_scale else 1.0 / hspan)
        return (u, v)
    m = mesh.copy()
    m.uvs = [_fix_seam(tuple(uv(mesh.verts[k]) for k in f)) for f in mesh.faces]
    return m


def uv_sphere(mesh):
    c = mesh.center()

    def uv(p):
        d = v_sub(p, c)
        l = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1.0
        return ((math.atan2(d[0], d[2]) / (2 * math.pi)) % 1.0, 0.5 + math.asin(max(-1, min(1, d[1] / l))) / math.pi)
    m = mesh.copy()
    m.uvs = [_fix_seam(tuple(uv(mesh.verts[k]) for k in f)) for f in mesh.faces]
    return m


def uv_transform(mesh, su=1.0, sv=1.0, ou=0.0, ov=0.0, rotate=0.0):
    if mesh.uvs is None:
        mesh = uv_box(mesh)
    ca, sa = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))
    m = mesh.copy()
    m.uvs = [tuple(((u * ca - v * sa) * su + ou, (u * sa + v * ca) * sv + ov) for u, v in f) for f in mesh.uvs]
    return m
