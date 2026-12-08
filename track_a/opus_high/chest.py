"""Sunken pirate treasure chest - procedural Blender build script.

Run:  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P chest.py
Outputs chest.glb and preview.png next to this script.
"""
import bpy
import bmesh
import math
import os
import random
import numpy as np
from mathutils import Vector, Matrix

OUT = "/Users/fsaint/git/3d/track_a/opus_high"
TEX = os.path.join(OUT, "tex")
os.makedirs(TEX, exist_ok=True)

random.seed(1717)
RNG = np.random.default_rng(1717)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---------------------------------------------------------------------------
# Dimensions (Blender Z-up, metres). Front of chest faces -Y.
# ---------------------------------------------------------------------------
W = 1.0          # body width (X)
D = 0.64         # body depth (Y)
H = 0.47         # body wall height
Z0 = 0.07        # bottom of body (sunk slightly in sand)
ZT = Z0 + H      # top of walls
T = 0.045        # wall thickness
RIM = 0.014      # iron rim on top of walls
R = D / 2.0      # lid dome radius
HS = 0.07        # straight front/back part of the lid below the dome
LID_ANGLE = -45.0
HINGE = Vector((0.0, D / 2.0, ZT + RIM))


# ---------------------------------------------------------------------------
# Procedural textures (generated with numpy, saved as PNG, packed in the glb)
# ---------------------------------------------------------------------------
def value_noise(size, cx, cy, rng):
    grid = rng.random((cy, cx))
    ys = np.arange(size) / size * cy
    xs = np.arange(size) / size * cx
    y0 = np.floor(ys).astype(int)
    x0 = np.floor(xs).astype(int)
    fy = ys - y0
    fx = xs - x0
    fy = fy * fy * (3 - 2 * fy)
    fx = fx * fx * (3 - 2 * fx)
    y1 = (y0 + 1) % cy
    x1 = (x0 + 1) % cx
    y0 %= cy
    x0 %= cx
    g00 = grid[np.ix_(y0, x0)]
    g01 = grid[np.ix_(y0, x1)]
    g10 = grid[np.ix_(y1, x0)]
    g11 = grid[np.ix_(y1, x1)]
    fx = fx[None, :]
    fy = fy[:, None]
    a = g00 * (1 - fx) + g01 * fx
    b = g10 * (1 - fx) + g11 * fx
    return a * (1 - fy) + b * fy


def fbm(size, cx, cy, octaves, rng, gain=0.5):
    out = np.zeros((size, size))
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        out += amp * value_noise(size, cx * 2 ** o, cy * 2 ** o, rng)
        tot += amp
        amp *= gain
    return out / tot


def lerp_col(a, b, t):
    a = np.array(a)[None, None, :]
    b = np.array(b)[None, None, :]
    return a * (1 - t[..., None]) + b * t[..., None]


def save_image(name, rgb):
    size = rgb.shape[0]
    img = bpy.data.images.new(name, size, size, alpha=False)
    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0, 1)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = os.path.join(TEX, name + ".png")
    img.file_format = "PNG"
    img.save()
    img.pack()
    return img


def make_wood_tex():
    s = 512
    rng = np.random.default_rng(11)
    streak = fbm(s, 2, 48, 4, rng)                      # long grain streaks along u
    warp = fbm(s, 3, 3, 3, rng)
    v = np.arange(s)[:, None] / s
    lines = 0.5 + 0.5 * np.sin((v * 46.0 + warp * 2.5) * 2 * math.pi)
    lines = lines ** 3
    patches = fbm(s, 4, 4, 4, rng)
    band = fbm(s, 1, 8, 1, rng)                         # per-plank brightness bands
    t = 0.55 * streak + 0.18 * (1 - lines) + 0.27 * patches
    t = np.clip((t - 0.25) / 0.55, 0, 1)
    col = lerp_col((0.12, 0.145, 0.15), (0.29, 0.335, 0.33), t)
    col *= (0.82 + 0.35 * band)[..., None]
    # mossy green tint
    moss = np.clip((fbm(s, 5, 5, 4, rng) - 0.55) * 4.0, 0, 1) * 0.55
    col = col * (1 - moss[..., None]) + np.array([0.30, 0.38, 0.17]) * moss[..., None]
    # dark grain cracks
    cracks = (fbm(s, 3, 90, 2, rng) > 0.74).astype(float) * 0.35
    col *= (1 - cracks)[..., None]
    return save_image("wood", col)


def make_iron_tex():
    s = 256
    rng = np.random.default_rng(23)
    base = fbm(s, 6, 6, 4, rng)
    col = lerp_col((0.30, 0.31, 0.33), (0.47, 0.48, 0.50), base)
    rust = np.clip((fbm(s, 5, 5, 5, rng) - 0.52) * 3.5, 0, 1)
    col = col * (1 - rust[..., None]) + np.array([0.42, 0.26, 0.15]) * rust[..., None]
    return save_image("iron", col)


def make_brass_tex():
    s = 256
    rng = np.random.default_rng(31)
    base = fbm(s, 6, 6, 4, rng)
    col = lerp_col((0.62, 0.46, 0.20), (0.82, 0.64, 0.32), base)
    pat = np.clip((fbm(s, 5, 5, 5, rng) - 0.58) * 3.0, 0, 1) * 0.8
    col = col * (1 - pat[..., None]) + np.array([0.38, 0.36, 0.22]) * pat[..., None]
    return save_image("brass", col)


def make_sand_tex():
    s = 512
    rng = np.random.default_rng(41)
    base = fbm(s, 8, 8, 5, rng)
    col = lerp_col((0.70, 0.58, 0.40), (0.88, 0.77, 0.58), base)
    speck = rng.random((s, s))
    col *= (1 - 0.18 * (speck > 0.93))[..., None]
    col += 0.10 * (speck < 0.03)[..., None]
    return save_image("sand", col)


