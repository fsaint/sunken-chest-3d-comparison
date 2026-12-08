# Sunken pirate treasure chest - fish tank decoration asset.
# Run: /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P chest.py
# Builds the whole scene from an empty file, exports chest.glb, renders preview.png.
import bpy
import bmesh
import math
import os
import random
import sys

import numpy as np
from mathutils import Matrix, Vector, Euler, noise

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
GLB_PATH = os.path.join(OUT_DIR, "chest.glb")
PREVIEW_PATH = os.path.join(OUT_DIR, "preview.png")
DO_RENDER = "--no-render" not in sys.argv

SEED = 1337
random.seed(SEED)
np.random.seed(SEED)
noise.seed_set(SEED)

# ---------------------------------------------------------------------------
# Dimensions (metres, Blender Z-up; glTF exporter converts to +Y up)
# ---------------------------------------------------------------------------
W = 1.00          # chest body width (X)
D = 0.62          # chest body depth (Y)
H = 0.47          # chest body height (Z)
R = D / 2.0       # lid radius (half cylinder)
Z0 = 0.045        # bottom of chest (sunk slightly into the sand mound)
ZT = Z0 + H       # top rim of the body / hinge height
LID_ANGLE = 45.0  # degrees open
HINGE = Vector((0.0, D / 2.0 + 0.012, ZT))

# ---------------------------------------------------------------------------
# Scene reset
# ---------------------------------------------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'


def link(obj):
    scene.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# Procedural textures painted with numpy (exportable images, packed into GLB)
# ---------------------------------------------------------------------------
def _tile_noise(size, cells, rng):
    """Seamless value noise via bicubic-ish upsampling of a periodic grid."""
    g = rng.random((cells, cells)).astype(np.float32)
    x = np.arange(size, dtype=np.float32) * cells / size
    i0 = np.floor(x).astype(int)
    f = x - i0
    f = f * f * (3 - 2 * f)
    i1 = (i0 + 1) % cells
    i0 = i0 % cells
    # interpolate rows then columns
    a = g[i0][:, i0]
    b = g[i0][:, i1]
    c = g[i1][:, i0]
    d = g[i1][:, i1]
    fx = f[None, :]
    fy = f[:, None]
    top = a * (1 - fx) + b * fx
    bot = c * (1 - fx) + d * fx
    return top * (1 - fy) + bot * fy


def fbm(size, base_cells, octaves, rng, gain=0.5):
    out = np.zeros((size, size), np.float32)
    amp, tot = 1.0, 0.0
    cells = base_cells
    for _ in range(octaves):
        out += amp * _tile_noise(size, cells, rng)
        tot += amp
        amp *= gain
        cells *= 2
    return out / tot


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def srgb_to_lin(c):
    c = np.asarray(c, np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def make_image(name, rgb, non_color=False):
    """rgb: HxWx3 float array in display (sRGB) space for colour maps."""
    h, w, _ = rgb.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=False)
    if non_color:
        img.colorspace_settings.name = 'Non-Color'
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.clip(rgb, 0, 1)
    img.pixels.foreach_set(px.ravel())
    img.file_format = 'PNG'
    img.pack()
    return img


def hex_rgb(hx):
    hx = hx.lstrip('#')
    return np.array([int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], np.float32)


def lerp_col(c0, c1, t):
    return c0[None, None, :] * (1 - t[..., None]) + c1[None, None, :] * t[..., None]


