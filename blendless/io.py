"""Import downloaded models: GLB / glTF (+textures), OBJ (+MTL, textures, UVs), STL, PLY.
FBX / DAE / 3DS / BLEND are converted through Blender or assimp if one of them is installed.

    model = load("downloads/old_car.glb")       # -> Group (names, materials, textures, UVs kept)
    print(describe(model))                      # tree of parts, materials, textures, animations
    model = model.fit(4.5).drop()               # normalize size, stand on the ground
    car = model.find("wheel_FL")                # grab a part, edit, re-export
"""
import base64
import json
import math
import os
import shutil
import struct
import subprocess
import tempfile

from .core import Mesh, Group, Material, np, _mm

_CT = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
_NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}
_NORM_DIV = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}


def load(path, **kw):
    """Load any supported 3D file -> Group. Units are kept; use .fit()/.scale() to normalize."""
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.glb', '.gltf', '.vrm'):
        return load_gltf(path, **kw)
    if ext == '.obj':
        return load_obj(path, **kw)
    if ext == '.stl':
        return load_stl(path, **kw)
    if ext == '.ply':
        return load_ply(path, **kw)
    if ext in ('.fbx', '.dae', '.3ds', '.blend', '.x3d', '.dxf', '.usd', '.usdz', '.usdc', '.abc'):
        return load_gltf(convert_to_glb(path), **kw)
    raise ValueError('unsupported format %s (glb gltf obj stl ply; fbx/dae/blend need Blender or assimp)' % ext)


def convert_to_glb(path):
    """Convert FBX/DAE/BLEND/... to GLB using Blender (headless) or assimp, whichever is installed."""
    out = os.path.join(tempfile.mkdtemp(prefix='blendless_'), os.path.splitext(os.path.basename(path))[0] + '.glb')
    src = os.path.abspath(path)
    blender = shutil.which('blender') or next((p for p in [
        r'C:\Program Files\Blender Foundation\Blender 4.2\blender.exe',
        r'C:\Program Files\Blender Foundation\Blender 4.1\blender.exe',
        r'C:\Program Files\Blender Foundation\Blender 3.6\blender.exe',
        '/Applications/Blender.app/Contents/MacOS/Blender'] if os.path.exists(p)), None)
    if blender:
        ext = os.path.splitext(path)[1].lower()
        imp = {'.fbx': 'bpy.ops.import_scene.fbx(filepath=src)', '.dae': 'bpy.ops.wm.collada_import(filepath=src)',
               '.3ds': 'bpy.ops.import_scene.autodesk_3ds(filepath=src)', '.blend': 'bpy.ops.wm.open_mainfile(filepath=src)',
               '.usd': 'bpy.ops.wm.usd_import(filepath=src)', '.usdz': 'bpy.ops.wm.usd_import(filepath=src)',
               '.usdc': 'bpy.ops.wm.usd_import(filepath=src)', '.abc': 'bpy.ops.wm.alembic_import(filepath=src)'}.get(
            ext, 'bpy.ops.import_scene.fbx(filepath=src)')
        expr = ('import bpy;src=%r;out=%r\nif not src.endswith(".blend"): bpy.ops.wm.read_factory_settings(use_empty=True)\n'
                '%s\nbpy.ops.export_scene.gltf(filepath=out, export_format="GLB")' % (src, out, imp))
        subprocess.run([blender, '-b', '--python-expr', expr], check=True, capture_output=True)
        return out
    assimp = shutil.which('assimp')
    if assimp:
        subprocess.run([assimp, 'export', src, out, '-fglb2'], check=True, capture_output=True)
        return out
    raise RuntimeError('To import %s install Blender (blender on PATH) or assimp, or convert it to GLB '
                       'online/elsewhere first. GLB/glTF/OBJ/STL/PLY load directly.' % os.path.basename(path))

# ----------------------------------------------------------------------------
# glTF
# ----------------------------------------------------------------------------


def _quat_mat(q):
    x, y, z, w = q
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
            (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
            (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))


