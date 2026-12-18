import json, struct, sys
import numpy as np
def check(path):
    b = open(path,'rb').read()
    magic, ver, total = struct.unpack('<III', b[:12]); assert magic == 0x46546C67 and ver == 2 and total == len(b)
    jl, jt = struct.unpack('<II', b[12:20]); assert jt == 0x4E4F534A and jl % 4 == 0
    g = json.loads(b[20:20+jl])
    bl, bt = struct.unpack('<II', b[20+jl:28+jl]); assert bt == 0x004E4942
    binc = b[28+jl:28+jl+bl]; assert len(binc) == g['buffers'][0]['byteLength']
    for v in g['bufferViews']:
        assert v['byteOffset'] % 4 == 0 and v['byteOffset'] + v['byteLength'] <= bl
    for m in g['meshes']:
        for p in m['primitives']:
            pa = g['accessors'][p['attributes']['POSITION']]; na = g['accessors'][p['attributes']['NORMAL']]
            ia = g['accessors'][p['indices']]
            assert pa['count'] == na['count'] and 'min' in pa and 'max' in pa
            v = g['bufferViews'][ia['bufferView']]
            idx = np.frombuffer(binc[v['byteOffset']:v['byteOffset']+v['byteLength']], '<u4')
            assert len(idx) == ia['count'] and len(idx) % 3 == 0 and idx.max() < pa['count']
            nv = g['bufferViews'][na['bufferView']]
            n = np.frombuffer(binc[nv['byteOffset']:nv['byteOffset']+nv['byteLength']], '<f4').reshape(-1,3)
            l = np.linalg.norm(n, axis=1); assert np.all(np.abs(l-1) < 1e-3), (m['name'], l.min(), l.max())
            pv = g['bufferViews'][pa['bufferView']]
            P = np.frombuffer(binc[pv['byteOffset']:pv['byteOffset']+pv['byteLength']], '<f4').reshape(-1,3)
            assert np.allclose(P.min(0), pa['min'], atol=1e-5) and np.allclose(P.max(0), pa['max'], atol=1e-5)
            assert 0 <= p['material'] < len(g['materials'])
    print('OK', path, len(g['meshes']), 'meshes', len(g['materials']), 'materials', len(b)//1024, 'KB')
for p in sys.argv[1:]: check(p)