def height_to_normal(hgt, strength):
    dx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * strength
    dy = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0)) * strength
    n = np.dstack([-dx, -dy, np.ones_like(hgt)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


def _aniso_noise(size, cx, cy, rng):
    """Seamless value noise with separate cell counts along X (cx) and Y (cy)."""
    g = rng.random((cy, cx)).astype(np.float32)

    def axis(n_cells):
        t = np.arange(size, dtype=np.float32) * n_cells / size
        i0 = np.floor(t).astype(int)
        f = t - i0
        f = f * f * (3 - 2 * f)
        return i0 % n_cells, (i0 + 1) % n_cells, f
    x0, x1, fx = axis(cx)
    y0, y1, fy = axis(cy)
    top = g[y0][:, x0] * (1 - fx[None, :]) + g[y0][:, x1] * fx[None, :]
    bot = g[y1][:, x0] * (1 - fx[None, :]) + g[y1][:, x1] * fx[None, :]
    return top * (1 - fy[:, None]) + bot * fy[:, None]


def aniso_fbm(size, cx, cy, octaves, rng, gain=0.5):
    out = np.zeros((size, size), np.float32)
    amp, tot = 1.0, 0.0
    for _ in range(octaves):
        out += amp * _aniso_noise(size, cx, cy, rng)
        tot += amp
        amp *= gain
        cx, cy = cx * 2, cy * 2
    return out / tot


def tex_wood(size=1024):
    """Weathered grey-green planks; grain runs along U (image X)."""
    rng = np.random.default_rng(SEED + 1)
    yy = np.mgrid[0:size, 0:size][0].astype(np.float32) / size
    streak = aniso_fbm(size, 2, 40, 5, rng)
    streak2 = aniso_fbm(size, 3, 24, 4, rng)
    warp = aniso_fbm(size, 3, 5, 3, rng)
    blotch = fbm(size, 3, 4, rng)
    phase = yy * 17.0 + warp * 1.1 + 0.35 * np.sin(yy * 2 * np.pi * 3.0)
    line = (0.5 + 0.5 * np.cos(2 * np.pi * phase)) ** 16
    fine = aniso_fbm(size, 8, 160, 2, rng)
    c_dark = hex_rgb('2c3433')
    c_mid = hex_rgb('434c4a')
    c_light = hex_rgb('69716d')
    col = lerp_col(c_dark, c_mid, smoothstep(0.3, 0.7, streak))
    lt = smoothstep(0.6, 0.8, streak2) * 0.75
    col = col * (1 - lt[..., None]) + c_light[None, None, :] * lt[..., None]
    col *= (1 - 0.16 * line[..., None])
    col *= (0.9 + 0.2 * fine[..., None])
    tint = lerp_col(hex_rgb('4a5964'), hex_rgb('55674a'), smoothstep(0.35, 0.65, blotch))
    col = col * 0.8 + tint * 0.2
    hgt = 0.7 * streak + 0.5 * fine - 0.25 * line
    nrm = height_to_normal(hgt, 2.0)
    rough = 0.85 + 0.1 * (streak - 0.5)
    return col, nrm, rough


def tex_iron(size=512):
    rng = np.random.default_rng(SEED + 2)
    n1 = fbm(size, 4, 5, rng)
    n2 = fbm(size, 8, 4, rng)
    n3 = fbm(size, 32, 2, rng)
    base = lerp_col(hex_rgb('4b4e51'), hex_rgb('77797c'), smoothstep(0.3, 0.75, n2))
    rust_m = smoothstep(0.6, 0.74, n1 + 0.25 * (n3 - 0.5)) + 0.35 * smoothstep(0.72, 0.85, n3)
    rust_m = np.clip(rust_m, 0, 1)
    rust = lerp_col(hex_rgb('5c4030'), hex_rgb('8a5c3a'), n3)
    col = base * (1 - rust_m[..., None]) + rust * rust_m[..., None]
    hgt = n2 * 0.6 + n3 * 0.4 + rust_m * 0.3
    nrm = height_to_normal(hgt, 6.0)
    rough = 0.6 + 0.12 * (n2 - 0.5) + 0.3 * rust_m
    metal = 0.75 - 0.5 * rust_m
    return col, nrm, rough, metal


def tex_brass(size=512):
    rng = np.random.default_rng(SEED + 3)
    n1 = fbm(size, 4, 5, rng)
    n2 = fbm(size, 16, 3, rng)
    col = lerp_col(hex_rgb('76592e'), hex_rgb('bb9a5c'), smoothstep(0.25, 0.75, n2 * 0.6 + n1 * 0.4))
    grime = smoothstep(0.55, 0.75, n1)
    col = col * (1 - 0.45 * grime[..., None]) + hex_rgb('3f4a3a')[None, None, :] * 0.45 * grime[..., None]
    rough = 0.38 + 0.35 * grime
    metal = 0.95 - 0.5 * grime
    nrm = height_to_normal(n2 * 0.5 + n1 * 0.5, 4.0)
    return col, nrm, rough, metal


def tex_sand(size=512):
    rng = np.random.default_rng(SEED + 4)
    n1 = fbm(size, 4, 4, rng)
    n2 = fbm(size, 64, 2, rng)
    speck = rng.random((size, size)).astype(np.float32)
    col = lerp_col(hex_rgb('9a8768'), hex_rgb('cdb993'), smoothstep(0.25, 0.75, n1 * 0.7 + n2 * 0.3))
    dark = (speck > 0.985).astype(np.float32)
    light = (speck < 0.012).astype(np.float32)
    col = col * (1 - 0.35 * dark[..., None]) + 0.25 * light[..., None]
    nrm = height_to_normal(n2 * 0.7 + speck * 0.15 + n1 * 0.5, 3.0)
    return col, nrm


def pack_orm(rough, metal=None):
    """glTF metallicRoughness texture: G = roughness, B = metallic."""
    h, w = rough.shape
    arr = np.zeros((h, w, 3), np.float32)
    arr[..., 0] = 1.0
    arr[..., 1] = rough
    arr[..., 2] = 0.0 if metal is None else metal
    return arr


# ---------------------------------------------------------------------------
# Materials (Principled BSDF only; image textures are packed into the GLB)
# ---------------------------------------------------------------------------
def _lin(hx):
    return tuple(float(v) for v in srgb_to_lin(hex_rgb(hx))) + (1.0,)


def make_material(name, color='#808080', metallic=0.0, roughness=0.5,
                  col_img=None, nrm_img=None, orm_img=None, nrm_strength=1.0,
                  emission=None, emission_strength=0.0, specular=0.5,
                  ior=1.5, coat=0.0):
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    out = nt.nodes.get("Material Output")
    bsdf.inputs['Base Color'].default_value = _lin(color)
    bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = roughness
    bsdf.inputs['IOR'].default_value = ior
    bsdf.inputs['Specular IOR Level'].default_value = specular
    if coat > 0:
        bsdf.inputs['Coat Weight'].default_value = coat
        bsdf.inputs['Coat Roughness'].default_value = 0.08
    uvn = None
    if col_img or nrm_img or orm_img:
        uvn = nt.nodes.new('ShaderNodeUVMap')
        uvn.uv_map = "UVMap"
        uvn.location = (-1100, 0)
    if col_img is not None:
        tn = nt.nodes.new('ShaderNodeTexImage')
        tn.image = col_img
        tn.location = (-700, 300)
        nt.links.new(uvn.outputs['UV'], tn.inputs['Vector'])
        nt.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
    if orm_img is not None:
        tn = nt.nodes.new('ShaderNodeTexImage')
        tn.image = orm_img
        tn.location = (-700, 0)
        nt.links.new(uvn.outputs['UV'], tn.inputs['Vector'])
        sep = nt.nodes.new('ShaderNodeSeparateColor')
        sep.location = (-400, 0)
        nt.links.new(tn.outputs['Color'], sep.inputs['Color'])
        nt.links.new(sep.outputs['Green'], bsdf.inputs['Roughness'])
        nt.links.new(sep.outputs['Blue'], bsdf.inputs['Metallic'])
    if nrm_img is not None:
        tn = nt.nodes.new('ShaderNodeTexImage')
        tn.image = nrm_img
        tn.location = (-700, -300)
        nt.links.new(uvn.outputs['UV'], tn.inputs['Vector'])
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.location = (-400, -300)
        nm.inputs['Strength'].default_value = nrm_strength
        nt.links.new(tn.outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
    if emission is not None and emission_strength > 0:
        bsdf.inputs['Emission Color'].default_value = _lin(emission)
        bsdf.inputs['Emission Strength'].default_value = emission_strength
    mat.diffuse_color = _lin(color)
    return mat


print("Painting textures ...")
_wc, _wn, _wr = tex_wood(1024)
IMG_WOOD = make_image("T_Wood_Color", _wc)
IMG_WOOD_N = make_image("T_Wood_Normal", _wn, non_color=True)
_wcs = _wc[::2, ::2] * np.array([0.5, 0.53, 0.53], np.float32)
IMG_WOOD_IN = make_image("T_WoodInside_Color", _wcs)
_ic, _in, _ir, _im = tex_iron(512)
IMG_IRON = make_image("T_Iron_Color", _ic)
IMG_IRON_N = make_image("T_Iron_Normal", _in, non_color=True)
IMG_IRON_ORM = make_image("T_Iron_ORM", pack_orm(_ir, _im), non_color=True)
_bc, _bn, _br, _bmt = tex_brass(512)
IMG_BRASS = make_image("T_Brass_Color", _bc)
IMG_BRASS_N = make_image("T_Brass_Normal", _bn, non_color=True)
IMG_BRASS_ORM = make_image("T_Brass_ORM", pack_orm(_br, _bmt), non_color=True)
_sc, _sn = tex_sand(512)
IMG_SAND = make_image("T_Sand_Color", _sc)
IMG_SAND_N = make_image("T_Sand_Normal", _sn, non_color=True)

M_WOOD = make_material("Wood", '#56635f', 0.0, 0.85, IMG_WOOD, IMG_WOOD_N, nrm_strength=0.6)
M_WOOD_IN = make_material("WoodInside", '#2c3433', 0.0, 0.9, IMG_WOOD_IN, IMG_WOOD_N, nrm_strength=0.4)
M_IRON = make_material("Iron", '#6e6f70', 0.8, 0.55, IMG_IRON, IMG_IRON_N, IMG_IRON_ORM, nrm_strength=0.5)
M_BRASS = make_material("Brass", '#b08a48', 0.95, 0.45, IMG_BRASS, IMG_BRASS_N, IMG_BRASS_ORM, nrm_strength=0.4)
M_SAND = make_material("Sand", '#d2b987', 0.0, 0.95, IMG_SAND, IMG_SAND_N, nrm_strength=0.9)
M_GOLD = make_material("Gold", '#ffcf4a', 0.85, 0.27)
M_GOLD_DEEP = make_material("GoldDeep", '#a8761e', 0.85, 0.45)
M_GOBLET = make_material("GobletGold", '#dcbc82', 1.0, 0.3)
M_RUBY = make_material("Ruby", '#d4002c', 0.0, 0.04, emission='#ff1040', emission_strength=0.12, specular=1.0, ior=1.76)
M_EMERALD = make_material("Emerald", '#0ea828', 0.0, 0.04, emission='#20ff40', emission_strength=0.1, specular=1.0, ior=1.58)
M_SAPPHIRE = make_material("Sapphire", '#1236e0', 0.0, 0.04, emission='#2040ff', emission_strength=0.15, specular=1.0, ior=1.76)
M_AMETHYST = make_material("PinkGem", '#e0209a', 0.0, 0.05, emission='#ff30b0', emission_strength=0.2, specular=1.0, ior=1.6)
M_PEARL = make_material("Pearl", '#f1e8da', 0.0, 0.28, coat=0.6)
M_ALGAE = make_material("Algae", '#536f2a', 0.0, 0.8)
M_MOSS = make_material("Moss", '#405f27', 0.0, 0.88)
M_BARNACLE = make_material("Barnacle", '#b0a795', 0.0, 0.85)
M_DARK = make_material("DarkHole", '#151515', 0.0, 0.9)
M_BARN_IN = make_material("BarnacleInside", '#5e554a', 0.0, 0.9)
M_PEBBLE = make_material("Pebble", '#857d72', 0.0, 0.75)


# ---------------------------------------------------------------------------
# Mesh building helpers
# ---------------------------------------------------------------------------
def _perp(n):
    a = Vector((1, 0, 0)) if abs(n.x) < 0.9 else Vector((0, 1, 0))
    return (a - n * a.dot(n)).normalized()


class Builder:
    """Accumulates parts (each a small bmesh) into one object mesh."""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.bm.loops.layers.uv.new("UVMap")
        self.mats = []

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def add(self, pbm, mat, uv='box', scale=1.0, grain=(1, 0, 0), smooth=False,
            offset=None, cyl_center=(0.0, 0.0), sharp_angle=None):
        uvl = pbm.loops.layers.uv.get("UVMap") or pbm.loops.layers.uv.new("UVMap")
        if offset is None:
            offset = (random.random() * 7.0, random.random() * 7.0)
        g = Vector(grain).normalized()
        idx = None if callable(mat) else self._mi(mat)
        pbm.normal_update()
        for f in pbm.faces:
            f.material_index = self._mi(mat(f)) if idx is None else idx
            f.smooth = smooth
            n = f.normal
            if uv == 'box':
                if abs(n.dot(g)) > 0.92 or n.length < 0.5:
                    ud = _perp(n) if n.length > 0.5 else Vector((1, 0, 0))
                else:
                    ud = (g - n * g.dot(n)).normalized()
                vd = n.cross(ud)
                for l in f.loops:
                    p = l.vert.co
                    l[uvl].uv = (p.dot(ud) * scale + offset[0], p.dot(vd) * scale + offset[1])
            elif uv == 'cyl':
                cy, cz = cyl_center
                for l in f.loops:
                    p = l.vert.co
                    ang = math.atan2(p.z - cz, p.y - cy)
                    l[uvl].uv = (p.x * scale + offset[0], ang * R * scale + offset[1])
            elif uv == 'xy':
                for l in f.loops:
                    p = l.vert.co
                    l[uvl].uv = (p.x * scale + offset[0], p.y * scale + offset[1])
            else:
                for l in f.loops:
                    l[uvl].uv = (0.5, 0.5)
        if smooth and sharp_angle is not None:
            for e in pbm.edges:
                if len(e.link_faces) == 2:
                    a = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
                    if a > math.radians(sharp_angle):
                        e.smooth = False
        tmp = bpy.data.meshes.new("_tmp")
        pbm.to_mesh(tmp)
        self.bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        pbm.free()

    def finish(self, weighted=True, origin=None):
        # triangulate here (fixed quad split) so the exported index order is reproducible
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces[:], quad_method='FIXED', ngon_method='EAR_CLIP')
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        obj = bpy.data.objects.new(self.name, me)
        link(obj)
        if origin is not None:
            me.transform(Matrix.Translation(-Vector(origin)))
            obj.location = Vector(origin)
        if weighted:
            mod = obj.modifiers.new("WN", 'WEIGHTED_NORMAL')
            mod.mode = 'FACE_AREA'
            mod.keep_sharp = True
            mod.weight = 50
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            bpy.ops.object.modifier_apply(modifier=mod.name)
            obj.select_set(False)
        return obj


def xf(bm, M):
    bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
    return bm


def bevel_all(bm, width, segments=1):
    if width <= 0:
        return bm
    bmesh.ops.bevel(bm, geom=list(bm.verts) + list(bm.edges), offset=width,
                    offset_type='OFFSET', segments=segments, profile=0.5,
                    affect='EDGES', clamp_overlap=True)
    return bm


def box(sx, sy, sz, center=(0, 0, 0), bev=0.0, rot=None, segs=1):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    xf(bm, Matrix.Diagonal((sx, sy, sz, 1.0)))
    bevel_all(bm, bev, segs)
    M = Matrix.Translation(center)
    if rot is not None:
        M = M @ Euler(rot).to_matrix().to_4x4()
    return xf(bm, M)


def cylinder(r, h, segs=12, center=(0, 0, 0), bev=0.0, r2=None, caps=True):
    """Cylinder along Z centred at origin before transform."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, cap_tris=False, segments=segs,
                          radius1=r, radius2=r if r2 is None else r2, depth=h)
    bevel_all(bm, bev)
    return xf(bm, Matrix.Translation(center))


def lathe(profile, segs=16, close_top=False, close_bottom=False):
    """profile: list of (radius, z) from bottom to top, revolved around Z.
    Zero radius points become single pole vertices (no merge step, fully deterministic)."""
    bm = bmesh.new()
    rings = []
    for (r, z) in profile:
        if r < 1e-9:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / segs),
                                        r * math.sin(2 * math.pi * i / segs), z)) for i in range(segs)])
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        if len(a) == 1 and len(b) == 1:
            continue
        for i in range(segs):
            j = (i + 1) % segs
            if len(a) == 1:
                bm.faces.new((a[0], b[j], b[i]))
            elif len(b) == 1:
                bm.faces.new((a[i], a[j], b[0]))
            else:
                bm.faces.new((a[i], a[j], b[j], b[i]))
    if close_bottom and len(rings[0]) > 1:
        bm.faces.new(list(reversed(rings[0])))
    if close_top and len(rings[-1]) > 1:
        bm.faces.new(rings[-1])
    return bm


def uv_sphere(r, segs=7, rings=5):
    prof = [(r * math.sin(math.pi * k / rings), -r * math.cos(math.pi * k / rings)) for k in range(rings + 1)]
    prof[0] = (0.0, -r)
    prof[-1] = (0.0, r)
    return lathe(prof, segs)


def torus(R_, r_, seg_major=16, seg_minor=8, arc=2 * math.pi, closed=True):
    """Torus in XY plane around Z axis. Optional partial arc."""
    bm = bmesh.new()
    n_major = seg_major if closed else seg_major + 1
    rings = []
    for i in range(n_major):
        a = arc * i / seg_major
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(seg_minor):
            b = 2 * math.pi * j / seg_minor
            rr = R_ + r_ * math.cos(b)
            ring.append(bm.verts.new((rr * ca, rr * sa, r_ * math.sin(b))))
        rings.append(ring)
    last = len(rings) if closed else len(rings) - 1
    for i in range(last):
        a = rings[i]
        b = rings[(i + 1) % len(rings)]
        for j in range(seg_minor):
            k = (j + 1) % seg_minor
            bm.faces.new((a[j], b[j], b[k], a[k]))
    if not closed:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    return bm


def dome(r, h, segs=8):
    """Low-poly rivet head; base at z=0 pointing +Z."""
    prof = [(r, 0.0), (r * 0.7, h * 0.78)]
    bm = lathe(prof, segs)
    top = bm.verts.new((0, 0, h))
    ring = [v for v in bm.verts if abs(v.co.z - h * 0.78) < 1e-7]
    ring.sort(key=lambda v: math.atan2(v.co.y, v.co.x))
    for i in range(len(ring)):
        bm.faces.new((ring[i], ring[(i + 1) % len(ring)], top))
    return bm


def basis(ex, ey, ez, pos=(0, 0, 0)):
    """Matrix whose columns are the images of the local X, Y, Z axes."""
    m = Matrix((ex, ey, ez)).transposed().to_4x4()
    m.translation = Vector(pos)
    return m


def orient_matrix(pos, normal, up_hint=(0, 0, 1), spin=0.0):
    """Matrix mapping local +Z to `normal` at `pos`."""
    n = Vector(normal).normalized()
    up = Vector(up_hint)
    if abs(n.dot(up)) > 0.95:
        up = Vector((0, 1, 0)) if abs(n.y) < 0.95 else Vector((1, 0, 0))
    x = up.cross(n).normalized()
    y = n.cross(x)
    m = Matrix((x, y, n)).transposed().to_4x4()
    m = m @ Matrix.Rotation(spin, 4, 'Z')
    m.translation = Vector(pos)
    return m


def prism_from_polygon(pts, z0, z1, tri=True):
    """Extrude a 2D polygon (counter-clockwise list of (x, y)) from z0 to z1."""
    bm = bmesh.new()
    bot = [bm.verts.new((x, y, z0)) for (x, y) in pts]
    top = [bm.verts.new((x, y, z1)) for (x, y) in pts]
    n = len(pts)
    bm.faces.new(list(reversed(bot)))
    bm.faces.new(top)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if tri:
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    return bm


# ---------------------------------------------------------------------------
# Shared constants for hardware
# ---------------------------------------------------------------------------
T = 0.045      # wall / plank thickness
BT = 0.014     # iron band protrusion
CW = 0.07      # corner band width
TOP_B = (ZT - 0.062, ZT + 0.0)     # top rim band z-range
BOT_B = (Z0 + 0.0, Z0 + 0.06)      # bottom band z-range
STRAP_X = (-0.22, 0.22)
STRAP_W = 0.062
HS = 0.05      # lid skirt height
ZC = ZT + HS   # lid arc centre height (closed)
RIVET_R = 0.0105
RIVET_H = 0.0085
WOOD_SCALE = 1.6
GOLD_SCALE = 1.0


def jitter(a):
    return (random.random() * 2 - 1) * a


def add_rivet(b, pos, normal, mat=None, scale=1.0):
    bm = dome(RIVET_R * scale, RIVET_H * scale, 8)
    xf(bm, orient_matrix(pos, normal, spin=random.random()))
    b.add(bm, mat or M_IRON, uv='box', scale=4.0, smooth=True)


def rivet_line(b, p0, p1, normal, spacing, mat=None):
    p0, p1 = Vector(p0), Vector(p1)
    L = (p1 - p0).length
    n = max(1, int(round(L / spacing)))
    for i in range(n + 1):
        add_rivet(b, p0.lerp(p1, i / n), normal, mat)


# ---------------------------------------------------------------------------
# Chest body
# ---------------------------------------------------------------------------
print("Building chest body ...")
body = Builder("ChestBody")

# --- wooden planks (three per wall, slight hand-made irregularity)
plank_h = H / 3.0
for k in range(3):
    z0 = Z0 + k * plank_h
    zc = z0 + plank_h / 2
    for side in (-1, 1):   # front (-1) / back (+1)
        out = jitter(0.0015)
        bm = box(W, T, plank_h - 0.004, (0, side * (D / 2 - T / 2) + side * out, zc), bev=0.007,
                 rot=(jitter(0.010), 0, jitter(0.002)))
        body.add(bm, M_WOOD, scale=WOOD_SCALE, grain=(1, 0, 0))
        bm = box(T, D - 2 * T, plank_h - 0.004, (side * (W / 2 - T / 2) + side * out, 0, zc),
                 bev=0.007, rot=(0, jitter(0.012), 0))
        body.add(bm, M_WOOD, scale=WOOD_SCALE, grain=(0, 1, 0))
# bottom board (keeps the box closed for any viewing angle)
body.add(box(W - 0.02, D - 0.02, 0.03, (0, 0, Z0 + 0.015)), M_WOOD_IN, scale=WOOD_SCALE)

# --- iron rim band (top) and bottom band, built from 4 pieces each
for (za, zb) in (TOP_B, BOT_B):
    hz = zb - za
    zc = (za + zb) / 2
    inner = T + 0.004 if za > Z0 + 0.1 else T * 0.5
    for side in (-1, 1):
        y_out = side * (D / 2 + BT)
        y_in = side * (D / 2 - inner)
        body.add(box(W + 2 * BT, abs(y_out - y_in), hz, (0, (y_out + y_in) / 2, zc), bev=0.005),
                 M_IRON, scale=2.0)
        x_out = side * (W / 2 + BT)
        x_in = side * (W / 2 - inner)
        ylen = D - 2 * inner
        body.add(box(abs(x_out - x_in), ylen, hz, ((x_out + x_in) / 2, 0, zc), bev=0.005),
                 M_IRON, scale=2.0)

# --- vertical iron corner bands
zv0, zv1 = BOT_B[1], TOP_B[0]
for sx in (-1, 1):
    for sy in (-1, 1):
        cx = sx * (W / 2 + BT - (CW + BT) / 2)
        cy = sy * (D / 2 + BT - (CW + BT) / 2)
        body.add(box(CW + BT, CW + BT, zv1 - zv0 + 0.004, (cx, cy, (zv0 + zv1) / 2), bev=0.005),
                 M_IRON, scale=2.0)

# --- brass vertical straps on front and back
STRAP_T = 0.019
for sy in (-1, 1):
    for x in STRAP_X:
        y = sy * (D / 2 + STRAP_T / 2 - 0.004)
        body.add(box(STRAP_W, STRAP_T, ZT - Z0 + 0.002, (x, y, (Z0 + ZT) / 2 + 0.002), bev=0.005),
                 M_BRASS, scale=2.0)

# --- brass corner brackets (8)
BRK = 0.125
for sx in (-1, 1):
    for sy in (-1, 1):
        for top in (True, False):
            za, zb = (ZT - 0.088, ZT - 0.0) if top else (Z0 - 0.004, Z0 + 0.088)
            ext = BT + 0.008
            x_out, x_in = sx * (W / 2 + ext), sx * (W / 2 - BRK)
            y_out, y_in = sy * (D / 2 + ext), sy * (D / 2 - BRK)
            body.add(box(abs(x_out - x_in), abs(y_out - y_in), zb - za,
                         ((x_out + x_in) / 2, (y_out + y_in) / 2, (za + zb) / 2), bev=0.008),
                     M_BRASS, scale=2.0)
            # rivets on the bracket faces
            zr = (za + zb) / 2
            add_rivet(body, (sx * (W / 2 - BRK * 0.55), sy * (D / 2 + ext), zr), (0, sy, 0))
            add_rivet(body, (sx * (W / 2 + ext), sy * (D / 2 - BRK * 0.55), zr), (sx, 0, 0))

# --- rivets along corner bands and straps
zr0, zr1 = Z0 + 0.13, ZT - 0.125
for sx in (-1, 1):
    for sy in (-1, 1):
        xc = sx * (W / 2 + BT - (CW + BT) / 2 - 0.004)
        yc = sy * (D / 2 + BT - (CW + BT) / 2 - 0.004)
        rivet_line(body, (xc, sy * (D / 2 + BT), zr0), (xc, sy * (D / 2 + BT), zr1), (0, sy, 0), 0.075)
        rivet_line(body, (sx * (W / 2 + BT), yc, zr0), (sx * (W / 2 + BT), yc, zr1), (sx, 0, 0), 0.075)
    for x in STRAP_X:
        for sy2 in (-1, 1):
            y = sy2 * (D / 2 + STRAP_T - 0.004)
            rivet_line(body, (x, y, Z0 + 0.03), (x, y, ZT - 0.03), (0, sy2, 0), 0.072)
# rivets on the top band (front + sides)
for x in (-0.36, -0.10, 0.10, 0.36):
    add_rivet(body, (x, -(D / 2 + BT), (TOP_B[0] + TOP_B[1]) / 2), (0, -1, 0))
for sx in (-1, 1):
    for y in (-0.12, 0.12):
        add_rivet(body, (sx * (W / 2 + BT), y, (TOP_B[0] + TOP_B[1]) / 2), (sx, 0, 0))
    for y in (-0.16, 0.0, 0.16):
        add_rivet(body, (sx * (W / 2 + BT), y, (BOT_B[0] + BOT_B[1]) / 2 + 0.005), (sx, 0, 0))
for x in (-0.36, -0.10, 0.10, 0.36):
    add_rivet(body, (x, -(D / 2 + BT), (BOT_B[0] + BOT_B[1]) / 2 + 0.005), (0, -1, 0))

# --- front lock plate (brass) with iron staple
LP_Z = (ZT - 0.145, ZT + 0.0)
LP_T = 0.022
lp_y = -(D / 2 + LP_T / 2)
body.add(box(0.14, LP_T, LP_Z[1] - LP_Z[0], (0, lp_y, (LP_Z[0] + LP_Z[1]) / 2), bev=0.008),
         M_BRASS, scale=2.0)
for x in (-0.045, 0.045):
    for z in (LP_Z[0] + 0.025, LP_Z[1] - 0.022):
        add_rivet(body, (x, -(D / 2 + LP_T), z), (0, -1, 0), scale=0.9)
STAPLE_Z = ZT - 0.075
STAPLE_Y = -(D / 2 + LP_T)
bm = torus(0.024, 0.0065, 10, 6, arc=math.pi, closed=False)
# torus lies in XY around Z; rotate so the half ring sticks out of the plate (-Y) in the YZ plane
xf(bm, Matrix.Translation((0, STAPLE_Y + 0.002, STAPLE_Z)) @ basis((0, 0, 1), (0, -1, 0), (1, 0, 0)))
body.add(bm, M_IRON, scale=4.0, smooth=True)

# --- back hinges (barrels on the hinge axis)
for x in (-0.30, 0.30):
    bm = cylinder(0.016, 0.09, 10)
    xf(bm, Matrix.Translation((x, D / 2 + 0.012, ZT)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'))
    body.add(bm, M_IRON, scale=4.0, smooth=True, sharp_angle=50)
    body.add(box(0.07, 0.008, 0.09, (x, D / 2 + BT + 0.003, ZT - 0.06), bev=0.003), M_IRON, scale=3.0)

# --- side ring handles
for sx in (-1, 1):
    xs = sx * (W / 2)
    zb = ZT - 0.105
    # mounting block + loop
    body.add(box(0.03, 0.075, 0.05, (xs + sx * 0.012, 0, zb), bev=0.007), M_IRON, scale=3.0)
    for y in (-0.025, 0.025):
        add_rivet(body, (xs + sx * 0.027, y, zb + 0.004), (sx, 0, 0), scale=0.8)
    bm = torus(0.016, 0.0065, 8, 6, arc=math.pi, closed=False)
    xf(bm, Matrix.Translation((xs + sx * 0.026, 0, zb - 0.024)) @ basis((0, 0, 1), (sx, 0, 0), (0, sx, 0)))
    body.add(bm, M_IRON, scale=4.0, smooth=True)
    # the ring itself, hanging flat against the side, slightly tilted out at the bottom
    ring_r = 0.072
    bm = torus(ring_r, 0.0125, 18, 8)
    M = (Matrix.Translation((xs + sx * 0.035, 0.0, zb - 0.03 - ring_r))
         @ Matrix.Rotation(sx * math.radians(8), 4, 'Y')
         @ Matrix.Rotation(math.pi / 2, 4, 'Y'))
    xf(bm, M)
    body.add(bm, M_IRON, scale=4.0, smooth=True)


# ---------------------------------------------------------------------------
# Lid (built closed in world space, origin moved to the hinge, then opened)
# ---------------------------------------------------------------------------
print("Building lid ...")
lid = Builder("Lid")
T_L = 0.04     # lid plank thickness
TE = 0.04      # lid end cap thickness


def lid_outline(off, n_arc=24, skirt=True, a0=math.pi, a1=0.0):
    """Points (y, z) + outward normals along the lid profile at radial offset `off`."""
    rr = R + off
    pts, nrm = [], []
    if skirt:
        pts.append((-rr, ZT + 0.002))
        nrm.append((-1.0, 0.0))
    for i in range(n_arc + 1):
        a = a0 + (a1 - a0) * i / n_arc
        pts.append((rr * math.cos(a), ZC + rr * math.sin(a)))
        nrm.append((math.cos(a), math.sin(a)))
    if skirt:
        pts.append((rr, ZT + 0.002))
        nrm.append((1.0, 0.0))
    return pts, nrm


def ribbon(curve_a, curve_b, x0, x1):
    """Closed-section band between two matching YZ polylines, spanning X [x0, x1]."""
    bm = bmesh.new()
    rows = []
    for (ya, za), (yb, zb) in zip(curve_a, curve_b):
        rows.append([bm.verts.new((x0, ya, za)), bm.verts.new((x1, ya, za)),
                     bm.verts.new((x1, yb, zb)), bm.verts.new((x0, yb, zb))])
    for k in range(len(rows) - 1):
        a, b = rows[k], rows[k + 1]
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(list(reversed(rows[0])))
    bm.faces.new(rows[-1])
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def lid_point(x, ang, off=0.0):
    rr = R + off
    return Vector((x, rr * math.cos(ang), ZC + rr * math.sin(ang)))


def lid_normal(ang):
    return Vector((0.0, math.cos(ang), math.sin(ang)))


def inner_or(mat_out, mat_in, centre):
    """Material chooser: faces facing the lid's inside get mat_in."""
    c = Vector(centre)

    def f(face):
        fc = face.calc_center_median()
        to_c = Vector((0.0, c.y - fc.y, c.z - fc.z))
        if to_c.length < 1e-6:
            return mat_out
        return mat_in if face.normal.dot(to_c.normalized()) > 0.6 else mat_out
    return f


# --- curved planks (4 around the arc), with small gaps between them
XL = W / 2 - TE
n_pl = 4
for k in range(n_pl):
    a0 = math.pi * k / n_pl + math.radians(0.45)
    a1 = math.pi * (k + 1) / n_pl - math.radians(0.45)
    oj = jitter(0.002)
    ca = [(y, z) for (y, z) in lid_outline(oj, 5, False, a0, a1)[0]]
    cb = [(y, z) for (y, z) in lid_outline(oj - T_L, 5, False, a0, a1)[0]]
    bm = ribbon(ca, cb, -XL, XL)
    lid.add(bm, inner_or(M_WOOD, M_WOOD_IN, (0, 0, ZC)), uv='cyl', scale=WOOD_SCALE,
            cyl_center=(0.0, ZC), offset=(random.random() * 5, random.random() * 5))
# backing shell inside the plank thickness: closes the see-through gaps between planks
ca = lid_outline(-0.016, 24, False)[0]
cb = lid_outline(-0.026, 24, False)[0]
lid.add(ribbon(ca, cb, -XL, XL), M_WOOD_IN, uv='cyl', scale=WOOD_SCALE, cyl_center=(0.0, ZC))
# --- skirt planks (front/back)
for sy in (-1, 1):
    bm = box(2 * XL, T_L, HS + 0.004, (0, sy * (R - T_L / 2), ZT + 0.002 + (HS + 0.004) / 2))
    lid.add(bm, inner_or(M_WOOD, M_WOOD_IN, (0, 0, ZC)), scale=WOOD_SCALE)
# --- D-shaped end caps
for sx in (-1, 1):
    pts = lid_outline(0.0, 20, True)[0]
    bm = prism_from_polygon(pts, 0.0, TE)
    xf(bm, basis((0, 1, 0), (0, 0, 1), (1, 0, 0)))
    xf(bm, Matrix.Translation((W / 2 - TE if sx > 0 else -W / 2, 0, 0)))
    bm.normal_update()

    def endcap_mat(face, sx=sx):
        return M_WOOD_IN if face.normal.x * sx < -0.7 else M_WOOD
    lid.add(bm, endcap_mat, scale=WOOD_SCALE, grain=(0, 1, 0))

# --- iron skirt bands (front/back edge of the lid)
for sy in (-1, 1):
    y_out, y_in = sy * (R + BT), sy * (R - 0.6 * T_L)
    lid.add(box(W + 2 * BT, abs(y_out - y_in), HS + 0.01, (0, (y_out + y_in) / 2, ZT + 0.002 + (HS + 0.01) / 2),
                bev=0.005), M_IRON, scale=2.0)
# --- iron bands over the dome ends + on the D faces
for sx in (-1, 1):
    ca = lid_outline(0.0, 20, False)[0]
    cb = lid_outline(BT, 20, False)[0]
    xa, xb = sx * (W / 2 - 0.06), sx * (W / 2 + BT)
    lid.add(ribbon(ca, cb, min(xa, xb), max(xa, xb)), M_IRON, scale=2.0)
    ca = lid_outline(0.0, 20, True)[0]
    cb = lid_outline(-0.062, 20, True)[0]
    xa, xb = sx * (W / 2), sx * (W / 2 + BT)
    lid.add(ribbon(ca, cb, min(xa, xb), max(xa, xb)), M_IRON, scale=2.0)
    # rivets on the end band (D face) and on the dome band
    for i in range(1, 10):
        a = math.pi * i / 10
        p = lid_point(0, a, -0.031)
        add_rivet(lid, (sx * (W / 2 + BT), p.y, p.z), (sx, 0, 0))
        q = lid_point(sx * (W / 2 - 0.024), a, BT)
        if 0.1 < a < math.pi - 0.1:
            add_rivet(lid, q, lid_normal(a))
# --- brass corner brackets on the lid
for sx in (-1, 1):
    for sy in (-1, 1):
        ext = BT + 0.008
        x_out, x_in = sx * (W / 2 + ext), sx * (W / 2 - 0.11)
        y_out, y_in = sy * (R + ext), sy * (R - 0.10)
        za, zb = ZT + 0.002, ZC + 0.03
        lid.add(box(abs(x_out - x_in), abs(y_out - y_in), zb - za,
                    ((x_out + x_in) / 2, (y_out + y_in) / 2, (za + zb) / 2), bev=0.008), M_BRASS, scale=2.0)
        zr = (za + zb) / 2
        add_rivet(lid, (sx * (W / 2 - 0.06), sy * (R + ext), zr), (0, sy, 0))
        add_rivet(lid, (sx * (W / 2 + ext), sy * (R - 0.055), zr), (sx, 0, 0))
# --- brass straps over the dome
LS_T = 0.016
for x in STRAP_X:
    ca = lid_outline(-0.002, 18, False)[0]
    cb = lid_outline(LS_T, 18, False)[0]
    lid.add(ribbon(ca, cb, x - STRAP_W / 2, x + STRAP_W / 2), M_BRASS, scale=2.0)
    for sy in (-1, 1):
        lid.add(box(STRAP_W, 0.01, HS + 0.012,
                    (x, sy * (R + BT + 0.003), ZT + 0.002 + (HS + 0.012) / 2), bev=0.004), M_BRASS, scale=2.0)
        add_rivet(lid, (x, sy * (R + BT + 0.008), ZT + 0.03), (0, sy, 0))
    for i in range(1, 9):
        a = math.pi * i / 9
        add_rivet(lid, lid_point(x, a, LS_T), lid_normal(a))
# rivets along the front/back skirt bands
for sy in (-1, 1):
    for x in (-0.36, -0.11, 0.11, 0.36):
        if sy < 0 and abs(x) < 0.1:
            continue
        add_rivet(lid, (x, sy * (R + BT), ZT + 0.03), (0, sy, 0))

# --- hasp: brass hinge plate, iron barrel, hanging iron tongue with slot
HP_Y = -(R + BT)
lid.add(box(0.12, 0.012, 0.075, (0, HP_Y - 0.004, ZT + 0.006 + 0.0375), bev=0.005), M_BRASS, scale=2.0)
for x in (-0.042, 0.042):
    add_rivet(lid, (x, HP_Y - 0.010, ZT + 0.058), (0, -1, 0), scale=0.85)
bm = cylinder(0.0105, 0.07, 10)
xf(bm, Matrix.Translation((0, HP_Y - 0.017, ZT + 0.016)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'))
lid.add(bm, M_IRON, scale=4.0, smooth=True, sharp_angle=50)
tongue = [(-0.03, 0.016)] + [(-0.03, -0.085)]
for i in range(1, 8):
    a = math.pi + math.pi * i / 8
    tongue.append((0.03 * math.cos(a), -0.085 + 0.03 * math.sin(a)))
tongue += [(0.03, -0.085), (0.03, 0.016)]
bm = prism_from_polygon(tongue, R + BT + 0.013, R + BT + 0.022)
xf(bm, basis((1, 0, 0), (0, 0, 1), (0, -1, 0)))
xf(bm, Matrix.Translation((0, 0, ZT)))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
lid.add(bm, M_IRON, scale=3.0)
def keyhole(cx, cz, r, w_top, w_bot, depth, n=12):
    """Keyhole outline (CCW): circle on top, tapered slot below."""
    pts = []
    for i in range(n + 1):
        a = math.radians(-60) + math.radians(300) * i / n
        pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    pts += [(cx - w_bot / 2, cz - depth), (cx + w_bot / 2, cz - depth)]
    return pts


slot = keyhole(0.0, -0.066, 0.011, 0.011, 0.015, 0.036)
bm = prism_from_polygon(slot, R + BT + 0.0215, R + BT + 0.0235)
xf(bm, basis((1, 0, 0), (0, 0, 1), (0, -1, 0)))
xf(bm, Matrix.Translation((0, 0, ZT)))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
lid.add(bm, M_DARK, uv=None)


# ---------------------------------------------------------------------------
# Padlock hanging from the staple on the front lock plate
# ---------------------------------------------------------------------------
print("Building padlock ...")
pad = Builder("Padlock")
EYE = Vector((0.0, STAPLE_Y - 0.012, STAPLE_Z - 0.006))
SH_R, SH_W, SH_LEG = 0.032, 0.0095, 0.04
pad_parts = []
bm = torus(SH_R, SH_W, 12, 8, arc=math.pi, closed=False)
xf(bm, Matrix.Translation((0, 0, -SH_R)) @ basis((1, 0, 0), (0, 0, 1), (0, -1, 0)))
pad_parts.append((bm, M_IRON, True))
for sx in (-1, 1):
    bm = cylinder(SH_W, SH_LEG, 8, center=(sx * SH_R, 0, -SH_R - SH_LEG / 2), caps=False)
    pad_parts.append((bm, M_IRON, True))
PB_W, PB_TOP, PB_T = 0.13, -SH_R - SH_LEG + 0.004, 0.042
outline = [(-PB_W / 2, PB_TOP), (-PB_W / 2, PB_TOP - 0.065)]
for i in range(1, 10):
    a = math.pi + math.pi * i / 10
    outline.append((PB_W / 2 * math.cos(a), PB_TOP - 0.065 + 0.07 * math.sin(a)))
outline += [(PB_W / 2, PB_TOP - 0.065), (PB_W / 2, PB_TOP)]
bm = prism_from_polygon(outline, -PB_T / 2, PB_T / 2, tri=False)
bevel_all(bm, 0.009)
xf(bm, basis((1, 0, 0), (0, 0, 1), (0, -1, 0)))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
pad_parts.append((bm, M_IRON, False))
kh = keyhole(0.0, PB_TOP - 0.06, 0.012, 0.01, 0.018, 0.045)
bm = prism_from_polygon(kh, PB_T / 2 - 0.002, PB_T / 2 + 0.0015)
xf(bm, basis((1, 0, 0), (0, 0, 1), (0, -1, 0)))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
pad_parts.append((bm, M_DARK, False))
PAD_M = (Matrix.Translation(EYE) @ Matrix.Rotation(math.radians(1.5), 4, 'X') @ Matrix.Rotation(math.radians(-3), 4, 'Y')
         @ Matrix.Scale(1.2, 4))
for bm, mat, smooth in pad_parts:
    xf(bm, PAD_M)
    pad.add(bm, mat, scale=3.0, smooth=smooth, sharp_angle=60 if smooth else None)


# ---------------------------------------------------------------------------
# Treasure inside the chest
# ---------------------------------------------------------------------------
print("Building treasure ...")
tre = Builder("Treasure")
HX = W / 2 - T + 0.012
HY = D / 2 - T + 0.012


def heap_z(x, y):
    u = min(1.0, abs(x) / HX)
    v = min(1.0, abs(y - 0.03) / (HY + 0.03))
    m = (1 - u ** 2.2) ** 0.9 * (1 - v ** 2) ** 0.8
    n = noise.noise(Vector((x * 7.0, y * 7.0, 0.37))) * 0.016 + noise.noise(Vector((x * 17, y * 17, 3.1))) * 0.006
    return ZT - 0.012 + 0.125 * m + n


def heap_normal(x, y):
    e = 0.01
    dzx = (heap_z(x + e, y) - heap_z(x - e, y)) / (2 * e)
    dzy = (heap_z(x, y + e) - heap_z(x, y - e)) / (2 * e)
    return Vector((-dzx, -dzy, 1.0)).normalized()


# heap base surface (deep gold, mostly covered by coins)
bm = bmesh.new()
NX, NY = 30, 18
grid = []
for j in range(NY + 1):
    row = []
    for i in range(NX + 1):
        x = -HX + 2 * HX * i / NX
        y = -HY + 2 * HY * j / NY
        row.append(bm.verts.new((x, y, heap_z(x, y))))
    grid.append(row)
for j in range(NY):
    for i in range(NX):
        bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
tre.add(bm, M_GOLD_DEEP, uv=None, smooth=True)


def coin_bm(r=0.031, th=0.008, segs=10):
    bm = bmesh.new()
    bot = [bm.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), -th / 2))
           for i in range(segs)]
    top = [bm.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), th / 2))
           for i in range(segs)]
    ri = r * 0.72
    inn = [bm.verts.new((ri * math.cos(2 * math.pi * i / segs), ri * math.sin(2 * math.pi * i / segs),
                         th / 2 - 0.0018)) for i in range(segs)]
    bm.faces.new(list(reversed(bot)))
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
        bm.faces.new((top[i], top[j], inn[j], inn[i]))
    bm.faces.new(inn)
    return bm


