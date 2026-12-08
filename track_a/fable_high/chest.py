# Sunken pirate treasure chest - procedural game asset.
# Run: /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P chest.py
# Builds everything from an empty file, exports chest.glb and renders preview.png.
import bpy, bmesh, math, random, os
import numpy as np
from math import sin, cos, pi, radians
from mathutils import Vector, Matrix
from mathutils import geometry as mgeo

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 11
rng = random.Random(SEED)
nrng = np.random.default_rng(SEED)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ----------------------------------------------------------------- dimensions
W, D, H = 1.0, 0.70, 0.60          # chest body outer size (x, y, z)
BZ = 0.045                         # body bottom (slightly sunk into the sand)
TOP = BZ + H
T = 0.045                          # wall thickness
FY = -D / 2                        # front face y
HB = 0.075                         # iron band height
P_BAND, P_POST, P_STRAP, P_BRK = 0.016, 0.012, 0.022, 0.027   # protrusions
STRAP_X, STRAP_W = 0.21, 0.09
BRK = 0.125                        # corner bracket size
# lid (local coords: hinge axis = origin, lid spans y<0, z>0 when closed)
HOFF = 0.016
HINGE = Vector((0.0, D / 2 + HOFF, TOP + 0.010))
R = D / 2
HR = 0.05                          # straight rim below the half cylinder
TL = 0.04
YB, YF = -HOFF, -D - HOFF
YC = (YB + YF) / 2
NPL = 8                            # lid planks around the dome
LID_OPEN = radians(45)
# sand
SAX, SAY, SHM = 0.86, 0.70, 0.07
NB = 8                             # plank bands in the wood texture
US = 1.0                           # wood u scale (tiles per metre)


# ------------------------------------------------------------------ textures
def fbm(size, fy, fx, octaves, pers=0.5):
    h = w = size
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        gy, gx = min(fy * 2 ** o, h), min(fx * 2 ** o, w)
        g = nrng.random((gy, gx)).astype(np.float32)
        ys, xs = np.arange(h) * gy / h, np.arange(w) * gx / w
        y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
        ty, tx = ys - y0, xs - x0
        ty, tx = ty * ty * (3 - 2 * ty), tx * tx * (3 - 2 * tx)
        y1, x1 = (y0 + 1) % gy, (x0 + 1) % gx
        a, b, c, d = g[y0][:, x0], g[y0][:, x1], g[y1][:, x0], g[y1][:, x1]
        n = (a * (1 - tx) + b * tx) * (1 - ty)[:, None] + (c * (1 - tx) + d * tx) * ty[:, None]
        out += amp * n
        tot += amp
        amp *= pers
    return out / tot


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lerp3(c0, c1, t):
    return np.asarray(c0, np.float32)[None, None, :] * (1 - t[..., None]) + \
        np.asarray(c1, np.float32)[None, None, :] * t[..., None]


def normal_from_height(hgt, strength):
    dx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * strength
    dy = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(hgt)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def make_image(name, arr, noncolor=False):
    h, w, _ = arr.shape
    img = bpy.data.images.new(name, w, h, alpha=False)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(arr, 0, 1)
    img.pixels.foreach_set(rgba.ravel())
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    img.pack()
    return img


def tex_wood():
    S = 512
    bh = S // NB
    grain = fbm(S, 26, 2, 4, 0.55)
    broad = fbm(S, 10, 2, 3)
    blot = fbm(S, 6, 6, 4)
    fine = fbm(S, 128, 8, 2)
    t = np.clip(0.5 * grain + 0.35 * broad + 0.15 * fine, 0, 1)
    t = sstep(0.22, 0.80, t)
    col = lerp3((0.240, 0.295, 0.300), (0.500, 0.565, 0.530), t)
    # pale weathered streaks
    pale = sstep(0.62, 0.8, broad * 0.6 + grain * 0.4)
    col = col * (1 - 0.35 * pale[..., None]) + np.array((0.58, 0.62, 0.55), np.float32) * 0.35 * pale[..., None]
    rows = np.arange(S)
    band = rows // bh
    vin = rows % bh
    edge = np.clip(np.minimum(vin, bh - 1 - vin) / 5.0, 0, 1)
    tone = np.array([1.0, 0.9, 1.08, 0.95, 1.04, 0.88, 0.97, 0.92], np.float32)
    hue = np.array([(1, 1, 1), (0.97, 1, 1.03), (1.03, 1, 0.97), (1, 1.02, 1.02),
                    (0.98, 1, 1), (1, 1.03, 0.98), (1, 1.02, 0.97), (0.98, 1.03, 0.98)], np.float32)
    col = col * tone[band][:, None, None] * hue[band][:, None, :]
    # algae tint in the mossy bands (5, 6, 7)
    moss_amt = np.array([0, 0, 0, 0, 0, 0.55, 0.8, 1.0], np.float32)[band][:, None]
    moss = sstep(0.47, 0.62, blot) * moss_amt
    green = lerp3((0.24, 0.32, 0.11), (0.40, 0.48, 0.18), grain)
    col = col * (1 - 0.75 * moss[..., None]) + green * 0.75 * moss[..., None]
    hgt = 0.55 * grain + 0.3 * broad + 0.15 * fine
    # cracks
    for _ in range(26):
        y = int(nrng.integers(0, S))
        if min(y % bh, bh - 1 - y % bh) < 8:
            continue
        x0, ln = int(nrng.integers(0, S)), int(nrng.integers(40, 170))
        xs = (x0 + np.arange(ln)) % S
        prof = np.sin(np.linspace(0, pi, ln)) ** 0.5
        for dy, k in ((0, 0.55), (1, 0.3)):
            col[(y + dy) % S, xs] *= (1 - k * prof)[:, None]
            hgt[(y + dy) % S, xs] -= 0.5 * k * prof
    col *= (0.42 + 0.58 * edge)[:, None, None]
    hgt = hgt * edge[:, None] - (1 - edge[:, None]) * 0.25
    return make_image("WoodColor", col), make_image("WoodNormal", normal_from_height(hgt, 2.2), True)


def tex_metal():
    S = 256
    n1, n2, n3 = fbm(S, 5, 5, 4), fbm(S, 9, 9, 3), fbm(S, 32, 32, 2)
    iron = lerp3((0.36, 0.37, 0.39), (0.60, 0.61, 0.63), sstep(0.25, 0.75, n2 * 0.7 + n3 * 0.3))
    rust = sstep(0.52, 0.68, n1)
    rcol = lerp3((0.42, 0.26, 0.16), (0.56, 0.37, 0.22), n3)
    iron = iron * (1 - 0.75 * rust[..., None]) + rcol * 0.75 * rust[..., None]
    m1, m2 = fbm(S, 5, 5, 4), fbm(S, 10, 10, 3)
    brass = lerp3((0.56, 0.42, 0.17), (0.80, 0.64, 0.30), sstep(0.25, 0.75, m2 * 0.6 + n3 * 0.4))
    pat = sstep(0.55, 0.72, m1)
    pcol = lerp3((0.40, 0.33, 0.17), (0.42, 0.45, 0.26), n2)
    brass = brass * (1 - 0.7 * pat[..., None]) + pcol * 0.7 * pat[..., None]
    hgt = fbm(S, 7, 7, 2) * 0.8 + n3 * 0.2
    return (make_image("IronColor", iron), make_image("BrassColor", brass),
            make_image("MetalNormal", normal_from_height(hgt, 2.5), True))


def tex_sand():
    S = 256
    n1, n2 = fbm(S, 6, 6, 4), fbm(S, 64, 64, 2)
    col = lerp3((0.78, 0.66, 0.46), (0.93, 0.82, 0.62), np.clip(0.6 * n1 + 0.4 * n2, 0, 1))
    speck = (nrng.random((S, S)) > 0.985).astype(np.float32)
    col = col * (1 - 0.25 * speck[..., None])
    hgt = 0.5 * n1 + 0.5 * n2
    return make_image("SandColor", col), make_image("SandNormal", normal_from_height(hgt, 2.0), True)


