"""Sunken pirate treasure chest - procedural Blender build + glTF export.
Run: Blender -b --factory-startup -P chest.py
"""
import bpy, bmesh, math, random, os
from math import sin, cos, pi, radians
from mathutils import Matrix, Vector

random.seed(7)
OUT = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------------ scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ------------------------------------------------------------------ materials
def mat(name, col, metal=0.0, rough=0.6, emit=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*col, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*col, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m

WOOD1 = mat("WoodA", (0.150, 0.185, 0.175), 0, 0.85)
WOOD2 = mat("WoodB", (0.115, 0.150, 0.150), 0, 0.85)
WOOD3 = mat("WoodC", (0.190, 0.215, 0.190), 0, 0.85)
WOODIN = mat("WoodInside", (0.060, 0.065, 0.060), 0, 0.9)
IRON = mat("Iron", (0.30, 0.29, 0.29), 0.75, 0.55)
RIVET = mat("IronRivet", (0.38, 0.36, 0.35), 0.75, 0.45)
BRASS = mat("Brass", (0.62, 0.45, 0.17), 0.8, 0.45)
GOLD = mat("Gold", (1.0, 0.70, 0.12), 1.0, 0.28)
GOLDD = mat("GoldHeap", (0.80, 0.50, 0.08), 1.0, 0.4)
GOBLET = mat("GobletGold", (0.85, 0.60, 0.25), 1.0, 0.35)
PEARL = mat("Pearl", (0.95, 0.90, 0.82), 0.1, 0.25)
RED = mat("GemRed", (0.85, 0.02, 0.10), 0.2, 0.08, 0.25)
GREEN = mat("GemGreen", (0.03, 0.70, 0.10), 0.2, 0.08, 0.25)
BLUE = mat("GemBlue", (0.05, 0.15, 0.90), 0.2, 0.08, 0.25)
PINK = mat("GemPink", (0.85, 0.05, 0.60), 0.2, 0.1, 0.25)
ALGAE = mat("Algae", (0.25, 0.42, 0.08), 0, 0.8)
BARN = mat("Barnacle", (0.72, 0.66, 0.58), 0, 0.9)
DARK = mat("Dark", (0.02, 0.02, 0.02), 0, 0.9)
SAND = mat("Sand", (0.76, 0.62, 0.40), 0, 0.95)

# ------------------------------------------------------------------ helpers
def T(x, y, z): return Matrix.Translation((x, y, z))
def R(axis, deg): return Matrix.Rotation(radians(deg), 4, axis)
def S(x, y=None, z=None):
    if y is None: y = z = x
    return Matrix.Diagonal((x, y, z, 1))
M_YZ = Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # local x,y,z -> world y,z,x
M_XZ = R('X', 90)                                                     # local x,y,z -> world x,z,-y
def align(n):
    return Vector((0, 0, 1)).rotation_difference(Vector(n).normalized()).to_matrix().to_4x4()


class Builder:
    def __init__(self, name):
        self.name = name
        self.v, self.f, self.fm, self.fs, self.mats = [], [], [], [], []

    def emit(self, bm, M, m, smooth=False, recalc=True, smooth_fn=None):
        if recalc:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.verts.index_update()
        if m not in self.mats:
            self.mats.append(m)
        mi = self.mats.index(m)
        base = len(self.v)
        for v in bm.verts:
            self.v.append(M @ v.co)
        for f in bm.faces:
            self.f.append([base + v.index for v in f.verts])
            self.fm.append(mi)
            self.fs.append(smooth_fn(f) if smooth_fn else smooth)
        bm.free()

    def box(self, size, M, m, bevel=0.006):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0, matrix=S(*size))
        if bevel > 0:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=1,
                            affect='EDGES', profile=0.5)
        self.emit(bm, M, m)

    def cyl(self, r, h, M, m, segs=12, r2=None):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r,
                              radius2=r if r2 is None else r2, depth=h)
        self.emit(bm, M, m, smooth_fn=lambda f: len(f.verts) == 4)

    def sphere(self, r, M, m, u=8, v=5):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=r)
        self.emit(bm, M, m, smooth=True)

    def torus(self, Rm, r, M, m, maj=16, mino=6):
        bm = bmesh.new()
        rings = []
        for i in range(maj):
            a = 2 * pi * i / maj
            ring = []
            for j in range(mino):
                b = 2 * pi * j / mino
                rr = Rm + r * cos(b)
                ring.append(bm.verts.new((rr * cos(a), rr * sin(a), r * sin(b))))
            rings.append(ring)
        for i in range(maj):
            for j in range(mino):
                bm.faces.new((rings[i][j], rings[(i + 1) % maj][j],
                              rings[(i + 1) % maj][(j + 1) % mino], rings[i][(j + 1) % mino]))
        self.emit(bm, M, m, smooth=True)

    def lathe(self, prof, M, m, segs=12, smooth=True):
        bm = bmesh.new()
        cols = []
        for i in range(segs):
            a = 2 * pi * i / segs
            cols.append([bm.verts.new((r * cos(a), r * sin(a), z)) for r, z in prof])
        for i in range(segs):
            c0, c1 = cols[i], cols[(i + 1) % segs]
            for j in range(len(prof) - 1):
                bm.faces.new((c0[j], c1[j], c1[j + 1], c0[j + 1]))
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
        self.emit(bm, M, m, smooth=smooth)

    def prism(self, poly, depth, M, m):
        """2D polygon (local XY) extruded +-depth/2 along local Z."""
        bm = bmesh.new()
        lo = [bm.verts.new((x, y, -depth / 2)) for x, y in poly]
        hi = [bm.verts.new((x, y, depth / 2)) for x, y in poly]
        bm.faces.new(lo); bm.faces.new(hi)
        n = len(poly)
        for i in range(n):
            bm.faces.new((lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i]))
        self.emit(bm, M, m)

    def arc_strip(self, cy, cz, r_in, r_out, a0, a1, segs, depth, xc, m):
        """Arc band in the YZ plane, extruded along X. angle 0 = +Y (back), pi = -Y (front)."""
        outer = [(cy + r_out * cos(a0 + (a1 - a0) * i / segs), cz + r_out * sin(a0 + (a1 - a0) * i / segs))
                 for i in range(segs + 1)]
        inner = [(cy + r_in * cos(a0 + (a1 - a0) * i / segs), cz + r_in * sin(a0 + (a1 - a0) * i / segs))
                 for i in range(segs + 1)]
        # build as quads per segment sharing verts (cleaner than a concave ngon)
        bm = bmesh.new()
        def col(p, x): return bm.verts.new((x, p[0], p[1]))
        x0, x1 = xc - depth / 2, xc + depth / 2
        O0 = [col(p, x0) for p in outer]; O1 = [col(p, x1) for p in outer]
        I0 = [col(p, x0) for p in inner]; I1 = [col(p, x1) for p in inner]
        for i in range(segs):
            bm.faces.new((O0[i], O0[i + 1], O1[i + 1], O1[i]))
            bm.faces.new((I0[i], I1[i], I1[i + 1], I0[i + 1]))
            bm.faces.new((O0[i], I0[i], I0[i + 1], O0[i + 1]))
            bm.faces.new((O1[i], O1[i + 1], I1[i + 1], I1[i]))
        bm.faces.new((O0[0], O1[0], I1[0], I0[0]))
        bm.faces.new((O0[-1], I0[-1], I1[-1], O1[-1]))
        self.emit(bm, Matrix.Identity(4), m)

    def rivet(self, p, r=0.017):
        self.sphere(r, T(*p), RIVET, u=8, v=4)

    def algae_blade(self, M, h, w, lean=0.0, ph=0.0, th=0.008):
        n = 5
        L, Rr = [], []
        for i in range(n + 1):
            t = i / n
            cx = lean * t + 0.25 * w * sin(t * 5 + ph)
            ww = w * (1 - t) ** 0.7 * 0.5 + 0.002
            L.append((cx - ww, h * t)); Rr.append((cx + ww, h * t))
        self.prism(Rr + L[::-1], th, M, ALGAE)

    def algae_clump(self, M, s=1.0, down=False):
        k = -1 if down else 1
        for dx, h, w, lean, ph in ((-0.035, 0.11, 0.035, -0.02, 0.3), (0.0, 0.17, 0.04, 0.015, 1.7),
                                   (0.035, 0.09, 0.03, 0.03, 3.1)):
            self.algae_blade(M @ T(dx * s, 0, 0), k * h * s, w * s, lean * s, ph)

    def barnacle(self, p, n, s=0.035):
        prof = [(1.0, -0.2), (0.62, 0.8), (0.4, 0.85), (0.32, 0.45), (0.0, 0.45)]
        bm_prof = [(r * s, z * s) for r, z in prof]
        self.lathe(bm_prof[:3], T(*p) @ align(n), BARN, segs=8)
        self.lathe(bm_prof[2:], T(*p) @ align(n), DARK, segs=8)

    def build(self, loc=(0, 0, 0)):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata([tuple(v) for v in self.v], [], self.f)
        for m in self.mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.fm)
        me.polygons.foreach_set("use_smooth", self.fs)
        me.update()
        ob = bpy.data.objects.new(self.name, me)
        ob.location = loc
        scene.collection.objects.link(ob)
        return ob