def poisson(n_try, min_d, xr, yr, rng, existing=None):
    pts = list(existing or [])
    out = []
    for _ in range(n_try):
        p = (rng.uniform(*xr), rng.uniform(*yr))
        if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > min_d ** 2 for q in pts):
            pts.append(p)
            out.append(p)
    return out


crng = random.Random(SEED + 10)
coin_pts = poisson(5000, 0.0415, (-HX + 0.03, HX - 0.03), (-HY + 0.03, HY - 0.03), crng)
for (x, y) in coin_pts:
    n = heap_normal(x, y)
    lean = crng.random()
    if lean < 0.12:
        tilt = math.radians(crng.uniform(45, 72))
    else:
        tilt = math.radians(crng.uniform(0, 28))
    axis = Vector((crng.uniform(-1, 1), crng.uniform(-1, 1), 0)).normalized()
    nn = (Matrix.Rotation(tilt, 3, axis) @ n).normalized()
    z = heap_z(x, y) + 0.003 + math.sin(tilt) * 0.031 * 0.55
    bm = coin_bm()
    xf(bm, orient_matrix((x, y, z), nn, spin=crng.random() * 6.28))
    tre.add(bm, M_GOLD, uv=None, smooth=True, sharp_angle=40)
print("coins on heap:", len(coin_pts))

