"""Export: GLB (glTF 2.0 binary, with textures, normal maps, hierarchy and animations), OBJ+MTL(+PNG), STL,
plus export_game() presets for Unity / Godot / Unreal / web (LODs + colliders + manifest).

GLB is the best target: one file, PBR materials, opens in Blender, Unity (glTFast), Unreal, Godot,
three.js, <model-viewer>, Windows 3D Viewer.
"""
import json
import math
import os
import struct

from .core import Mesh, Group, Material, triangulate_faces, corner_normals, srgb_to_linear, np


def _flatten(node):
    """-> list of (path_name, Mesh) with transforms already baked."""
    out = []

    def walk(n, prefix):
        nm = n.name or ''
        if isinstance(n, Group):
            for c in n.children:
                walk(c, (prefix + '/' + nm) if nm else prefix)
        else:
            out.append(((prefix + '/' + (nm or 'part')).strip('/'), n))
    walk(node, '')
    return out


def _needs_uv(mesh):
    m = mesh.material
    return mesh.uvs is not None or (m is not None and (m.texture is not None or m.normal_map is not None))


def _render_arrays(mesh, offset=(0.0, 0.0, 0.0), with_uv=False):
    """Split to unique (vertex, normal[, uv]) -> (pos, nrm, uv or None, idx) lists."""
    if np is not None:
        from .core import tri_normals_np
        tris, cn, uv = tri_normals_np(mesh, with_uv=True) if with_uv else tri_normals_np(mesh) + (None,)
        V = np.asarray(mesh.verts, dtype=np.float64).reshape(-1, 3) - np.asarray(offset)
        cv = tris.reshape(-1)
        cols = [cv[:, None].astype(np.float64), np.round(cn.reshape(-1, 3), 4)]
        if uv is not None:
            cols.append(np.round(uv.reshape(-1, 2), 5))
        key = np.concatenate(cols, axis=1)
        uniq, inv = np.unique(key, axis=0, return_inverse=True)
        pos = V[uniq[:, 0].astype(np.int64)]
        return (pos.tolist(), uniq[:, 1:4].tolist(), uniq[:, 4:6].tolist() if uv is not None else None,
                inv.reshape(-1).tolist())
    from .core import triangulate_corners
    from .texture import box_uv_for_face
    fi, loc = triangulate_corners(mesh.verts, mesh.faces)
    tris = [tuple(mesh.faces[f][c] for c in t) for f, t in zip(fi, loc)]
    cn = corner_normals(mesh, tris)
    sc = mesh.material.uv_scale if mesh.material is not None else 1.0
    pos, nrm, uvs, idx = [], [], [], []
    table = {}
    for k, (t, ns) in enumerate(zip(tris, cn)):
        if with_uv:
            if mesh.uvs is not None:
                tuv = [mesh.uvs[fi[k]][c] for c in loc[k]]
            else:
                tuv = box_uv_for_face(mesh.verts, t, sc)
        for j, (vi, n) in enumerate(zip(t, ns)):
            uvv = tuple(round(x, 5) for x in tuv[j]) if with_uv else ()
            key = (vi, round(n[0], 4), round(n[1], 4), round(n[2], 4)) + uvv
            q = table.get(key)
            if q is None:
                q = len(pos)
                table[key] = q
                p = mesh.verts[vi]
                pos.append((p[0] - offset[0], p[1] - offset[1], p[2] - offset[2]))
                nrm.append(n)
                uvs.append(uvv)
            idx.append(q)
    return pos, nrm, (uvs if with_uv else None), idx


def save(node, path, **kw):
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.glb', '.gltf'):
        return save_glb(node, path, **kw)
    if ext == '.obj':
        return save_obj(node, path, **kw)
    if ext == '.stl':
        return save_stl(node, path, **kw)
    raise ValueError('unknown format %r (use .glb, .obj or .stl)' % ext)

# ----------------------------------------------------------------------------
# GLB
# ----------------------------------------------------------------------------