# ------------------------------------------------------------------ dimensions
W, D, H = 1.0, 0.66, 0.50
Z0 = 0.05
ZT = Z0 + H
WT = 0.04           # wall thickness
PR = 0.012          # iron protrusion
BP = 0.022          # brass bracket protrusion
OPEN_DEG = 45.0

def sand_h(x, y):
    phi = math.atan2(y, x)
    rm = 0.95 + 0.07 * sin(3 * phi + 1.0) + 0.05 * sin(5 * phi + 0.4)
    u = math.hypot(x, y / 0.82) / rm
    if u >= 1: return 0.0
    return 0.095 * (1 - u ** 3) + 0.006 * sin(9 * x + 2) * cos(8 * y) * (1 - u)

# ------------------------------------------------------------------ Sand
b = Builder("Sand")
bm = bmesh.new()
RINGS, SEGS = 9, 40
ctr = bm.verts.new((0, 0, sand_h(0, 0)))
ring_v = []
for i in range(1, RINGS + 1):
    u = (i / RINGS) ** 0.8
    ring = []
    for j in range(SEGS):
        phi = 2 * pi * j / SEGS
        rm = 0.95 + 0.07 * sin(3 * phi + 1.0) + 0.05 * sin(5 * phi + 0.4)
        x, y = u * rm * cos(phi), u * rm * sin(phi) * 0.82
        ring.append(bm.verts.new((x, y, 0.0 if i == RINGS else sand_h(x, y))))
    ring_v.append(ring)