# --- goblets
GOB_PROFILE = [(0.0, 0.0), (0.05, 0.0), (0.053, 0.007), (0.046, 0.014), (0.022, 0.03), (0.012, 0.05),
               (0.021, 0.061), (0.012, 0.073), (0.015, 0.085), (0.042, 0.1), (0.062, 0.124), (0.07, 0.155),
               (0.072, 0.188), (0.076, 0.195), (0.068, 0.198), (0.064, 0.186), (0.06, 0.152),
               (0.047, 0.122), (0.022, 0.109), (0.0, 0.106)]


def cup_radius(z):
    pts = GOB_PROFILE[9:14]
    for (r0, z0), (r1, z1) in zip(pts, pts[1:]):
        if z0 <= z <= z1:
            return r0 + (r1 - r0) * (z - z0) / (z1 - z0)
    return 0.07


def add_goblet(b, M):
    bm = lathe(GOB_PROFILE, 16)
    xf(bm, M)
    b.add(bm, M_GOBLET, uv=None, smooth=True, sharp_angle=55)
    # beaded band
    zb = 0.13
    bm = torus(cup_radius(zb) + 0.001, 0.0038, 24, 5)
    xf(bm, M @ Matrix.Translation((0, 0, zb)))
    b.add(bm, M_PEARL, uv=None, smooth=True)
    # cabochon jewels
    for i in range(6):
        a = 2 * math.pi * i / 6 + 0.3
        z = 0.158
        rr = cup_radius(z)
        pos = Vector((rr * math.cos(a), rr * math.sin(a), z))
        nrm = Vector((math.cos(a), math.sin(a), -0.12)).normalized()
        g = dome(0.0115, 0.0065, 8)
        xf(g, Matrix.Diagonal((1.0, 1.25, 1.0, 1.0)))
        xf(g, M @ orient_matrix(pos - nrm * 0.001, nrm, up_hint=(0, 0, 1)))
        b.add(g, M_AMETHYST if i % 2 == 0 else M_EMERALD, uv=None, smooth=True)