# ----------------------------------------------------------------- materials
MATS = {}


def lin(c):
    return tuple(((v / 12.92) if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c)


def make_mat(name, srgb, metallic=0.0, rough=0.5, tex=None, nrm=None, nrm_strength=1.0, emission=0.0):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    col = (*lin(srgb), 1.0)
    bsdf.inputs['Base Color'].default_value = col
    bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = rough
    if emission > 0:
        bsdf.inputs['Emission Color'].default_value = col
        bsdf.inputs['Emission Strength'].default_value = emission
    if tex is not None:
        tn = nt.nodes.new('ShaderNodeTexImage')
        tn.image = tex
        nt.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
    if nrm is not None:
        tn = nt.nodes.new('ShaderNodeTexImage')
        tn.image = nrm
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = nrm_strength
        nt.links.new(tn.outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
    m.use_backface_culling = True
    m.diffuse_color = col
    MATS[name] = m
    return m


wood_c, wood_n = tex_wood()
iron_c, brass_c, metal_n = tex_metal()
sand_c, sand_n = tex_sand()
make_mat("Wood", (0.30, 0.35, 0.33), 0.0, 0.85, wood_c, wood_n, 1.0)
make_mat("Iron", (0.48, 0.49, 0.51), 0.6, 0.5, iron_c, metal_n, 0.8)
make_mat("Brass", (0.72, 0.56, 0.25), 0.85, 0.40, brass_c, metal_n, 0.6)
make_mat("Gold", (1.00, 0.76, 0.20), 0.9, 0.25)
make_mat("GoldDark", (0.62, 0.42, 0.10), 0.8, 0.5)
make_mat("Bronze", (0.86, 0.62, 0.30), 0.9, 0.3)
make_mat("Pearl", (0.97, 0.93, 0.86), 0.0, 0.22)
make_mat("Ruby", (0.86, 0.04, 0.14), 0.0, 0.08, emission=0.12)
make_mat("Emerald", (0.05, 0.72, 0.16), 0.0, 0.08, emission=0.12)
make_mat("Sapphire", (0.08, 0.22, 0.92), 0.0, 0.08, emission=0.12)
make_mat("Pink", (0.92, 0.12, 0.62), 0.0, 0.10, emission=0.12)
make_mat("Barnacle", (0.74, 0.69, 0.60), 0.0, 0.9)
make_mat("Dark", (0.07, 0.055, 0.05), 0.0, 0.9)
make_mat("Algae", (0.37, 0.47, 0.15), 0.0, 0.55)
make_mat("Sand", (0.80, 0.68, 0.47), 0.0, 0.95, sand_c, sand_n, 0.7)


# ------------------------------------------------------------- mesh builder
def uv_plank(band, width, uoff):
    def f(l, w, n):
        t = min(max(0.5 + l.y / width, 0.04), 0.96)
        return (l.x * US + uoff, (band + t) / NB)
    return f


def uv_box(scale=1.3, off=None):
    off = off or (rng.random(), rng.random())

    def f(l, w, n):
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        if ax >= ay and ax >= az:
            u, v = w.y, w.z
        elif ay >= az:
            u, v = w.x, w.z
        else:
            u, v = w.x, w.y
        return (u * scale + off[0], v * scale + off[1])
    return f


def uv_const():
    u, v = rng.random(), rng.random()
    return lambda l, w, n: (u, v)


class Part:
    def __init__(self, name):
        self.name = name
        self.verts, self.faces, self.fmat, self.uvs, self.mats = [], [], [], [], []

    def add(self, geo, mat, M=None, uv=None):
        verts, faces = geo
        M = M if M is not None else Matrix.Identity(4)
        flip = M.determinant() < 0
        base = len(self.verts)
        lv = [Vector(v) for v in verts]
        wv = [M @ v for v in lv]
        self.verts.extend(wv)
        if mat not in self.mats:
            self.mats.append(mat)
        mi = self.mats.index(mat)
        for f in faces:
            f = list(reversed(f)) if flip else list(f)
            self.faces.append([base + i for i in f])
            self.fmat.append(mi)
            if uv is None:
                self.uvs.append([(0.5, 0.5)] * len(f))
            else:
                n = mgeo.normal([wv[i] for i in f])
                self.uvs.append([uv(lv[i], wv[i], n) for i in f])

    def tris(self):
        return sum(len(f) - 2 for f in self.faces)

    def build(self):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata([tuple(v) for v in self.verts], [], self.faces)
        me.polygons.foreach_set('material_index', self.fmat)
        me.polygons.foreach_set('use_smooth', [True] * len(self.faces))
        uvl = me.uv_layers.new(name='UVMap')
        uvl.data.foreach_set('uv', [c for f in self.uvs for uv in f for c in uv])
        for m in self.mats:
            me.materials.append(MATS[m])
        me.update()
        # area-weighted vertex normals: big flat faces stay flat, bevels look rounded
        acc = np.zeros((len(me.vertices), 3))
        for p in me.polygons:
            wgt = p.area ** 2
            n = np.array(p.normal) * wgt
            for vi in p.vertices:
                acc[vi] += n
        ln = np.linalg.norm(acc, axis=1)
        bad = ln < 1e-30
        acc[bad] = (0, 0, 1)
        ln[bad] = 1
        acc /= ln[:, None]
        me.normals_split_custom_set_from_vertices([tuple(v) for v in acc])
        ob = bpy.data.objects.new(self.name, me)
        scene.collection.objects.link(ob)
        return ob


# ---------------------------------------------------------------- primitives
def bm_geo(bm):
    bm.verts.index_update()
    verts = [v.co.copy() for v in bm.verts]
    faces = [[v.index for v in f.verts] for f in bm.faces]
    bm.free()
    return verts, faces


def finish(bm, bevel=0.0, angle=30.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel > 0:
        th = radians(angle)
        edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > th]
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, offset_type='OFFSET', segments=1,
                        profile=0.5, affect='EDGES', clamp_overlap=True)
    return bm_geo(bm)


def box(lo, hi, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    lo, hi = Vector(lo), Vector(hi)
    c, s = (lo + hi) / 2, hi - lo
    for v in bm.verts:
        v.co = Vector((v.co.x * s.x, v.co.y * s.y, v.co.z * s.z)) + c
    return finish(bm, bevel)


def cbox(size, bevel=0.0):
    s = Vector(size) / 2
    return box(-s, s, bevel)


def prism(loop_a, loop_b, bevel=0.0):
    bm = bmesh.new()
    a = [bm.verts.new(p) for p in loop_a]
    b = [bm.verts.new(p) for p in loop_b]
    n = len(a)
    bm.faces.new(a)
    bm.faces.new(b[::-1])
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], b[i], b[j], a[j]))
    return finish(bm, bevel)


def sweep(path, o_in, o_out, x0, x1, bevel=0.0):
    """Rectangular section swept along a (y, z, ny, nz) path in the YZ plane."""
    bm = bmesh.new()
    rings = []
    for (y, z, ny, nz) in path:
        rings.append((bm.verts.new((x0, y + ny * o_in, z + nz * o_in)),
                      bm.verts.new((x0, y + ny * o_out, z + nz * o_out)),
                      bm.verts.new((x1, y + ny * o_out, z + nz * o_out)),
                      bm.verts.new((x1, y + ny * o_in, z + nz * o_in))))
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(4):
            k2 = (k + 1) % 4
            bm.faces.new((r0[k], r0[k2], r1[k2], r1[k]))
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1][::-1])
    return finish(bm, bevel)