# ---------------------------------------------------------------------------
# Materials (Principled BSDF only -> survives glTF)
# ---------------------------------------------------------------------------
def srgb(c):
    return tuple(((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c)


def make_mat(name, color=(0.8, 0.8, 0.8), metallic=0.0, rough=0.5, image=None,
             emission=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    nt = m.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs[0], out.inputs[0])
    lin = srgb(color)
    bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    if coat > 0:
        bsdf.inputs["Coat Weight"].default_value = coat
    if emission > 0:
        bsdf.inputs["Emission Color"].default_value = (*lin, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission
    if image is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = image
        tex.location = (-400, 200)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    m.diffuse_color = (*lin, 1.0)
    return m


img_wood = make_wood_tex()
img_iron = make_iron_tex()
img_brass = make_brass_tex()
img_sand = make_sand_tex()

M_WOOD = make_mat("Wood", image=img_wood, rough=0.85)
M_WOOD_IN = make_mat("WoodInterior", (0.16, 0.17, 0.16), rough=0.9)
M_IRON = make_mat("Iron", image=img_iron, metallic=0.55, rough=0.65)
M_BRASS = make_mat("Brass", image=img_brass, metallic=0.85, rough=0.42)
M_DARK = make_mat("DarkHole", (0.05, 0.04, 0.04), rough=0.9)
M_GOLD = make_mat("Gold", (1.0, 0.80, 0.25), metallic=0.85, rough=0.28)
M_GOLD_DEEP = make_mat("GoldHeap", (0.78, 0.55, 0.14), metallic=0.75, rough=0.45)
M_GOBLET = make_mat("GobletGold", (0.86, 0.66, 0.36), metallic=0.9, rough=0.3)
M_SILVER = make_mat("SilverBeads", (0.70, 0.82, 0.85), metallic=0.8, rough=0.3)
M_RUBY = make_mat("Ruby", (0.90, 0.08, 0.22), rough=0.06, emission=0.25, coat=0.6)
M_EMERALD = make_mat("Emerald", (0.10, 0.80, 0.18), rough=0.06, emission=0.25, coat=0.6)
M_SAPPHIRE = make_mat("Sapphire", (0.12, 0.25, 0.95), rough=0.06, emission=0.25, coat=0.6)
M_MAGENTA = make_mat("Amethyst", (0.85, 0.15, 0.65), rough=0.08, emission=0.2, coat=0.5)
M_PEARL = make_mat("Pearl", (0.95, 0.90, 0.82), rough=0.25, coat=0.8)
M_ALGAE = make_mat("Algae", (0.36, 0.50, 0.14), rough=0.7)
M_ALGAE_DK = make_mat("AlgaeDark", (0.24, 0.36, 0.11), rough=0.8)
M_BARNACLE = make_mat("Barnacle", (0.86, 0.82, 0.74), rough=0.8)
M_SAND = make_mat("Sand", image=img_sand, rough=0.95)


# ---------------------------------------------------------------------------
# Mesh builder: accumulates geometry with per-face materials and box UVs
# ---------------------------------------------------------------------------
class Builder:
    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.mats = []

    def mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def add(self, src, mat, M=None, uvs=1.0, uvo=(0.0, 0.0), flat=False, recalc=False):
        if M is None:
            M = Matrix.Identity(4)
        if recalc:
            bmesh.ops.recalc_face_normals(src, faces=src.faces[:])
        flip = M.to_3x3().determinant() < 0
        mi = self.mi(mat)
        vmap = {v: self.bm.verts.new(M @ v.co) for v in src.verts}
        for f in src.faces:
            vs = [vmap[v] for v in f.verts]
            if flip:
                vs.reverse()
            try:
                nf = self.bm.faces.new(vs)
            except ValueError:
                continue
            nf.material_index = mi
            nf.smooth = not flat
            nf.normal_update()
            n = nf.normal
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            for lp in nf.loops:
                c = lp.vert.co
                if az >= ax and az >= ay:
                    u, v = c.x, c.y
                elif ax >= ay:
                    u, v = c.y, c.z
                else:
                    u, v = c.x, c.z
                lp[self.uv].uv = (u * uvs + uvo[0], v * uvs + uvo[1])
        src.free()

    def build(self, sharp_deg=35.0, parent=None, location=None, rotation=None):
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        me.set_sharp_from_angle(angle=math.radians(sharp_deg))
        ob = bpy.data.objects.new(self.name, me)
        scene.collection.objects.link(ob)
        if location is not None:
            ob.location = location
        if rotation is not None:
            ob.rotation_euler = rotation
        if parent is not None:
            ob.parent = parent
        return ob


# ---------------------------------------------------------------------------
# Primitive generators (return temporary bmesh)
# ---------------------------------------------------------------------------
def bm_box(mn, mx, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    c = [(mn[i] + mx[i]) / 2 for i in range(3)]
    s = [abs(mx[i] - mn[i]) for i in range(3)]
    for v in bm.verts:
        v.co = Vector((c[0] + v.co.x * s[0], c[1] + v.co.y * s[1], c[2] + v.co.z * s[2]))
    if bevel > 0:
        bev = min(bevel, min(s) * 0.45)
        bmesh.ops.bevel(bm, geom=bm.edges[:] + bm.verts[:], offset=bev, segments=1,
                        affect="EDGES", profile=0.5, clamp_overlap=True)
    return bm


def bm_lathe(profile, seg):
    """profile: list of (r, z) from bottom, along the outside, to top."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * k / seg),
                                        r * math.sin(2 * math.pi * k / seg), z))
                          for k in range(seg)])
    for a, b in zip(rings[:-1], rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        for k in range(seg):
            k2 = (k + 1) % seg
            if len(a) == 1:
                bm.faces.new((a[0], b[k2], b[k]))
            elif len(b) == 1:
                bm.faces.new((a[k], a[k2], b[0]))
            else:
                bm.faces.new((a[k], a[k2], b[k2], b[k]))
    return bm


def bm_torus(Rm, r, seg=16, rseg=8):
    bm = bmesh.new()
    vs = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        ring = []
        for j in range(rseg):
            b = 2 * math.pi * j / rseg
            rr = Rm + r * math.cos(b)
            ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), r * math.sin(b))))
        vs.append(ring)
    for i in range(seg):
        for j in range(rseg):
            i2, j2 = (i + 1) % seg, (j + 1) % rseg
            bm.faces.new((vs[i][j], vs[i2][j], vs[i2][j2], vs[i][j2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def bm_sphere(r, u=8, v=6):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=r)
    return bm


def bm_prism(pts, t, z0=0.0):
    bm = bmesh.new()
    bot = [bm.verts.new((x, y, z0)) for x, y in pts]
    top = [bm.verts.new((x, y, z0 + t)) for x, y in pts]
    bm.faces.new(top)
    bm.faces.new(list(reversed(bot)))
    n = len(pts)
    for i in range(n):
        i2 = (i + 1) % n
        bm.faces.new((bot[i], bot[i2], top[i2], top[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def bm_loft(outline, layers):
    """Gem-like loft: outline polygon (unit), layers [(scale, z)] top->bottom."""
    bm = bmesh.new()
    rings = []
    for s, z in layers:
        if s < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((x * s, y * s, z)) for x, y in outline])
    n = len(outline)
    if len(rings[0]) > 1:
        bm.faces.new(rings[0])
    if len(rings[-1]) > 1:
        bm.faces.new(list(reversed(rings[-1])))
    for a, b in zip(rings[:-1], rings[1:]):
        for k in range(n):
            k2 = (k + 1) % n
            if len(b) == 1:
                bm.faces.new((a[k2], a[k], b[0]))
            elif len(a) == 1:
                bm.faces.new((a[0], b[k], b[k2]))
            else:
                bm.faces.new((a[k2], a[k], b[k], b[k2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def frame(pos, normal, up=Vector((0, 0, 1))):
    z = Vector(normal).normalized()
    x = Vector(up).cross(z)
    if x.length < 1e-4:
        x = Vector((0, 1, 0)).cross(z)
    x.normalize()
    y = z.cross(x)
    M = Matrix((x, y, z)).transposed().to_4x4()
    M.translation = Vector(pos)
    return M


def rot_frame(pos, axis_dir, spin=0.0):
    q = Vector(axis_dir).normalized().to_track_quat("Z", "Y")
    M = q.to_matrix().to_4x4() @ Matrix.Rotation(spin, 4, "Z")
    M.translation = Vector(pos)
    return M


def add_box(b, mn, mx, mat, bevel=0.006, uvs=1.0, uvo=(0, 0)):
    b.add(bm_box(mn, mx, bevel), mat, uvs=uvs, uvo=uvo)


def add_rivet(b, pos, normal, r=0.013):
    prof = [(r, 0.0), (0.85 * r, 0.42 * r), (0.45 * r, 0.72 * r), (0.0, 0.8 * r)]
    b.add(bm_lathe(prof, 8), M_IRON, frame(Vector(pos) - Vector(normal).normalized() * 0.002, normal), uvs=2.0)


COIN_PROF = lambda r, h: [(0.0, -h), (r, -h), (r, h), (0.78 * r, h * 0.95), (0.70 * r, 0.35 * h), (0.0, 0.35 * h)]


def add_coin(b, pos, normal, r=0.044, h=0.0055, spin=0.0, mat=None):
    b.add(bm_lathe(COIN_PROF(r, h), 10), mat or M_GOLD, rot_frame(pos, normal, spin))


def sx_pairs():
    return [(-1, -1), (1, -1), (-1, 1), (1, 1)]


def srt(a, b):
    return (min(a, b), max(a, b))


# ---------------------------------------------------------------------------
# Organic decorations: algae fronds, slime drips, moss patches, barnacles
# ---------------------------------------------------------------------------
def frond_outlines(height, rng, n_leaves=3):
    outs = []
    for i in range(n_leaves):
        ang = math.radians(-22 + 44 * i / max(1, n_leaves - 1) + rng.uniform(-8, 8))
        L = height * rng.uniform(0.6, 1.0)
        wd = height * rng.uniform(0.07, 0.10)
        d = Vector((math.sin(ang), math.cos(ang)))
        p = Vector((-d.y, d.x))
        ph = rng.uniform(0, 6)
        left, right = [], []
        N = 9
        for k in range(N + 1):
            t = k / N
            w = wd * (math.sin(math.pi * min(1.0, t * 1.15 + 0.08)) ** 0.7) * (1 - 0.45 * t) + 0.002
            wav = 0.09 * L * math.sin(t * 5.0 + ph) * t
            c = d * (t * L) + p * wav
            left.append(c + p * w)
            right.append(c - p * w)
        pts = left + list(reversed(right))
        outs.append([(q.x, q.y) for q in pts])
    return outs


def add_frond(b, pos, normal, height, seed, up=Vector((0, 0, 1))):
    rng = random.Random(seed)
    M = frame(pos, normal, up)
    for k, o in enumerate(frond_outlines(height, rng, rng.choice([3, 3, 4]))):
        b.add(bm_prism(o, 0.006, 0.0 + 0.0005 * k), M_ALGAE if k % 2 == 0 else M_ALGAE_DK, M)


def add_drip(b, pos, normal, width, length, seed, up=Vector((0, 0, 1))):
    rng = random.Random(seed)
    N = 14
    top, bot = [], []
    tongues = [(rng.uniform(-0.4, 0.4) * width, rng.uniform(0.4, 1.0) * length, rng.uniform(0.05, 0.12) * width * 3)
               for _ in range(3)]
    for k in range(N + 1):
        x = -width / 2 + width * k / N
        top.append((x, 0.012 + 0.006 * math.sin(k * 1.7 + seed)))
        edge = 1 - (2 * x / width) ** 4
        yb = 0.02 * edge + 0.008
        for tx, tl, tw in tongues:
            yb += tl * math.exp(-((x - tx) / tw) ** 2) * edge
        bot.append((x, -yb))
    pts = top + list(reversed(bot))
    b.add(bm_prism(pts, 0.007), M_ALGAE, frame(pos, normal, up))


def add_moss(b, pos, normal, rad, seed, up=Vector((0, 0, 1)), stretch=(1.0, 0.6)):
    rng = random.Random(seed)
    N = 16
    ph = [rng.uniform(0, 6) for _ in range(3)]
    pts = []
    for k in range(N):
        a = 2 * math.pi * k / N
        rr = rad * (1 + 0.25 * math.sin(3 * a + ph[0]) + 0.15 * math.sin(5 * a + ph[1]) + rng.uniform(-0.1, 0.1))
        pts.append((rr * math.cos(a) * stretch[0], rr * math.sin(a) * stretch[1]))
    b.add(bm_prism(pts, 0.003), M_ALGAE_DK, frame(pos, normal, up))


def add_barnacle(b, pos, normal, r):
    prof = [(r, 0.0), (0.92 * r, 0.25 * r), (0.62 * r, 0.75 * r), (0.48 * r, 0.85 * r),
            (0.36 * r, 0.78 * r), (0.30 * r, 0.35 * r), (0.0, 0.3 * r)]
    b.add(bm_lathe(prof, 10), M_BARNACLE, frame(Vector(pos) - Vector(normal) * 0.003, normal))


# ---------------------------------------------------------------------------
# Root
# ---------------------------------------------------------------------------
root = bpy.data.objects.new("SunkenTreasureChest", None)
scene.collection.objects.link(root)

# ---------------------------------------------------------------------------
# Sand mound
# ---------------------------------------------------------------------------
SAX, SAY, SAND_H = 0.86, 0.66, 0.09


def sand_outline(th):
    return 1 + 0.09 * math.sin(3 * th + 0.5) + 0.06 * math.sin(5 * th + 1.3) + 0.035 * math.sin(8 * th + 2.1)


def sand_profile(t, x, y):
    tp = max(0.0, (t - 0.42) / 0.58)
    z = SAND_H * max(0.0, 1 - tp ** 2.6) ** 1.1
    z += 0.007 * math.sin(9 * x + 1) * math.sin(7 * y + 2) * (1 - t)
    return z + 0.003


def sand_h(x, y):
    th = math.atan2(y / SAY, x / SAX)
    t = math.hypot(x / SAX, y / SAY) / sand_outline(th)
    return sand_profile(min(t, 1.0), x, y)


def sand_normal(x, y):
    e = 0.01
    dx = (sand_h(x + e, y) - sand_h(x - e, y)) / (2 * e)
    dy = (sand_h(x, y + e) - sand_h(x, y - e)) / (2 * e)
    return Vector((-dx, -dy, 1)).normalized()


def build_sand():
    b = Builder("Sand")
    bm = bmesh.new()
    NR, NS = 14, 64
    center = bm.verts.new((0, 0, sand_profile(0, 0, 0)))
    rings = []
    for i in range(1, NR + 1):
        t = i / NR
        ring = []
        for k in range(NS):
            th = 2 * math.pi * k / NS
            rr = t * sand_outline(th)
            x, y = SAX * rr * math.cos(th), SAY * rr * math.sin(th)
            ring.append(bm.verts.new((x, y, sand_profile(t, x, y) if i < NR else 0.0)))
        rings.append(ring)
    for k in range(NS):
        bm.faces.new((center, rings[0][k], rings[0][(k + 1) % NS]))
    for a, c in zip(rings[:-1], rings[1:]):
        for k in range(NS):
            k2 = (k + 1) % NS
            bm.faces.new((a[k], c[k], c[k2], a[k2]))
    bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    b.add(bm, M_SAND, uvs=1.0)
    ob = b.build(sharp_deg=80, parent=root)
    return ob


def build_spilled_coins():
    b = Builder("SpilledCoins")
    spots = [(-0.62, -0.46, 0.4), (-0.18, -0.62, 1.2), (0.12, -0.66, 0.2), (0.70, -0.28, 2.0),
             (0.52, -0.55, 0.9), (-0.80, 0.05, 2.5), (0.82, 0.18, 1.7), (-0.45, -0.62, 3.0)]
    for i, (x, y, sp) in enumerate(spots):
        n = sand_normal(x, y)
        tilt = Vector((random.uniform(-0.15, 0.15), random.uniform(-0.15, 0.15), 0))
        n = (n + tilt).normalized()
        lowest = 0.044 * math.sqrt(max(0.0, 1 - n.z * n.z)) + 0.0055 * n.z + 0.001
        add_coin(b, (x, y, max(sand_h(x, y) + 0.002, lowest)), n, spin=sp)
    # a small leaning stack near the front
    for j in range(3):
        add_coin(b, (0.30 + 0.004 * j, -0.52, sand_h(0.30, -0.52) + 0.004 + 0.0095 * j),
                 Vector((0.03 * j, 0.02, 1)), spin=j)
    return b.build(sharp_deg=40, parent=root)


# ---------------------------------------------------------------------------
# Chest body
# ---------------------------------------------------------------------------
def build_body():
    b = Builder("ChestBody")
    gap = 0.007
    nplank = 3
    ph = (H - gap * (nplank - 1)) / nplank
    # front/back planks
    for sy in (-1, 1):
        for i in range(nplank):
            z0 = Z0 + i * (ph + gap)
            jit = random.uniform(-0.003, 0.003)
            y0, y1 = srt(sy * (D / 2 + jit), sy * (D / 2 - T))
            add_box(b, (-W / 2, y0, z0), (W / 2, y1, z0 + ph), M_WOOD, 0.009,
                    uvo=(random.random(), random.random()))
    # side planks
    for sx in (-1, 1):
        for i in range(nplank):
            z0 = Z0 + i * (ph + gap)
            jit = random.uniform(-0.003, 0.003)
            x0, x1 = srt(sx * (W / 2 + jit), sx * (W / 2 - T))
            add_box(b, (x0, -D / 2 + T * 0.5, z0), (x1, D / 2 - T * 0.5, z0 + ph), M_WOOD, 0.009,
                    uvo=(random.random(), random.random()))
    # floor + dark interior
    add_box(b, (-W / 2 + T, -D / 2 + T, Z0), (W / 2 - T, D / 2 - T, Z0 + 0.04), M_WOOD_IN, 0.0)

    bt = 0.014
    # top rim (iron) sitting on the wall tops
    for sy in (-1, 1):
        y0, y1 = srt(sy * (D / 2 + bt), sy * (D / 2 - T - 0.006))
        add_box(b, (-W / 2 - bt, y0, ZT), (W / 2 + bt, y1, ZT + RIM), M_IRON, 0.004, uvs=2)
    for sx in (-1, 1):
        x0, x1 = srt(sx * (W / 2 + bt), sx * (W / 2 - T - 0.006))
        add_box(b, (x0, -D / 2, ZT), (x1, D / 2, ZT + RIM), M_IRON, 0.004, uvs=2)
    # horizontal iron bands (top + bottom) wrapping the 4 sides
    for zb0, zb1 in ((ZT - 0.075, ZT + 0.002), (Z0, Z0 + 0.06)):
        for sy in (-1, 1):
            y0, y1 = srt(sy * (D / 2 + bt), sy * D / 2 - sy * 0.002)
            add_box(b, (-W / 2 - bt, y0, zb0), (W / 2 + bt, y1, zb1), M_IRON, 0.004, uvs=2)
        for sx in (-1, 1):
            x0, x1 = srt(sx * (W / 2 + bt), sx * W / 2 - sx * 0.002)
            add_box(b, (x0, -D / 2, zb0), (x1, D / 2, zb1), M_IRON, 0.004, uvs=2)
    # vertical iron corner bands (L-shaped)
    ct, cw = 0.019, 0.075
    for sx, sy in sx_pairs():
        add_box(b, (min(sx * (W / 2 - cw), sx * (W / 2 + ct)), min(sy * D / 2, sy * (D / 2 + ct)), Z0 - 0.002),
                (max(sx * (W / 2 - cw), sx * (W / 2 + ct)), max(sy * D / 2, sy * (D / 2 + ct)), ZT + RIM + 0.002),
                M_IRON, 0.005, uvs=2)
        add_box(b, (min(sx * W / 2, sx * (W / 2 + ct)), min(sy * (D / 2 - cw), sy * (D / 2 + ct)), Z0 - 0.002),
                (max(sx * W / 2, sx * (W / 2 + ct)), max(sy * (D / 2 - cw), sy * (D / 2 + ct)), ZT + RIM + 0.002),
                M_IRON, 0.005, uvs=2)
    # brass corner caps (top and bottom)
    kt, kw, kh = 0.027, 0.12, 0.105
    for sx, sy in sx_pairs():
        for zc0, zc1 in ((Z0 - 0.004, Z0 + kh), (ZT + RIM + 0.004 - kh, ZT + RIM + 0.004)):
            add_box(b, (min(sx * (W / 2 - kw), sx * (W / 2 + kt)), min(sy * D / 2, sy * (D / 2 + kt)), zc0),
                    (max(sx * (W / 2 - kw), sx * (W / 2 + kt)), max(sy * D / 2, sy * (D / 2 + kt)), zc1),
                    M_BRASS, 0.006, uvs=2)
            add_box(b, (min(sx * W / 2, sx * (W / 2 + kt)), min(sy * (D / 2 - kw), sy * (D / 2 + kt)), zc0),
                    (max(sx * W / 2, sx * (W / 2 + kt)), max(sy * (D / 2 - kw), sy * (D / 2 + kt)), zc1),
                    M_BRASS, 0.006, uvs=2)
            # rivets on the caps
            zc = (zc0 + zc1) / 2
            add_rivet(b, (sx * (W / 2 - kw * 0.45), sy * (D / 2 + kt), zc), (0, sy, 0), 0.015)
            add_rivet(b, (sx * (W / 2 + kt), sy * (D / 2 - kw * 0.45), zc), (sx, 0, 0), 0.015)
    # brass vertical straps front/back
    st, sw = 0.022, 0.075
    for sy in (-1, 1):
        for xs in (-0.25, 0.25):
            add_box(b, (xs - sw / 2, min(sy * D / 2, sy * (D / 2 + st)), Z0 - 0.002),
                    (xs + sw / 2, max(sy * D / 2, sy * (D / 2 + st)), ZT + RIM + 0.003), M_BRASS, 0.005, uvs=2)
            if sy < 0:
                for z in np.linspace(Z0 + 0.035, ZT - 0.02, 5):
                    add_rivet(b, (xs, sy * (D / 2 + st), z), (0, sy, 0), 0.013)
    # rivets on front corner bands & sides
    for sx in (-1, 1):
        for z in np.linspace(Z0 + 0.15, ZT - 0.13, 3):
            add_rivet(b, (sx * (W / 2 - cw * 0.45), -(D / 2 + ct), z), (0, -1, 0), 0.013)
            add_rivet(b, (sx * (W / 2 + ct), -(D / 2 - cw * 0.45), z), (sx, 0, 0), 0.013)
            add_rivet(b, (sx * (W / 2 + ct), (D / 2 - cw * 0.45), z), (sx, 0, 0), 0.013)
        # rivets on top band
        for xr in (0.13, 0.37):
            add_rivet(b, (sx * xr, -(D / 2 + bt), ZT - 0.037), (0, -1, 0), 0.012)
        for yr in (-0.13, 0.0, 0.13):
            add_rivet(b, (sx * (W / 2 + bt), yr, ZT - 0.037), (sx, 0, 0), 0.012)
            add_rivet(b, (sx * (W / 2 + bt), yr, Z0 + 0.03), (sx, 0, 0), 0.012)
        for xr in (0.13, 0.37):
            add_rivet(b, (sx * xr, -(D / 2 + bt), Z0 + 0.03), (0, -1, 0), 0.012)

    # padlock mounting plate (brass) + iron staple loop
    add_box(b, (-0.068, -(D / 2 + 0.03), ZT - 0.16), (0.068, -D / 2, ZT - 0.02), M_BRASS, 0.007, uvs=2)
    for xr in (-0.045, 0.045):
        add_rivet(b, (xr, -(D / 2 + 0.03), ZT - 0.045), (0, -1, 0), 0.011)
    b.add(bm_torus(0.024, 0.0065, 14, 6), M_IRON, rot_frame((0, -(D / 2 + 0.033), ZT - 0.095), (1, 0, 0)), uvs=2)

    # side ring handles
    for sx in (-1, 1):
        zc = Z0 + 0.30
        add_box(b, (min(sx * W / 2, sx * (W / 2 + 0.03)), -0.045, zc - 0.03),
                (max(sx * W / 2, sx * (W / 2 + 0.03)), 0.045, zc + 0.045), M_IRON, 0.008, uvs=2)
        b.add(bm_torus(0.018, 0.009, 12, 6), M_IRON,
              rot_frame((sx * (W / 2 + 0.034), 0, zc - 0.012), (0, 1, 0)), uvs=2)
        b.add(bm_torus(0.072, 0.0125, 24, 8), M_IRON,
              rot_frame((sx * (W / 2 + 0.042), 0, zc - 0.012 - 0.08), (1, 0, 0)), uvs=2)

    # back hinges
    for xh in (-0.3, 0.3):
        cyl = bmesh.new()
        bmesh.ops.create_cone(cyl, cap_ends=True, cap_tris=False, segments=10, radius1=0.018, radius2=0.018, depth=0.12)
        b.add(cyl, M_IRON, rot_frame((xh, D / 2 + 0.012, ZT + RIM), (1, 0, 0)), uvs=2)
        add_box(b, (xh - 0.04, D / 2, ZT - 0.11), (xh + 0.04, D / 2 + 0.02, ZT + 0.0), M_IRON, 0.005, uvs=2)

    # barnacles (front-left wall) and algae
    fy = -(D / 2 + 0.002)
    for (x, z, r) in ((-0.16, ZT - 0.17, 0.027), (-0.125, ZT - 0.205, 0.022), (-0.175, ZT - 0.215, 0.02)):
        add_barnacle(b, (x, fy, z), (0, -1, 0), r)
    add_frond(b, (-0.38, fy, Z0 + 0.065), (0, -1, 0), 0.20, 3)
    add_frond(b, (0.38, fy - 0.0, Z0 + 0.065), (0, -1, 0), 0.12, 8)
    add_drip(b, (0.40, -(D / 2 + bt + 0.001), ZT - 0.03), (0, -1, 0), 0.07, 0.10, 5)
    add_drip(b, (W / 2 + bt + 0.001, -0.18, ZT - 0.03), (1, 0, 0), 0.08, 0.12, 9)
    add_drip(b, (-0.06, -(D / 2 + bt + 0.001), ZT - 0.035), (0, -1, 0), 0.05, 0.07, 13)
    add_moss(b, (-0.12, fy, Z0 + 0.11), (0, -1, 0), 0.05, 21)
    add_moss(b, (0.12, fy, Z0 + 0.09), (0, -1, 0), 0.04, 22)
    add_moss(b, (W / 2 + 0.002, 0.12, Z0 + 0.12), (1, 0, 0), 0.06, 23)
    add_frond(b, (W / 2 + 0.002, 0.17, Z0 + 0.06), (1, 0, 0), 0.13, 31)
    return b.build(sharp_deg=35, parent=root)


def build_padlock():
    b = Builder("Padlock")
    # local: origin at hang point (top of shackle), lock hangs along -Z, faces -Y
    b.add(bm_torus(0.034, 0.0095, 18, 8), M_IRON, rot_frame((0, 0, -0.042), (0, 1, 0)), uvs=3)
    pts = []
    w2, top, bot = 0.068, -0.055, -0.185
    for k in range(6):  # top-right rounded corner -> etc
        a = math.radians(90 * k / 5)
        pts.append((w2 - 0.012 + 0.012 * math.cos(a), top - 0.012 + 0.012 * math.sin(a)))
    pts.append((-w2 + 0.012, top))
    for k in range(6):
        a = math.radians(90 + 90 * k / 5)
        pts.append((-w2 + 0.012 + 0.012 * math.cos(a), top - 0.012 + 0.012 * math.sin(a)))
    for k in range(9):  # rounded bottom
        a = math.radians(180 + 180 * k / 8)
        pts.append((w2 * 0.98 * math.cos(a), bot + 0.045 + 0.045 * math.sin(a)))
    pts = list(reversed(pts))
    pad = bm_prism(pts, 0.044, -0.022)
    # prism along local Z -> rotate so thickness is along Y and outline in XZ
    Mp = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # (x,y,z)->(x,z,y)
    b.add(pad, M_IRON, Mp, uvs=3)
    # keyhole
    kh = [(0.012 * math.cos(2 * math.pi * k / 10), 0.012 * math.sin(2 * math.pi * k / 10)) for k in range(10)]
    b.add(bm_prism(kh, 0.004), M_DARK, frame((0, -0.0235, -0.105), (0, -1, 0)))
    b.add(bm_box((-0.006, -0.026, -0.145), (0.006, -0.021, -0.105), 0.0), M_DARK)
    hang = Vector((0, -(D / 2 + 0.040), ZT - 0.115))
    b.bm.transform(Matrix.Scale(1.3, 4))
    ob = b.build(sharp_deg=40, parent=root, location=hang, rotation=(math.radians(-13), 0, math.radians(4)))
    return ob


# ---------------------------------------------------------------------------
# Lid (built in hinge-local space, origin on the hinge axis)
# ---------------------------------------------------------------------------
L_ARC = math.pi * R
L_TOT = 2 * HS + L_ARC


def lid_pt(s, off):
    if s <= HS:
        y, z, n = -D, s, (-1.0, 0.0)
    elif s <= HS + L_ARC:
        ph = math.pi - (s - HS) / R
        n = (math.cos(ph), math.sin(ph))
        y, z = -D / 2 + R * n[0], HS + R * n[1]
    else:
        y, z, n = 0.0, HS - (s - HS - L_ARC), (1.0, 0.0)
    return Vector((0.0, y + n[0] * off, z + n[1] * off)), Vector((0.0, n[0], n[1]))


def s_samples(s0, s1, step=0.03):
    pts = {s0, s1}
    for bp in (HS, HS + L_ARC):
        if s0 < bp < s1:
            pts.add(bp)
    n = max(1, int(math.ceil((s1 - s0) / step)))
    for i in range(n + 1):
        pts.add(s0 + (s1 - s0) * i / n)
    return sorted(pts)


def bm_lid_sweep(x0, x1, s0, s1, off0, off1, step=0.04):
    bm = bmesh.new()
    rings = []
    for s in s_samples(s0, s1, step):
        p0, n = lid_pt(s, 0.0)
        ring = []
        for (x, o) in ((x0, off0), (x0, off1), (x1, off1), (x1, off0)):
            ring.append(bm.verts.new((x, p0.y + n.y * o, p0.z + n.z * o)))
        rings.append(ring)
    for a, c in zip(rings[:-1], rings[1:]):
        for k in range(4):
            k2 = (k + 1) % 4
            bm.faces.new((a[k], a[k2], c[k2], c[k]))
    bm.faces.new(rings[0])
    bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def build_lid():
    b = Builder("Lid")
    # wood planks around the dome
    cuts = [0.0, HS + 0.02, HS + L_ARC * 0.2, HS + L_ARC * 0.4, HS + L_ARC * 0.6, HS + L_ARC * 0.8, HS + L_ARC - 0.02, L_TOT]
    for i in range(len(cuts) - 1):
        s0 = cuts[i] + (0.0035 if i > 0 else 0.0)
        s1 = cuts[i + 1] - (0.0035 if i < len(cuts) - 2 else 0.0)
        jit = random.uniform(-0.002, 0.003)
        b.add(bm_lid_sweep(-W / 2, W / 2, s0, s1, -T, jit), M_WOOD, uvo=(random.random(), random.random()))
    # wooden end caps
    for sx in (-1, 1):
        outline = []
        for s in s_samples(0.0, L_TOT, 0.04):
            p, n = lid_pt(s, -0.004)
            outline.append((p.y, p.z))
        cap = bm_prism(outline, T)
        x0 = sx * W / 2 - (T if sx > 0 else 0)
        Mc = Matrix(((0, 0, 1, x0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
        b.add(cap, M_WOOD, Mc, uvo=(random.random(), random.random()))
    # iron end bands (curved) + flat rims on the end faces
    for sx in (-1, 1):
        xa, xb = srt(sx * (W / 2 + 0.01), sx * (W / 2 - 0.065))
        b.add(bm_lid_sweep(xa, xb, 0.0, L_TOT, -0.002, 0.02), M_IRON, uvs=2)
        xa, xb = srt(sx * (W / 2 - 0.002), sx * (W / 2 + 0.012))
        b.add(bm_lid_sweep(xa, xb, 0.0, L_TOT, -0.075, 0.0), M_IRON, uvs=2)
        for s in s_samples(0.06, L_TOT - 0.06, 0.11):
            p, n = lid_pt(s, 0.02)
            add_rivet(b, (sx * (W / 2 - 0.027), p.y, p.z), n, 0.013)
        for s in s_samples(0.1, L_TOT - 0.1, 0.12):
            p, n = lid_pt(s, -0.04)
            add_rivet(b, (sx * (W / 2 + 0.012), p.y, p.z), (sx, 0, 0), 0.012)
    # iron front & back bands along the bottom edge
    for s0, s1 in ((0.0, HS + 0.005), (L_TOT - HS - 0.005, L_TOT)):
        b.add(bm_lid_sweep(-W / 2 - 0.008, W / 2 + 0.008, s0, s1, -0.002, 0.014), M_IRON, uvs=2)
    for xr in (-0.37, -0.13, 0.13, 0.37):
        p, n = lid_pt(HS * 0.5, 0.014)
        add_rivet(b, (xr, p.y, p.z), n, 0.012)
    # brass straps over the dome
    for xs in (-0.25, 0.25):
        b.add(bm_lid_sweep(xs - 0.0375, xs + 0.0375, 0.0, L_TOT, -0.002, 0.024), M_BRASS, uvs=2)
        for s in s_samples(0.035, L_TOT - 0.035, 0.105):
            p, n = lid_pt(s, 0.024)
            add_rivet(b, (xs, p.y, p.z), n, 0.013)
    # brass corner brackets on front corners
    for sx in (-1, 1):
        x0, x1 = srt(sx * (W / 2 - 0.12), sx * (W / 2 + 0.03))
        add_box(b, (x0, -D - 0.03, -0.004), (x1, -D + 0.002, 0.1), M_BRASS, 0.006, uvs=2)
        x0, x1 = srt(sx * (W / 2 + 0.008), sx * (W / 2 + 0.03))
        add_box(b, (x0, -D - 0.03, -0.004), (x1, -D + 0.11, 0.1), M_BRASS, 0.006, uvs=2)
        add_rivet(b, (sx * (W / 2 - 0.06), -D - 0.03, 0.05), (0, -1, 0), 0.015)
        add_rivet(b, (sx * (W / 2 + 0.03), -D + 0.06, 0.05), (sx, 0, 0), 0.015)
    # front hasp: brass hinge plate, barrel, iron tongue with keyhole slot
    add_box(b, (-0.075, -D - 0.034, 0.012), (0.075, -D - 0.012, 0.095), M_BRASS, 0.006, uvs=2)
    for xr in (-0.045, 0.045):
        add_rivet(b, (xr, -D - 0.034, 0.06), (0, -1, 0), 0.012)
    cyl = bmesh.new()
    bmesh.ops.create_cone(cyl, cap_ends=True, cap_tris=False, segments=10, radius1=0.015, radius2=0.015, depth=0.11)
    b.add(cyl, M_IRON, rot_frame((0, -D - 0.036, 0.012), (1, 0, 0)), uvs=2)
    tongue = [(-0.042, 0.01), (0.042, 0.01), (0.042, -0.10)]
    for k in range(1, 8):
        a = math.radians(180 * k / 8)
        tongue.append((0.042 * math.cos(a), -0.10 - 0.042 * math.sin(a)))
    tongue.append((-0.042, -0.10))
    Mt = Matrix(((1, 0, 0, 0), (0, 0, 1, -D - 0.042), (0, 1, 0, 0), (0, 0, 0, 1)))
    b.add(bm_prism(tongue, 0.011), M_IRON, Mt, uvs=3)
    slot = [(0.013 * math.cos(2 * math.pi * k / 10), -0.085 + 0.017 * math.sin(2 * math.pi * k / 10)) for k in range(10)]
    Ms = Matrix(((1, 0, 0, 0), (0, 0, 1, -D - 0.045), (0, 1, 0, 0), (0, 0, 0, 1)))
    b.add(bm_prism(slot, 0.004), M_DARK, Ms)
    # dark underside lining so the open lid reads as hollow
    lining = bm_lid_sweep(-W / 2 + T, W / 2 - T, 0.0, L_TOT, -T - 0.004, -T + 0.001)
    b.add(lining, M_WOOD_IN)
    # barnacles + algae on the lid
    for (x, sfrac, r) in ((0.34, 0.27, 0.026), (0.375, 0.32, 0.021), (0.31, 0.33, 0.018)):
        p, n = lid_pt(HS + L_ARC * sfrac, 0.0)
        add_barnacle(b, (x, p.y, p.z), n, r)
    p, n = lid_pt(HS + L_ARC * 0.22, 0.001)
    add_frond(b, (-0.38, p.y, p.z), n, 0.17, 41, up=Vector((0, 1, 0.3)))
    p, n = lid_pt(HS + L_ARC * 0.30, 0.001)
    add_moss(b, (0.40, p.y, p.z), n, 0.05, 43, up=Vector((0, 1, 0)))
    add_moss(b, (-0.05, p.y, p.z), n, 0.04, 44, up=Vector((0, 1, 0)))
    # frond on the right end cap face
    add_frond(b, (W / 2 + 0.001, -D / 2 + 0.05, HS + 0.03), (1, 0, 0), 0.16, 47, up=Vector((0, -0.3, 1)))
    ob = b.build(sharp_deg=35, parent=root, location=HINGE, rotation=(math.radians(LID_ANGLE), 0, 0))
    return ob


# ---------------------------------------------------------------------------
# Treasure
# ---------------------------------------------------------------------------
IX, IY = W / 2 - T - 0.004, D / 2 - T - 0.004


def heap_h(x, y):
    u = x / (IX + 0.09)
    v = (y + 0.03) / (IY + 0.12)
    bmp = max(0.0, 1 - u * u) ** 0.8 * max(0.0, 1 - v * v) ** 0.8
    return ZT - 0.02 + 0.13 * bmp + 0.014 * math.sin(x * 21 + 1) * math.sin(y * 17 + 0.5)


def heap_n(x, y):
    e = 0.01
    dx = (heap_h(x + e, y) - heap_h(x - e, y)) / (2 * e)
    dy = (heap_h(x, y + e) - heap_h(x, y - e)) / (2 * e)
    return Vector((-dx, -dy, 1)).normalized()


def rand_tilt(n, amt):
    return (n + Vector((random.uniform(-amt, amt), random.uniform(-amt, amt), random.uniform(-amt, amt)))).normalized()


def goblet(b, pos, axis, scale, spin):
    s = scale
    prof = [(0.0, 0.0), (0.05, 0.0), (0.052, 0.008), (0.03, 0.014), (0.014, 0.03), (0.011, 0.055),
            (0.022, 0.066), (0.022, 0.074), (0.011, 0.084), (0.016, 0.095), (0.045, 0.11),
            (0.064, 0.135), (0.072, 0.17), (0.074, 0.205), (0.066, 0.205), (0.063, 0.17),
            (0.055, 0.138), (0.035, 0.12), (0.0, 0.115)]
    prof = [(r * s, z * s) for r, z in prof]
    M = rot_frame(pos, axis, spin)
    b.add(bm_lathe(prof, 22), M_GOBLET, M)
    # beaded silver band + jewel studs
    b.add(bm_torus(0.0655 * s, 0.0042 * s, 24, 5), M_SILVER, M @ Matrix.Translation((0, 0, 0.14 * s)))
    for k in range(6):
        a = 2 * math.pi * k / 6 + 0.3
        rr = 0.071 * s
        p = Vector((rr * math.cos(a), rr * math.sin(a), 0.172 * s))
        mat = M_EMERALD if k % 2 == 0 else M_MAGENTA
        sm = bm_sphere(0.0115 * s, 8, 6)
        b.add(sm, mat, M @ frame(p, Vector((math.cos(a), math.sin(a), 0))) @ Matrix.Diagonal((1, 1, 0.55, 1)))


OCT = [(math.cos(2 * math.pi * k / 8 + math.pi / 8), math.sin(2 * math.pi * k / 8 + math.pi / 8)) for k in range(8)]
EMERALD_CUT = [(0.62, 1.0), (-0.62, 1.0), (-1.0, 0.68), (-1.0, -0.68), (-0.62, -1.0), (0.62, -1.0), (1.0, -0.68), (1.0, 0.68)]
EMERALD_CUT = [(x * 0.75, y) for x, y in EMERALD_CUT]


def gem(b, pos, normal, r, mat, cut="brilliant", spin=0.0):
    if cut == "brilliant":
        bm = bm_loft(OCT, [(0.56 * r, 0.40 * r), (r, 0.06 * r), (r, -0.04 * r), (0.0, -0.78 * r)])
    else:
        bm = bm_loft(EMERALD_CUT, [(0.68 * r, 0.42 * r), (r, 0.08 * r), (r, -0.04 * r), (0.45 * r, -0.5 * r)])
    b.add(bm, mat, rot_frame(pos, normal, spin), flat=True)


def catmull(pts, samples=12):
    out = []
    P = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(samples):
            t = k / samples
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(pts[-1])
    return out


def pearl_strand(b, ctrl, r=0.0155, closed=False):
    pts = []
    for x, y, z in ctrl:
        if z is None:
            z = heap_h(x, y) + 0.012 + r
        pts.append(Vector((x, y, z)))
    if closed:
        pts = pts + [pts[0]]
    curve = catmull(pts, 16)
    spacing = 2.05 * r
    acc = 0.0
    placed = [curve[0]]
    for a, c in zip(curve[:-1], curve[1:]):
        seg = (c - a).length
        d = 0.0
        while acc + seg - d >= spacing:
            d += spacing - acc
            acc = 0.0
            placed.append(a.lerp(c, d / seg))
        acc += seg - d
    if closed and (placed[-1] - placed[0]).length < spacing * 0.8:
        placed.pop()
    for p in placed:
        b.add(bm_sphere(r, 7, 5), M_PEARL, Matrix.Translation(p))


def build_treasure():
    b = Builder("Treasure")
    # base heap surface (hidden under coins, fills the gaps)
    bm = bmesh.new()
    NX, NY = 22, 14
    grid = [[bm.verts.new((-IX + 2 * IX * i / NX, -IY + 2 * IY * j / NY,
                           heap_h(-IX + 2 * IX * i / NX, -IY + 2 * IY * j / NY) - 0.016))
             for j in range(NY + 1)] for i in range(NX + 1)]
    for i in range(NX):
        for j in range(NY):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    # skirt down into the chest
    border = [grid[i][0] for i in range(NX + 1)] + [grid[NX][j] for j in range(1, NY + 1)] + \
             [grid[i][NY] for i in range(NX - 1, -1, -1)] + [grid[0][j] for j in range(NY - 1, 0, -1)]
    low = [bm.verts.new((v.co.x, v.co.y, ZT - 0.12)) for v in border]
    n = len(border)
    for k in range(n):
        k2 = (k + 1) % n
        bm.faces.new((border[k], low[k], low[k2], border[k2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    b.add(bm, M_GOLD_DEEP)

    # coins: jittered grid, two layers
    for layer, (nx, ny, amt) in enumerate(((11, 6, 0.35), (9, 5, 0.5), (6, 4, 0.6))):
        for i in range(nx):
            for j in range(ny):
                x = -IX + 0.012 + (2 * IX - 0.024) * (i + random.uniform(0.1, 0.9)) / nx
                y = -IY + 0.012 + (2 * IY - 0.024) * (j + random.uniform(0.1, 0.9)) / ny
                nrm = rand_tilt(heap_n(x, y), amt)
                add_coin(b, (x, y, heap_h(x, y) - 0.002 + 0.009 * layer), nrm, spin=random.uniform(0, 6.28))
    # a row of coins spilling over the front and side rims
    for k in range(12):
        x = -IX + 0.04 + (2 * IX - 0.08) * (k + random.uniform(0.2, 0.8)) / 12
        y = -IY + random.uniform(0.0, 0.035)
        nrm = rand_tilt(Vector((0, -0.55, 1)), 0.35)
        add_coin(b, (x, y, heap_h(x, y) + 0.004), nrm, spin=random.uniform(0, 6.28))
    for sx in (-1, 1):
        for k in range(3):
            y = -IY + 0.08 + 0.15 * k + random.uniform(-0.03, 0.03)
            x = sx * (IX - random.uniform(0.0, 0.03))
            add_coin(b, (x, y, heap_h(x, y) + 0.004), rand_tilt(Vector((sx * 0.5, 0, 1)), 0.35), spin=random.uniform(0, 6.28))
    # coins standing up / leaning near the front for a chunky silhouette
    for x in (-0.10, 0.05, 0.22, -0.32, 0.36):
        y = -IY + 0.05 + random.uniform(0, 0.08)
        add_coin(b, (x, y, heap_h(x, y) + 0.012), Vector((random.uniform(-0.4, 0.4), -1.0, 0.9)), spin=random.uniform(0, 6))

    # goblets
    goblet(b, Vector((-0.25, 0.04, heap_h(-0.25, 0.04) - 0.03)), Vector((-0.75, -0.55, 0.62)), 1.25, 0.4)
    goblet(b, Vector((0.27, 0.05, heap_h(0.27, 0.05) - 0.03)), Vector((0.62, -0.62, 0.62)), 1.25, 1.1)

    cam = Vector((0.45, -0.8, 0.45)).normalized()
    up = Vector((0, 0, 1))

    def tn(w, jitter=0.15):
        return rand_tilt(up.lerp(cam, w), jitter)

    gems = [((0.02, -0.06), 0.075, M_RUBY, "brilliant", 0.55),
            ((-0.30, -0.13), 0.058, M_RUBY, "brilliant", 0.5),
            ((0.38, -0.04), 0.048, M_RUBY, "brilliant", 0.6),
            ((-0.07, -0.19), 0.062, M_EMERALD, "emerald", 0.6),
            ((0.10, 0.10), 0.052, M_EMERALD, "brilliant", 0.4),
            ((-0.15, 0.08), 0.048, M_SAPPHIRE, "brilliant", 0.5),
            ((0.21, -0.17), 0.058, M_SAPPHIRE, "brilliant", 0.6),
            ((-0.38, 0.12), 0.04, M_EMERALD, "brilliant", 0.3)]
    for (x, y), r, mat, cut, w in gems:
        gem(b, (x, y, heap_h(x, y) + 0.012 + 0.25 * r), tn(w), r, mat, cut, spin=random.uniform(0, 6.28))

    # pearl strands
    fy = -(D / 2 + 0.042)
    pearl_strand(b, [(-0.02, -0.02, None), (-0.14, -0.16, None), (-0.27, -IY + 0.02, ZT + 0.045),
                     (-0.285, fy, ZT - 0.02), (-0.31, fy, ZT - 0.12), (-0.35, fy, ZT - 0.16),
                     (-0.40, fy, ZT - 0.12), (-0.425, fy, ZT - 0.03), (-0.43, -IY + 0.02, ZT + 0.04),
                     (-0.36, -0.12, None), (-0.24, 0.0, None)])
    ctrl = []
    for k in range(10):
        a = 2 * math.pi * k / 10
        ctrl.append((0.13 + 0.14 * math.cos(a), -0.08 + 0.09 * math.sin(a), None))
    pearl_strand(b, ctrl, closed=True)
    pearl_strand(b, [(0.30, -0.20, None), (0.38, -0.12, None), (0.42, 0.02, None)])
    return b.build(sharp_deg=40, parent=root)


sand = build_sand()
spilled = build_spilled_coins()
body = build_body()
padlock = build_padlock()
lid = build_lid()
treasure = build_treasure()

asset_objs = [root, sand, spilled, body, padlock, lid, treasure]

# ---------------------------------------------------------------------------
# Stats + export
# ---------------------------------------------------------------------------
bpy.context.view_layer.update()
tri_total = 0
for ob in asset_objs:
    if ob.type == "MESH":
        ob.data.calc_loop_triangles()
        nt = len(ob.data.loop_triangles)
        tri_total += nt
        print(f"STAT {ob.name}: {nt} tris")
print(f"STAT TOTAL TRIS {tri_total}")

for ob in bpy.data.objects:
    ob.select_set(ob in asset_objs)
bpy.context.view_layer.objects.active = root
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "chest.glb"), export_format="GLB",
                          use_selection=True, export_apply=True, export_yup=True)

# ---------------------------------------------------------------------------
# Preview render (camera / lights / shadow catcher are not exported)
# ---------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = 54
cam_ob = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam_ob)
cam_ob.location = (1.45, -2.65, 1.45)
target = Vector((0.03, 0.0, 0.40))
cam_ob.rotation_euler = (target - cam_ob.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam_ob


def add_light(name, kind, energy, loc, target, size=1.0, angle=None):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    if kind == "AREA":
        ld.size = size
    if angle is not None:
        ld.angle = math.radians(angle)
    lo = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(lo)
    lo.location = loc
    lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return lo


add_light("Key", "SUN", 2.3, (-2.0, -2.6, 3.4), (0, 0, 0.3), angle=12)
add_light("Fill", "AREA", 160, (3.0, -1.2, 1.4), (0, 0, 0.4), size=2.5)
add_light("Rim", "AREA", 300, (0.5, 3.0, 2.5), (0, 0, 0.4), size=2.0)

world = bpy.data.worlds.new("World")
scene.world = world
if world.node_tree is None:
    world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.62, 0.64, 0.66, 1)
bg.inputs["Strength"].default_value = 0.7

pd = bpy.data.meshes.new("ShadowPlane")
pbm = bmesh.new()
bmesh.ops.create_grid(pbm, x_segments=1, y_segments=1, size=6.0)
pbm.to_mesh(pd)
pbm.free()
plane = bpy.data.objects.new("ShadowPlane", pd)
scene.collection.objects.link(plane)
plane.is_shadow_catcher = True

r = scene.render
r.engine = "CYCLES"
r.resolution_x = r.resolution_y = 1024
r.resolution_percentage = 100
r.film_transparent = True
scene.cycles.samples = 96
scene.cycles.use_denoising = True
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    scene.cycles.device = "GPU"
except Exception as e:
    print("GPU setup failed, using CPU", e)
scene.view_settings.view_transform = "Standard"
scene.view_settings.exposure = 0.0

tmp = os.path.join(TEX, "_render_rgba.png")
r.filepath = tmp
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGBA"
bpy.ops.render.render(write_still=True)

# composite over light grey
img = bpy.data.images.load(tmp)
px = np.array(img.pixels[:], dtype=np.float32).reshape(1024, 1024, 4)
a = px[..., 3:4]
bgc = np.array([0.86, 0.86, 0.87], dtype=np.float32)
# subtle vertical gradient like a studio backdrop
grad = np.linspace(0.96, 1.03, 1024, dtype=np.float32)[:, None, None]
bgimg = bgc[None, None, :] * grad
outc = px[..., :3] * a + bgimg * (1 - a)
outimg = bpy.data.images.new("preview", 1024, 1024, alpha=False)
o = np.ones((1024, 1024, 4), dtype=np.float32)
o[..., :3] = np.clip(outc, 0, 1)
outimg.pixels.foreach_set(o.ravel())
outimg.filepath_raw = os.path.join(OUT, "preview.png")
outimg.file_format = "PNG"
outimg.save()
os.remove(tmp)
print("DONE")