def _pack_f32(vals):
    if np is not None:
        return np.asarray(vals, dtype='<f4').tobytes()
    return struct.pack('<%df' % len(vals), *vals)


def save_glb(node, path, name='model', bake_animation=False):
    """Write GLB. Hierarchy (Groups) becomes glTF nodes; .animate() clips become glTF animations."""
    from .anim import euler_to_quat, has_anim
    if isinstance(node, Mesh):
        node = Group(node, name=node.name or name)
    bin_ = bytearray()
    accessors, views, meshes, nodes, materials = [], [], [], [], []
    images, textures = [], []
    mat_index, tex_index = {}, {}
    ext_used = set()

    def add_view(data, target=None):
        while len(bin_) % 4:
            bin_.append(0)
        off = len(bin_)
        bin_.extend(data)
        v = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if target:
            v['target'] = target
        views.append(v)
        return len(views) - 1

    def add_acc(data, ctype, count, typ, mn=None, mx=None, target=34962):
        a = {'bufferView': add_view(data, target), 'componentType': ctype, 'count': count, 'type': typ}
        if mn is not None:
            a['min'], a['max'] = mn, mx
        accessors.append(a)
        return len(accessors) - 1

    def tex_id(t):
        if id(t) in tex_index:
            return tex_index[id(t)]
        bv = add_view(t.png())
        images.append({'name': t.name, 'mimeType': 'image/png', 'bufferView': bv})
        textures.append({'source': len(images) - 1, 'sampler': 0, 'name': t.name})
        tex_index[id(t)] = len(textures) - 1
        return tex_index[id(t)]

    def mat_id(m):
        if m is None:
            m = Material('default', '#cccccc')
        if id(m) in mat_index:
            return mat_index[id(m)]
        lin = srgb_to_linear(m.color)
        pbr = {'baseColorFactor': [lin[0], lin[1], lin[2], m.opacity],
               'metallicFactor': m.metallic, 'roughnessFactor': m.roughness}
        if m.texture is not None:
            pbr['baseColorTexture'] = {'index': tex_id(m.texture)}
        d = {'name': m.name, 'pbrMetallicRoughness': pbr}
        if m.normal_map is not None:
            d['normalTexture'] = {'index': tex_id(m.normal_map), 'scale': m.normal_strength}
        if m.opacity < 1.0:
            d['alphaMode'] = 'BLEND'
        if m.double_sided:
            d['doubleSided'] = True
        if m.emissive is not None:
            e = srgb_to_linear(m.emissive)
            s = m.emissive_strength
            mx = max(e) * s
            if mx > 1.0:
                d['extensions'] = {'KHR_materials_emissive_strength': {'emissiveStrength': mx}}
                d['emissiveFactor'] = [c * s / mx for c in e]
                ext_used.add('KHR_materials_emissive_strength')
            else:
                d['emissiveFactor'] = [c * s for c in e]
        materials.append(d)
        mat_index[id(m)] = len(materials) - 1
        return mat_index[id(m)]

    def mesh_node(m, pname, origin):
        if not m.faces:
            return None
        wuv = _needs_uv(m)
        pos, nrm, uv, idx = _render_arrays(m, origin, wuv)
        if not idx:
            return None
        lo = [min(p[i] for p in pos) for i in range(3)]
        hi = [max(p[i] for p in pos) for i in range(3)]
        attrs = {'POSITION': add_acc(_pack_f32([c for p in pos for c in p]), 5126, len(pos), 'VEC3', lo, hi),
                 'NORMAL': add_acc(_pack_f32([c for p in nrm for c in p]), 5126, len(nrm), 'VEC3')}
        if uv is not None:
            attrs['TEXCOORD_0'] = add_acc(_pack_f32([c for u in uv for c in (u[0], 1.0 - u[1])]), 5126, len(uv), 'VEC2')
        ia = add_acc(struct.pack('<%dI' % len(idx), *idx), 5125, len(idx), 'SCALAR', target=34963)
        meshes.append({'name': pname, 'primitives': [{'attributes': attrs, 'indices': ia, 'material': mat_id(m.material)}]})
        nodes.append({'name': pname, 'mesh': len(meshes) - 1})
        return len(nodes) - 1

    anim_channels = []   # (node index, Anim, parent origin)
    counter = [0]

    def build(n, origin, path_name):
        """Returns node index. origin = world position of the parent node's frame."""
        counter[0] += 1
        nm = n.name or ('part%d' % counter[0] if isinstance(n, Mesh) else 'group%d' % counter[0])
        my_origin = origin
        if n.anim is not None and not bake_animation:
            my_origin = n.anim.pivot
        if isinstance(n, Mesh):
            if my_origin is origin:
                return mesh_node(n, nm, origin)
            # animated mesh: wrapper node carries the animation
            child = mesh_node(n, nm + '_mesh', my_origin)
            nodes.append({'name': nm, 'children': [child] if child is not None else []})
            idx = len(nodes) - 1
        else:
            kids = [build(c, my_origin, nm) for c in n.children]
            nodes.append({'name': nm, 'children': [k for k in kids if k is not None]})
            idx = len(nodes) - 1
            if not nodes[idx]['children']:
                del nodes[idx]['children']
        if my_origin is not origin:
            t = [my_origin[i] - origin[i] for i in range(3)]
            nodes[idx]['translation'] = t
            anim_channels.append((idx, n.anim, t))
        return idx

    root = build(node, (0.0, 0.0, 0.0), '')
    gltf = {'asset': {'version': '2.0', 'generator': 'blendless'},
            'scene': 0, 'scenes': [{'name': name, 'nodes': [root]}],
            'nodes': nodes, 'meshes': meshes, 'materials': materials, 'accessors': accessors,
            'bufferViews': views, 'buffers': [{'byteLength': 0}]}
    if anim_channels:
        samplers, channels = [], []
        dmax = max(an.duration for _, an, _ in anim_channels)
        for ni, an, base in anim_channels:
            keys = list(an.keys)
            if an.loop and an.duration > 0 and an.duration < dmax - 1e-6:
                # repeat shorter looping clips so everything loops together in one take
                reps = int(math.ceil(dmax / an.duration - 1e-9))
                keys = [(k[0] + r * an.duration,) + tuple(k[1:]) for r in range(reps) for k in an.keys
                        if not (r > 0 and k[0] == 0.0)]
                keys = [k for k in keys if k[0] <= dmax + 1e-9]
            an = type(an)(an.pivot, dmax, an.loop, keys, an.name)
            times = [k[0] for k in an.keys]
            tin = add_acc(_pack_f32(times), 5126, len(times), 'SCALAR', [min(times)], [max(times)], target=None)
            tr = [c for k in an.keys for c in (base[0] + k[1][0], base[1] + k[1][1], base[2] + k[1][2])]
            rq = [c for k in an.keys for c in euler_to_quat(*k[2])]
            sc = [c for k in an.keys for c in k[3]]
            for tpath, data, typ in (('translation', tr, 'VEC3'), ('rotation', rq, 'VEC4'), ('scale', sc, 'VEC3')):
                out = add_acc(_pack_f32(data), 5126, len(times), typ, target=None)
                samplers.append({'input': tin, 'output': out, 'interpolation': 'LINEAR'})
                channels.append({'sampler': len(samplers) - 1, 'target': {'node': ni, 'path': tpath}})
        gltf['animations'] = [{'name': 'Take', 'samplers': samplers, 'channels': channels}]
    if images:
        gltf['images'] = images
        gltf['textures'] = textures
        gltf['samplers'] = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}]
    if ext_used:
        gltf['extensionsUsed'] = sorted(ext_used)
    while len(bin_) % 4:
        bin_.append(0)
    gltf['buffers'][0]['byteLength'] = len(bin_)
    js = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    while len(js) % 4:
        js += b' '
    total = 12 + 8 + len(js) + 8 + len(bin_)
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(struct.pack('<III', 0x46546C67, 2, total))
        fh.write(struct.pack('<II', len(js), 0x4E4F534A))
        fh.write(js)
        fh.write(struct.pack('<II', len(bin_), 0x004E4942))
        fh.write(bin_)
    return path