def cyl(r1, r2, h, n, cap0=True, cap1=True):
    verts, faces = [], []
    ring = [(cos(2 * pi * i / n), sin(2 * pi * i / n)) for i in range(n)]
    verts += [Vector((r1 * c, r1 * s, 0)) for c, s in ring]
    verts += [Vector((r2 * c, r2 * s, h)) for c, s in ring]
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
    if cap0:
        b = len(verts)
        verts += [Vector((r1 * c, r1 * s, 0)) for c, s in ring]
        faces.append([b + i for i in reversed(range(n))])
    if cap1:
        b = len(verts)
        verts += [Vector((r2 * c, r2 * s, h)) for c, s in ring]
        faces.append([b + i for i in range(n)])
    return verts, faces


def dome(r, h, n=8, rings=2):
    verts, faces = [], []
    for k in range(rings):
        a = (pi / 2) * k / rings
        for i in range(n):
            t = 2 * pi * i / n
            verts.append(Vector((r * cos(a) * cos(t), r * cos(a) * sin(t), h * sin(a))))
    apex = len(verts)
    verts.append(Vector((0, 0, h)))
    for k in range(rings - 1):
        for i in range(n):
            j = (i + 1) % n
            faces.append([k * n + i, k * n + j, (k + 1) * n + j, (k + 1) * n + i])
    b = (rings - 1) * n
    for i in range(n):
        faces.append([b + i, b + (i + 1) % n, apex])
    return verts, faces


def lathe(profile, n, jitter=None):
    verts, faces, rings = [], [], []
    for (r, z) in profile:
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append(Vector((0, 0, z)))
        else:
            idx = []
            for i in range(n):
                f = jitter[i] if jitter else 1.0
                t = 2 * pi * i / n
                idx.append(len(verts))
                verts.append(Vector((r * f * cos(t), r * f * sin(t), z)))
            rings.append(idx)
    for k in range(len(rings) - 1):
        A, B = rings[k], rings[k + 1]
        for i in range(n):
            j = (i + 1) % n
            if len(A) == 1 and len(B) == 1:
                continue
            if len(A) == 1:
                faces.append([A[0], B[j], B[i]])
            elif len(B) == 1:
                faces.append([A[i], A[j], B[0]])
            else:
                faces.append([A[i], A[j], B[j], B[i]])
    return verts, faces


def sphere(r, segs=8, rings=5):
    prof = [(r * sin(pi * k / rings), -r * cos(pi * k / rings)) for k in range(rings + 1)]
    prof[0], prof[-1] = (0.0, -r), (0.0, r)
    return lathe(prof, segs)


def torus(Rm, r, nseg, ntube, a0=0.0, a1=2 * pi):
    full = abs((a1 - a0) - 2 * pi) < 1e-6
    na = nseg if full else nseg + 1
    verts, faces = [], []
    for i in range(na):
        a = a0 + (a1 - a0) * i / nseg
        for k in range(ntube):
            b = 2 * pi * k / ntube
            verts.append(Vector(((Rm + r * cos(b)) * cos(a), (Rm + r * cos(b)) * sin(a), r * sin(b))))
    for i in range(nseg):
        i2 = (i + 1) % na
        for k in range(ntube):
            k2 = (k + 1) % ntube
            faces.append([i * ntube + k, i2 * ntube + k, i2 * ntube + k2, i * ntube + k2])
    if not full:
        b = len(verts)
        verts += [verts[k].copy() for k in range(ntube)]
        faces.append([b + k for k in range(ntube)])
        b = len(verts)
        verts += [verts[(na - 1) * ntube + k].copy() for k in range(ntube)]
        faces.append([b + k for k in reversed(range(ntube))])
    return verts, faces


def split_flat(geo):
    verts, faces = geo
    nv, nf = [], []
    for f in faces:
        b = len(nv)
        nv += [Vector(verts[i]) for i in f]
        nf.append(list(range(b, b + len(f))))
    return nv, nf


def gem_brilliant():
    T = [Vector((0.56 * cos(2 * pi * i / 8), 0.56 * sin(2 * pi * i / 8), 0.34)) for i in range(8)]
    G = [Vector((cos(2 * pi * j / 16), sin(2 * pi * j / 16), 0.0)) for j in range(16)]
    C = Vector((0, 0, -0.62))
    verts = T + G + [C]
    t = lambda i: i % 8
    g = lambda j: 8 + j % 16
    faces = [[t(i) for i in range(8)]]
    for i in range(8):
        faces.append([g(2 * i - 1), g(2 * i), t(i)])
        faces.append([g(2 * i), g(2 * i + 1), t(i)])
        faces.append([g(2 * i + 1), t(i + 1), t(i)])
    for j in range(16):
        faces.append([g(j + 1), g(j), 24])
    return split_flat((verts, faces))


def gem_emerald(a=1.0, b=0.75, c=0.3):
    def octo(s, cc, z):
        A, B, Cc = a * s, b * s, c * cc
        return [Vector(p + (z,)) for p in ((A, -B + Cc), (A, B - Cc), (A - Cc, B), (-A + Cc, B),
                                           (-A, B - Cc), (-A, -B + Cc), (-A + Cc, -B), (A - Cc, -B))]
    levels = [octo(0.25, 0.2, -0.55), octo(0.72, 0.75, -0.3), octo(1.0, 1.0, 0.0),
              octo(0.85, 0.9, 0.17), octo(0.62, 0.7, 0.3)]
    verts = [v for l in levels for v in l]
    faces = [[i for i in reversed(range(8))]]
    for k in range(len(levels) - 1):
        for i in range(8):
            j = (i + 1) % 8
            faces.append([k * 8 + i, k * 8 + j, (k + 1) * 8 + j, (k + 1) * 8 + i])
    faces.append([(len(levels) - 1) * 8 + i for i in range(8)])
    return split_flat((verts, faces))


def coin_geo(r=0.042, th=0.011, n=12):
    ring = [(cos(2 * pi * i / n), sin(2 * pi * i / n)) for i in range(n)]
    verts = [Vector((r * c, r * s, -th / 2)) for c, s in ring]            # B
    verts += [Vector((r * c, r * s, th / 2)) for c, s in ring]            # T
    verts += [Vector((0.74 * r * c, 0.74 * r * s, th / 2 - 0.003)) for c, s in ring]  # I
    verts += [Vector((r * c, r * s, -th / 2)) for c, s in ring]           # bottom cap (hard edge)
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
        faces.append([n + i, n + j, 2 * n + j, 2 * n + i])
    faces.append([2 * n + i for i in range(n)])
    faces.append([3 * n + i for i in reversed(range(n))])
    return verts, faces


def keyhole_geo(r, h, w0, w1, n=10):
    """Flat keyhole decal in the XZ plane facing -Y, circle centred on the origin."""
    verts = [Vector((r * cos(2 * pi * i / n), 0, r * sin(2 * pi * i / n))) for i in range(n)]
    faces = [list(range(n))]
    verts += [Vector((-w0, 0, -r * 0.6)), Vector((-w1, 0, -h)), Vector((w1, 0, -h)), Vector((w0, 0, -r * 0.6))]
    faces.append([n, n + 1, n + 2, n + 3])
    return verts, faces


def signed_volume(geo):
    verts, faces = geo
    vol = 0.0
    for f in faces:
        for k in range(1, len(f) - 1):
            vol += Vector(verts[f[0]]).dot(Vector(verts[f[k]]).cross(Vector(verts[f[k + 1]])))
    return vol / 6


for _name, _g in (("cyl", cyl(1, 1, 1, 8)), ("lathe", sphere(1)), ("torus", torus(1, .3, 8, 6)),
                  ("torus_arc", torus(1, .3, 8, 6, 0, pi)), ("brilliant", gem_brilliant()),
                  ("emerald", gem_emerald()), ("coin", coin_geo()), ("box", box((0, 0, 0), (1, 1, 1), 0.1)),
                  ("prism", prism([(0, 0, 0), (1, 0, 0), (1, 0, 1)], [(0, 1, 0), (1, 1, 0), (1, 1, 1)]))):
    assert signed_volume(_g) > 0, "inverted primitive: " + _name