# left goblet: lying on its side, cup facing front-left; right goblet: tilted upright
gl_pos = Vector((-0.26, 0.0, heap_z(-0.26, 0.0) + 0.075))
M_gl = orient_matrix(gl_pos, (-0.72, -0.48, 0.5), up_hint=(0, 0, 1), spin=0.4) @ Matrix.Scale(1.25, 4) \
    @ Matrix.Translation((0, 0, -0.1))
add_goblet(tre, M_gl)
gr_pos = Vector((0.27, 0.06, heap_z(0.27, 0.06) + 0.085))
M_gr = orient_matrix(gr_pos, (0.62, -0.28, 0.73), up_hint=(0, 0, 1), spin=1.3) @ Matrix.Scale(1.25, 4) \
    @ Matrix.Translation((0, 0, -0.1))
add_goblet(tre, M_gr)


# --- faceted gems
def gem_brilliant(r, n=10, sx=1.0):
    bm = bmesh.new()
    tab = [bm.verts.new((0.56 * r * math.cos(2 * math.pi * (i + 0.5) / n) * sx,
                         0.56 * r * math.sin(2 * math.pi * (i + 0.5) / n), 0.34 * r)) for i in range(n)]
    gir = [bm.verts.new((r * math.cos(2 * math.pi * i / n) * sx, r * math.sin(2 * math.pi * i / n), 0.0))
           for i in range(n)]
    cul = bm.verts.new((0, 0, -0.72 * r))
    bm.faces.new(tab)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((tab[i], gir[i], gir[j]))
        bm.faces.new((tab[i], gir[j], tab[j]))
        bm.faces.new((gir[j], gir[i], cul))
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def gem_emerald(lx, ly, h):
    c = 0.28

    def octo(sx_, sy_, z):
        pts = [(1, 1 - c), (1 - c, 1), (-(1 - c), 1), (-1, 1 - c), (-1, -(1 - c)), (-(1 - c), -1), (1 - c, -1), (1, -(1 - c))]
        return [(p[0] * sx_, p[1] * sy_, z) for p in pts]
    bm = bmesh.new()
    rings = [octo(lx * 0.62, ly * 0.55, 0.36 * h), octo(lx * 0.86, ly * 0.82, 0.22 * h), octo(lx, ly, 0.0),
             octo(lx * 0.78, ly * 0.72, -0.3 * h), octo(lx * 0.3, ly * 0.12, -0.62 * h)]
    vr = [[bm.verts.new(p) for p in ring] for ring in rings]
    bm.faces.new(vr[0])
    for a, b2 in zip(vr, vr[1:]):
        for i in range(8):
            j = (i + 1) % 8
            bm.faces.new((a[i], b2[i], b2[j], a[j]))
    bm.faces.new(list(reversed(vr[-1])))
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def place_gem(b, bm, mat, x, y, lift, face_dir, spin=0.0):
    z = heap_z(x, y) + lift
    xf(bm, orient_matrix((x, y, z), face_dir, spin=spin))
    b.add(bm, mat, uv=None, smooth=False)