def _node_matrix(n):
    """4x4 as (R3x3 incl. scale, t3)."""
    if 'matrix' in n:
        m = n['matrix']  # column-major
        R = ((m[0], m[4], m[8]), (m[1], m[5], m[9]), (m[2], m[6], m[10]))
        return R, (m[12], m[13], m[14])
    t = n.get('translation', [0, 0, 0])
    q = n.get('rotation', [0, 0, 0, 1])
    s = n.get('scale', [1, 1, 1])
    R = _quat_mat(q)
    R = tuple(tuple(R[i][j] * s[j] for j in range(3)) for i in range(3))
    return R, tuple(t)


def _compose(A, B):
    """A then parent? returns parent(A) * child(B)."""
    Ra, ta = A
    Rb, tb = B
    R = _mm(Ra, Rb)
    t = tuple(sum(Ra[i][k] * tb[k] for k in range(3)) + ta[i] for i in range(3))
    return R, t


def _det(R):
    return (R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1]) - R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0])
            + R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0]))


def _linear_to_srgb(c):
    return tuple(12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c)


def load_gltf(path, merge_primitives=False, keep_hierarchy=True):
    """GLB/glTF -> Group mirroring the node tree. World transforms are baked into vertices.
    Info about skins/animations/extensions is stored in group.meta (dict)."""
    data = open(path, 'rb').read()
    base = os.path.dirname(os.path.abspath(path))
    if data[:4] == b'glTF':
        jl, = struct.unpack('<I', data[12:16])
        g = json.loads(data[20:20 + jl].decode('utf-8'))
        rest = data[20 + jl:]
        binchunk = rest[8:8 + struct.unpack('<I', rest[:4])[0]] if len(rest) >= 8 else b''
    else:
        g = json.loads(data.decode('utf-8'))
        binchunk = b''
    req = set(g.get('extensionsRequired', []))
    if req & {'KHR_draco_mesh_compression', 'EXT_meshopt_compression'}:
        raise RuntimeError('This file uses %s compression. Re-export it uncompressed (e.g. with Blender, '
                           'or `npx gltf-transform copy in.glb out.glb`), then load again.' % ', '.join(sorted(req)))
    buffers = []
    for b in g.get('buffers', []):
        uri = b.get('uri')
        if uri is None:
            buffers.append(binchunk)
        elif uri.startswith('data:'):
            buffers.append(base64.b64decode(uri.split(',', 1)[1]))
        else:
            from urllib.parse import unquote
            buffers.append(open(os.path.join(base, unquote(uri)), 'rb').read())

    def view_bytes(vi):
        v = g['bufferViews'][vi]
        b = buffers[v['buffer']]
        o = v.get('byteOffset', 0)
        return b[o:o + v['byteLength']], v.get('byteStride')

    def accessor(ai):
        a = g['accessors'][ai]
        fmt, size = _CT[a['componentType']]
        nc = _NC[a['type']]
        cnt = a['count']
        if 'bufferView' not in a:
            vals = [[0.0] * nc for _ in range(cnt)]
        else:
            raw, stride = view_bytes(a['bufferView'])
            off = a.get('byteOffset', 0)
            esz = size * nc
            stride = stride or esz
            if np is not None:
                dt = np.dtype('<' + fmt)
                if stride == esz:
                    arr = np.frombuffer(raw, dtype=dt, count=cnt * nc, offset=off).reshape(cnt, nc)
                else:
                    arr = np.ndarray((cnt, nc), dtype=dt, buffer=raw, offset=off, strides=(stride, size))
                arr = arr.astype(np.float64)
                if a.get('normalized') and a['componentType'] in _NORM_DIV:
                    arr = np.maximum(arr / _NORM_DIV[a['componentType']], -1.0)
                vals = arr.tolist()
            else:
                vals = []
                for i in range(cnt):
                    vals.append(list(struct.unpack_from('<%d%s' % (nc, fmt), raw, off + i * stride)))
                if a.get('normalized') and a['componentType'] in _NORM_DIV:
                    d = _NORM_DIV[a['componentType']]
                    vals = [[max(x / d, -1.0) for x in v] for v in vals]
        if 'sparse' in a:
            sp = a['sparse']
            ifmt, isz = _CT[sp['indices']['componentType']]
            ir, _ = view_bytes(sp['indices']['bufferView'])
            vr, _ = view_bytes(sp['values']['bufferView'])
            io_, vo = sp['indices'].get('byteOffset', 0), sp['values'].get('byteOffset', 0)
            for k in range(sp['count']):
                idx = struct.unpack_from('<' + ifmt, ir, io_ + k * isz)[0]
                vals[idx] = list(struct.unpack_from('<%d%s' % (nc, fmt), vr, vo + k * size * nc))
        return vals

    # textures
    from .texture import Texture, load_image
    tex_cache = {}

    def texture(info, srgb=True):
        if info is None:
            return None
        ti = info['index']
        key = (ti, srgb)
        if key in tex_cache:
            return tex_cache[key]
        t = g['textures'][ti]
        src = t.get('source')
        if src is None:
            src = next(iter(t.get('extensions', {}).values()), {}).get('source')  # webp/basisu ext
        img = g['images'][src]
        try:
            if 'bufferView' in img:
                raw = view_bytes(img['bufferView'])[0]
            elif img['uri'].startswith('data:'):
                raw = base64.b64decode(img['uri'].split(',', 1)[1])
            else:
                from urllib.parse import unquote
                raw = open(os.path.join(base, unquote(img['uri'])), 'rb').read()
            tx = Texture(load_image(raw), img.get('name') or t.get('name') or 'tex%d' % ti, srgb=srgb)
        except Exception as e:  # unreadable image (e.g. KTX2) -> keep the factor color only
            print('warning: texture %d not loaded (%s)' % (ti, e))
            tx = None
        tex_cache[key] = tx
        return tx

    mats = []
    for mi, m in enumerate(g.get('materials', [])):
        pbr = m.get('pbrMetallicRoughness', {})
        sg = m.get('extensions', {}).get('KHR_materials_pbrSpecularGlossiness')
        bc = pbr.get('baseColorFactor', [1, 1, 1, 1])
        btex = pbr.get('baseColorTexture')
        if sg:
            bc = sg.get('diffuseFactor', bc)
            btex = sg.get('diffuseTexture', btex)
        col = _linear_to_srgb(bc[:3])
        em = m.get('emissiveFactor')
        emissive = _linear_to_srgb(em) if em and max(em) > 0 else None
        est = m.get('extensions', {}).get('KHR_materials_emissive_strength', {}).get('emissiveStrength', 1.0)
        mats.append(Material(m.get('name') or 'mat%d' % mi, col, pbr.get('metallicFactor', 1.0),
                             pbr.get('roughnessFactor', 1.0), emissive, est,
                             bc[3] if m.get('alphaMode', 'OPAQUE') == 'BLEND' else 1.0,
                             texture=texture(btex, True), normal_map=texture(m.get('normalTexture'), False),
                             double_sided=m.get('doubleSided', False),
                             normal_strength=(m.get('normalTexture') or {}).get('scale', 1.0)))

    mesh_cache = {}

    def build_mesh(mi, M, name):
        R, t = M
        flip = _det(R) < 0
        parts = []
        gm = g['meshes'][mi]
        for pi, prim in enumerate(gm['primitives']):
            if prim.get('mode', 4) != 4:
                continue
            at = prim['attributes']
            if 'POSITION' not in at:
                continue
            if 'KHR_draco_mesh_compression' in prim.get('extensions', {}):
                raise RuntimeError('Draco-compressed mesh: re-export uncompressed first.')
            P = accessor(at['POSITION'])
            if np is not None:
                A = np.asarray(P, dtype=np.float64) @ np.asarray(R).T + np.asarray(t)
                V = [tuple(v) for v in A.tolist()]
            else:
                V = [tuple(sum(R[i][k] * p[k] for k in range(3)) + t[i] for i in range(3)) for p in P]
            if 'indices' in prim:
                I = [int(x[0]) for x in accessor(prim['indices'])]
            else:
                I = list(range(len(V)))
            F = [tuple(I[k:k + 3]) for k in range(0, len(I) - 2, 3)]
            UV = accessor(at['TEXCOORD_0']) if 'TEXCOORD_0' in at else None
            if flip:
                F = [(c, b, a) for (a, b, c) in F]
            mesh = Mesh(V, F, mats[prim['material']] if 'material' in prim and prim['material'] < len(mats) else None,
                        name if len(gm['primitives']) == 1 else '%s_%d' % (name, pi), smooth_angle=180)
            if UV is not None:
                mesh.uvs = [tuple((UV[i][0], 1.0 - UV[i][1]) for i in f) for f in F]
            parts.append(mesh)
        return parts

    meta = {'source': os.path.basename(path), 'generator': g.get('asset', {}).get('generator'),
            'animations': [{'name': a.get('name', 'anim%d' % i), 'channels': len(a.get('channels', []))}
                           for i, a in enumerate(g.get('animations', []))],
            'skins': [{'name': s.get('name', 'skin%d' % i), 'joints': len(s.get('joints', []))}
                      for i, s in enumerate(g.get('skins', []))],
            'extensions': g.get('extensionsUsed', []), 'textures': len(g.get('textures', [])),
            'materials': len(mats)}
    nodes = g.get('nodes', [])
    I = (((1, 0, 0), (0, 1, 0), (0, 0, 1)), (0.0, 0.0, 0.0))

    def walk(ni, parent, depth=0):
        n = nodes[ni]
        M = _compose(parent, _node_matrix(n))
        name = n.get('name') or 'node%d' % ni
        kids = []
        if 'mesh' in n:
            kids.extend(build_mesh(n['mesh'], M, g['meshes'][n['mesh']].get('name') or name))
        for c in n.get('children', []):
            k = walk(c, M, depth + 1)
            if k is not None:
                kids.append(k)
        if not kids:
            return None
        if len(kids) == 1 and isinstance(kids[0], Mesh) and not n.get('children'):
            kids[0].name = name
            return kids[0]
        return Group(*kids, name=name)
    scene = g.get('scenes', [{'nodes': list(range(len(nodes)))}])[g.get('scene', 0)]
    roots = [walk(r, I) for r in scene.get('nodes', [])]
    out = Group(*[r for r in roots if r is not None], name=os.path.splitext(os.path.basename(path))[0])
    out.meta = meta
    if not keep_hierarchy:
        out = Group(*out.parts(), name=out.name)
        out.meta = meta
    return out