for j in range(SEGS):
    bm.faces.new((ctr, ring_v[0][j], ring_v[0][(j + 1) % SEGS]))
    for i in range(RINGS - 1):
        bm.faces.new((ring_v[i][j], ring_v[i + 1][j], ring_v[i + 1][(j + 1) % SEGS], ring_v[i][(j + 1) % SEGS]))
bm.faces.new(ring_v[-1][::-1])  # flat bottom cap
b.emit(bm, Matrix.Identity(4), SAND, smooth_fn=lambda f: len(f.verts) <= 4, recalc=True)
sand = b.build()

# ------------------------------------------------------------------ ChestBody
b = Builder("ChestBody")
ph = H / 3
woods = [WOOD1, WOOD2, WOOD3]
for i in range(3):
    zc = Z0 + ph * (i + 0.5)
    for s in (-1, 1):
        b.box((W - 0.01, WT, ph - 0.008), T(0, s * (D / 2 - WT / 2), zc), woods[(i + (s > 0)) % 3], 0.007)
        b.box((WT, D - 2 * WT, ph - 0.008), T(s * (W / 2 - WT / 2), 0, zc), woods[(i + 1 + (s > 0)) % 3], 0.007)
b.box((W - 0.02, D - 0.02, 0.03), T(0, 0, Z0 + 0.015), WOOD2, 0)
# inner dark liner so plank gaps don't show light
b.box((W - 2 * WT + 0.004, D - 2 * WT + 0.004, H - 0.06), T(0, 0, Z0 + H / 2 - 0.02), WOODIN, 0)