place_gem(tre, gem_brilliant(0.062, 12, 1.2), M_RUBY, -0.02, -0.07, 0.045, (0.05, -0.75, 0.66), 0.2)
place_gem(tre, gem_brilliant(0.043, 10, 1.15), M_RUBY, -0.33, -0.13, 0.035, (-0.2, -0.6, 0.78), 0.5)
place_gem(tre, gem_brilliant(0.04, 10, 1.1), M_RUBY, 0.36, -0.06, 0.03, (0.4, -0.5, 0.77), 1.0)
place_gem(tre, gem_emerald(0.05, 0.042, 0.05), M_EMERALD, -0.16, -0.17, 0.03, (0.1, -0.7, 0.7), 0.3)
place_gem(tre, gem_emerald(0.04, 0.034, 0.045), M_EMERALD, 0.07, 0.12, 0.03, (0.1, -0.35, 0.93), -0.4)
place_gem(tre, gem_brilliant(0.042, 10, 1.15), M_SAPPHIRE, -0.15, 0.11, 0.03, (-0.15, -0.45, 0.88), 0.1)
place_gem(tre, gem_brilliant(0.046, 10, 1.2), M_SAPPHIRE, 0.22, -0.16, 0.03, (0.25, -0.7, 0.67), 0.7)
place_gem(tre, gem_brilliant(0.03, 8, 1.0), M_EMERALD, 0.38, 0.14, 0.022, (0.2, -0.3, 0.93), 0.0)
place_gem(tre, gem_brilliant(0.028, 8, 1.0), M_SAPPHIRE, -0.40, 0.15, 0.02, (-0.3, -0.3, 0.9), 0.0)


# --- pearl strands (placed on top of the heap/coins with ray casts)
from mathutils.bvhtree import BVHTree

tre_bvh = BVHTree.FromBMesh(tre.bm)
PEARL_R = 0.0115


def surf_z(x, y):
    hit = tre_bvh.ray_cast(Vector((x, y, ZT + 0.6)), Vector((0, 0, -1)))
    hz = heap_z(x, y)
    if hit[0] is None:
        return hz + PEARL_R
    return min(max(hit[0].z, hz + 0.004), hz + 0.03) + PEARL_R * 0.8


def catmull(pts, samples=24):
    pts = [Vector(p) for p in pts]
    ext = [pts[0] * 2 - pts[1]] + pts + [pts[-1] * 2 - pts[-2]]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(samples):
            t = k / samples
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t))
    out.append(pts[-1])
    return out


def resample(poly, step):
    res = [poly[0]]
    acc = 0.0
    for a, b in zip(poly, poly[1:]):
        seg = (b - a).length
        while acc + seg >= step:
            t = (step - acc) / seg
            p = a.lerp(b, t)
            res.append(p)
            a = p
            seg = (b - a).length
            acc = 0.0
        acc += seg
    return res


def pearl_strand(b, ctrl, on_heap):
    pts3 = []
    for (x, y, z), oh in zip(ctrl, on_heap):
        pts3.append((x, y, surf_z(x, y) if oh else z))
    path = catmull(pts3, 20)
    # re-project heap parts so the strand drapes over coins
    proj = []
    for p in path:
        if p.z > ZT - 0.005 and abs(p.x) < HX - 0.01 and abs(p.y) < HY - 0.01:
            proj.append(Vector((p.x, p.y, max(p.z, surf_z(p.x, p.y)))))
        else:
            proj.append(p)
    for p in resample(proj, PEARL_R * 2.05):
        bm = uv_sphere(PEARL_R, 7, 5)
        xf(bm, Matrix.Translation(p))
        b.add(bm, M_PEARL, uv=None, smooth=True)


FY = -(D / 2 + BT + PEARL_R + 0.008)
pearl_strand(tre, [(-0.40, 0.04, 0), (-0.36, -0.10, 0), (-0.31, -0.22, 0), (-0.28, FY + 0.012, ZT + 0.012),
                   (-0.255, FY, ZT - 0.05), (-0.205, FY, ZT - 0.088), (-0.15, FY, ZT - 0.06),
                   (-0.125, FY + 0.012, ZT + 0.01), (-0.10, -0.22, 0), (-0.08, -0.12, 0), (-0.13, -0.02, 0)],
             [True, True, True, False, False, False, False, False, True, True, True])
pearl_strand(tre, [(0.06, -0.19, 0), (0.15, -0.22, 0), (0.25, -0.17, 0), (0.27, -0.07, 0), (0.19, -0.01, 0),
                   (0.11, -0.04, 0), (0.10, -0.12, 0), (0.16, -0.15, 0)], [True] * 8)
pearl_strand(tre, [(-0.43, 0.20, 0), (-0.34, 0.24, 0), (-0.22, 0.22, 0), (-0.12, 0.17, 0), (-0.04, 0.2, 0)],
             [True] * 5)


# ---------------------------------------------------------------------------
# Sand mound
# ---------------------------------------------------------------------------
print("Building sand ...")


def r_super(a, A=0.65, B=0.43, p=4.0):
    c, s_ = abs(math.cos(a)), abs(math.sin(a))
    return 1.0 / ((c / A) ** p + (s_ / B) ** p) ** (1.0 / p)


def r_outer(a):
    ca, sa = math.cos(a), math.sin(a)
    n = noise.noise(Vector((ca * 1.3, sa * 1.3, 4.2))) * 0.09 + noise.noise(Vector((ca * 3.1, sa * 3.1, 7.7))) * 0.035
    return r_super(a) + 0.14 + n + 0.04 * max(0.0, -sa) * (1 + 0.6 * max(0.0, -ca))


def sand_height(x, y, q, f=1.0):
    """q in [0, 1]: position on the slope outside the plateau; f: fraction inside the plateau."""
    n = (noise.noise(Vector((x * 4.5, y * 4.5, 9.0))) * 0.012
         + noise.noise(Vector((x * 11, y * 11, 2.0))) * 0.004) * (1 - q) ** 1.2
    if q >= 1.0:
        return 0.0
    base = 0.07 * math.cos(q * math.pi / 2) ** 1.1
    berm = 0.007 * math.exp(-((q - 0.04) / 0.14) ** 2)
    z = base + berm + n
    if f < 1.0:   # inside the plateau (under the chest): ease down to a flat bed
        t = max(0.0, (f - 0.5) / 0.5)
        z = 0.064 + (z - 0.064) * t * t * (3 - 2 * t)
    return max(0.0, z)


sand_bm = bmesh.new()
NA = 72
inner_f = [0.5, 0.85, 1.0]
outer_q = [0.08, 0.18, 0.3, 0.43, 0.56, 0.68, 0.79, 0.88, 0.95, 1.0]
centre = sand_bm.verts.new((0, 0, sand_height(0, 0, 0.0, 0.0)))
rings = []
for f in inner_f:
    ring = []
    for i in range(NA):
        a = 2 * math.pi * i / NA
        r = r_super(a) * f
        x, y = r * math.cos(a), r * math.sin(a)
        ring.append(sand_bm.verts.new((x, y, sand_height(x, y, 0.0, f))))
    rings.append(ring)
for q in outer_q:
    ring = []
    for i in range(NA):
        a = 2 * math.pi * i / NA
        r = r_super(a) + (r_outer(a) - r_super(a)) * q
        x, y = r * math.cos(a), r * math.sin(a)
        ring.append(sand_bm.verts.new((x, y, sand_height(x, y, q))))
    rings.append(ring)
for i in range(NA):
    sand_bm.faces.new((centre, rings[0][i], rings[0][(i + 1) % NA]))
for k in range(len(rings) - 1):
    for i in range(NA):
        j = (i + 1) % NA
        sand_bm.faces.new((rings[k][i], rings[k + 1][i], rings[k + 1][j], rings[k][j]))
sand_bm.normal_update()
sand_bvh = BVHTree.FromBMesh(sand_bm)
sand = Builder("Sand")
sand.add(sand_bm, M_SAND, uv='xy', scale=2.2, smooth=True, offset=(0.0, 0.0))


def sand_hit(x, y):
    hit = sand_bvh.ray_cast(Vector((x, y, 1.0)), Vector((0, 0, -1)))
    if hit[0] is None:
        return None, None
    n = hit[1]
    if n.z < 0:
        n = -n
    return hit[0], n


# --- spilled coins and pebbles
spill = Builder("SpilledCoins")
srng = random.Random(SEED + 20)
spill_pos = [(-0.58, -0.42, 0), (-0.22, -0.47, 0), (0.03, -0.46, 0), (0.055, -0.465, 1), (0.31, -0.45, 0),
             (0.66, -0.30, 0), (-0.70, 0.02, 0), (0.60, 0.36, 0), (-0.45, 0.43, 0), (0.74, 0.06, 0)]