def align(pos, normal, roll=0.0):
    q = Vector((0, 0, 1)).rotation_difference(Vector(normal).normalized())
    return Matrix.Translation(Vector(pos)) @ q.to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, 'Z')


def frame(center, x_axis, y_axis):
    x, y = Vector(x_axis).normalized(), Vector(y_axis).normalized()
    z = x.cross(y)
    M = Matrix((x, y, z)).transposed().to_4x4()
    M.translation = Vector(center)
    return M


ROT_Z2X = Matrix.Rotation(pi / 2, 4, 'Y')     # +z -> +x
ROT_Z2Y = Matrix.Rotation(-pi / 2, 4, 'X')    # +z -> +y
RIVET = dome(0.0165, 0.011, 8, 2)
COIN = coin_geo()


def add_plank(part, center, x_axis, y_axis, length, width, thick, band, bevel=0.007):
    part.add(cbox((length, width, thick), bevel), "Wood", frame(center, x_axis, y_axis),
             uv_plank(band, width, rng.random()))


def add_box(part, mat, lo, hi, bevel=0.008):
    part.add(box(lo, hi, bevel), mat, uv=uv_box())


def rivet(part, pos, normal, s=1.0):
    part.add(RIVET, "Iron", align(pos, normal) @ Matrix.Scale(s, 4), uv_const())


# ----------------------------------------------------------- algae / growth
def blade(part, mapf, u0, v0, ang, length, w0, amp=0.012, freq=2.2, phase=0.0, nseg=7, kind="frond",
          thick=0.008):
    du, dv = sin(ang), cos(ang)
    pu, pv = cos(ang), -sin(ang)
    verts, faces = [], []
    for i in range(nseg + 1):
        s = i / nseg
        wob = amp * sin(s * freq * pi + phase) * min(1.0, s * 2.5)
        cu, cv = u0 + du * length * s + pu * wob, v0 + dv * length * s + pv * wob
        if kind == "frond":
            w = 1.3 * w0 * (0.22 + 0.78 * (1 - s) ** 0.8) * (1.0 if s < 0.9 else 0.6)
        else:  # drip: runs thin then ends in a round drop
            w = w0 * (1.0 - 0.55 * sstep(0.0, 0.5, np.float32(s)) + 0.35 * sstep(0.6, 0.9, np.float32(s)))
            w = float(w)
        if i == nseg:
            verts.append(mapf(cu + du * w * 0.5, cv + dv * w * 0.5, -0.002))
        else:
            verts.append(mapf(cu - pu * w / 2, cv - pv * w / 2, -0.003))
            verts.append(mapf(cu, cv, thick))
            verts.append(mapf(cu + pu * w / 2, cv + pv * w / 2, -0.003))
    for i in range(nseg - 1):
        a, b = i * 3, (i + 1) * 3
        faces.append([a, a + 1, b + 1, b])
        faces.append([a + 1, a + 2, b + 2, b + 1])
    a, tip = (nseg - 1) * 3, nseg * 3
    faces.append([a, a + 1, tip])
    faces.append([a + 1, a + 2, tip])
    _add_oriented(part, verts, faces, mapf, u0 + du * length * 0.5, v0 + dv * length * 0.5)


def patch(part, mapf, u0, v0, rad, n=9, thick=0.006, squash=1.0):
    verts = [mapf(u0, v0, thick)]
    for i in range(n):
        a = 2 * pi * i / n
        rr = rad * (0.65 + 0.6 * rng.random())
        verts.append(mapf(u0 + rr * cos(a), v0 + rr * sin(a) * squash, -0.003))
    faces = [[0, 1 + i, 1 + (i + 1) % n] for i in range(n)]
    _add_oriented(part, verts, faces, mapf, u0, v0)


def _add_oriented(part, verts, faces, mapf, u, v):
    out = (mapf(u, v, 0.02) - mapf(u, v, 0.0)).normalized()
    fixed = []
    for f in faces:
        n = mgeo.normal([verts[i] for i in f])
        fixed.append(f if n.dot(out) > 0 else f[::-1])
    part.add((verts, fixed), "Algae")


def barnacle(part, pos, normal, r, h):
    jit = [0.85 + 0.3 * rng.random() for _ in range(8)]
    M = align(pos, normal, rng.random() * 6.28)
    part.add(lathe([(r, -0.004), (0.9 * r, 0.3 * h), (0.68 * r, 0.8 * h), (0.5 * r, 1.15 * h), (0.36 * r, 1.17 * h),
                    (0.3 * r, 0.95 * h)], 8, jit), "Barnacle", M)
    part.add(lathe([(0.3 * r, 0.95 * h), (0.2 * r, 0.6 * h), (0.0, 0.55 * h)], 8, jit), "Dark", M)


# ============================================================ CHEST BODY
body = Part("ChestBody")
ph = H / 4
bands_front, bands_back = [7, 2, 0, 3], [6, 1, 4, 2]
bands_right, bands_left = [5, 3, 1, 0], [6, 4, 2, 1]
for i in range(4):
    zc = BZ + (i + 0.5) * ph
    add_plank(body, (0, FY + T / 2, zc), (1, 0, 0), (0, 0, 1), W - 0.004, ph, T, bands_front[i])
    add_plank(body, (0, -FY - T / 2, zc), (-1, 0, 0), (0, 0, 1), W - 0.004, ph, T, bands_back[i])
    add_plank(body, (W / 2 - T / 2, 0, zc), (0, 1, 0), (0, 0, 1), D - 2 * T + 0.01, ph, T, bands_right[i])
    add_plank(body, (-W / 2 + T / 2, 0, zc), (0, -1, 0), (0, 0, 1), D - 2 * T + 0.01, ph, T, bands_left[i])
body.add(box((-W / 2 + 0.01, FY + 0.01, BZ), (W / 2 - 0.01, -FY - 0.01, BZ + 0.03)), "Wood", uv=uv_box(1.0))

# iron rim bands (top + bottom), corner posts
for (z0, z1) in ((TOP - HB, TOP + 0.004), (BZ - 0.004, BZ + HB)):
    for s in (-1, 1):
        ya, yb = sorted((s * (D / 2 + P_BAND), s * (D / 2 - T - 0.006)))
        add_box(body, "Iron", (-W / 2 - P_BAND, ya, z0), (W / 2 + P_BAND, yb, z1))
        xa, xb = sorted((s * (W / 2 + P_BAND), s * (W / 2 - T - 0.006)))
        add_box(body, "Iron", (xa, -D / 2 + T + 0.006, z0), (xb, D / 2 - T - 0.006, z1))
for sx in (-1, 1):
    for sy in (-1, 1):
        xa, xb = sorted((sx * (W / 2 + P_POST), sx * (W / 2 - 0.07)))
        ya, yb = sorted((sy * (D / 2 + P_POST), sy * (D / 2 - 0.07)))
        add_box(body, "Iron", (xa, ya, BZ + HB - 0.006), (xb, yb, TOP - HB + 0.006))
        # brass corner brackets
        xa, xb = sorted((sx * (W / 2 + P_BRK), sx * (W / 2 - BRK)))
        ya, yb = sorted((sy * (D / 2 + P_BRK), sy * (D / 2 - BRK)))
        add_box(body, "Brass", (xa, ya, TOP - 0.10), (xb, yb, TOP + 0.007), 0.011)
        add_box(body, "Brass", (xa, ya, BZ - 0.008), (xb, yb, BZ + 0.10), 0.011)
        for zb in (TOP - 0.047, BZ + 0.055):
            rivet(body, (sx * (W / 2 - 0.058), sy * (D / 2 + P_BRK), zb), (0, sy, 0), 1.15)
            rivet(body, (sx * (W / 2 + P_BRK), sy * (D / 2 - 0.058), zb), (sx, 0, 0), 1.15)
        for k in range(3):
            zr = BZ + 0.165 + k * 0.135
            rivet(body, (sx * (W / 2 - 0.03), sy * (D / 2 + P_POST), zr), (0, sy, 0))
            rivet(body, (sx * (W / 2 + P_POST), sy * (D / 2 - 0.03), zr), (sx, 0, 0))
