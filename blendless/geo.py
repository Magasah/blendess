"""Real-world locations from OpenStreetMap: buildings, roads, paths, parks, water, trees -> 3D scene.

    from blendless import geo
    lat, lon = geo.geocode("Dushanbe, Rudaki 57")           # or take coordinates from a map
    city = geo.city(lat, lon, radius=250, exclude=[(0, 0, 30)])   # keep a 30 m circle free for a hero model
    model = Group(city, my_monument)

Coordinates: origin = (lat, lon); +X = east, -Z = north (TOP view shows north up), meters, Y up.
Data (c) OpenStreetMap contributors, ODbL 1.0 - credit it in your game.
Network: Overpass API (fetch is cached in .osm_cache/), Nominatim for geocode().
"""
import hashlib
import json
import math
import os
import random
import urllib.parse
import urllib.request

from .core import Group, Mesh, Material, np
from .prims import extrude, box, cylinder, icosphere, cone

OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter',
            'https://overpass.private.coffee/api/interpreter']
UA = 'blendless-geo/0.2 (3D modeling library)'
ATTRIBUTION = 'Map data (c) OpenStreetMap contributors, ODbL'

ROAD_WIDTH = {'motorway': 16, 'trunk': 14, 'primary': 12, 'secondary': 10, 'tertiary': 8, 'residential': 6.5,
              'unclassified': 6, 'living_street': 5, 'service': 4, 'motorway_link': 7, 'trunk_link': 7,
              'primary_link': 7, 'secondary_link': 6, 'tertiary_link': 6, 'pedestrian': 6, 'footway': 2.5,
              'path': 2, 'cycleway': 2.5, 'steps': 2.5, 'track': 3, 'corridor': 2}
FOOT = {'footway', 'path', 'cycleway', 'steps', 'pedestrian', 'track', 'corridor', 'bridleway'}


def geocode(query):
    """Address / place name -> (lat, lon) via OpenStreetMap Nominatim."""
    url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode({'q': query, 'format': 'json', 'limit': 1})
    r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=30))
    if not r:
        raise ValueError('not found: %s' % query)
    return float(r[0]['lat']), float(r[0]['lon'])


def fetch_osm(lat, lon, radius=300, cache_dir='.osm_cache'):
    """Raw OSM elements around a point (cached)."""
    key = hashlib.md5(('%.6f,%.6f,%d' % (lat, lon, radius)).encode()).hexdigest()[:12]
    cp = os.path.join(cache_dir, 'osm_%s.json' % key)
    if cache_dir and os.path.exists(cp):
        return json.load(open(cp, encoding='utf-8'))
    q = ('[out:json][timeout:90];(way(around:{r},{la},{lo})["building"];relation(around:{r},{la},{lo})["building"];'
         'way(around:{r},{la},{lo})["building:part"];'
         'way(around:{r},{la},{lo})["highway"];way(around:{r},{la},{lo})["area:highway"];'
         'way(around:{r},{la},{lo})["landuse"];way(around:{r},{la},{lo})["leisure"];relation(around:{r},{la},{lo})["leisure"];'
         'way(around:{r},{la},{lo})["natural"];relation(around:{r},{la},{lo})["natural"="water"];'
         'way(around:{r},{la},{lo})["waterway"];way(around:{r},{la},{lo})["amenity"="fountain"];'
         'node(around:{r},{la},{lo})["natural"="tree"];way(around:{r},{la},{lo})["place"="square"];'
         'way(around:{r},{la},{lo})["amenity"="parking"];node(around:{r},{la},{lo})["amenity"="fountain"];'
         ');out body;>;out skel qt;').format(r=int(radius), la=lat, lo=lon)
    import time
    last = None
    d = None
    for attempt in range(4):
        for ep in OVERPASS:
            try:
                req = urllib.request.Request(ep, data=urllib.parse.urlencode({'data': q}).encode(), headers={'User-Agent': UA})
                raw = urllib.request.urlopen(req, timeout=150).read()
                d = json.loads(raw)
                break
            except Exception as e:  # busy server / HTML error page -> next mirror
                body = getattr(e, 'read', None)
                last = '%s %s' % (e, body()[:120] if body else '')
        if d is not None:
            break
        time.sleep(2 * 2 ** attempt)
    if d is None:
        raise RuntimeError('Overpass request failed (servers busy?): %s' % last)
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        json.dump(d, open(cp, 'w', encoding='utf-8'))
    return d