# ----------------------------------------------------------------------------
# OBJ / STL / PLY
# ----------------------------------------------------------------------------


def _load_mtl(path):
    from .texture import Texture
    mats = {}
    cur = None
    base = os.path.dirname(os.path.abspath(path))
    if not os.path.exists(path):
        return mats
    for line in open(path, encoding='utf-8', errors='ignore'):
        p = line.strip().split()
        if not p:
            continue
        k = p[0].lower()
        if k == 'newmtl':
            cur = {'name': ' '.join(p[1:]), 'Kd': (0.8, 0.8, 0.8), 'd': 1.0, 'Ns': 50}
            mats[cur['name']] = cur
        elif cur is None:
            continue
        elif k == 'kd':
            cur['Kd'] = tuple(float(x) for x in p[1:4])
        elif k in ('d',):
            cur['d'] = float(p[1])
        elif k == 'tr':
            cur['d'] = 1 - float(p[1])
        elif k == 'ns':
            cur['Ns'] = float(p[1])
        elif k == 'map_kd':
            cur['map'] = os.path.join(base, p[-1])
        elif k in ('map_bump', 'bump', 'norm'):
            cur['bump'] = os.path.join(base, p[-1])
    out = {}
    for n, c in mats.items():
        tex = Texture.load(c['map']) if 'map' in c and os.path.exists(c['map']) else None
        nm = Texture.load(c['bump']) if 'bump' in c and os.path.exists(c['bump']) else None
        if nm is not None:
            nm.srgb = False
        out[n] = Material(n, '#ffffff' if tex is not None else c['Kd'], 0.0, max(0.05, 1 - c['Ns'] / 1000.0),
                          opacity=c['d'], texture=tex, normal_map=nm)
    return out


