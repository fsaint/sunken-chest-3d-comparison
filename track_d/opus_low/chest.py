#!/usr/bin/env python3
"""Sunken pirate treasure chest -> chest.glb (stdlib only)."""
import json, math, random, struct, os

random.seed(42)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chest.glb")

# ---------------- materials ----------------
MATS = {
    "wood_a": ([0.10, 0.14, 0.13, 1], 0.0, 0.9),
    "wood_b": ([0.13, 0.17, 0.15, 1], 0.0, 0.9),
    "wood_c": ([0.08, 0.11, 0.10, 1], 0.0, 0.9),
    "wood_in": ([0.12, 0.13, 0.12, 1], 0.0, 0.95),
    "iron": ([0.30, 0.30, 0.31, 1], 0.8, 0.6),
    "brass": ([0.62, 0.45, 0.20, 1], 0.9, 0.45),
    "rivet": ([0.38, 0.37, 0.36, 1], 0.85, 0.5),
    "gold": ([1.0, 0.74, 0.18, 1], 1.0, 0.3),
    "ruby": ([0.85, 0.03, 0.15, 1], 0.1, 0.1),
    "emerald": ([0.05, 0.75, 0.15, 1], 0.1, 0.1),
    "sapphire": ([0.05, 0.2, 0.9, 1], 0.1, 0.1),
    "amethyst": ([0.8, 0.1, 0.6, 1], 0.1, 0.1),
    "pearl": ([0.95, 0.92, 0.85, 1], 0.1, 0.3),
    "sand": ([0.62, 0.48, 0.28, 1], 0.0, 1.0),
    "algae": ([0.30, 0.50, 0.12, 1], 0.0, 0.8),
    "barnacle": ([0.82, 0.78, 0.70, 1], 0.0, 0.9),
}
MAT_NAMES = list(MATS)


# ---------------- math helpers ----------------
def norm(v):
    l = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
    return (v[0] / l, v[1] / l, v[2] / l)

def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

def mmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]

def rot(ax, ay, az):
    cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    X = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    Y = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    Z = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    return mmul(Y, mmul(X, Z))

def apply(m, v):
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])

def frame_from_axis(axis):
    """Matrix mapping local +Y to axis."""
    y = norm(axis)
    t = (1, 0, 0) if abs(y[0]) < 0.9 else (0, 0, 1)
    x = norm(cross(y, t))
    z = cross(x, y)
    return [[x[0], y[0], z[0]], [x[1], y[1], z[1]], [x[2], y[2], z[2]]]