RIMH, RIMT = 0.07, 0.055
for zc in (ZT - RIMH / 2, Z0 + RIMH / 2):
    for s in (-1, 1):
        b.box((W + 2 * PR, RIMT, RIMH), T(0, s * (D / 2 + PR - RIMT / 2), zc), IRON, 0.008)
        b.box((RIMT, D + 2 * PR, RIMH), T(s * (W / 2 + PR - RIMT / 2), 0, zc), IRON, 0.008)
# corner posts
for sx in (-1, 1):
    for sy in (-1, 1):
        b.box((0.075, 0.075, H - 0.01), T(sx * (W / 2 + PR - 0.0375), sy * (D / 2 + PR - 0.0375), Z0 + H / 2), IRON, 0.008)
        for zc in (ZT + 0.004 - 0.055, Z0 - 0.004 + 0.055):
            b.box((0.13, 0.11, 0.11), T(sx * (W / 2 + BP - 0.065), sy * (D / 2 + BP - 0.055), zc), BRASS, 0.01)
            b.rivet((sx * (W / 2 - 0.045), sy * (D / 2 + BP), zc))
            b.rivet((sx * (W / 2 + BP), sy * (D / 2 - 0.035), zc))
        for dz in (0.17, 0.25, 0.33):
            b.rivet((sx * (W / 2 - 0.025), sy * (D / 2 + PR), Z0 + dz), 0.015)
            b.rivet((sx * (W / 2 + PR), sy * (D / 2 - 0.025), Z0 + dz), 0.015)
# brass straps front/back
SX = 0.25
for sx in (-1, 1):
    for sy in (-1, 1):
        b.box((0.09, 0.022, H - 0.004), T(sx * SX, sy * (D / 2 + PR + 0.003), Z0 + H / 2), BRASS, 0.006)
        for dz in (0.045, 0.18, 0.32, 0.455):
            b.rivet((sx * SX, sy * (D / 2 + PR + 0.014), Z0 + dz))
# rim rivets
for zc in (ZT - RIMH / 2, Z0 + RIMH / 2):
    for sy in (-1, 1):
        for x in (-0.37, -0.13, 0.13, 0.37):
            if abs(x) < 0.2 and sy < 0 and zc > 0.3: continue
            b.rivet((x, sy * (D / 2 + PR), zc), 0.015)
    for sx in (-1, 1):
        for y in (-0.14, 0.14):
            b.rivet((sx * (W / 2 + PR), y, zc), 0.015)
# side ring handles
for sx in (-1, 1):
    hz = Z0 + 0.36
    b.box((0.035, 0.10, 0.065), T(sx * (W / 2 + 0.017), 0, hz), IRON, 0.008)
    b.cyl(0.022, 0.07, T(sx * (W / 2 + 0.035), 0, hz - 0.012) @ R('X', 90), IRON, 8)
    b.torus(0.085, 0.015, T(sx * (W / 2 + 0.036), 0, hz - 0.09) @ R('Y', 90) @ R('X', sx * 6), IRON, 18, 6)
# barnacles front-left
FY = -(D / 2)
for dx, dz, s in ((-0.40, 0.33, 0.034), (-0.35, 0.36, 0.028), (-0.365, 0.30, 0.03)):
    b.barnacle((dx, FY - 0.002, Z0 + dz), (0, -1, 0.15), s)