n_spilled = 0
for (x, y, stack) in spill_pos:
    p, n = sand_hit(x, y)
    if p is None:
        continue
    tilt = math.radians(srng.uniform(3, 14))
    axis = Vector((srng.uniform(-1, 1), srng.uniform(-1, 1), 0)).normalized()
    nn = (Matrix.Rotation(tilt, 3, axis) @ n).normalized()
    p = p + n * (0.002 + 0.0085 * stack) + nn * 0.0
    bm = coin_bm(segs=14)
    xf(bm, orient_matrix(p + Vector((0, 0, 0.003)), nn, spin=srng.random() * 6.28))
    spill.add(bm, M_GOLD, uv=None, smooth=True, sharp_angle=40)
    n_spilled += 1
print("spilled coins:", n_spilled)
for (x, y, s_) in [(-0.42, -0.50, 0.018), (0.43, -0.44, 0.014), (0.72, -0.12, 0.016), (-0.66, 0.28, 0.012)]:
    p, n = sand_hit(x, y)
    if p is None:
        continue
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    xf(bm, orient_matrix(p, n, spin=srng.random() * 6.28) @ Matrix.Diagonal((s_ * 1.3, s_, s_ * 0.55, 1.0)))
    spill.add(bm, M_PEBBLE, uv=None, smooth=True)


# ---------------------------------------------------------------------------
# Algae decals and barnacles
# ---------------------------------------------------------------------------
print("Adding algae and barnacles ...")


def emit_uvw(b, verts, faces, mapping, mat, smooth=True):
    bm = bmesh.new()
    vs = [bm.verts.new(mapping(*v)) for v in verts]
    for f in faces:
        try:
            bm.faces.new([vs[i] for i in f])
        except ValueError:
            pass
    bm.normal_update()
    b.add(bm, mat, uv=None, smooth=smooth)


def blob_geo(rad, th, rng, sq=(1.0, 1.0), n=14):
    """Soft blob: thicker centre, thin rim. Returns verts (u, v, w) and faces."""
    ph = rng.random() * 10
    outl = []
    for i in range(n):
        a = 2 * math.pi * i / n
        rr = rad * (1 + 0.28 * noise.noise(Vector((math.cos(a) * 1.7, math.sin(a) * 1.7, ph)))
                    + 0.12 * math.sin(3 * a + ph))
        outl.append((rr * math.cos(a) * sq[0], rr * math.sin(a) * sq[1]))
    verts = [(0.0, 0.0, th)]
    for frac, w in ((0.5, th * 0.8), (1.0, th * 0.25)):
        verts += [(u * frac, v * frac, w) for (u, v) in outl]
    verts += [(u, v, 0.0) for (u, v) in outl]
    faces = []
    r1, r2, rb = 1, 1 + n, 1 + 2 * n
    for i in range(n):
        j = (i + 1) % n
        faces.append((0, r1 + i, r1 + j))
        faces.append((r1 + i, r2 + i, r2 + j, r1 + j))
        faces.append((r2 + i, rb + i, rb + j, r2 + j))
    faces.append(tuple(reversed(range(rb, rb + n))))
    return verts, faces


def blade_geo(base, length, ang, w0, th, rng, steps=9, wiggle=0.02, tail=False):
    """Tapered seaweed blade (or drip tail) from `base` in direction `ang` (0 = +v)."""
    ph = rng.random() * 6.28
    d = (math.sin(ang), math.cos(ang))
    lat = (d[1], -d[0])
    cl, wd = [], []
    for k in range(steps + 1):
        t = k / steps
        off = wiggle * math.sin(t * 6.0 + ph) * t
        cl.append((base[0] + d[0] * length * t + lat[0] * off, base[1] + d[1] * length * t + lat[1] * off))
        if tail:
            wd.append(w0 * (0.9 - 0.45 * t) + 0.45 * w0 * math.exp(-((t - 0.88) / 0.08) ** 2))
        else:
            wd.append(w0 * (1 - t ** 1.4) * (0.85 + 0.15 * math.sin(t * 9 + ph)) + 0.0015)
    if tail:
        wd[-1] *= 0.4
    verts, faces = [], []
    for k in range(steps + 1):
        if k + 1 <= steps:
            tx, ty = cl[k + 1][0] - cl[k][0], cl[k + 1][1] - cl[k][1]
        else:
            tx, ty = cl[k][0] - cl[k - 1][0], cl[k][1] - cl[k - 1][1]
        L = math.hypot(tx, ty) or 1.0
        nx, ny = ty / L, -tx / L
        hw = wd[k] / 2
        for sgn in (-1, 1):
            verts.append((cl[k][0] + nx * hw * sgn, cl[k][1] + ny * hw * sgn, th))
        for sgn in (-1, 1):
            verts.append((cl[k][0] + nx * hw * sgn, cl[k][1] + ny * hw * sgn, 0.0))
    for k in range(steps):
        a, b2 = 4 * k, 4 * (k + 1)
        faces.append((a, a + 1, b2 + 1, b2))            # top
        faces.append((a + 2, b2 + 2, b2 + 3, a + 3))    # bottom
        faces.append((a, b2, b2 + 2, a + 2))            # side -
        faces.append((a + 1, a + 3, b2 + 3, b2 + 1))    # side +
    faces.append((0, 2, 3, 1))
    e = 4 * steps
    faces.append((e, e + 1, e + 3, e + 2))
    return verts, faces


def flat_map(origin, udir, vdir, ndir):
    o, U, V, N = Vector(origin), Vector(udir), Vector(vdir), Vector(ndir)
    return lambda u, v, w: o + U * u + V * v + N * w


def lid_map(x0, a0, off=0.0, vsign=1.0):
    return lambda u, v, w: lid_point(x0 + u, a0 + vsign * v / R, off + w)


def frond(b, mapping, rng, n=4, length=0.17, spread=0.5, w0=0.02, mat=None):
    for k in range(n):
        ang = (k - (n - 1) / 2) * spread / max(1, n - 1) * 2 + rng.uniform(-0.12, 0.12)
        L = length * rng.uniform(0.65, 1.05)
        v, f = blade_geo((rng.uniform(-0.01, 0.01), 0.0), L, ang, w0 * rng.uniform(0.8, 1.1), 0.003, rng)
        emit_uvw(b, v, f, mapping, mat or M_ALGAE)


def drip(b, mapping_top, mapping_face, rng, width=0.09, n_tails=3, max_len=0.2, mat=None):
    v, f = blob_geo(width / 2, 0.004, rng, sq=(1.0, 0.35))
    emit_uvw(b, v, f, mapping_top, mat or M_ALGAE)
    # sheet hanging just under the band, tails run down from it
    v, f = blob_geo(width * 0.5, 0.0035, rng, sq=(1.0, 0.42))
    v = [(a, c - width * 0.12, w) for (a, c, w) in v]
    emit_uvw(b, v, f, mapping_face, mat or M_ALGAE)
    for k in range(n_tails):
        u0 = (k / max(1, n_tails - 1) - 0.5) * width * 0.8 + rng.uniform(-0.008, 0.008)
        L = max_len * rng.uniform(0.35, 1.0)
        v, f = blade_geo((u0, -0.005), L, math.pi + rng.uniform(-0.1, 0.1), rng.uniform(0.016, 0.028), 0.0035,
                         rng, steps=10, wiggle=0.014, tail=True)
        emit_uvw(b, v, f, mapping_face, mat or M_ALGAE)


def moss(b, mapping, rng, rad=0.05, sq=(1.0, 0.7), mat=None, count=3):
    for k in range(count):
        du, dv = rng.uniform(-rad, rad) * 0.8, rng.uniform(-rad, rad) * 0.5
        v, f = blob_geo(rad * rng.uniform(0.4, 0.8), 0.003, rng, sq=sq)
        v = [(a + du, c + dv, w) for (a, c, w) in v]
        emit_uvw(b, v, f, mapping, mat or M_MOSS)


arng = random.Random(SEED + 30)
FD = D / 2 + 0.004          # decal offset in front of the wood
# front face: seaweed bottom-left, drips right, moss bottom
frond(body, flat_map((-0.355, -FD, BOT_B[1] - 0.005), (1, 0, 0), (0, 0, 1), (0, -1, 0)), arng, n=4, length=0.2)
drip(body, flat_map((0.345, -(D / 2 + BT + 0.001), TOP_B[0] + 0.03), (1, 0, 0), (0, 0, 1), (0, -1, 0)),
     flat_map((0.345, -FD, TOP_B[0] + 0.004), (1, 0, 0), (0, 0, 1), (0, -1, 0)), arng, width=0.085, n_tails=3,
     max_len=0.22)
moss(body, flat_map((0.31, -FD, BOT_B[1] + 0.03), (1, 0, 0), (0, 0, 1), (0, -1, 0)), arng, rad=0.05)
moss(body, flat_map((-0.05, -FD, BOT_B[1] + 0.02), (1, 0, 0), (0, 0, 1), (0, -1, 0)), arng, rad=0.035, count=2)
# right side (+X)
drip(body, flat_map((W / 2 + BT + 0.001, -0.17, TOP_B[0] + 0.03), (0, 1, 0), (0, 0, 1), (1, 0, 0)),
     flat_map((W / 2 + 0.004, -0.17, TOP_B[0] + 0.004), (0, 1, 0), (0, 0, 1), (1, 0, 0)), arng, width=0.08,
     n_tails=2, max_len=0.2)
moss(body, flat_map((W / 2 + 0.004, -0.13, BOT_B[1] + 0.035), (0, 1, 0), (0, 0, 1), (1, 0, 0)), arng, rad=0.05)
moss(body, flat_map((W / 2 + 0.004, 0.15, BOT_B[1] + 0.03), (0, 1, 0), (0, 0, 1), (1, 0, 0)), arng, rad=0.045)
# left side and back
frond(body, flat_map((-(W / 2 + 0.004), 0.12, BOT_B[1] - 0.005), (0, -1, 0), (0, 0, 1), (-1, 0, 0)), arng, n=3,
      length=0.17)
moss(body, flat_map((-(W / 2 + 0.004), -0.12, BOT_B[1] + 0.04), (0, -1, 0), (0, 0, 1), (-1, 0, 0)), arng)
moss(body, flat_map((0.05, FD, BOT_B[1] + 0.04), (-1, 0, 0), (0, 0, 1), (0, 1, 0)), arng, rad=0.06)
frond(body, flat_map((-0.36, FD, BOT_B[1] - 0.005), (-1, 0, 0), (0, 0, 1), (0, 1, 0)), arng, n=3, length=0.15)