def to_xz(lat, lon, lat0, lon0):
    """lat/lon -> local meters (x east, z south)."""
    x = (lon - lon0) * 111320.0 * math.cos(math.radians(lat0))
    z = -(lat - lat0) * 110574.0
    return x, z


def _num(v, default=None):
    if v is None:
        return default
    try:
        return float(str(v).replace('m', '').replace(',', '.').split(';')[0].strip())
    except ValueError:
        return default


def _area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))


def _clean(pts):
    out = []
    for p in pts:
        if not out or (abs(p[0] - out[-1][0]) > 0.05 or abs(p[1] - out[-1][1]) > 0.05):
            out.append(p)
    if len(out) > 2 and abs(out[0][0] - out[-1][0]) < 0.05 and abs(out[0][1] - out[-1][1]) < 0.05:
        out.pop()
    return out


def _join_rings(ways):
    """Join open way segments (lists of points) into closed rings."""
    segs = [list(w) for w in ways if len(w) > 1]
    rings = []
    while segs:
        cur = segs.pop(0)
        changed = True
        while changed and cur[0] != cur[-1]:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == cur[-1]:
                    cur += s[1:]
                elif s[-1] == cur[-1]:
                    cur += s[::-1][1:]
                elif s[-1] == cur[0]:
                    cur = s[:-1] + cur
                elif s[0] == cur[0]:
                    cur = s[::-1][:-1] + cur
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        rings.append(cur)
    return rings


def _ribbon(pts, width, y, name=None, material=None):
    """Flat strip of `width` along a 2D polyline (x, z) at height y."""
    if len(pts) < 2:
        return None
    hw = width / 2
    left, right = [], []
    n = len(pts)
    for i in range(n):
        a = pts[max(0, i - 1)]
        b = pts[min(n - 1, i + 1)]
        dx, dz = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dx, dz) or 1.0
        nx, nz = -dz / l, dx / l
        scale = 1.0
        if 0 < i < n - 1:  # miter
            d1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
            l1 = math.hypot(*d1) or 1.0
            n1 = (-d1[1] / l1, d1[0] / l1)
            c = n1[0] * nx + n1[1] * nz
            scale = 1.0 / max(c, 0.5)
        p = pts[i]
        left.append((p[0] + nx * hw * scale, y, p[1] + nz * hw * scale))
        right.append((p[0] - nx * hw * scale, y, p[1] - nz * hw * scale))
    V = left + right
    F = []
    for i in range(n - 1):
        F.append((i, n + i, n + i + 1, i + 1))
    m = Mesh(V, F, material, name)
    # make faces point up
    from .core import face_normal
    if face_normal(V, F[0])[1] < 0:
        m = m.flip()
    return m


def _flat(poly, y, thick, material, name, holes=None):
    try:
        m = extrude(poly, thick, holes=holes, axis='y', material=material, name=name)
    except Exception:
        return None
    return m.move(0, y + thick / 2, 0)


def _clip_poly(pts, R):
    """Sutherland-Hodgman clip of a polygon to the square [-R, R]^2."""
    def clip(poly, inside, inter):
        out = []
        for i in range(len(poly)):
            a, b = poly[i - 1], poly[i]
            ia, ib = inside(a), inside(b)
            if ib:
                if not ia:
                    out.append(inter(a, b))
                out.append(b)
            elif ia:
                out.append(inter(a, b))
        return out
    poly = list(pts)
    for ax, sgn in ((0, 1), (0, -1), (1, 1), (1, -1)):
        if not poly:
            break
        def inside(p, ax=ax, sgn=sgn):
            return p[ax] * sgn <= R

        def inter(a, b, ax=ax, sgn=sgn):
            t = (sgn * R - a[ax]) / ((b[ax] - a[ax]) or 1e-12)
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        poly = clip(poly, inside, inter)
    return _clean(poly)