b.barnacle((W / 2, 0.2, Z0 + 0.14), (1, 0, 0.1), 0.03)
# algae: seaweed on front, drips from rim, on right side
b.algae_clump(T(-0.36, FY - 0.006, Z0 + 0.03) @ M_XZ, 1.0)
b.algae_clump(T(0.37, FY - PR - 0.005, ZT - 0.02) @ M_XZ, 1.1, down=True)
b.box((0.13, 0.012, 0.035), T(0.37, FY - PR - 0.004, ZT - 0.02), ALGAE, 0.004)
b.algae_clump(T(W / 2 + PR + 0.005, -0.17, ZT - 0.02) @ M_YZ, 0.9, down=True)
b.box((0.012, 0.11, 0.03), T(W / 2 + PR + 0.004, -0.17, ZT - 0.02), ALGAE, 0.004)
b.algae_clump(T(W / 2 + 0.006, 0.18, Z0 + 0.04) @ M_YZ, 0.7)
b.algae_clump(T(-W / 2 - 0.006, -0.1, Z0 + 0.04) @ M_YZ @ R('Y', 180), 0.8)
for x, z, s in ((0.36, 0.1, 0.06), (0.42, 0.06, 0.04), (-0.1, 0.03, 0.05)):
    b.sphere(s, T(x, FY - 0.001, Z0 + z) @ S(1, 0.12, 0.7), ALGAE, 8, 4)
body = b.build()

# ------------------------------------------------------------------ Padlock
b = Builder("Padlock")
py = FY - PR
b.box((0.17, 0.024, 0.15), T(0, py - 0.006, ZT - 0.07), BRASS, 0.008)
for sx in (-1, 1):
    b.rivet((sx * 0.06, py - 0.018, ZT - 0.025), 0.012)
b.torus(0.03, 0.011, T(0, py - 0.03, ZT - 0.095) @ R('Y', 90), IRON, 12, 6)
LK = T(0, py - 0.045, ZT - 0.165) @ R('X', -6)
b.torus(0.058, 0.016, LK @ S(1, 1, 1.25) @ R('X', 90) @ S(1, 1.25, 1), IRON, 16, 6)
b.box((0.21, 0.075, 0.17), LK @ T(0, 0, -0.125), IRON, 0.02)
b.cyl(0.105, 0.075, LK @ T(0, 0, -0.2) @ R('X', 90) @ S(1, 0.55, 1), IRON, 16)
b.cyl(0.02, 0.01, LK @ T(0, -0.037, -0.125) @ R('X', 90), DARK, 10)
b.box((0.018, 0.01, 0.055), LK @ T(0, -0.037, -0.155), DARK, 0)
padlock = b.build()

# ------------------------------------------------------------------ Lid (local coords, hinge at origin, closed pose)
b = Builder("Lid")
RL = D / 2
HR = 0.07
CY, CZ = -RL, HR
for s, yc in ((-1, -D - PR + RIMT / 2), (1, PR - RIMT / 2)):
    b.box((W + 2 * PR, RIMT, HR), T(0, yc, HR / 2), IRON, 0.008)
for sx in (-1, 1):
    b.box((RIMT, D + 2 * PR, HR), T(sx * (W / 2 + PR - RIMT / 2), 0 - D / 2, HR / 2), IRON, 0.008)
# wood arc planks
NP = 6
for i in range(NP):
    a0 = pi * i / NP + 0.008
    a1 = pi * (i + 1) / NP - 0.008
    b.arc_strip(CY, CZ, RL - 0.04, RL - 0.003, a0, a1, 3, W - 0.05, 0, woods[(i * 2 + 1) % 3])