# lid: frond on the front-left of the dome, moss patches right, frond on the right D face
frond(lid, lid_map(-0.33, math.radians(168), 0.003, vsign=-1.0), arng, n=4, length=0.2, w0=0.02)
moss(lid, lid_map(0.33, math.radians(140), 0.003), arng, rad=0.05, sq=(1.0, 0.8), mat=M_MOSS)
moss(lid, lid_map(0.05, math.radians(60), 0.003), arng, rad=0.045, sq=(1.0, 0.8), mat=M_MOSS, count=2)
frond(lid, flat_map((W / 2 + 0.003, 0.08, ZT + 0.02), (0, -1, 0), (0, 0, 1), (1, 0, 0)), arng, n=3, length=0.14,
      spread=0.6, w0=0.018)
frond(lid, flat_map((-(W / 2 + 0.003), -0.06, ZT + 0.03), (0, 1, 0), (0, 0, 1), (-1, 0, 0)), arng, n=3,
      length=0.12, w0=0.016)


def barnacle(b, pos, nrm, s=1.0, rng=None):
    prof = [(0.026 * s, 0.0), (0.0205 * s, 0.0065 * s), (0.0135 * s, 0.0125 * s), (0.0085 * s, 0.0158 * s),
            (0.0058 * s, 0.0146 * s), (0.0042 * s, 0.009 * s)]
    bm = lathe(prof, 12)
    for v in bm.verts:
        k = 1.0 + 0.13 * math.sin(math.atan2(v.co.y, v.co.x) * 6) if v.co.z < 0.013 * s else 1.0
        v.co.x = v.co.x * k + noise.noise(v.co * 90.0) * 0.0015 * s
        v.co.y = v.co.y * k + noise.noise(v.co * 90.0 + Vector((5, 5, 5))) * 0.0015 * s
    nrm = Vector(nrm) + Vector(((rng.random() - 0.5) * 0.35, (rng.random() - 0.5) * 0.35, (rng.random() - 0.5) * 0.35))
    M = orient_matrix(pos, nrm.normalized(), spin=(rng.random() if rng else 0) * 6.28)
    xf(bm, M)
    b.add(bm, M_BARNACLE, uv=None, smooth=True, sharp_angle=70)
    inner = cylinder(0.0048 * s, 0.002, 8, center=(0, 0, 0.0108 * s))
    xf(inner, M @ Matrix.Diagonal((1.0, 0.5, 1.0, 1.0)))
    b.add(inner, M_BARN_IN, uv=None)


brng = random.Random(SEED + 40)
for (x, z, s_) in [(-0.38, ZT - 0.097, 1.3), (-0.335, ZT - 0.127, 1.45), (-0.384, ZT - 0.152, 1.1),
                   (-0.352, ZT - 0.085, 0.7), (-0.298, ZT - 0.152, 0.8), (-0.41, ZT - 0.125, 0.65)]:
    barnacle(body, (x, -(D / 2 + 0.002), z), (0, -1, 0), s_, brng)
for (x, a, s_) in [(0.30, 142, 1.1), (0.345, 136, 1.3), (0.335, 150, 0.95)]:
    barnacle(lid, lid_point(x, math.radians(a), 0.0), lid_normal(math.radians(a)), s_, brng)
barnacle(body, (W / 2 + 0.002, 0.2, Z0 + 0.12), (1, 0, 0), 0.9, brng)


# ---------------------------------------------------------------------------
# Finalise objects, hierarchy and export
# ---------------------------------------------------------------------------
print("Finalising objects ...")
root = bpy.data.objects.new("SunkenTreasureChest", None)
root.empty_display_type = 'PLAIN_AXES'
root.empty_display_size = 0.3
link(root)

# diagnostic: how much treasure would poke through a closed lid
_bad = 0
for v in tre.bm.verts:
    p = v.co
    if p.z > ZT + 0.002 and abs(p.y) < D / 2 and abs(p.x) < W / 2:
        inside = (p.z < ZC and abs(p.y) < R - T_L) or (p.y ** 2 + (p.z - ZC) ** 2 < (R - T_L) ** 2)
        if not inside:
            _bad += 1
print("treasure verts outside closed lid:", _bad, "of", len(tre.bm.verts))
o_body = body.finish()
o_lid = lid.finish(origin=HINGE)
o_lid.rotation_euler = (math.radians(-LID_ANGLE), 0.0, 0.0)
o_pad = pad.finish()
o_tre = tre.finish(weighted=False)      # smooth/sharp flags only (keeps export bit-stable)
o_sand = sand.finish(weighted=False)
o_spill = spill.finish(weighted=False)
asset_objs = [o_sand, o_body, o_lid, o_pad, o_tre, o_spill]
for o in asset_objs:
    o.parent = root
bpy.context.view_layer.update()

bpy.ops.object.select_all(action='DESELECT')
for o in [root] + asset_objs:
    o.select_set(True)
bpy.context.view_layer.objects.active = root
bpy.ops.export_scene.gltf(
    filepath=GLB_PATH,
    export_format='GLB',
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_texcoords=True,
    export_normals=True,
    export_materials='EXPORT',
    export_image_format='JPEG',
    export_jpeg_quality=90,
    export_cameras=False,
    export_lights=False,
    export_animations=False,
)
print("Exported", GLB_PATH)


# --- statistics straight from the exported file
def glb_stats(path):
    import json
    import struct
    with open(path, 'rb') as fh:
        data = fh.read()
    magic, ver, length = struct.unpack_from('<III', data, 0)
    clen, ctype = struct.unpack_from('<II', data, 12)
    gl = json.loads(data[20:20 + clen].decode('utf-8'))
    acc = gl['accessors']
    mesh_tris = []
    for m in gl['meshes']:
        t = 0
        for p in m['primitives']:
            if p.get('mode', 4) != 4:
                continue
            if 'indices' in p:
                t += acc[p['indices']]['count'] // 3
            else:
                t += acc[p['attributes']['POSITION']]['count'] // 3
        mesh_tris.append(t)
    nodes = []
    total = 0
    for n in gl['nodes']:
        t = mesh_tris[n['mesh']] if 'mesh' in n else 0
        total += t
        nodes.append((n.get('name'), t, n.get('translation'), n.get('rotation')))
    return total, nodes, len(gl.get('materials', [])), len(gl.get('images', [])), len(data)


total_tris, node_list, n_mat, n_img, nbytes = glb_stats(GLB_PATH)
print("GLB triangles:", total_tris, "materials:", n_mat, "images:", n_img, "bytes:", nbytes)
for nm, t, tr, rot in node_list:
    print("  node %-22s tris=%6d  t=%s r=%s" % (nm, t, tr, rot))
scene_tris = 0
for o in asset_objs:
    o.data.calc_loop_triangles()
    scene_tris += len(o.data.loop_triangles)
print("Scene triangles:", scene_tris)
with open(os.path.join(OUT_DIR, "stats.json"), "w") as fh:
    import json
    json.dump({"glb_triangles": total_tris, "scene_triangles": scene_tris, "materials": n_mat,
               "images": n_img, "glb_bytes": nbytes,
               "nodes": [{"name": nm, "triangles": t, "translation": tr, "rotation": rot}
                         for nm, t, tr, rot in node_list]}, fh, indent=1)


# ---------------------------------------------------------------------------
# Preview render (studio backdrop + lights; none of this is exported)
# ---------------------------------------------------------------------------
def setup_preview(az_deg=33.0, el_deg=22.0, dist=2.85, lens=50.0, target=(0.0, -0.02, 0.43)):
    az, el = math.radians(az_deg), math.radians(el_deg)
    tgt = Vector(target)
    dirv = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = lens
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100
    cam = link(bpy.data.objects.new("PreviewCam", cam_data))
    cam.location = tgt + dirv * dist
    cam.rotation_euler = (-dirv).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = cam

    # cyclorama backdrop facing the camera
    bm = bmesh.new()
    prof = [(-10.0, 0.0), (1.2, 0.0)]
    rc = 2.5
    for i in range(1, 13):
        a = math.pi / 2 * i / 12
        prof.append((1.2 + rc * math.sin(a), rc * (1 - math.cos(a))))
    prof.append((1.2 + rc, 10.0))
    rows = []
    for (y, z) in prof:
        rows.append((bm.verts.new((-12, y, z)), bm.verts.new((12, y, z))))
    for a, b2 in zip(rows, rows[1:]):
        bm.faces.new((a[0], a[1], b2[1], b2[0]))
    for f in bm.faces:
        f.smooth = True
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    bd = link(bpy.data.objects.new("Backdrop", me))
    bd.rotation_euler = (0, 0, az)
    bd_mat = make_material("BackdropMat", '#8a8b8e', 0.0, 0.9, specular=0.2)
    me.materials.append(bd_mat)

    def area(name, loc, energy, size, color=(1, 1, 1)):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = link(bpy.data.objects.new(name, ld))
        lo.location = Vector(loc)
        d = (tgt - lo.location).normalized()
        lo.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
        return lo

    area("Key", (-2.4, -2.6, 3.4), 520, 2.2, (1.0, 0.97, 0.92))
    area("Fill", (3.2, -2.0, 1.5), 140, 3.0, (0.92, 0.96, 1.0))
    area("Rim", (1.0, 3.0, 3.0), 380, 2.0, (1.0, 1.0, 1.0))
    area("Top", (0.0, -0.5, 4.5), 90, 3.0, (1.0, 1.0, 1.0))

    world = bpy.data.worlds.new("World")
    scene.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    bg = world.node_tree.nodes.get("Background")
    bg.inputs['Color'].default_value = (0.62, 0.63, 0.66, 1.0)
    bg.inputs['Strength'].default_value = 0.4

    r = scene.render
    r.engine = 'CYCLES'
    r.resolution_x = 1024
    r.resolution_y = 1024
    r.resolution_percentage = 100
    r.film_transparent = False
    r.image_settings.file_format = 'PNG'
    r.filepath = PREVIEW_PATH
    cyc = scene.cycles
    cyc.samples = 160
    cyc.use_denoising = True
    cyc.max_bounces = 8
    cyc.transparent_max_bounces = 8
    try:
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'METAL'
        prefs.refresh_devices()
        for d_ in prefs.devices:
            d_.use = d_.type == 'METAL'
        cyc.device = 'GPU'
    except Exception as e:
        print("GPU setup failed, using CPU:", e)
    try:
        scene.view_settings.view_transform = 'Khronos PBR Neutral'
        scene.view_settings.look = 'None'
    except Exception:
        try:
            scene.view_settings.view_transform = 'Standard'
        except Exception:
            pass
    scene.view_settings.exposure = 0.0


if DO_RENDER:
    setup_preview()
    print("Rendering preview ...")
    bpy.ops.render.render(write_still=True)
    print("Saved", PREVIEW_PATH)
print("DONE")