# ---------------- mesh container ----------------
class Mesh:
    def __init__(self):
        self.parts = {}  # mat -> [pos, nrm, idx]

    def add(self, mat, pos, nrm, idx, m=None, t=(0, 0, 0)):
        p = self.parts.setdefault(mat, [[], [], []])
        base = len(p[0])
        for v, n in zip(pos, nrm):
            if m:
                v = apply(m, v); n = apply(m, n)
            p[0].append((v[0] + t[0], v[1] + t[1], v[2] + t[2]))
            p[1].append(norm(n))
        p[2].extend(i + base for i in idx)

    def tris(self):
        return sum(len(p[2]) // 3 for p in self.parts.values())


def box(M, mat, c, s, m=None):
    hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
    pos, nrm, idx = [], [], []
    faces = [((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
             ((0, 1, 0), (0, 0, 1), (1, 0, 0)), ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
             ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (0, 1, 0), (1, 0, 0))]
    for n, u, v in faces:
        b = len(pos)
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pos.append(tuple((n[i] + su * u[i] + sv * v[i]) * (hx, hy, hz)[i] for i in range(3)))
            nrm.append(n)
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    M.add(mat, pos, nrm, idx, m, c)


def lathe(M, mat, prof, c, seg=16, m=None, smooth=True):
    """prof: list of (r, y). Revolve around local Y."""
    pos, nrm, idx = [], [], []
    n = len(prof)
    for j in range(seg + 1):
        a = 2 * math.pi * j / seg
        ca, sa = math.cos(a), math.sin(a)
        for i, (r, y) in enumerate(prof):
            p0 = prof[max(i - 1, 0)]; p1 = prof[min(i + 1, n - 1)]
            dr, dy = p1[0] - p0[0], p1[1] - p0[1]
            nr, ny = dy, -dr
            pos.append((r * ca, y, r * sa))
            nrm.append((nr * ca, ny, nr * sa))
    for j in range(seg):
        for i in range(n - 1):
            a = j * n + i; b = a + n
            idx += [a, a + 1, b + 1, a, b + 1, b]
    M.add(mat, pos, nrm, idx, m, c)


def cyl(M, mat, c, r, h, seg=12, m=None):
    lathe(M, mat, [(0, -h / 2), (r, -h / 2), (r, -h / 2), (r, h / 2), (r, h / 2), (0, h / 2)], c, seg, m)


def coin(M, c, m, r=0.035):
    t = 0.008
    lathe(M, "gold", [(0, t / 2 + 0.001), (r * 0.8, t / 2), (r, t / 2), (r, -t / 2), (0, -t / 2)], c, 12, m)


def sphere(M, mat, c, r, seg=8, sy=1.0):
    prof = [(r * math.sin(math.pi * i / seg), -r * sy * math.cos(math.pi * i / seg)) for i in range(seg + 1)]
    lathe(M, mat, prof, c, seg * 2 // 1 if seg < 8 else seg)


def torus(M, mat, c, R, r, axis=(0, 1, 0), seg=20, sseg=8):
    m = frame_from_axis(axis)
    pos, nrm, idx = [], [], []
    for j in range(seg + 1):
        a = 2 * math.pi * j / seg
        for i in range(sseg + 1):
            b = 2 * math.pi * i / sseg
            n = (math.cos(b) * math.cos(a), math.sin(b), math.cos(b) * math.sin(a))
            pos.append(((R + r * math.cos(b)) * math.cos(a), r * math.sin(b), (R + r * math.cos(b)) * math.sin(a)))
            nrm.append(n)
    for j in range(seg):
        for i in range(sseg):
            a = j * (sseg + 1) + i; b = a + sseg + 1
            idx += [a, b, b + 1, a, b + 1, a + 1]
    M.add(mat, pos, nrm, idx, m, c)


def gem(M, mat, c, r, m):
    """Faceted brilliant-ish gem: flat-shaded."""
    k = 8
    crown = [(r * 0.6 * math.cos(2 * math.pi * i / k), r * 0.35, r * 0.6 * math.sin(2 * math.pi * i / k)) for i in range(k)]
    girdle = [(r * math.cos(2 * math.pi * (i + .5) / k), r * 0.1, r * math.sin(2 * math.pi * (i + .5) / k)) for i in range(k)]
    tip = (0, -r * 0.8, 0)
    tris = []
    top = (0, r * 0.35, 0)
    for i in range(k):
        j = (i + 1) % k
        tris += [(top, crown[j], crown[i]), (crown[i], crown[j], girdle[i]),
                 (crown[j], girdle[j], girdle[i]), (girdle[i], girdle[j], tip)]
    pos, nrm, idx = [], [], []
    for a, b, cc in tris:
        n = norm(cross([b[i] - a[i] for i in range(3)], [cc[i] - a[i] for i in range(3)]))
        n = n if n[1] * 0 + sum(n[i] * (a[i] + b[i] + cc[i]) for i in range(3)) > 0 else tuple(-x for x in n)
        if n != norm(cross([b[i] - a[i] for i in range(3)], [cc[i] - a[i] for i in range(3)])):
            b, cc = cc, b
        L = len(pos)
        pos += [a, b, cc]; nrm += [n, n, n]; idx += [L, L + 1, L + 2]
    M.add(mat, pos, nrm, idx, m, c)


def rivets_line(M, p0, p1, n, r=0.013):
    for i in range(n):
        t = (i + 0.5) / n
        c = tuple(p0[k] + (p1[k] - p0[k]) * t for k in range(3))
        sphere(M, "rivet", c, r, 4)


# ---------------- dimensions ----------------
W, D, H = 1.0, 0.62, 0.48     # body
Y0 = 0.05                     # chest bottom (sunk into sand)
TOP = Y0 + H
R = D / 2                     # lid radius
T = 0.035                     # wall thickness
WOODS = ["wood_a", "wood_b", "wood_c"]

# ================= SAND =================
sand = Mesh()
rings, segs = 10, 40
pos, nrm, idx = [], [], []
rad = [1.0 + 0.12 * math.sin(3 * a * 2 * math.pi / segs + 1) + 0.08 * math.sin(5 * a * 2 * math.pi / segs) for a in range(segs)]
def sand_h(x, z):
    d = math.sqrt((x / 0.78) ** 2 + (z / 0.58) ** 2)
    return max(0.0, 0.09 * (1 - d * d)) + 0.006 * math.sin(x * 23) * math.cos(z * 19)
grid = []
for i in range(rings + 1):
    for j in range(segs):
        a = 2 * math.pi * j / segs
        f = i / rings
        x = math.cos(a) * 0.78 * rad[j] * f
        z = math.sin(a) * 0.58 * rad[j] * f
        y = sand_h(x / rad[j], z / rad[j]) if i < rings else 0.0
        grid.append((x, y, z))
# normals via finite diff of neighbours
for i in range(rings + 1):
    for j in range(segs):
        p = grid[i * segs + j]
        a = grid[min(i + 1, rings) * segs + j]; b = grid[max(i - 1, 0) * segs + j]
        c = grid[i * segs + (j + 1) % segs]; d = grid[i * segs + (j - 1) % segs]
        n = cross([c[k] - d[k] for k in range(3)], [a[k] - b[k] for k in range(3)])
        if i == 0: n = (0, 1, 0)
        n = norm(n)
        if n[1] < 0: n = tuple(-v for v in n)
        pos.append(p); nrm.append(n)
for i in range(rings):
    for j in range(segs):
        a = i * segs + j; b = i * segs + (j + 1) % segs
        idx += [a, b, b + segs, a, b + segs, a + segs]
sand.add("sand", pos, nrm, idx)
# spilled coins
for (x, z, tilt) in [(-0.5, 0.4, 0.1), (-0.25, 0.47, 0.05), (0.05, 0.5, 0.2), (0.58, 0.3, 0.15), (-0.62, 0.15, 0.3), (0.38, 0.45, 0.0)]:
    coin(sand, (x, max(sand_h(x, z), 0) + 0.006, z), rot(tilt, random.random() * 3, 0))

# ================= CHEST BODY =================
body = Mesh()
# floor
box(body, "wood_in", (0, Y0 + 0.02, 0), (W - 0.02, 0.04, D - 0.02))
# planked walls (3 planks per wall)
ph = H / 3
for k in range(3):
    y = Y0 + ph * (k + 0.5)
    w = WOODS[k % 3]
    for sz in (1, -1):
        box(body, WOODS[(k + (sz > 0)) % 3], (0, y, sz * (D / 2 - T / 2)), (W - 0.004, ph - 0.008, T))
        box(body, "wood_in", (0, y, sz * (D / 2 - T - 0.002)), (W - 2 * T, ph, 0.004))
    for sx in (1, -1):
        box(body, WOODS[(k + 1 + (sx > 0)) % 3], (sx * (W / 2 - T / 2), y, 0), (T, ph - 0.008, D - 0.004))
        box(body, "wood_in", (sx * (W / 2 - T - 0.002), y, 0), (0.004, ph, D - 2 * T))
# iron bands top and bottom
for y, hh in ((TOP - 0.025, 0.05), (Y0 + 0.035, 0.06)):
    box(body, "iron", (0, y, D / 2 + 0.006), (W + 0.02, hh, 0.014))
    box(body, "iron", (0, y, -D / 2 - 0.006), (W + 0.02, hh, 0.014))
    box(body, "iron", (W / 2 + 0.006, y, 0), (0.014, hh, D + 0.02))
    box(body, "iron", (-W / 2 - 0.006, y, 0), (0.014, hh, D + 0.02))
    for sx in (-1, 1):
        rivets_line(body, (-W / 2 + 0.03, y, sx * (D / 2 + 0.014)), (W / 2 - 0.03, y, sx * (D / 2 + 0.014)), 9)
# iron vertical corner bands
for sx in (-1, 1):
    for sz in (-1, 1):
        box(body, "iron", (sx * (W / 2 + 0.004), Y0 + H / 2, sz * (D / 2 + 0.004)), (0.06, H, 0.06))
        # brass corner brackets top & bottom
        for y in (TOP - 0.045, Y0 + 0.045):
            box(body, "brass", (sx * (W / 2 + 0.008), y, sz * (D / 2 + 0.008)), (0.1, 0.09, 0.1))
            sphere(body, "rivet", (sx * (W / 2 - 0.02), y, sz * (D / 2 + 0.06)), 0.014, 4)
            sphere(body, "rivet", (sx * (W / 2 + 0.06), y, sz * (D / 2 - 0.02)), 0.014, 4)
# brass vertical straps front/back
for sx in (-0.25, 0.25):
    for sz in (-1, 1):
        box(body, "brass", (sx, Y0 + H / 2, sz * (D / 2 + 0.012)), (0.06, H - 0.02, 0.012))
        rivets_line(body, (sx, Y0 + 0.08, sz * (D / 2 + 0.02)), (sx, TOP - 0.06, sz * (D / 2 + 0.02)), 4)
# front latch plate + padlock
box(body, "brass", (0, TOP - 0.07, D / 2 + 0.016), (0.11, 0.1, 0.012))
for dx in (-0.04, 0.04):
    sphere(body, "rivet", (dx, TOP - 0.035, D / 2 + 0.024), 0.011, 4)
torus(body, "iron", (0, TOP - 0.09, D / 2 + 0.03), 0.022, 0.007, axis=(1, 0, 0), seg=14, sseg=6)
torus(body, "iron", (0, TOP - 0.15, D / 2 + 0.035), 0.035, 0.009, axis=(0, 0, 1), seg=16, sseg=6)
box(body, "iron", (0, TOP - 0.215, D / 2 + 0.035), (0.11, 0.1, 0.035))
cyl(body, "iron", (0, TOP - 0.265, D / 2 + 0.035), 0.055, 0.035, 16, rot(math.pi / 2, 0, 0))
box(body, "wood_in", (0, TOP - 0.215, D / 2 + 0.0535), (0.014, 0.035, 0.002))
cyl(body, "wood_in", (0, TOP - 0.195, D / 2 + 0.0535), 0.012, 0.002, 10, rot(math.pi / 2, 0, 0))
# side ring handles
for sx in (-1, 1):
    box(body, "iron", (sx * (W / 2 + 0.012), TOP - 0.15, 0), (0.012, 0.07, 0.07))
    torus(body, "iron", (sx * (W / 2 + 0.03), TOP - 0.22, 0), 0.07, 0.012, axis=(1, 0, 0), seg=20, sseg=8)
# algae patches
for (c, s) in [((-0.38, Y0 + 0.16, D / 2 + 0.002), (0.05, 0.16, 0.006)), ((-0.33, Y0 + 0.12, D / 2 + 0.002), (0.03, 0.1, 0.006)),
               ((0.12, TOP - 0.1, D / 2 + 0.002), (0.05, 0.12, 0.006)), ((W / 2 + 0.002, Y0 + 0.15, 0.2), (0.006, 0.15, 0.06)),
               ((0.4, TOP - 0.12, D / 2 + 0.002), (0.04, 0.14, 0.006)), ((-W / 2 - 0.002, Y0 + 0.2, -0.1), (0.006, 0.2, 0.08))]:
    box(body, "algae", c, s)
# barnacles
for c in [(-0.41, TOP - 0.13, D / 2 + 0.01), (-0.37, TOP - 0.16, D / 2 + 0.01), (-0.42, TOP - 0.19, D / 2 + 0.01)]:
    lathe(body, "barnacle", [(0.0, 0.012), (0.008, 0.016), (0.016, 0.006), (0.02, -0.01)], c, 8, rot(math.pi / 2, 0, 0))

# ================= TREASURE =================
tr = Mesh()
heap_y = TOP - 0.02
# heap mound (gold) - ellipsoidal cap filling chest
prof = []
for i in range(9):
    t = i / 8
    prof.append(((1 - t) * 1.0, heap_y - 0.12 + 0.2 * math.sin(t * math.pi / 2)))
prof.append((0, heap_y + 0.08))
lathe(tr, "gold", [(r * 1.0, y) for r, y in prof], (0, 0, 0), 20,
      [[(W - 2 * T) / 2 * 0.98, 0, 0], [0, 1, 0], [0, 0, (D - 2 * T) / 2 * 0.98]])

def heap_top(x, z):
    d = math.sqrt((x / ((W - 2 * T) / 2)) ** 2 + (z / ((D - 2 * T) / 2)) ** 2)
    d = min(d, 1)
    return heap_y - 0.12 + 0.2 * math.sin((1 - d) * math.pi / 2)

for i in range(170):
    x = random.uniform(-0.44, 0.44); z = random.uniform(-0.26, 0.26)
    coin(tr, (x, heap_top(x, z) + random.uniform(-0.01, 0.012), z),
         rot(random.uniform(-0.6, 0.6), random.uniform(0, 6.28), random.uniform(-0.6, 0.6)))
# gems
for mat, (x, z), r in [("ruby", (-0.05, 0.05), 0.07), ("ruby", (-0.32, 0.12), 0.05), ("ruby", (0.38, 0.1), 0.045),
                       ("emerald", (-0.17, 0.18), 0.05), ("emerald", (0.08, -0.08), 0.05),
                       ("sapphire", (0.2, 0.18), 0.055), ("sapphire", (-0.2, -0.12), 0.045), ("amethyst", (0.3, -0.12), 0.04)]:
    gem(tr, mat, (x, heap_top(x, z) + r * 0.4, z), r, rot(random.uniform(-0.4, 0.2), random.uniform(0, 6), random.uniform(-0.3, 0.3)))
# goblets
gob = [(0.0, 0.0), (0.06, 0.0), (0.06, 0.01), (0.012, 0.025), (0.01, 0.08), (0.03, 0.1), (0.06, 0.13),
       (0.075, 0.17), (0.08, 0.2), (0.074, 0.2), (0.068, 0.17), (0.0, 0.13)]
for (x, z, tilt, yaw) in [(-0.27, -0.05, 0.5, 0.4), (0.28, 0.02, -0.4, -0.3)]:
    m = rot(0, yaw, tilt)
    c = (x, heap_top(x, z) - 0.05, z)
    lathe(tr, "gold", gob, c, 16, m)
    torus(tr, "brass", tuple(c[k] + apply(m, (0, 0.17, 0))[k] for k in range(3)), 0.077, 0.006, apply(m, (0, 1, 0)), 20, 4)
    for k in range(6):
        a = 2 * math.pi * k / 6
        p = apply(m, (0.078 * math.cos(a), 0.15, 0.078 * math.sin(a)))
        sphere(tr, ["ruby", "emerald", "amethyst"][k % 3], tuple(c[i] + p[i] for i in range(3)), 0.013, 4)
# pearl strands (draped curves)
for (x0, z0, x1, z1, sag) in [(-0.46, 0.27, -0.05, 0.1, 0.06), (0.0, 0.22, 0.3, 0.2, 0.05), (-0.42, 0.3, -0.4, 0.36, 0.0)]:
    n = 22
    for i in range(n):
        t = i / (n - 1)
        x = x0 + (x1 - x0) * t; z = z0 + (z1 - z0) * t + sag * math.sin(t * math.pi)
        y = heap_top(x, min(z, 0.27)) + 0.012
        if z > 0.27:  # hanging over the front edge
            y = TOP - (z - 0.27) * 2.5
            z = D / 2 + 0.03
        sphere(tr, "pearl", (x, y, z), 0.016, 4)

# ================= LID (local: hinge axis at origin, along X) =================
lid = Mesh()
seg = 16
Ro, Ri = R, R - T
def arc_surface(mesh, mat, r, x0, x1, outward, a0=0, a1=math.pi):
    pos, nrm, idx = [], [], []
    for i in range(seg + 1):
        a = a0 + (a1 - a0) * i / seg
        y, z = r * math.sin(a), R + r * math.cos(a)
        n = (0, math.sin(a), math.cos(a)) if outward else (0, -math.sin(a), -math.cos(a))
        pos += [(x0, y, z), (x1, y, z)]; nrm += [n, n]
    for i in range(seg):
        a = 2 * i
        idx += [a, a + 2, a + 3, a, a + 3, a + 1] if outward else [a, a + 3, a + 2, a, a + 1, a + 3]
    mesh.add(mat, pos, nrm, idx)
# outer planks (3 strips around arc)
for k in range(3):
    arc_surface(lid, WOODS[k], Ro, -W / 2, W / 2, True, math.pi * k / 3 + 0.01, math.pi * (k + 1) / 3 - 0.01)
    arc_surface(lid, "wood_c", Ro - 0.004, -W / 2, W / 2, True, math.pi * k / 3, math.pi * (k + 1) / 3)
arc_surface(lid, "wood_in", Ri, -W / 2 + T, W / 2 - T, False)
# end caps (half discs) outer and inner + rim
for sx in (-1, 1):
    for xx, mat, out in ((sx * W / 2, "wood_b", True), (sx * (W / 2 - T), "wood_in", False)):
        pos, nrm, idx = [(xx, 0, R)], [(sx if out else -sx, 0, 0)], []
        for i in range(seg + 1):
            a = math.pi * i / seg
            pos.append((xx, Ro * math.sin(a), R + Ro * math.cos(a))); nrm.append(nrm[0])
        for i in range(seg):
            idx += [0, i + 1, i + 2] if (sx > 0) == out else [0, i + 2, i + 1]
        lid.add(mat, pos, nrm, idx)
# rim (bottom edge front/back)
box(lid, "wood_in", (0, 0.004, 2 * R - T / 2), (W, 0.008, T))
box(lid, "wood_in", (0, 0.004, T / 2), (W, 0.008, T))

def arc_band(mesh, mat, x, w, r0, th, rv=0):
    for i in range(seg):
        a0, a1 = math.pi * i / seg, math.pi * (i + 1) / seg
        am = (a0 + a1) / 2
        rr = r0 + th / 2
        c = (x, rr * math.sin(am), R + rr * math.cos(am))
        length = 2 * rr * math.sin((a1 - a0) / 2) + 0.002
        box(mesh, mat, c, (w, length, th), rot(-(math.pi / 2 - am), 0, 0) if False else
            [[1, 0, 0], [0, math.cos(am), math.sin(am)], [0, -math.sin(am), math.cos(am)]])
        if rv and i % 3 == 1:
            sphere(mesh, "rivet", (x, (r0 + th + 0.004) * math.sin(am), R + (r0 + th + 0.004) * math.cos(am)), 0.013, 4)
for x in (-W / 2 + 0.03, W / 2 - 0.03):
    arc_band(lid, "iron", x, 0.06, Ro, 0.014, 1)
for x in (-0.25, 0.25):
    arc_band(lid, "brass", x, 0.06, Ro, 0.012, 1)
# lid bottom iron band along front and back edge
for z in (2 * R + 0.006, -0.006):
    box(lid, "iron", (0, 0.025, z), (W + 0.02, 0.05, 0.014))
    rivets_line(lid, (-W / 2 + 0.05, 0.025, z + (0.01 if z > 0 else -0.01)), (W / 2 - 0.05, 0.025, z + (0.01 if z > 0 else -0.01)), 9)
# brass corner brackets on lid
for sx in (-1, 1):
    for z in (2 * R, 0):
        box(lid, "brass", (sx * (W / 2 + 0.008), 0.045, z + (0.008 if z else -0.008)), (0.1, 0.09, 0.1))
# hasp hanging from lid front
box(lid, "brass", (0, 0.07, 2 * R + 0.016), (0.12, 0.06, 0.012))
cyl(lid, "iron", (0, 0.04, 2 * R + 0.024), 0.012, 0.12, 10, rot(0, 0, math.pi / 2))
box(lid, "iron", (0, -0.03, 2 * R + 0.026), (0.06, 0.12, 0.01))
# barnacles & algae on lid
for a, x in ((1.0, 0.33), (1.05, 0.38), (0.9, 0.36)):
    p = (x, (Ro + 0.005) * math.sin(a), R + (Ro + 0.005) * math.cos(a))
    lathe(lid, "barnacle", [(0.0, 0.014), (0.009, 0.018), (0.018, 0.006), (0.022, -0.008)], p, 8,
          frame_from_axis((0, math.sin(a), math.cos(a))))
for a0, x, w in ((0.5, -0.38, 0.06), (1.9, 0.1, 0.08)):
    arc_surface(lid, "algae", Ro + 0.002, x, x + w, True, a0, a0 + 0.4)

# ================= GLB WRITER =================
buf = bytearray()
views, accs, meshes = [], [], []

def push(data, target):
    while len(buf) % 4: buf.append(0)
    off = len(buf); buf.extend(data)
    views.append({"buffer": 0, "byteOffset": off, "byteLength": len(data), "target": target})
    return len(views) - 1

def mesh_to_gltf(name, M):
    prims = []
    for mat, (pos, nrm, idx) in M.parts.items():
        pv = push(b"".join(struct.pack("<3f", *p) for p in pos), 34962)
        mn = [min(p[i] for p in pos) for i in range(3)]; mx = [max(p[i] for p in pos) for i in range(3)]
        accs.append({"bufferView": pv, "componentType": 5126, "count": len(pos), "type": "VEC3", "min": mn, "max": mx})
        pa = len(accs) - 1
        nv = push(b"".join(struct.pack("<3f", *n) for n in nrm), 34962)
        accs.append({"bufferView": nv, "componentType": 5126, "count": len(nrm), "type": "VEC3"})
        na = len(accs) - 1
        iv = push(struct.pack("<%dI" % len(idx), *idx), 34963)
        accs.append({"bufferView": iv, "componentType": 5125, "count": len(idx), "type": "SCALAR"})
        prims.append({"attributes": {"POSITION": pa, "NORMAL": na}, "indices": len(accs) - 1,
                      "material": MAT_NAMES.index(mat)})
    meshes.append({"name": name, "primitives": prims})
    return len(meshes) - 1

ang = math.radians(-45)
nodes = [
    {"name": "SunkenTreasureChest", "children": [1, 2, 3, 4]},
    {"name": "Sand", "mesh": mesh_to_gltf("Sand", sand)},
    {"name": "ChestBody", "mesh": mesh_to_gltf("ChestBody", body)},
    {"name": "Treasure", "mesh": mesh_to_gltf("Treasure", tr)},
    {"name": "Lid", "mesh": mesh_to_gltf("Lid", lid), "translation": [0, TOP, -D / 2],
     "rotation": [math.sin(ang / 2), 0, 0, math.cos(ang / 2)]},
]
materials = []
for n in MAT_NAMES:
    col, met, rough = MATS[n]
    mm = {"name": n, "pbrMetallicRoughness": {"baseColorFactor": col, "metallicFactor": met, "roughnessFactor": rough}}
    if n in ("ruby", "emerald", "sapphire", "amethyst"):
        mm["emissiveFactor"] = [c * 0.25 for c in col[:3]]
    materials.append(mm)
while len(buf) % 4: buf.append(0)
gltf = {"asset": {"version": "2.0", "generator": "chest.py (stdlib)"}, "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [0]}], "nodes": nodes, "meshes": meshes,
        "materials": materials, "accessors": accs, "bufferViews": views,
        "buffers": [{"byteLength": len(buf)}]}
js = json.dumps(gltf, separators=(",", ":")).encode()
js += b" " * ((4 - len(js) % 4) % 4)
total = 12 + 8 + len(js) + 8 + len(buf)
with open(OUT, "wb") as f:
    f.write(struct.pack("<4sII", b"glTF", 2, total))
    f.write(struct.pack("<I4s", len(js), b"JSON")); f.write(js)
    f.write(struct.pack("<I4s", len(buf), b"BIN\0")); f.write(buf)
print("wrote", OUT, "tris:", sum(m.tris() for m in (sand, body, tr, lid)))