# dark inner liner
b.arc_strip(CY, CZ, RL - 0.045, RL - 0.03, 0, pi, 12, W - 0.06, 0, WOODIN)
# end caps (3 plank bands each)
rc = RL - 0.02
bands = [(0.0, 0.34), (0.34, 0.68), (0.68, 1.0)]
for sx in (-1, 1):
    for k, (f1, f2) in enumerate(bands):
        a1 = math.asin(f1) + (0.012 if k else 0)
        a2 = math.asin(f2) - (0.012 if k < 2 else 0)
        n = 5
        right = [(CY + rc * cos(a1 + (a2 - a1) * j / n), CZ + rc * sin(a1 + (a2 - a1) * j / n)) for j in range(n + 1)]
        left = [(2 * CY - p[0], p[1]) for p in right[::-1]]
        if k == 2: left = left[1:]
        b.prism(right + left, 0.035, T(sx * (W / 2 - 0.0225), 0, 0) @ M_YZ, woods[(k + (sx > 0)) % 3])
    # iron end arch
    b.arc_strip(CY, CZ, RL - 0.075, RL + PR, 0, pi, 18, 0.06, sx * (W / 2 + PR - 0.03), IRON)
    for k in range(7):
        a = radians(12 + k * 26)
        b.rivet((sx * (W / 2 + PR), CY + (RL - 0.032) * cos(a), CZ + (RL - 0.032) * sin(a)), 0.016)
    for k in range(5):
        a = radians(26 + k * 32)
        b.rivet((sx * (W / 2 - 0.018), CY + (RL + PR) * cos(a), CZ + (RL + PR) * sin(a)), 0.014)
    # brass strap over the dome
    b.arc_strip(CY, CZ, RL - 0.008, RL + 0.016, 0, pi, 18, 0.09, sx * SX, BRASS)
    for yc in (-D - PR - 0.003, PR + 0.003):
        b.box((0.09, 0.022, HR + 0.004), T(sx * SX, yc, HR / 2), BRASS, 0.006)
    b.rivet((sx * SX, -D - PR - 0.014, HR / 2))
    b.rivet((sx * SX, PR + 0.014, HR / 2))
    for a in (22, 56, 90, 124, 158):
        a = radians(a)
        b.rivet((sx * SX, CY + (RL + 0.016) * cos(a), CZ + (RL + 0.016) * sin(a)))
    # corner brackets
    for yc, sy in ((-D - BP + 0.055, -1), (BP - 0.055, 1)):
        b.box((0.13, 0.11, 0.10), T(sx * (W / 2 + BP - 0.065), yc, 0.048), BRASS, 0.01)
        b.rivet((sx * (W / 2 - 0.045), yc + sy * 0.055, 0.048))
        b.rivet((sx * (W / 2 + BP), yc - sy * 0.02, 0.048))
    # back hinges
    b.cyl(0.02, 0.13, T(sx * SX, PR + 0.012, 0) @ R('Y', 90), IRON, 10)
# front rim rivets
for x in (-0.37, 0.37):
    b.rivet((x, -D - PR, HR / 2), 0.015)
# hasp
hy = -D - PR
b.box((0.21, 0.024, 0.075), T(0, hy - 0.006, 0.04), BRASS, 0.008)
for sx in (-1, 1):
    b.rivet((sx * 0.075, hy - 0.018, 0.05), 0.012)
b.cyl(0.016, 0.15, T(0, hy - 0.022, 0.0) @ R('Y', 90), IRON, 10)
HM = T(0, hy - 0.022, 0.0) @ R('X', 8)
b.box((0.10, 0.014, 0.12), HM @ T(0, 0, -0.06), IRON, 0.005)
b.cyl(0.05, 0.014, HM @ T(0, 0, -0.12) @ R('X', 90), IRON, 14)
b.cyl(0.017, 0.006, HM @ T(0, -0.006, -0.105) @ R('X', 90), DARK, 10)
b.box((0.014, 0.006, 0.045), HM @ T(0, -0.006, -0.125), DARK, 0)
# barnacles on top
for x, a, s in ((0.30, 100, 0.036), (0.36, 108, 0.028), (0.345, 93, 0.03)):
    a = radians(a)
    n = (0, cos(a), sin(a))
    b.barnacle((x, CY + (RL - 0.004) * cos(a), CZ + (RL - 0.004) * sin(a)), n, s)
# algae on lid: end cap seaweed + patches on dome
b.algae_clump(T(W / 2 - 0.002, CY - 0.12, CZ + 0.01) @ M_YZ, 1.0)
for x, a, s in ((-0.37, 140, 0.05), (-0.34, 128, 0.035), (0.38, 150, 0.045), (0.1, 60, 0.04), (-0.05, 110, 0.03)):
    a = radians(a)
    p = (x, CY + (RL - 0.003) * cos(a), CZ + (RL - 0.003) * sin(a))
    b.sphere(s, T(*p) @ align((0, cos(a), sin(a))) @ S(1.3, 0.8, 0.12), ALGAE, 8, 4)