def load_obj(path, material=None):
    """OBJ (+ .mtl with colors and textures, vt UVs) -> Group (one Mesh per object/material block)."""
    verts, tverts = [], []
    mats = {}
    groups = []
    cur = None
    curmat = None
    curname = 'part'
    base = os.path.dirname(os.path.abspath(path))

    def new_block():
        nonlocal cur
        cur = {'name': curname, 'mat': curmat, 'faces': [], 'uvs': []}
        groups.append(cur)
    for line in open(path, encoding='utf-8', errors='ignore'):
        p = line.split()
        if not p:
            continue
        k = p[0]
        if k == 'v':
            verts.append(tuple(float(x) for x in p[1:4]))
        elif k == 'vt':
            tverts.append((float(p[1]), float(p[2]) if len(p) > 2 else 0.0))
        elif k == 'mtllib':
            mats.update(_load_mtl(os.path.join(base, ' '.join(p[1:]))))
        elif k in ('o', 'g'):
            curname = ' '.join(p[1:]) or 'part'
            cur = None
        elif k == 'usemtl':
            curmat = ' '.join(p[1:])
            cur = None
        elif k == 'f':
            if cur is None:
                new_block()
            idx, tix = [], []
            for q in p[1:]:
                s = q.split('/')
                i = int(s[0])
                idx.append(i - 1 if i > 0 else len(verts) + i)
                if len(s) > 1 and s[1]:
                    t = int(s[1])
                    tix.append(t - 1 if t > 0 else len(tverts) + t)
            cur['faces'].append(tuple(idx))
            cur['uvs'].append(tuple(tverts[t] for t in tix) if len(tix) == len(idx) else None)
    out = []
    for gi, b in enumerate(groups):
        if not b['faces']:
            continue
        used = sorted({i for f in b['faces'] for i in f})
        remap = {o: n for n, o in enumerate(used)}
        m = Mesh([verts[i] for i in used], [tuple(remap[i] for i in f) for f in b['faces']],
                 material or mats.get(b['mat']), b['name'], smooth_angle=40)
        if all(u is not None for u in b['uvs']):
            m.uvs = b['uvs']
        out.append(m)
    gr = Group(*out, name=os.path.splitext(os.path.basename(path))[0])
    gr.meta = {'source': os.path.basename(path), 'materials': len(mats)}
    return gr