# brass straps front + back, with rivets; hinge barrels at the back
for sy in (-1, 1):
    for sx in (-1, 1):
        x = sx * STRAP_X
        ya, yb = sorted((sy * (D / 2 + P_STRAP), sy * (D / 2 - 0.004)))
        add_box(body, "Brass", (x - STRAP_W / 2, ya, BZ + 0.002), (x + STRAP_W / 2, yb, TOP + 0.002), 0.007)
        for k in range(5):
            rivet(body, (x, sy * (D / 2 + P_STRAP), BZ + 0.045 + k * (H - 0.09) / 4), (0, sy, 0))
    for x in (-0.315, -0.125, 0.125, 0.315):
        rivet(body, (x, sy * (D / 2 + P_BAND), TOP - HB / 2), (0, sy, 0))
    for x in (-0.315, -0.105, 0.0, 0.105, 0.315):
        rivet(body, (x, sy * (D / 2 + P_BAND), BZ + 0.05), (0, sy, 0))
for sx in (-1, 1):
    for y in (-0.15, 0.15):
        rivet(body, (sx * (W / 2 + P_BAND), y, TOP - HB / 2), (sx, 0, 0))
    for y in (-0.15, 0.0, 0.15):
        rivet(body, (sx * (W / 2 + P_BAND), y, BZ + 0.05), (sx, 0, 0))
    body.add(cyl(0.017, 0.017, 0.11, 10), "Iron",
             Matrix.Translation((sx * STRAP_X - 0.055, HINGE.y, HINGE.z - 0.004)) @ ROT_Z2X, uv_box())

# lock plate + staple
ZS = TOP - 0.115
add_box(body, "Brass", (-0.085, FY - 0.028, TOP - 0.20), (0.085, FY, TOP - 0.02), 0.01)
ST_Y = FY - 0.028 - 0.014
body.add(torus(0.032, 0.010, 12, 6), "Iron", Matrix.Translation((0, ST_Y, ZS)) @ ROT_Z2X, uv_const())
for sx in (-1, 1):
    rivet(body, (sx * 0.06, FY - 0.028, TOP - 0.175), (0, -1, 0), 0.8)

# ring handles on both sides
for sx in (-1, 1):
    xa, xb = sorted((sx * (W / 2 - 0.002), sx * (W / 2 + 0.03)))
    add_box(body, "Iron", (xa, -0.07, TOP - 0.245), (xb, 0.07, TOP - 0.165), 0.009)
    body.add(cyl(0.023, 0.023, 0.085, 10), "Iron",
             Matrix.Translation((sx * (W / 2 + 0.034), -0.0425, TOP - 0.215)) @ ROT_Z2Y, uv_box())
    body.add(torus(0.095, 0.0145, 18, 6), "Iron",
             Matrix.Translation((sx * (W / 2 + 0.036), 0, TOP - 0.215 - 0.095 + 0.012)) @ ROT_Z2X, uv_box(2.0))
    for y in (-0.05, 0.05):
        rivet(body, (sx * (W / 2 + 0.03), y, TOP - 0.185), (sx, 0, 0), 0.7)


def band_off(z):
    te, be = TOP - HB, BZ + HB
    if z >= te or z <= be:
        return P_BAND
    d = min(te - z, z - be)
    return P_BAND * max(0.0, 1 - d / 0.025) ** 2


def map_front(u, v, off):
    return Vector((u, FY - band_off(v) - off, v))


def map_right(u, v, off):
    return Vector((W / 2 + band_off(v) + off, u, v))


def map_left(u, v, off):
    return Vector((-W / 2 - band_off(v) - off, u, v))


# algae: fronds bottom-left of the front, slime drips from the right of the front rim
blade(body, map_front, -0.335, BZ + 0.05, radians(-8), 0.25, 0.05, 0.016, 2.4, 0.3)
blade(body, map_front, -0.31, BZ + 0.05, radians(14), 0.19, 0.045, 0.014, 2.0, 1.5)
blade(body, map_front, -0.36, BZ + 0.05, radians(-24), 0.13, 0.04, 0.010, 1.8, 2.5)
blade(body, map_front, 0.335, TOP + 0.002, radians(180), 0.27, 0.075, 0.008, 1.5, 0.5, kind="drip", nseg=9)
blade(body, map_front, 0.375, TOP + 0.002, radians(180), 0.15, 0.05, 0.005, 1.5, 1.5, kind="drip")
blade(body, map_front, 0.295, TOP + 0.002, radians(180), 0.11, 0.045, 0.004, 1.5, 2.5, kind="drip")
# right side
blade(body, map_right, -0.10, TOP + 0.002, radians(180), 0.25, 0.07, 0.006, 1.5, 1.0, kind="drip", nseg=9)
blade(body, map_right, -0.145, TOP + 0.002, radians(180), 0.12, 0.05, 0.004, 1.5, 2.0, kind="drip")
blade(body, map_right, 0.20, BZ + 0.05, radians(10), 0.17, 0.045, 0.012, 2.2, 0.8)
blade(body, map_right, 0.17, BZ + 0.05, radians(-18), 0.11, 0.04, 0.010, 2.0, 2.1)
# left side
blade(body, map_left, 0.05, BZ + 0.05, radians(-6), 0.2, 0.05, 0.014, 2.2, 0.2)
blade(body, map_left, 0.09, BZ + 0.05, radians(20), 0.13, 0.04, 0.010, 2.0, 1.2)
blade(body, map_left, -0.16, TOP + 0.002, radians(180), 0.2, 0.06, 0.006, 1.5, 0.3, kind="drip")
# barnacles on the front, left of the left strap
for (bx, bz, br) in ((-0.345, TOP - 0.215, 0.034), (-0.305, TOP - 0.25, 0.03), (-0.355, TOP - 0.275, 0.027)):
    barnacle(body, (bx, FY, bz), (0, -1, 0), br, br * 0.95)

# ================================================================== LID
lid = Part("Lid")
DA = pi / NPL


def lid_path(nseg=16, z0=0.0):
    pts = [(YF, z0, -1.0, 0.0)]
    for k in range(nseg + 1):
        a = pi * k / nseg
        pts.append((YC - R * cos(a), HR + R * sin(a), -cos(a), sin(a)))
    pts.append((YB, z0, 1.0, 0.0))
    return pts


def dome_point(x, a, off=0.0):
    a = min(max(a, 1e-4), pi - 1e-4)
    am = (math.floor(a / DA) + 0.5) * DA
    rad = R * cos(DA / 2) / cos(a - am) + off
    return Vector((x, YC - rad * cos(a), HR + rad * sin(a)))


def dome_normal(a):
    return Vector((0, -cos(a), sin(a)))


lid_bands = [5, 0, 3, 1, 4, 2, 0, 6]
for i in range(NPL):
    am = (i + 0.5) * DA
    rc = R * cos(DA / 2) - TL / 2
    add_plank(lid, (0, YC - rc * cos(am), HR + rc * sin(am)), (1, 0, 0), (0, sin(am), cos(am)),
              W - 0.004, 2 * R * sin(DA / 2) + 0.002, TL, lid_bands[i])
add_plank(lid, (0, YF + TL / 2, HR / 2 + 0.003), (1, 0, 0), (0, 0, 1), W - 0.004, HR + 0.006, TL, 2)
add_plank(lid, (0, YB - TL / 2, HR / 2 + 0.003), (-1, 0, 0), (0, 0, 1), W - 0.004, HR + 0.006, TL, 3)
# D shaped end caps (wood)
cap_off = rng.random()


def uv_cap(l, w, n):
    return (w.y * US + cap_off, (1 + min(max(w.z / 0.40, 0.02), 0.98) * 3) / NB)