lid = b.build(loc=(0, D / 2, ZT + 0.004))
lid.rotation_euler = (radians(-OPEN_DEG), 0, 0)

# ------------------------------------------------------------------ Treasure
b = Builder("Treasure")
IX, IY = W / 2 - WT, D / 2 - WT
def heap_h(x, y):
    return ZT - 0.035 + 0.12 * (1 - (x / 0.5) ** 2) * (1 - (y / 0.33) ** 2)
bm = bmesh.new()
NX, NY = 10, 7
gv = [[bm.verts.new((-IX + 2 * IX * i / NX, -IY + 2 * IY * j / NY,
                     heap_h(-IX + 2 * IX * i / NX, -IY + 2 * IY * j / NY))) for j in range(NY + 1)] for i in range(NX + 1)]
for i in range(NX):
    for j in range(NY):
        bm.faces.new((gv[i][j], gv[i + 1][j], gv[i + 1][j + 1], gv[i][j + 1]))
b.emit(bm, Matrix.Identity(4), GOLDD, smooth=True, recalc=False)

def coin(bb, x, y, z, tilt=25):
    M = T(x, y, z) @ R('Z', random.uniform(0, 360)) @ R('X', random.uniform(-tilt, tilt)) @ R('Y', random.uniform(-tilt, tilt))
    bb.cyl(0.052, 0.014, M, GOLD, 12)
    bb.cyl(0.038, 0.004, M @ T(0, 0, 0.007), GOLDD, 12)

for i in range(95):
    x = random.uniform(-IX + 0.05, IX - 0.05)
    y = random.uniform(-IY + 0.05, IY - 0.05)
    coin(b, x, y, heap_h(x, y) + random.uniform(0.004, 0.03))
# a few standing coins
for x, y in ((-0.02, 0.12), (0.22, 0.08), (-0.2, -0.02)):
    b.cyl(0.052, 0.014, T(x, y, heap_h(x, y) + 0.04) @ R('Z', random.uniform(-40, 40)) @ R('X', 70), GOLD, 12)

# goblets
GP = [(0, 0), (0.055, 0), (0.055, 0.012), (0.016, 0.03), (0.016, 0.075), (0.05, 0.10), (0.088, 0.15),
      (0.095, 0.25), (0.083, 0.25), (0.078, 0.16), (0.04, 0.118), (0, 0.112)]
def goblet(M):
    b.lathe(GP, M, GOBLET, 14)
    b.torus(0.094, 0.007, M @ T(0, 0, 0.165), PEARL, 14, 4)
    for k in range(6):
        a = k * pi / 3
        b.sphere(0.017, M @ T(0.093 * cos(a), 0.093 * sin(a), 0.21), PINK if k % 2 else GREEN, 8, 4)
goblet(T(-0.27, 0.07, ZT + 0.0) @ R('Z', 20) @ R('Y', -42) @ R('X', 18))
goblet(T(0.29, 0.06, ZT + 0.0) @ R('Z', -15) @ R('Y', 38) @ R('X', -12))

# big gems
GEMP = [(0, -0.6), (1.0, 0.0), (0.62, 0.38), (0, 0.38)]
def gem(x, y, s, m, segs=8, sx=1.25):
    M = (T(x, y, heap_h(x, y) + 0.045 * s / 0.07) @ R('Z', random.uniform(0, 360))
         @ R('X', random.uniform(-35, 35)) @ R('Y', random.uniform(-35, 35)) @ S(s * sx, s, s))
    b.lathe(GEMP, M, m, segs, smooth=False)
gem(0.0, -0.06, 0.085, RED)
gem(-0.12, -0.19, 0.065, GREEN, 4, 1.0)
gem(0.33, -0.15, 0.06, BLUE)
gem(-0.34, -0.14, 0.06, RED)
gem(0.08, 0.13, 0.06, GREEN)
gem(-0.13, 0.10, 0.055, BLUE)
gem(0.40, 0.02, 0.05, RED)

# pearls: loop on heap, and strand draping over front-left rim
PRL = 0.018
for k in range(22):
    a = 2 * pi * k / 22
    x, y = 0.2 + 0.13 * cos(a), -0.17 + 0.075 * sin(a)
    b.sphere(PRL, T(x, y, heap_h(x, y) + 0.03), PEARL, 8, 5)