def load_stl(path, material=None):
    data = open(path, 'rb').read()
    V, F = [], []
    if data[:5].lower() == b'solid' and b'facet' in data[:1000]:
        cur = []
        for line in data.decode('utf-8', 'ignore').splitlines():
            p = line.split()
            if p and p[0] == 'vertex':
                cur.append(tuple(float(x) for x in p[1:4]))
                if len(cur) == 3:
                    F.append((len(V), len(V) + 1, len(V) + 2))
                    V.extend(cur)
                    cur = []
    else:
        n, = struct.unpack('<I', data[80:84])
        for i in range(n):
            vals = struct.unpack_from('<12f', data, 84 + i * 50)
            F.append((len(V), len(V) + 1, len(V) + 2))
            V.extend([vals[3:6], vals[6:9], vals[9:12]])
    m = Mesh(V, F, material, os.path.splitext(os.path.basename(path))[0], smooth_angle=30).weld(1e-6)
    return Group(m, name=m.name)


def load_ply(path, material=None):
    data = open(path, 'rb').read()
    end = data.index(b'end_header') + len(b'end_header')
    while data[end:end + 1] in (b'\r', b'\n'):
        end += 1
    header = data[:end].decode('ascii', 'ignore').splitlines()
    fmt = 'ascii'
    elements = []
    for line in header:
        p = line.split()
        if not p:
            continue
        if p[0] == 'format':
            fmt = p[1]
        elif p[0] == 'element':
            elements.append([p[1], int(p[2]), []])
        elif p[0] == 'property':
            elements[-1][2].append(p[1:])
    tmap = {'char': 'b', 'uchar': 'B', 'short': 'h', 'ushort': 'H', 'int': 'i', 'uint': 'I', 'float': 'f',
            'double': 'd', 'int8': 'b', 'uint8': 'B', 'int16': 'h', 'uint16': 'H', 'int32': 'i', 'uint32': 'I',
            'float32': 'f', 'float64': 'd'}
    V, F, C = [], [], []
    if fmt == 'ascii':
        toks = data[end:].decode('ascii', 'ignore').split()
        pos = 0
        for name, cnt, props in elements:
            for _ in range(cnt):
                rec = {}
                for pr in props:
                    if pr[0] == 'list':
                        k = int(toks[pos]); pos += 1
                        rec[pr[-1]] = [int(float(x)) for x in toks[pos:pos + k]]; pos += k
                    else:
                        rec[pr[-1]] = float(toks[pos]); pos += 1
                (V if name == 'vertex' else F).append(rec)
    else:
        e = '<' if fmt == 'binary_little_endian' else '>'
        pos = end
        for name, cnt, props in elements:
            for _ in range(cnt):
                rec = {}
                for pr in props:
                    if pr[0] == 'list':
                        k, = struct.unpack_from(e + tmap[pr[1]], data, pos); pos += struct.calcsize(tmap[pr[1]])
                        f = e + '%d%s' % (k, tmap[pr[2]])
                        rec[pr[-1]] = list(struct.unpack_from(f, data, pos)); pos += struct.calcsize(f)
                    else:
                        f = e + tmap[pr[0]]
                        rec[pr[-1]], = struct.unpack_from(f, data, pos); pos += struct.calcsize(f)
                (V if name == 'vertex' else F).append(rec)
    verts = [(v['x'], v['y'], v['z']) for v in V]
    faces = [tuple(f.get('vertex_indices', f.get('vertex_index', []))) for f in F]
    mat = material
    if mat is None and V and 'red' in V[0]:
        avg = [sum(v[c] for v in V) / len(V) / 255.0 for c in ('red', 'green', 'blue')]
        mat = Material('ply_color', tuple(avg))
    m = Mesh(verts, [f for f in faces if len(f) >= 3], mat, os.path.splitext(os.path.basename(path))[0], smooth_angle=40)
    return Group(m, name=m.name)