def _clip_line(pts, R):
    """Split/clip a polyline to the square [-R, R]^2 -> list of polylines."""
    def ins(p):
        return abs(p[0]) <= R and abs(p[1]) <= R

    def cut(a, b):  # point where segment a->b crosses the square boundary (a inside, b outside or reverse)
        lo, hi = 0.0, 1.0
        for _ in range(30):
            m = (lo + hi) / 2
            q = (a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m)
            if ins(q) == ins(a):
                lo = m
            else:
                hi = m
        return (a[0] + (b[0] - a[0]) * lo, a[1] + (b[1] - a[1]) * lo)
    out, cur = [], []
    for i, p in enumerate(pts):
        if ins(p):
            if not cur and i > 0:
                cur.append(cut(p, pts[i - 1]))
            cur.append(p)
        else:
            if cur:
                cur.append(cut(pts[i - 1], p))
                out.append(cur)
                cur = []
    if cur:
        out.append(cur)
    return [c for c in out if len(c) >= 2]


def _in_poly(x, z, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, z1 = poly[i]
        x2, z2 = poly[(i + 1) % n]
        if (z1 > z) != (z2 > z) and x < (x2 - x1) * (z - z1) / ((z2 - z1) or 1e-12) + x1:
            inside = not inside
    return inside


def _tree_proto(seed, mat_leaf, mat_bark, h=7.0):
    rnd = random.Random(seed)
    trunk = cylinder(0.18, h * 0.45, 7, r_top=0.12).drop(0).mat(mat_bark)
    crown = icosphere(h * 0.28, 1).scale(1, 1.15, 1).jitter(h * 0.03, seed).drop(h * 0.32).mat(mat_leaf)
    return Group(trunk, crown, name='tree')


def city(lat, lon, radius=250, data=None, trees=True, park_trees=0.004, exclude=None, detail=True,
         textures=True, default_height=10.0, clip=True, seed=0):
    """Build a 3D city block around (lat, lon) from OpenStreetMap.
    exclude: list of (x, z, r) circles where nothing is generated (place your own hero models there).
    park_trees: extra trees per m^2 scattered in parks/gardens (0 = only mapped trees).
    Returns Group(ground, landuse, water, roads, paths, buildings, trees) with .meta (attribution, counts)."""
    from . import texture as T
    d = data or fetch_osm(lat, lon, radius)
    nodes = {e['id']: (e['lat'], e['lon']) for e in d['elements'] if e['type'] == 'node' and 'lat' in e}
    ways = {e['id']: e for e in d['elements'] if e['type'] == 'way'}
    excl = exclude or []

    def P(nid):
        la, lo = nodes[nid]
        return to_xz(la, lo, lat, lon)

    def way_pts(w):
        return [P(n) for n in w.get('nodes', []) if n in nodes]

    def blocked(pts, hero=True):
        if clip and pts and all(abs(x) > radius or abs(z) > radius for x, z in pts) and not \
                (min(p[0] for p in pts) < -radius and max(p[0] for p in pts) > radius):
            pass
        if not hero:
            return False
        for (ex, ez, er) in excl:
            cx = sum(p[0] for p in pts) / len(pts)
            cz = sum(p[1] for p in pts) / len(pts)
            if math.hypot(cx - ex, cz - ez) < er:
                return True
        return False

    if textures and np is not None:
        m_asph = T.material(T.asphalt(), uv_scale=0.25, roughness=0.9, name='osm_asphalt')
        m_pave = T.material(T.paving('#c9c2b5'), uv_scale=0.5, roughness=0.85, name='osm_paving')
        m_grass = T.material(T.grass(), uv_scale=0.2, roughness=0.95, name='osm_grass')
        m_water = Material('osm_water', '#ffffff', 0.0, 0.08, texture=T.water(), uv_scale=0.1)
        m_ground = T.material(T.concrete('#b9b4a9'), uv_scale=0.1, roughness=0.95, name='osm_ground')
        facades = [T.material(T.facade(c, seed=i), uv_scale=1 / 12.8, roughness=0.85, name='osm_facade%d' % i, normal_strength=1.0)
                   for i, c in enumerate(('#e3dccd', '#d9cbb3', '#c9c3bb', '#e8e2d6', '#cdb9a0'))]
        m_roof = T.material(T.concrete('#8a8781'), uv_scale=0.2, name='osm_roof')
    else:
        m_asph = Material('osm_asphalt', '#45464a', roughness=0.9)
        m_pave = Material('osm_paving', '#c9c2b5', roughness=0.85)
        m_grass = Material('osm_grass', '#5d9a3c', roughness=0.95)
        m_water = Material('osm_water', '#3a7fb0', roughness=0.08)
        m_ground = Material('osm_ground', '#b9b4a9', roughness=0.95)
        facades = [Material('osm_facade%d' % i, c, roughness=0.85) for i, c in enumerate(('#e3dccd', '#d9cbb3', '#c9c3bb'))]
        m_roof = Material('osm_roof', '#8a8781')
    m_leaf = Material('osm_leaves', '#4a8a32', roughness=0.85)
    m_bark = Material('osm_bark', '#6b4a2f', roughness=0.95)

    G = {k: [] for k in ('landuse', 'water', 'roads', 'paths', 'buildings', 'trees')}
    green = []
    counts = {'buildings': 0, 'roads': 0, 'paths': 0, 'areas': 0, 'trees': 0}
    rnd = random.Random(seed)

    def add_area(pts, kind, name, holes=None):
        if clip:
            pts = _clip_poly(pts, radius)
            holes = [h for h in (_clip_poly(h, radius) for h in (holes or [])) if len(h) >= 3] or None
        if len(pts) < 3:
            return
        if kind == 'water':
            m = _flat(pts, 0.0, 0.06, m_water, name, holes)
            if m is not None:
                G['water'].append(m)
        elif kind == 'green':
            m = _flat(pts, 0.0, 0.04, m_grass, name, holes)
            if m is not None:
                G['landuse'].append(m)
                green.append(pts)
        elif kind == 'paved':
            m = _flat(pts, 0.0, 0.05, m_pave, name, holes)
            if m is not None:
                G['landuse'].append(m)
        counts['areas'] += 1

    GREEN = {'park', 'garden', 'grass', 'meadow', 'forest', 'wood', 'village_green', 'recreation_ground',
             'scrub', 'grassland', 'cemetery', 'pitch', 'playground', 'golf_course', 'orchard', 'flowerbed'}
    for w in ways.values():
        t = w.get('tags', {})
        if not t:
            continue
        pts = _clean(way_pts(w))
        closed = len(w.get('nodes', [])) > 3 and w['nodes'][0] == w['nodes'][-1]
        name = t.get('name:en') or t.get('name') or None
        if ('building' in t or 'building:part' in t) and closed:
            if len(pts) < 3 or blocked(pts) or (clip and any(abs(x) > radius or abs(z) > radius for x, z in pts)):
                continue
            h = _num(t.get('height'))
            lv = _num(t.get('building:levels'))
            if h is None:
                h = lv * 3.2 + 1.0 if lv else (default_height if t.get('building') not in ('house', 'garage', 'shed', 'kiosk') else 5.0)
            mh = _num(t.get('min_height'), 0.0) or ((_num(t.get('building:min_level'), 0) or 0) * 3.2)
            if h - mh < 0.5:
                continue
            fac = facades[w['id'] % len(facades)]
            if t.get('building:colour') and not textures:
                fac = Material('c', t['building:colour'])
            try:
                body = extrude(pts, h - mh, axis='y', name=name or 'building%d' % w['id']).drop(mh).mat(fac)
            except Exception:
                continue
            G['buildings'].append(body)
            counts['buildings'] += 1
        elif 'highway' in t and not closed or ('highway' in t and t.get('area') != 'yes'):
            hw = t['highway']
            if hw in ('proposed', 'construction', 'platform', 'bus_stop', 'elevator'):
                continue
            if len(pts) < 2:
                continue
            width = _num(t.get('width')) or ROAD_WIDTH.get(hw, 5)
            if not _num(t.get('width')) and t.get('lanes') and hw not in FOOT:
                width = max(width, _num(t['lanes'], 2) * 3.3)
            foot = hw in FOOT
            for seg in (_clip_line(pts, radius) if clip else [pts]):
                r = _ribbon(seg, width, 0.07 if foot else 0.09, name or hw, m_pave if foot else m_asph)
                if r is not None:
                    G['paths' if foot else 'roads'].append(r)
                    counts['paths' if foot else 'roads'] += 1
        elif closed and (t.get('area') == 'yes' and 'highway' in t or 'area:highway' in t or t.get('place') == 'square'
                         or t.get('amenity') == 'parking'):
            add_area(pts, 'paved', name)
        elif closed and (t.get('natural') == 'water' or t.get('amenity') == 'fountain' or 'water' in t
                         or t.get('leisure') == 'swimming_pool'):
            add_area(pts, 'water', name)
        elif closed and (t.get('leisure') in GREEN or t.get('landuse') in GREEN or t.get('natural') in GREEN):
            add_area(pts, 'green', name)
        elif t.get('natural') == 'tree_row' and trees:
            for i in range(len(pts) - 1):
                L = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                for k in range(max(1, int(L / 7))):
                    f = k / max(1, int(L / 7))
                    G['trees'].append(((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f)))
        elif 'waterway' in t and not closed and len(pts) >= 2:
            for seg in (_clip_line(pts, radius) if clip else [pts]):
                r = _ribbon(seg, _num(t.get('width')) or (8 if t['waterway'] == 'river' else 3), 0.03, name, m_water)
                if r is not None:
                    G['water'].append(r)
    # multipolygon relations (buildings with courtyards, parks, water)
    for e in d['elements']:
        if e['type'] != 'relation':
            continue
        t = e.get('tags', {})
        outer = [way_pts(ways[m['ref']]) for m in e.get('members', []) if m['type'] == 'way' and m['role'] == 'outer' and m['ref'] in ways]
        inner = [way_pts(ways[m['ref']]) for m in e.get('members', []) if m['type'] == 'way' and m['role'] == 'inner' and m['ref'] in ways]
        for ring in _join_rings(outer):
            ring = _clean(ring)
            holes = [_clean(h) for h in _join_rings(inner)]
            holes = [h for h in holes if len(h) >= 3 and _in_poly(h[0][0], h[0][1], ring)]
            if len(ring) < 3:
                continue
            if 'building' in t:
                if blocked(ring) or (clip and any(abs(x) > radius or abs(z) > radius for x, z in ring)):
                    continue
                h = _num(t.get('height')) or ((_num(t.get('building:levels')) or 3) * 3.2 + 1)
                try:
                    G['buildings'].append(extrude(ring, h, holes=holes or None, axis='y', name=t.get('name') or 'building').drop(0)
                                          .mat(facades[e['id'] % len(facades)]))
                    counts['buildings'] += 1
                except Exception:
                    pass
            elif t.get('natural') == 'water':
                add_area(ring, 'water', t.get('name'), holes or None)
            elif t.get('leisure') in GREEN or t.get('landuse') in GREEN:
                add_area(ring, 'green', t.get('name'), holes or None)
    # trees
    tree_pts = []
    if trees:
        for e in d['elements']:
            if e['type'] == 'node' and e.get('tags', {}).get('natural') == 'tree':
                tree_pts.append(to_xz(e['lat'], e['lon'], lat, lon))
        tree_pts += [p for p in G['trees'] if isinstance(p, tuple)]
        if park_trees > 0:
            for poly in green:
                xs, zs = [p[0] for p in poly], [p[1] for p in poly]
                area = abs(_area(poly))
                for _ in range(int(area * park_trees)):
                    x, z = rnd.uniform(min(xs), max(xs)), rnd.uniform(min(zs), max(zs))
                    if _in_poly(x, z, poly):
                        tree_pts.append((x, z))
    protos = [_tree_proto(i, m_leaf, m_bark, h) for i, h in enumerate((6.0, 7.5, 9.0))]
    tree_objs = []
    for i, (x, z) in enumerate(tree_pts):
        if abs(x) > radius or abs(z) > radius or any(math.hypot(x - ex, z - ez) < er for ex, ez, er in excl):
            continue
        tree_objs.append(protos[i % 3].rotate(0, (i * 47) % 360, 0).move(x, 0, z))
    counts['trees'] = len(tree_objs)
    ground = box(radius * 2, 0.2, radius * 2).drop(-0.2).mat(m_ground).named('ground')
    out = Group(ground, Group(*G['landuse'], name='landuse'), Group(*G['water'], name='water'),
                Group(*G['roads'], name='roads'), Group(*G['paths'], name='paths'),
                Group(*G['buildings'], name='buildings'), Group(*tree_objs, name='trees'),
                name='osm_%.5f_%.5f' % (lat, lon))
    out.meta = {'attribution': ATTRIBUTION, 'center': (lat, lon), 'radius': radius, 'counts': counts}
    return out