pts = []
for k in range(7):                      # on heap heading to rim
    t = k / 6
    x, y = -0.22 - 0.06 * t, -0.12 - 0.19 * t
    pts.append((x, y, max(heap_h(x, y) + 0.03, ZT + 0.02)))
for k in range(1, 12):                  # U hanging down front
    t = k / 12
    pts.append((-0.28 - 0.14 * sin(pi * t) * 0 - 0.13 * t, FY - PR - 0.02, ZT + 0.01 - 0.15 * sin(pi * t)))
for k in range(1, 5):                   # back up over rim into chest
    t = k / 4
    pts.append((-0.41 + 0.03 * t, FY - PR - 0.02 + 0.14 * t, ZT + 0.02 + 0.01 * t))
for p in pts:
    b.sphere(PRL, T(*p), PEARL, 8, 5)
treasure = b.build()

# ------------------------------------------------------------------ Spilled coins
b = Builder("SpilledCoins")
for x, y in ((-0.38, -0.58), (0.08, -0.62), (0.3, -0.56), (0.76, -0.2), (-0.72, -0.28), (0.74, 0.18),
             (-0.6, -0.5), (-0.7, 0.3)):
    coin(b, x, y, sand_h(x, y) + 0.008, 8)
coin(b, -0.55, -0.86, 0.008, 0)
spilled = b.build()

# ------------------------------------------------------------------ stats + export
dg = bpy.context.evaluated_depsgraph_get()
total = 0
print("=== OBJECTS ===")
for ob in scene.objects:
    if ob.type == 'MESH':
        ob.data.calc_loop_triangles()
        n = len(ob.data.loop_triangles)
        total += n
        print(f"{ob.name}: {n} tris")
print(f"TOTAL TRIS: {total}")

bpy.ops.object.select_all(action='DESELECT')
for ob in scene.objects:
    ob.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "chest.glb"), export_format='GLB',
                          use_selection=True, export_apply=True, export_yup=True)

# ------------------------------------------------------------------ preview render
def look_at(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()

cam_d = bpy.data.cameras.new("Cam"); cam_d.lens = 50
cam = bpy.data.objects.new("Cam", cam_d); scene.collection.objects.link(cam)
cam.location = (1.75, -2.65, 1.75)
look_at(cam, (0, -0.02, 0.47))
scene.camera = cam

def light(name, kind, loc, energy, size=None, col=(1, 1, 1)):
    ld = bpy.data.lights.new(name, kind); ld.energy = energy; ld.color = col
    if kind == 'AREA': ld.size = size
    if kind == 'SUN': ld.angle = radians(15)
    o = bpy.data.objects.new(name, ld); scene.collection.objects.link(o)
    o.location = loc; look_at(o, (0, 0, 0.4)); return o
light("Key", 'SUN', (-1.5, -3, 4), 1.1)
light("Fill", 'AREA', (3, -1.5, 2), 60, 3)
light("Front", 'AREA', (0.3, -3, 0.9), 30, 2)

world = bpy.data.worlds.new("W"); world.use_nodes = True
nt = world.node_tree
bg = nt.nodes["Background"]
bg.inputs[0].default_value = (1, 1, 1, 1)
lp = nt.nodes.new("ShaderNodeLightPath")
mx = nt.nodes.new("ShaderNodeMix")
mx.inputs[2].default_value = 0.3   # lighting strength
mx.inputs[3].default_value = 0.80   # camera-visible light grey background
nt.links.new(lp.outputs["Is Camera Ray"], mx.inputs[0])
nt.links.new(mx.outputs[0], bg.inputs[1])
scene.world = world

for eng in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT'):
    try:
        scene.render.engine = eng; break
    except Exception:
        pass
scene.render.resolution_x = scene.render.resolution_y = 1024
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = 'Standard'
scene.render.filepath = os.path.join(OUT, "preview.png")
bpy.ops.render.render(write_still=True)
print("DONE")