# ----------------------------------------------------------------------------
# describe (for AI)
# ----------------------------------------------------------------------------


def describe(model, max_lines=80):
    """Text tree of the model: groups, parts, triangle counts, sizes, materials, textures, file meta."""
    lines = []
    meta = getattr(model, 'meta', None)
    if meta:
        lines.append('FILE %s  generator=%s' % (meta.get('source'), meta.get('generator')))
        if meta.get('animations'):
            lines.append('  animations in file: ' + ', '.join('%s(%d ch)' % (a['name'], a['channels']) for a in meta['animations']))
        if meta.get('skins'):
            lines.append('  skins (rigged): ' + ', '.join('%s(%d joints)' % (s['name'], s['joints']) for s in meta['skins']))
        if meta.get('extensions'):
            lines.append('  extensions: ' + ', '.join(meta['extensions']))
    lo, hi = model.bounds()
    sz = [hi[i] - lo[i] for i in range(3)]
    unit = ''
    if max(sz) > 300:
        unit = '  <- probably centimeters or millimeters: use .scale(0.01) or .fit(real_size)'
    elif 0 < max(sz) < 0.05:
        unit = '  <- tiny: maybe a different unit, use .fit(real_size)'
    lines.append('SIZE %.3f x %.3f x %.3f%s' % (sz[0], sz[1], sz[2], unit))
    count = [0]

    def walk(n, d):
        if count[0] >= max_lines:
            return
        count[0] += 1
        pad = '  ' * d
        if isinstance(n, Group):
            lines.append('%s[%s] %d parts, %d tris' % (pad, n.name or '-', len(n.parts()), n.tri_count()))
            for c in n.children:
                walk(c, d + 1)
        else:
            m = n.material
            ms = '-'
            if m is not None:
                ms = '%s #%02x%02x%02x' % ((m.name,) + tuple(int(x * 255) for x in m.color))
                if m.texture is not None:
                    ms += ' tex=%s(%dx%d)' % (m.texture.name, *m.texture.size)
                if m.normal_map is not None:
                    ms += ' normal'
            s = n.size()
            lines.append('%s%s  tris=%d size=(%.2f %.2f %.2f) uv=%s mat=%s' % (
                pad, n.name or 'part', n.tri_count(), s[0], s[1], s[2], 'yes' if n.uvs else 'auto', ms))
    walk(model, 0)
    if count[0] >= max_lines:
        lines.append('... (truncated)')
    return '\n'.join(lines)