for sx in (-1, 1):
    outline = [(YF + 0.012, 0.003), (YF + 0.012, HR)]
    outline += [(YC - (R - 0.012) * cos(pi * k / 12), HR + (R - 0.012) * sin(pi * k / 12)) for k in range(1, 12)]
    outline += [(YB - 0.012, HR), (YB - 0.012, 0.003)]
    xa, xb = sorted((sx * (W / 2 - TL), sx * (W / 2 - 0.006)))
    lid.add(prism([(xa, y, z) for y, z in outline], [(xb, y, z) for y, z in outline]), "Wood", uv=uv_cap)
    # iron arch over the end + bottom bar
    xa, xb = sorted((sx * (W / 2 - 0.075), sx * (W / 2 + P_BAND)))
    lid.add(sweep(lid_path(16, 0.003), -0.075, P_BAND, xa, xb, 0.007), "Iron", uv=uv_box())
    xa, xb = sorted((sx * (W / 2 - TL - 0.004), sx * (W / 2 + 0.013)))
    add_box(lid, "Iron", (xa, YF - 0.012, 0.002), (xb, YB + 0.012, HB - 0.003))
    for k in range(7):
        a = pi * (k + 0.5) / 7
        rivet(lid, (sx * (W / 2 - 0.03), YC - (R + P_BAND) * cos(a), HR + (R + P_BAND) * sin(a)), dome_normal(a))
        rivet(lid, (sx * (W / 2 + P_BAND), YC - (R - 0.03) * cos(a), HR + (R - 0.03) * sin(a)), (sx, 0, 0))
    for y in (YC - 0.14, YC, YC + 0.14):
        rivet(lid, (sx * (W / 2 + 0.013), y, HB / 2), (sx, 0, 0))
    # brass strap over the dome
    x = sx * STRAP_X
    lid.add(sweep(lid_path(16, -0.004), -0.004, P_STRAP, x - STRAP_W / 2, x + STRAP_W / 2, 0.007), "Brass",
            uv=uv_box())
    for k in range(7):
        a = pi * (k + 0.5) / 7
        rivet(lid, (x, YC - (R + P_STRAP) * cos(a), HR + (R + P_STRAP) * sin(a)), dome_normal(a))
    # brass corner brackets
    for (y_out, y_in, ny) in ((YF - P_BRK, YF + BRK, -1), (YB + P_BRK, YB - BRK, 1)):
        xa, xb = sorted((sx * (W / 2 + P_BRK), sx * (W / 2 - BRK)))
        ya, yb = sorted((y_out, y_in))
        add_box(lid, "Brass", (xa, ya, -0.002), (xb, yb, 0.10), 0.011)
        rivet(lid, (sx * (W / 2 - 0.058), y_out, 0.05), (0, ny, 0), 1.15)
        rivet(lid, (sx * (W / 2 + P_BRK), y_out - ny * (P_BRK + 0.058), 0.05), (sx, 0, 0), 1.15)
# iron rim bands front/back
add_box(lid, "Iron", (-W / 2 - 0.012, YF - P_BAND, 0.0), (W / 2 + 0.012, YF + TL + 0.004, HB))
add_box(lid, "Iron", (-W / 2 - 0.012, YB - TL - 0.004, 0.0), (W / 2 + 0.012, YB + P_BAND, HB))
for x in (-0.315, -0.125, 0.125, 0.315):
    rivet(lid, (x, YF - P_BAND, HB / 2), (0, -1, 0))
    rivet(lid, (x, YB + P_BAND, HB / 2), (0, 1, 0))
# hasp hinge plate (brass)
add_box(lid, "Brass", (-0.085, YF - P_BRK, 0.006), (0.085, YF, 0.088), 0.009)
for sx in (-1, 1):
    rivet(lid, (sx * 0.055, YF - P_BRK, 0.052), (0, -1, 0), 0.9)


def map_dome(u, v, off):
    return dome_point(u, v / R, off)


def map_capR(u, v, off):
    return Vector((W / 2 - 0.006 + off, u, v))


blade(lid, map_dome, -0.345, 0.03, radians(4), 0.24, 0.05, 0.016, 2.4, 0.4)
blade(lid, map_dome, -0.315, 0.03, radians(22), 0.16, 0.045, 0.012, 2.0, 1.6)
blade(lid, map_dome, -0.375, 0.03, radians(-14), 0.12, 0.04, 0.010, 1.8, 2.6)
blade(lid, map_capR, YC + 0.09, 0.07, radians(-6), 0.19, 0.05, 0.014, 2.3, 0.7)
blade(lid, map_capR, YC + 0.12, 0.07, radians(16), 0.13, 0.04, 0.010, 2.0, 1.9)
blade(lid, map_capR, YC + 0.06, 0.07, radians(-25), 0.10, 0.035, 0.008, 1.8, 2.9)
for (bx, ba, br) in ((0.335, 1.62, 0.036), (0.385, 1.50, 0.028), (0.30, 1.42, 0.026)):
    barnacle(lid, dome_point(bx, ba), dome_normal((math.floor(ba / DA) + 0.5) * DA), br, br * 0.95)

# ================================================================= HASP
hasp = Part("Hasp")
hasp.add(cyl(0.013, 0.013, 0.11, 10), "Iron", Matrix.Translation((-0.055, 0, 0)) @ ROT_Z2X, uv_box())
ol = [(-0.03, 0.0), (-0.03, -0.065), (-0.045, -0.105), (-0.045, -0.135)]
ol += [(0.045 * cos(a), -0.135 + 0.045 * sin(a)) for a in [-pi + pi * k / 8 for k in range(1, 8)]]
ol += [(0.045, -0.135), (0.045, -0.105), (0.03, -0.065), (0.03, 0.0)]
hasp.add(prism([(x, -0.005, z) for x, z in ol], [(x, 0.005, z) for x, z in ol], 0.003), "Iron", uv=uv_box())
kh = keyhole_geo(0.016, 0.052, 0.006, 0.011)
hasp.add(kh, "Dark", Matrix.Translation((0, -0.0062, -0.112)))
hasp.add(kh, "Dark", Matrix.Translation((0, 0.0062, -0.112)) @ Matrix.Rotation(pi, 4, 'Z'))
HASP_LOC = Vector((0.0, YF - P_BRK - 0.007, 0.0))

# ============================================================== PADLOCK
pad = Part("Padlock")
SH_R, SH_r = 0.046, 0.012
pad.add(torus(SH_R, SH_r, 8, 6, 0, pi), "Iron",
        Matrix.Translation((0, 0, -SH_R)) @ Matrix.Rotation(pi / 2, 4, 'X'), uv_const())
for sx in (-1, 1):
    pad.add(cyl(SH_r, SH_r, 0.06, 6, True, False), "Iron", Matrix.Translation((sx * SH_R, 0, -SH_R - 0.06)),
            uv_const())
pz = -SH_R - 0.035
ol = [(-0.08, pz), (-0.088, pz - 0.008), (-0.088, pz - 0.075)]
ol += [(0.088 * cos(a), pz - 0.075 + 0.08 * sin(a)) for a in [-pi + pi * k / 10 for k in range(1, 10)]]
ol += [(0.088, pz - 0.075), (0.088, pz - 0.008), (0.08, pz)]
pad.add(prism([(x, -0.03, z) for x, z in ol], [(x, 0.03, z) for x, z in ol], 0.009), "Iron", uv=uv_box(1.6))
pad.add(keyhole_geo(0.02, 0.058, 0.008, 0.014), "Dark", Matrix.Translation((0, -0.0312, pz - 0.062)))
PAD_LOC = Vector((0.0, ST_Y - 0.008, ZS - 0.032 + 0.010 + SH_r))

# ============================================================= TREASURE
tre = Part("Treasure")
IA, IB = W / 2 - T, D / 2 - T