# ----------------------------------------------------------------------------
# OBJ / STL
# ----------------------------------------------------------------------------


def save_obj(node, path):
    """OBJ + MTL (+ PNG textures next to it). Imports natively in Unity, Unreal, Blender, Maya..."""
    if isinstance(node, Mesh):
        node = Group(node)
    parts = _flatten(node)
    base = os.path.splitext(path)[0]
    mtl_path = base + '.mtl'
    mats = {}
    lines = ['# blendless', 'mtllib %s' % os.path.basename(mtl_path)]
    voff, toff, noff = 1, 1, 1
    for pname, m in parts:
        mat = m.material or Material('default', '#cccccc')
        mats[mat.name] = mat
        wuv = _needs_uv(m)
        pos, nrm, uv, idx = _render_arrays(m, (0, 0, 0), wuv)
        lines.append('o %s' % pname.replace(' ', '_'))
        lines.append('usemtl %s' % mat.name)
        lines.extend('v %.6f %.6f %.6f' % tuple(p) for p in pos)
        lines.extend('vn %.4f %.4f %.4f' % tuple(n) for n in nrm)
        if uv is not None:
            lines.extend('vt %.5f %.5f' % (u[0], u[1]) for u in uv)
        for k in range(0, len(idx), 3):
            a, b, c = idx[k] + voff, idx[k + 1] + voff, idx[k + 2] + voff
            if uv is not None:
                lines.append('f %d/%d/%d %d/%d/%d %d/%d/%d' % (a, a, a, b, b, b, c, c, c))
            else:
                lines.append('f %d//%d %d//%d %d//%d' % (a, a, b, b, c, c))
        voff += len(pos)
    with open(path, 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    ml = []
    for mat in mats.values():
        ml += ['newmtl %s' % mat.name, 'Kd %.4f %.4f %.4f' % mat.color, 'Ns %d' % int((1 - mat.roughness) * 200),
               'd %.3f' % mat.opacity]
        if mat.texture is not None:
            fn = os.path.basename(base) + '_' + mat.texture.name + '.png'
            mat.texture.save(os.path.join(os.path.dirname(os.path.abspath(path)), fn))
            ml.append('map_Kd %s' % fn)
        if mat.normal_map is not None:
            fn = os.path.basename(base) + '_' + mat.normal_map.name + '.png'
            mat.normal_map.save(os.path.join(os.path.dirname(os.path.abspath(path)), fn))
            ml.append('norm %s' % fn)
            ml.append('map_Bump %s' % fn)
        ml.append('')
    with open(mtl_path, 'w') as fh:
        fh.write('\n'.join(ml))
    return path


def save_stl(node, path):
    """Binary STL of everything (for 3D printing)."""
    from .core import face_normal, v_norm
    tris = []
    for m in node.parts():
        V = m.verts
        for t in triangulate_faces(V, m.faces):
            tris.append((v_norm(face_normal(V, t)), V[t[0]], V[t[1]], V[t[2]]))
    with open(path, 'wb') as fh:
        fh.write(b'blendless STL'.ljust(80, b' '))
        fh.write(struct.pack('<I', len(tris)))
        for n, a, b, c in tris:
            fh.write(struct.pack('<12fH', *n, *a, *b, *c, 0))
    return path


def load_obj(path, material=None):
    from .io import load_obj as _l
    return _l(path, material)

# ----------------------------------------------------------------------------
# game engine export
# ----------------------------------------------------------------------------

ENGINE_NOTES = {
    'unity': 'Unity: install package com.unity.cloud.gltfast (Package Manager > Add by name) and drop the .glb '
             'into Assets, or use the .obj (imports natively). Unity uses meters and Y-up like blendless; '
             'it faces +Z forward like us. Add a LOD Group and assign the _LOD files; use *_collider as MeshCollider.',
    'godot': 'Godot 4: drop the .glb into the project (native). Nodes ending in "-col" become static collision; '
             'Godot auto-generates mesh LODs on import.',
    'unreal': 'Unreal 5: File > Import > .glb (Interchange). Unreal is centimeters/Z-up: the importer converts. '
              'Use the _LOD files as LODs in the Static Mesh editor; *_collider as custom collision (UCX_).',
    'web': 'three.js / Babylon / <model-viewer>: use the .glb directly. Keep under ~5 MB / 100k tris.',
}


def export_game(model, out_dir, name='asset', lods=(1.0, 0.5, 0.2), collider='boxes', pivot='bottom',
                engine='unity', max_tris=None, obj=False, merge=True):
    """One call -> engine-ready files:
        <name>.glb                       full model (+ "<name>-col" collision node for Godot)
        <name>_LOD0.glb ... _LODn.glb    reduced versions (lods = ratios)
        <name>_collider.glb              simple collision geometry
        <name>.json                      manifest: size, tris per LOD, materials, animations, engine notes
    pivot='bottom' puts the origin at the bottom-center (what engines expect for props/buildings)."""
    from .lod import simplify, collider as make_col
    from .anim import has_anim, max_duration
    os.makedirs(out_dir, exist_ok=True)
    m = model
    if pivot == 'bottom':
        lo, hi = m.bounds()
        m = m.move(-(lo[0] + hi[0]) / 2, -lo[1], -(lo[2] + hi[2]) / 2)
    elif pivot == 'center':
        m = m.at(0, 0, 0)
    if max_tris:
        tc = sum(p.tri_count() for p in m.parts())
        if tc > max_tris:
            m = simplify(m, target_tris=max_tris)
    files = []
    col = make_col(m, collider) if collider else None
    if col is not None and isinstance(col, Group):
        col = Group(col.merged(), name='collider')
    if merge and not has_anim(m) and isinstance(m, Group):
        m = m.merge_by_material(name)      # one mesh per material = few draw calls
    full = Group(m, col.named(name + '-col'), name=name) if col is not None and engine == 'godot' else m
    files.append(save_glb(full, os.path.join(out_dir, name + '.glb'), name=name))
    lod_info = []
    for i, r in enumerate(lods):
        mm = m if r >= 0.999 else simplify(m, r)
        p = save_glb(mm, os.path.join(out_dir, '%s_LOD%d.glb' % (name, i)), name=name)
        files.append(p)
        lod_info.append({'lod': i, 'ratio': r, 'tris': sum(x.tri_count() for x in mm.parts()), 'file': os.path.basename(p)})
    if col is not None:
        files.append(save_glb(col, os.path.join(out_dir, name + '_collider.glb'), name=name + '_collider'))
    if obj:
        files.append(save_obj(m, os.path.join(out_dir, name + '.obj')))
    lo, hi = m.bounds()
    mats = sorted({(p.material.name if p.material else 'default') for p in m.parts()})
    texs = sorted({t.name for p in m.parts() if p.material for t in (p.material.texture, p.material.normal_map) if t})
    manifest = {'name': name, 'units': 'meters', 'up': '+Y', 'forward': '+Z',
                'size': [round(hi[i] - lo[i], 4) for i in range(3)], 'pivot': pivot,
                'parts': len(m.parts()), 'merged_by_material': bool(merge and not has_anim(m)), 'lods': lod_info, 'collider': collider, 'materials': mats, 'textures': texs,
                'animated': has_anim(m), 'animation_seconds': max_duration(m),
                'files': [os.path.basename(f) for f in files], 'engine': engine,
                'how_to_import': ENGINE_NOTES.get(engine, '')}
    mp = os.path.join(out_dir, name + '.json')
    with open(mp, 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
    files.append(mp)
    return files