def heap_h(x, y):
    fx = max(0.0, 1 - (x / IA) ** 2)
    fy = max(0.0, 1 - (y / IB) ** 2)
    return TOP - 0.05 + 0.125 * (fx * fy) ** 0.7 + 0.010 * sin(9 * x + 1.0) * cos(11 * y + 2.0)


def heap_n(x, y):
    e = 0.01
    return Vector((-(heap_h(x + e, y) - heap_h(x - e, y)) / (2 * e),
                   -(heap_h(x, y + e) - heap_h(x, y - e)) / (2 * e), 1.0)).normalized()


def tilt(n, max_deg):
    a, b = radians(max_deg) * rng.random() ** 0.7, rng.random() * 2 * pi
    q = Vector((0, 0, 1)).rotation_difference(n)
    return q @ Vector((sin(a) * cos(b), sin(a) * sin(b), cos(a)))


# base mound under the coins
gx, gy = 12, 8
hv = [Vector((-IA + 2 * IA * i / gx, -IB + 2 * IB * j / gy, 0)) for j in range(gy + 1) for i in range(gx + 1)]
for v in hv:
    v.z = heap_h(v.x, v.y)
hf = [[j * (gx + 1) + i, j * (gx + 1) + i + 1, (j + 1) * (gx + 1) + i + 1, (j + 1) * (gx + 1) + i]
      for j in range(gy) for i in range(gx)]
tre.add((hv, hf), "GoldDark")
# coins
cx_n, cy_n = 13, 9
for j in range(cy_n):
    for i in range(cx_n):
        x = -0.405 + 0.81 * i / (cx_n - 1) + rng.uniform(-0.014, 0.014) * (0 < i < cx_n - 1)
        y = -0.255 + 0.51 * j / (cy_n - 1) + rng.uniform(-0.014, 0.014) * (0 < j < cy_n - 1)
        n = tilt(heap_n(x, y), 24)
        tre.add(COIN, "Gold", align((x, y, heap_h(x, y) + 0.010 + rng.uniform(0, 0.022)), n, rng.random() * 6.28))
for k in range(26):  # upper layer, more tumbled
    x, y = rng.uniform(-0.33, 0.33), rng.uniform(-0.19, 0.19)
    n = tilt(heap_n(x, y), 55 if k % 3 else 80)
    tre.add(COIN, "Gold", align((x, y, heap_h(x, y) + 0.035 + rng.uniform(0, 0.015)), n, rng.random() * 6.28))


def top_h(x, y):
    return heap_h(x, y) + 0.04


# gems
BR, EM = gem_brilliant(), gem_emerald()
gems = [("Ruby", BR, (0.03, -0.035), 0.072, (1.25, 1.0, 0.9), (0.10, -0.50, 0.86)),
        ("Emerald", EM, (-0.065, -0.215), 0.066, (1, 1, 1), (-0.10, -0.55, 0.83)),
        ("Sapphire", BR, (0.385, -0.205), 0.056, (1.15, 1, 0.9), (0.25, -0.45, 0.85)),
        ("Ruby", BR, (-0.255, -0.185), 0.05, (1.15, 1, 0.9), (-0.20, -0.50, 0.84)),
        ("Emerald", BR, (0.13, 0.135), 0.058, (1, 1, 1), (0.15, -0.60, 0.78)),
        ("Sapphire", BR, (-0.125, 0.10), 0.052, (1.1, 1, 0.9), (-0.25, -0.50, 0.83)),
        ("Ruby", BR, (0.415, 0.0), 0.046, (1, 1, 1), (0.45, -0.30, 0.84)),
        ("Emerald", EM, (-0.40, 0.19), 0.045, (1, 1, 1), (-0.30, -0.30, 0.90))]
for (mat, g, (x, y), s, sc, axis) in gems:
    M = align((x, y, top_h(x, y) + s * 0.22), axis, rng.random() * 6.28) @ \
        Matrix.Diagonal((s * sc[0], s * sc[1], s * sc[2], 1.0))
    tre.add(g, mat, M)

# goblets
GOB = [(0.0, 0.0), (0.050, 0.0), (0.054, 0.008), (0.030, 0.018), (0.014, 0.030), (0.012, 0.052),
       (0.021, 0.061), (0.012, 0.070), (0.018, 0.080), (0.052, 0.092), (0.079, 0.118), (0.092, 0.155),
       (0.095, 0.195), (0.098, 0.232), (0.100, 0.238), (0.093, 0.238), (0.088, 0.195), (0.084, 0.155),
       (0.070, 0.124), (0.045, 0.106), (0.0, 0.100)]
CAB = dome(0.0145, 0.010, 8, 2)
SETTING = dome(0.019, 0.004, 8, 1)
for (base, axis, roll) in (((-0.24, 0.07, TOP + 0.035), (-0.42, -0.34, 0.84), 0.3),
                           ((0.29, 0.07, TOP + 0.03), (0.36, -0.46, 0.81), 1.1)):
    M = align(base, axis, roll)
    tre.add(lathe(GOB, 14), "Bronze", M)
    tre.add(torus(0.0925, 0.0045, 14, 4), "Pearl", M @ Matrix.Translation((0, 0, 0.158)))
    for k in range(6):
        a = 2 * pi * k / 6
        d = Vector((cos(a), sin(a), 0.08)).normalized()
        p = Vector((0.0945 * cos(a), 0.0945 * sin(a), 0.198))
        tre.add(SETTING, "Gold", M @ align(p, d))
        tre.add(CAB, "Emerald" if k % 2 == 0 else "Pink", M @ align(p + d * 0.002, d))


# pearls
def closed_spline(ctrl, per=10):
    n, out = len(ctrl), []
    for i in range(n):
        p0, p1, p2, p3 = ctrl[(i - 1) % n], ctrl[i], ctrl[(i + 1) % n], ctrl[(i + 2) % n]
        for k in range(per):
            t = k / per
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    return out


def resample_closed(pts, spacing):
    seg = [(pts[(i + 1) % len(pts)] - pts[i]).length for i in range(len(pts))]
    total = sum(seg)
    n = max(3, round(total / spacing))
    out, i, acc = [], 0, 0.0
    for k in range(n):
        target = total * k / n
        while acc + seg[i] < target:
            acc += seg[i]
            i += 1
        t = (target - acc) / seg[i]
        out.append(pts[i].lerp(pts[(i + 1) % len(pts)], t))
    return out


PR = 0.0155
PEARL = sphere(PR, 8, 5)
hc = lambda x, y: Vector((x, y, top_h(x, y) + 0.008))
strand1 = [hc(-0.31, -0.10), hc(-0.20, -0.075), hc(-0.14, -0.17), Vector((-0.20, -0.275, TOP + 0.035)),
           Vector((-0.245, -0.335, TOP + 0.022)), Vector((-0.262, -0.385, TOP - 0.035)),
           Vector((-0.275, -0.372, TOP - 0.10)), Vector((-0.305, -0.369, TOP - 0.145)),
           Vector((-0.335, -0.372, TOP - 0.10)), Vector((-0.348, -0.385, TOP - 0.035)),
           Vector((-0.365, -0.335, TOP + 0.022)), Vector((-0.375, -0.265, TOP + 0.035)), hc(-0.37, -0.17)]
strand2 = []
for k in range(14):
    a = 2 * pi * k / 14
    rr = 1.0 + 0.10 * sin(3 * a + 0.6)
    strand2.append(hc(0.175 + 0.145 * rr * cos(a), -0.175 + 0.085 * rr * sin(a)))
for strand in (strand1, strand2):
    for p in resample_closed(closed_spline(strand), PR * 2.04):
        tre.add(PEARL, "Pearl", Matrix.Translation(p) @ Matrix.Rotation(rng.random() * 3, 4, 'X'))


# ================================================================= SAND
def sand_edge(th):
    return 1.0 + 0.10 * sin(2 * th + 1.0) + 0.07 * sin(3 * th + 2.2) + 0.04 * sin(5 * th + 0.4)


# centre the irregular mound outline on the origin
_ex = [SAX * sand_edge(2 * pi * k / 720) * cos(2 * pi * k / 720) for k in range(720)]
_ey = [SAY * sand_edge(2 * pi * k / 720) * sin(2 * pi * k / 720) for k in range(720)]
SOX, SOY = (min(_ex) + max(_ex)) / 2, (min(_ey) + max(_ey)) / 2


def sand_h(x, y):
    x, y = x + SOX, y + SOY
    th = math.atan2(y / SAY, x / SAX)
    rn = math.hypot(x / SAX, y / SAY) / sand_edge(th)
    if rn >= 1:
        return 0.0
    t = min(max((rn - 0.56) / 0.44, 0.0), 1.0)
    fall = 1 - t * t * (3 - 2 * t)
    return max(0.0, SHM * fall * (1 + 0.10 * sin(7 * x + 1.3) * sin(6 * y + 0.5))
               + 0.004 * (1 - rn) * sin(13 * x) * cos(11 * y))


def sand_n(x, y):
    e = 0.02
    return Vector((-(sand_h(x + e, y) - sand_h(x - e, y)) / (2 * e),
                   -(sand_h(x, y + e) - sand_h(x, y - e)) / (2 * e), 1.0)).normalized()


sand = Part("Sand")
rings_rn = [0.3, 0.5, 0.62, 0.72, 0.8, 0.87, 0.93, 0.97, 1.0]
NS = 60
sv, sf = [Vector((-SOX, -SOY, sand_h(-SOX, -SOY)))], []
for rn in rings_rn:
    for j in range(NS):
        th = 2 * pi * j / NS
        e = sand_edge(th)
        x, y = SAX * rn * e * cos(th) - SOX, SAY * rn * e * sin(th) - SOY
        sv.append(Vector((x, y, 0.0 if rn >= 1 else sand_h(x, y))))
for j in range(NS):
    sf.append([0, 1 + j, 1 + (j + 1) % NS])
for k in range(len(rings_rn) - 1):
    for j in range(NS):
        j2 = (j + 1) % NS
        sf.append([1 + k * NS + j, 1 + (k + 1) * NS + j, 1 + (k + 1) * NS + j2, 1 + k * NS + j2])
sand.add((sv, sf), "Sand", uv=lambda l, w, n: (w.x * 0.8 + 0.5, w.y * 0.8 + 0.5))

spill = Part("SpilledCoins")
for (x, y) in ((-0.40, -0.50), (0.0, -0.56), (0.19, -0.60), (0.66, -0.30), (-0.66, -0.16), (0.60, 0.22),
               (-0.12, -0.50)):
    n = tilt(sand_n(x, y), 5)
    zmin = 0.0055 * n.z + 0.042 * math.sqrt(max(0.0, 1 - n.z * n.z)) + 0.0005   # keep the rim above ground
    spill.add(COIN, "Gold", align((x, y, max(sand_h(x, y) + 0.006, zmin)), n, rng.random() * 6.28))
spill.add(COIN, "Gold", align((-0.52, -0.80, 0.0056), (0, 0, 1)))
# one coin leaning against another on the sand
spill.add(COIN, "Gold", align((0.035, -0.535, sand_h(0.035, -0.535) + 0.017), (0.25, -0.2, 0.9)))

# ============================================================== OBJECTS
root = bpy.data.objects.new("SunkenChest", None)
scene.collection.objects.link(root)
objs = {}
for p in (body, lid, hasp, pad, tre, sand, spill):
    objs[p.name] = p.build()
for name in ("ChestBody", "Lid", "Padlock", "Treasure", "Sand", "SpilledCoins"):
    objs[name].parent = root
objs["Lid"].location = HINGE
objs["Lid"].rotation_euler = (-LID_OPEN, 0, 0)          # 0 = closed, negative x = open
objs["Hasp"].parent = objs["Lid"]
objs["Hasp"].location = HASP_LOC
objs["Hasp"].rotation_euler = (LID_OPEN, 0, 0)          # counter-rotated so it hangs straight down
objs["Padlock"].location = PAD_LOC
objs["Padlock"].rotation_euler = (radians(-3), radians(6), 0)
objs["Padlock"].scale = (1.15, 1.15, 1.15)
bpy.context.view_layer.update()

# ---------------------------------------------------------------- stats
total = 0
print("=== OBJECTS ===")
for name, ob in objs.items():
    t = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    total += t
    print(f"  {name:14s} tris={t:6d} verts={len(ob.data.vertices):6d} mats={len(ob.data.materials)}")
print(f"=== TOTAL TRIANGLES: {total} ===")

# --------------------------------------------------------------- export
for ob in scene.objects:
    ob.select_set(True)
bpy.context.view_layer.objects.active = root
bpy.ops.export_scene.gltf(filepath=os.path.join(HERE, "chest.glb"), export_format='GLB', use_selection=True,
                          export_apply=True, export_yup=True, export_cameras=False, export_lights=False,
                          export_animations=False)
print("exported", os.path.getsize(os.path.join(HERE, "chest.glb")), "bytes")


# -------------------------------------------------------------- preview
def look_at(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()


gm = bpy.data.materials.new("_Ground")
gm.use_nodes = True
gb = next(n for n in gm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
gb.inputs['Base Color'].default_value = (0.50, 0.50, 0.52, 1)
gb.inputs['Roughness'].default_value = 1.0
gme = bpy.data.meshes.new("_Ground")
gme.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [(0, 1, 2, 3)])
gme.materials.append(gm)
ground = bpy.data.objects.new("_Ground", gme)
ground.location.z = -0.002
scene.collection.objects.link(ground)

world = bpy.data.worlds.new("World")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND')
bg.inputs['Color'].default_value = (0.80, 0.80, 0.82, 1)
bg.inputs['Strength'].default_value = 0.55
scene.world = world


def add_light(name, kind, loc, energy, target=(0, 0, 0.5), **kw):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    for k, v in kw.items():
        setattr(ld, k, v)
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    scene.collection.objects.link(ob)
    look_at(ob, target)
    return ob


add_light("Key", 'SUN', (-3.0, -4.2, 6.0), 1.8, angle=radians(12))
add_light("Fill", 'AREA', (3.5, -2.5, 2.0), 160.0, size=3.0)
add_light("Rim", 'AREA', (0.5, 2.5, 4.0), 140.0, size=3.0)

cam_d = bpy.data.cameras.new("Cam")
cam_d.lens = 50
cam = bpy.data.objects.new("Cam", cam_d)
scene.collection.objects.link(cam)
scene.camera = cam


def place_cam(az_deg, el_deg, dist, target=(0, 0, 0.52)):
    az, el = radians(az_deg), radians(el_deg)
    cam.location = Vector(target) + dist * Vector((sin(az) * cos(el), -cos(az) * cos(el), sin(el)))
    look_at(cam, target)


for eng in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT'):
    try:
        scene.render.engine = eng
        break
    except Exception:
        continue
try:
    scene.eevee.taa_render_samples = 48
    scene.eevee.use_raytracing = True
except Exception as e:
    print("eevee settings:", e)
scene.render.resolution_x = scene.render.resolution_y = 1024
scene.render.image_settings.file_format = 'PNG'
try:
    scene.view_settings.view_transform = 'Standard'
except Exception:
    pass

place_cam(36, 27, 3.35)
scene.render.filepath = os.path.join(HERE, "preview.png")
bpy.ops.render.render(write_still=True)

dbg = os.environ.get("CHEST_DEBUG_DIR")
if dbg:
    for nm, az, el, dist in (("front", 0, 8, 3.8), ("side", 90, 8, 3.8), ("back", 215, 25, 3.8),
                             ("top", 20, 60, 3.4), ("close", 30, 30, 2.2)):
        place_cam(az, el, dist)
        scene.render.filepath = os.path.join(dbg, "dbg_" + nm + ".png")
        bpy.ops.render.render(write_still=True)
print("done")
