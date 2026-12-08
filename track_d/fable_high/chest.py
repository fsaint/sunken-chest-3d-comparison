#!/usr/bin/env python3
"""Sunken pirate treasure chest -> chest.glb (binary glTF 2.0).

Pure Python 3 standard library.  All geometry, normals, UVs, PNG textures and
the GLB container are generated here.  Run:  python3 chest.py
"""
import json
import math
import os
import random
import struct
import zlib

pi = math.pi
sin, cos, hypot, sqrt = math.sin, math.cos, math.hypot, math.sqrt
rng = random.Random(20240607)

# ----------------------------------------------------------------------------
# dimensions (metres).  glTF: +Y up, chest front faces +Z.
# ----------------------------------------------------------------------------
W = 1.00      # body width  (x)
D = 0.68      # body depth  (z)
H = 0.52      # body height (y)
T = 0.04      # plank thickness
Y0 = 0.04     # body bottom above ground (sunk a little into the sand)
LIP = 0.07    # straight part of the lid under the dome
R = D / 2     # lid dome radius
E = 0.014     # iron band thickness
HINGE_Y = H + 0.004
LID_OPEN = math.radians(45.0)


# ----------------------------------------------------------------------------
# vector / transform helpers
# ----------------------------------------------------------------------------
def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def length(a): return sqrt(dot(a, a))


def norm(a):
    l = length(a)
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x


def smooth(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


class Xf:
    """Rotation(+uniform scale) matrix (rows) and translation."""
    __slots__ = ("r", "t")

    def __init__(self, r=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), t=(0.0, 0.0, 0.0)):
        self.r = r
        self.t = t

    def p(self, v):
        r, t = self.r, self.t
        return (r[0][0] * v[0] + r[0][1] * v[1] + r[0][2] * v[2] + t[0],
                r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2] + t[1],
                r[2][0] * v[0] + r[2][1] * v[1] + r[2][2] * v[2] + t[2])

    def n(self, v):
        r = self.r
        return (r[0][0] * v[0] + r[0][1] * v[1] + r[0][2] * v[2],
                r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2],
                r[2][0] * v[0] + r[2][1] * v[1] + r[2][2] * v[2])

    def __mul__(self, o):
        r = tuple(tuple(sum(self.r[i][k] * o.r[k][j] for k in range(3)) for j in range(3))
                  for i in range(3))
        return Xf(r, self.p(o.t))


IDENT = Xf()


def TR(x, y, z): return Xf(t=(x, y, z))


def RX(a):
    c, s = cos(a), sin(a)
    return Xf(((1, 0, 0), (0, c, -s), (0, s, c)))


def RY(a):
    c, s = cos(a), sin(a)
    return Xf(((c, 0, s), (0, 1, 0), (-s, 0, c)))


def RZ(a):
    c, s = cos(a), sin(a)
    return Xf(((c, -s, 0), (s, c, 0), (0, 0, 1)))


def SC(s): return Xf(((s, 0, 0), (0, s, 0), (0, 0, s)))


def AX(ax, ay, az, o=(0.0, 0.0, 0.0)):
    """Transform whose local x/y/z axes map to ax/ay/az."""
    return Xf(((ax[0], ay[0], az[0]), (ax[1], ay[1], az[1]), (ax[2], ay[2], az[2])), o)


def ALIGN_Y(n):
    n = norm(n)
    h = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 0.0, 1.0)
    x = norm(cross(h, n))
    z = cross(x, n)
    return AX(x, n, z)


def quat_axis(axis, ang):
    s = sin(ang / 2)
    return (axis[0] * s, axis[1] * s, axis[2] * s, cos(ang / 2))


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


# ----------------------------------------------------------------------------
# mesh containers
# ----------------------------------------------------------------------------
class Prim:
    def __init__(self):
        self.P, self.N, self.UV, self.I = [], [], [], []

    def v(self, p, n, uv=(0.0, 0.0)):
        self.P.append(p)
        self.N.append(n)
        self.UV.append(uv)
        return len(self.P) - 1

    def tri(self, a, b, c):
        """Add a triangle; winding is fixed up so it agrees with the vertex normals."""
        P, N = self.P, self.N
        cr = cross(sub(P[b], P[a]), sub(P[c], P[a]))
        if dot(cr, cr) < 1e-18:
            return
        ns = add(add(N[a], N[b]), N[c])
        if dot(cr, ns) < 0:
            b, c = c, b
        self.I += [a, b, c]

    def quad(self, a, b, c, d):
        self.tri(a, b, c)
        self.tri(a, c, d)


class Node:
    def __init__(self, name, t=(0.0, 0.0, 0.0), q=None):
        self.name = name
        self.t = t
        self.q = q
        self.prims = {}
        self.children = []

    def prim(self, mat):
        if mat not in self.prims:
            self.prims[mat] = Prim()
        return self.prims[mat]

    def tris(self):
        return sum(len(p.I) // 3 for p in self.prims.values()) + sum(c.tris() for c in self.children)


# ----------------------------------------------------------------------------
# primitive builders
# ----------------------------------------------------------------------------
def tile_uvf(scale, ou, ov):
    def f(p, a):
        o = [i for i in range(3) if i != a]
        return (ou + p[o[0]] * scale, ov + p[o[1]] * scale)
    return f


def bevel_box(pr, xf, h, b, uvf=None):
    """Chamfered box, 24 shared vertices with face normals (face-weighted look)."""
    b = min(b, h[0] * 0.9, h[1] * 0.9, h[2] * 0.9)
    idx = {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                s = (sx, sy, sz)
                for a in range(3):
                    p = [s[i] * (h[i] - (0.0 if i == a else b)) for i in range(3)]
                    n = [0.0, 0.0, 0.0]
                    n[a] = float(s[a])
                    uv = uvf(p, a) if uvf else (0.0, 0.0)
                    idx[(sx, sy, sz, a)] = pr.v(xf.p(p), xf.n(n), uv)
    for a in range(3):
        o = [i for i in range(3) if i != a]
        for sa in (-1, 1):
            q = []
            for s1, s2 in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                s = [0, 0, 0]
                s[a], s[o[0]], s[o[1]] = sa, s1, s2
                q.append(idx[(s[0], s[1], s[2], a)])
            pr.quad(*q)
    for c in range(3):
        a, bb = [i for i in range(3) if i != c]
        for sa in (-1, 1):
            for sb in (-1, 1):
                def key(sc, face):
                    s = [0, 0, 0]
                    s[a], s[bb], s[c] = sa, sb, sc
                    return idx[(s[0], s[1], s[2], face)]
                pr.quad(key(-1, a), key(1, a), key(1, bb), key(-1, bb))
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                pr.tri(idx[(sx, sy, sz, 0)], idx[(sx, sy, sz, 1)], idx[(sx, sy, sz, 2)])


def bbox(pr, x0, x1, y0, y1, z0, z1, bevel=0.004, xf=IDENT, scale=2.0):
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    z0, z1 = min(z0, z1), max(z0, z1)
    c = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    h = ((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2)
    bevel_box(pr, xf * TR(*c), h, bevel, tile_uvf(scale, rng.random(), rng.random()))


def band_v(band):
    return (band * 64 + 1.5) / 512.0, ((band + 1) * 64 - 1.5) / 512.0


def plank(pr, xf, half, long_axis, width_axis, band, uoff, bevel=0.007):
    thick_axis = 3 - long_axis - width_axis
    v0, v1 = band_v(band)

    def uvf(p, a):
        if a == long_axis:
            u = uoff + p[thick_axis]
            t = (p[width_axis] + half[width_axis]) / (2 * half[width_axis])
        elif a == thick_axis:
            u = uoff + p[long_axis]
            t = (p[width_axis] + half[width_axis]) / (2 * half[width_axis])
        else:
            u = uoff + p[long_axis]
            t = (p[thick_axis] + half[thick_axis]) / (2 * half[thick_axis])
        return (u, v0 + (v1 - v0) * t)
    bevel_box(pr, xf, half, bevel, uvf)


def lathe(pr, xf, runs, segs):
    """Surface of revolution about local Y.  Each run is a smooth polyline of (r, y),
    listed counter-clockwise around the solid (bottom -> outside going up -> top)."""
    for run in runs:
        nn = []
        for i in range(len(run)):
            ax = ay = 0.0
            for j in (i - 1, i):
                if 0 <= j < len(run) - 1:
                    dr = run[j + 1][0] - run[j][0]
                    dy = run[j + 1][1] - run[j][1]
                    l = hypot(dr, dy)
                    if l > 1e-9:
                        ax += dy / l
                        ay += -dr / l
            l = hypot(ax, ay) or 1.0
            nn.append((ax / l, ay / l))
        rings = []
        for (r, y), (nr, ny) in zip(run, nn):
            ring = []
            for k in range(segs):
                a = 2 * pi * k / segs
                c, s = cos(a), sin(a)
                ring.append(pr.v(xf.p((r * c, y, r * s)), xf.n((nr * c, ny, nr * s))))
            rings.append(ring)
        for i in range(len(run) - 1):
            for k in range(segs):
                k2 = (k + 1) % segs
                pr.quad(rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k])


def sphere(pr, xf, r, segs=8, rows=5):
    run = [(r * sin(pi * i / rows), -r * cos(pi * i / rows)) for i in range(rows + 1)]
    lathe(pr, xf, [run], segs)


def cylinder(pr, xf, r, l, segs=10, ch=0.003):
    """Capped cylinder along local Y from 0 to l."""
    lathe(pr, xf, [[(0, 0), (r - ch, 0)], [(r - ch, 0), (r, ch), (r, l - ch), (r - ch, l)],
                   [(r - ch, l), (0, l)]], segs)


def rivet(pr, pos, n, r=0.016):
    xf = TR(*pos) * ALIGN_Y(n)
    lathe(pr, xf, [[(r, -0.001), (r * 0.74, r * 0.48), (0, r * 0.72)]], 8)


def sweep(pr, frames, runs, inside, uvscale=2.0):
    """Sweep 2D profile runs [(a, b), ...] along frames [(origin, axisA, axisB)]."""
    ou, ov = rng.random(), rng.random()

    def fp(fr, a, b):
        o, A, B = fr
        return (o[0] + a * A[0] + b * B[0], o[1] + a * A[1] + b * B[1], o[2] + a * A[2] + b * B[2])
    for run in runs:
        npnt = len(run)
        segn = []
        plen = [0.0]
        for i in range(npnt - 1):
            da = run[i + 1][0] - run[i][0]
            db = run[i + 1][1] - run[i][1]
            l = hypot(da, db)
            plen.append(plen[-1] + l)
            n = (db / l, -da / l)
            mid = ((run[i][0] + run[i + 1][0]) / 2 - inside[0], (run[i][1] + run[i + 1][1]) / 2 - inside[1])
            if n[0] * mid[0] + n[1] * mid[1] < 0:
                n = (-n[0], -n[1])
            segn.append(n)
        pn = []
        for i in range(npnt):
            ax = ay = 0.0
            for j in (i - 1, i):
                if 0 <= j < npnt - 1:
                    ax += segn[j][0]
                    ay += segn[j][1]
            l = hypot(ax, ay) or 1.0
            pn.append((ax / l, ay / l))
        dist = 0.0
        prev = None
        cols = []
        for f in frames:
            p0 = fp(f, *run[0])
            if prev is not None:
                dist += length(sub(p0, prev))
            prev = p0
            o, A, B = f
            col = []
            for i, (a, b) in enumerate(run):
                nrm = (pn[i][0] * A[0] + pn[i][1] * B[0], pn[i][0] * A[1] + pn[i][1] * B[1],
                       pn[i][0] * A[2] + pn[i][1] * B[2])
                col.append(pr.v(fp(f, a, b), nrm, (ou + dist * uvscale, ov + plen[i] * uvscale)))
            cols.append(col)
        for j in range(len(frames) - 1):
            for i in range(npnt - 1):
                pr.quad(cols[j][i], cols[j + 1][i], cols[j + 1][i + 1], cols[j][i + 1])


def tube(pr, pts, rad, segs=8, closed=False, xf=IDENT):
    n = len(pts)
    tans = []
    for i in range(n):
        if closed:
            a, b = pts[(i - 1) % n], pts[(i + 1) % n]
        else:
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        tans.append(norm(sub(b, a)))
    t0 = tans[0]
    h = (0.0, 1.0, 0.0) if abs(t0[1]) < 0.9 else (1.0, 0.0, 0.0)
    nrm = norm(cross(t0, h))
    rings = []
    for i in range(n):
        t = tans[i]
        nrm = norm(sub(nrm, mul(t, dot(nrm, t))))
        bn = cross(t, nrm)
        ring = []
        for k in range(segs):
            a = 2 * pi * k / segs
            d = add(mul(nrm, cos(a)), mul(bn, sin(a)))
            ring.append(pr.v(xf.p(add(pts[i], mul(d, rad))), xf.n(d), (k / segs, i * 0.2)))
        rings.append(ring)
    for i in range(n if closed else n - 1):
        r0, r1 = rings[i], rings[(i + 1) % n]
        for k in range(segs):
            k2 = (k + 1) % segs
            pr.quad(r0[k], r0[k2], r1[k2], r1[k])


def extrude_poly(pr, xf, outline, z0, z1, ch=0.004, uvscale=2.0):
    """Extrude a CCW, star-shaped 2D outline along local z with chamfered rims."""
    n = len(outline)
    en = []
    for i in range(n):
        p, q = outline[i], outline[(i + 1) % n]
        dx, dy = q[0] - p[0], q[1] - p[1]
        l = hypot(dx, dy) or 1.0
        en.append((dy / l, -dx / l))
    vn = []
    for i in range(n):
        a, b = en[i - 1], en[i]
        sx, sy = a[0] + b[0], a[1] + b[1]
        l = hypot(sx, sy) or 1.0
        vn.append((sx / l, sy / l))
    inset = [(p[0] - vn[i][0] * ch, p[1] - vn[i][1] * ch) for i, p in enumerate(outline)]
    cx = sum(p[0] for p in outline) / n
    cy = sum(p[1] for p in outline) / n
    ou, ov = rng.random(), rng.random()
    side_rings = []
    for z, zs, nz in ((z1, z1 - ch, 1.0), (z0, z0 + ch, -1.0)):
        c = pr.v(xf.p((cx, cy, z)), xf.n((0, 0, nz)), (ou + cx * uvscale, ov + cy * uvscale))
        rf = [pr.v(xf.p((x, y, z)), xf.n((0, 0, nz)), (ou + x * uvscale, ov + y * uvscale)) for x, y in inset]
        rs = [pr.v(xf.p((x, y, zs)), xf.n((vn[i][0], vn[i][1], 0.0)),
                   (ou + x * uvscale, ov + y * uvscale)) for i, (x, y) in enumerate(outline)]
        for i in range(n):
            j = (i + 1) % n
            pr.tri(c, rf[i], rf[j])
            pr.quad(rf[i], rf[j], rs[j], rs[i])
        side_rings.append(rs)
    a, b = side_rings
    for i in range(n):
        j = (i + 1) % n
        pr.quad(a[i], a[j], b[j], b[i])


def poly_fan(pr, xf, pts2d, z, nz=1.0):
    n = len(pts2d)
    cx = sum(p[0] for p in pts2d) / n
    cy = sum(p[1] for p in pts2d) / n
    c = pr.v(xf.p((cx, cy, z)), xf.n((0, 0, nz)))
    ring = [pr.v(xf.p((x, y, z)), xf.n((0, 0, nz))) for x, y in pts2d]
    for i in range(n):
        pr.tri(c, ring[i], ring[(i + 1) % n])


def flat_tri(pr, a, b, c, ref):
    n = cross(sub(b, a), sub(c, a))
    l = length(n)
    if l < 1e-12:
        return
    n = mul(n, 1.0 / l)
    cen = mul(add(add(a, b), c), 1.0 / 3)
    if dot(n, sub(cen, ref)) < 0:
        n = mul(n, -1.0)
    pr.tri(pr.v(a, n), pr.v(b, n), pr.v(c, n))


def gem(pr, prl, xf, g, ex=1.0, ez=1.0, n=8, step=False):
    """Faceted gem: girdle in the local XZ plane, table up (+Y), culet down."""
    off = 0.0 if step else 0.5
    gird = [xf.p((g * ex * cos(2 * pi * i / n), 0.0, g * ez * sin(2 * pi * i / n))) for i in range(n)]
    tk = 0.66 if step else 0.6
    tab = [xf.p((tk * g * ex * cos(2 * pi * (i + off) / n), 0.34 * g, tk * g * ez * sin(2 * pi * (i + off) / n)))
           for i in range(n)]
    tc = xf.p((0.0, 0.34 * g, 0.0))
    cu = xf.p((0.0, -0.62 * g, 0.0))
    ref = xf.p((0.0, 0.0, 0.0))
    for i in range(n):
        j = (i + 1) % n
        alt = prl if i % 2 else pr
        if step:
            flat_tri(alt, gird[i], gird[j], tab[j], ref)
            flat_tri(alt, gird[i], tab[j], tab[i], ref)
        else:
            flat_tri(alt, gird[i], gird[j], tab[i], ref)
            flat_tri(pr, tab[i], gird[j], tab[j], ref)
        flat_tri(prl, tab[i], tab[j], tc, ref)
        flat_tri(pr, gird[i], gird[j], cu, ref)


def smooth_mesh(pr, P, tris, uvs=None, hint=(0.0, 1.0, 0.0)):
    N = [[0.0, 0.0, 0.0] for _ in P]
    for a, b, c in tris:
        n = cross(sub(P[b], P[a]), sub(P[c], P[a]))
        if dot(n, hint) < 0:
            n = mul(n, -1.0)
        for i in (a, b, c):
            N[i][0] += n[0]
            N[i][1] += n[1]
            N[i][2] += n[2]
    idx = [pr.v(P[i], norm(N[i]), uvs[i] if uvs else (0.0, 0.0)) for i in range(len(P))]
    for a, b, c in tris:
        pr.tri(idx[a], idx[b], idx[c])


def catmull(pts, closed=False, subdiv=10):
    out = []
    n = len(pts)

    def g(i):
        return pts[i % n] if closed else pts[min(max(i, 0), n - 1)]
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = g(i - 1), g(i), g(i + 1), g(i + 2)
        for s in range(subdiv):
            t = s / subdiv
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                                    + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in range(3)))
    out.append(pts[0] if closed else pts[-1])
    return out


def resample(poly, spacing):
    out = [poly[0]]
    need = spacing
    for i in range(len(poly) - 1):
        a, b = poly[i], poly[i + 1]
        seg = length(sub(b, a))
        pos = 0.0
        while seg - pos >= need:
            pos += need
            out.append(add(a, mul(sub(b, a), pos / seg)))
            need = spacing
        need -= seg - pos
    return out


# ----------------------------------------------------------------------------
# organic decals (algae fronds, slime blobs) laid over a surface function
# surf(u, v, h) -> (position, normal)
# ----------------------------------------------------------------------------
def frond(pr, surf, u0, v0, blades, lift=0.007, off=0.0025, drip=False):
    for ang, ln, width, wob, phase in blades:
        n = 7
        u, v = u0, v0
        rows = []
        for k in range(n + 1):
            t = k / n
            a = ang + wob * sin(t * 5.0 + phase)
            if drip:
                w = width * (0.8 + 0.2 * cos(t * 6 + phase)) * sqrt(max(0.0, 1 - t ** 4))
            else:
                w = width * (0.45 + 0.55 * min(1.0, t * 4)) * (1 - t ** 1.6)
            sd = (cos(a), -sin(a))
            pc, nc = surf(u, v, off + lift * (0.25 + 0.75 * w / width))
            pl, _ = surf(u - sd[0] * w, v - sd[1] * w, off * 0.4)
            pr_, _ = surf(u + sd[0] * w, v + sd[1] * w, off * 0.4)
            dl = sub(pl, pc)
            dr = sub(pr_, pc)
            nl = norm(add(nc, mul(norm(dl), 0.9))) if length(dl) > 1e-6 else nc
            nr = norm(add(nc, mul(norm(dr), 0.9))) if length(dr) > 1e-6 else nc
            rows.append((pr.v(pl, nl), pr.v(pc, nc), pr.v(pr_, nr)))
            u += sin(a) * ln / n
            v += cos(a) * ln / n
        for k in range(n):
            a, b = rows[k], rows[k + 1]
            pr.quad(a[0], a[1], b[1], b[0])
            pr.quad(a[1], a[2], b[2], b[1])


def blob(pr, surf, u0, v0, rad, m=16, lift=0.006, off=0.002, squash=1.0):
    pc, nc = surf(u0, v0, off + lift)
    c = pr.v(pc, nc)
    ring = []
    mid = []
    p1, p2, p3 = rng.uniform(0, 6.3), rng.uniform(0, 6.3), rng.uniform(0, 6.3)
    for i in range(m):
        a = 2 * pi * i / m
        r = rad * (1.0 + 0.24 * sin(2 * a + p1) + 0.20 * sin(3 * a + p2) + 0.12 * sin(5 * a + p3))
        du, dv = cos(a) * r, sin(a) * r * squash
        pe, _ = surf(u0 + du, v0 + dv, off * 0.3)
        pm, _ = surf(u0 + du * 0.6, v0 + dv * 0.6, off + lift * 0.8)
        d = norm(sub(pe, pc))
        ring.append(pr.v(pe, norm(add(nc, mul(d, 1.2)))))
        mid.append(pr.v(pm, norm(add(nc, mul(d, 0.35)))))
    for i in range(m):
        j = (i + 1) % m
        pr.tri(c, mid[i], mid[j])
        pr.quad(mid[i], mid[j], ring[j], ring[i])


def barnacle(node, pos, n, s=1.0, yaw=0.0):
    xf = TR(*pos) * ALIGN_Y(n) * RY(yaw) * SC(s)
    lathe(node.prim("Barnacle"), xf,
          [[(0.031, -0.002), (0.027, 0.012), (0.017, 0.027)], [(0.017, 0.027), (0.0115, 0.0265)]], 8)
    lathe(node.prim("BarnacleHole"), xf, [[(0.0115, 0.0265), (0.008, 0.012), (0.0, 0.009)]], 8)


# ----------------------------------------------------------------------------
# shared shape functions
# ----------------------------------------------------------------------------
SAND_RX, SAND_RZ = 0.78, 0.64


def sand_edge(th):
    c, s = abs(cos(th)), abs(sin(th))
    base = 1.0 / ((c / SAND_RX) ** 3 + (s / SAND_RZ) ** 3) ** (1.0 / 3)
    return base * (1 + 0.05 * sin(3 * th + 1.3) + 0.035 * sin(5 * th + 0.4) + 0.025 * sin(8 * th + 2.1))


def sand_profile(s, x, z):
    if s >= 1.0:
        return 0.0
    f = 1 - smooth((s - 0.66) / 0.34)
    lump = 0.006 * sin(7 * x + 1) * cos(6 * z + 2) + 0.004 * sin(13 * x + 4 * z)
    return max(0.0, (0.085 + lump) * f)


def sand_y(x, z):
    r = hypot(x, z)
    if r < 1e-6:
        return sand_profile(0.0, x, z)
    return sand_profile(r / sand_edge(math.atan2(z, x)), x, z)


def sand_normal(x, z):
    e = 0.01
    return norm((sand_y(x - e, z) - sand_y(x + e, z), 2 * e, sand_y(x, z - e) - sand_y(x, z + e)))


def heap_h(x, z):
    """Height (body-local) of the coin heap surface."""
    u = clamp(abs(x) / (W / 2 - T), 0, 1)
    v = clamp(abs(z) / (D / 2 - T), 0, 1)
    dome = (1 - u * u) ** 0.5 * (1 - v * v) ** 0.5
    return H - 0.042 + 0.145 * dome + 0.008 * sin(9 * x + 1) * cos(11 * z + 2)


def heap_normal(x, z):
    e = 0.012
    return norm((heap_h(x - e, z) - heap_h(x + e, z), 2 * e, heap_h(x, z - e) - heap_h(x, z + e)))


LID_C = (0.0, LIP, R)
LID_N = 9
LID_A = R - 0.004      # apothem of the outer plank faces


def lid_rd(phi): return (0.0, sin(phi), -cos(phi))


def lid_pt(x, phi, r): return (x, LIP + r * sin(phi), R - r * cos(phi))


def lid_frames(n=18):
    ax = (1.0, 0.0, 0.0)
    fr = [((0.0, 0.0, R), ax, (0.0, 0.0, -1.0)), ((0.0, LIP, R), ax, (0.0, 0.0, -1.0))]
    for i in range(1, n):
        fr.append((LID_C, ax, lid_rd(pi * i / n)))
    fr += [((0.0, LIP, R), ax, (0.0, 0.0, 1.0)), ((0.0, 0.0, R), ax, (0.0, 0.0, 1.0))]
    return fr


def lid_surf(u, v, h):
    """Faceted outer dome: u = x, v = arc length measured from the front lip upward."""
    phi = clamp(pi - v / R, 0.001, pi - 0.001)
    dl = pi / LID_N
    k = min(LID_N - 1, int(phi / dl))
    pm = (k + 0.5) * dl
    r = LID_A / cos(phi - pm) + h
    return lid_pt(u, phi, r), lid_rd(pm)


def coin(pr, xf, r=0.048, h=0.012, segs=12, bottom=False):
    runs = []
    if bottom:
        runs.append([(0.0, 0.0), (r, 0.0)])
    runs += [[(r, 0.0), (r, h)], [(r, h), (r * 0.82, h)], [(r * 0.82, h), (r * 0.72, h * 0.5)],
             [(r * 0.72, h * 0.5), (0.0, h * 0.5)]]
    lathe(pr, xf, runs, segs)


# ----------------------------------------------------------------------------
# chest body
# ----------------------------------------------------------------------------
def build_body():
    nd = Node("ChestBody", t=(0.0, Y0, 0.0))
    wood, iron, brass, riv = nd.prim("Wood"), nd.prim("Iron"), nd.prim("Brass"), nd.prim("Rivet")
    ph = H / 4
    row_bands = [(7, 6), (5, 6, 1), (0, 2, 3, 4), (0, 1, 2, 3, 4)]
    for i in range(4):
        yc = (i + 0.5) * ph
        for sz in (1, -1):
            j = rng.uniform(-0.003, 0.003)
            plank(wood, TR(0, yc, sz * (D / 2 - T / 2 + j)), (W / 2 - 0.002, ph / 2 - 0.003, T / 2), 0, 1,
                  rng.choice(row_bands[i]), rng.random(), 0.009)
        for sx in (1, -1):
            j = rng.uniform(-0.003, 0.003)
            plank(wood, TR(sx * (W / 2 - T / 2 + j), yc, 0), (T / 2, ph / 2 - 0.003, D / 2 - T), 2, 1,
                  rng.choice(row_bands[i]), rng.random(), 0.009)
    plank(wood, TR(0, T / 2, 0), (W / 2 - T, T / 2, D / 2 - T), 0, 2, 3, 0.3)
    back = nd.prim("Dark")
    for sg in (1, -1):
        bbox(back, -W / 2 + 0.012, W / 2 - 0.012, 0.01, H - 0.01, sg * (D / 2 - T + 0.007), sg * (D / 2 - 0.013), 0.001)
        bbox(back, sg * (W / 2 - T + 0.007), sg * (W / 2 - 0.013), 0.01, H - 0.01, -D / 2 + 0.014, D / 2 - 0.014, 0.001)

    e2 = E * 0.8
    # top rim + bottom band
    for sz in (1, -1):
        bbox(iron, -W / 2 - E, W / 2 + E, H - 0.075, H + 0.002, sz * (D / 2 - T - 0.006), sz * (D / 2 + E), 0.005)
        bbox(iron, -W / 2 - E, W / 2 + E, -0.004, 0.07, sz * (D / 2 - 0.012), sz * (D / 2 + E), 0.005)
    zi = D / 2 - T - 0.006
    for sx in (1, -1):
        bbox(iron, sx * (W / 2 - T - 0.006), sx * (W / 2 + E), H - 0.075, H + 0.002, -zi, zi, 0.005)
        bbox(iron, sx * (W / 2 - 0.012), sx * (W / 2 + E), -0.004, 0.07, -D / 2 + 0.012, D / 2 - 0.012, 0.005)
    # vertical corner bands
    for sx in (1, -1):
        for sz in (1, -1):
            bbox(iron, sx * (W / 2 - 0.075), sx * (W / 2 + e2), 0.06, H - 0.065,
                 sz * (D / 2 - 0.010), sz * (D / 2 + e2), 0.004)
            bbox(iron, sx * (W / 2 - 0.010), sx * (W / 2 + e2), 0.06, H - 0.065,
                 sz * (D / 2 - 0.075), sz * (D / 2 + e2), 0.004)
            for y in (0.155, 0.26, 0.365):
                rivet(riv, (sx * (W / 2 - 0.036), y, sz * (D / 2 + e2)), (0, 0, sz))
                rivet(riv, (sx * (W / 2 + e2), y, sz * (D / 2 - 0.036)), (sx, 0, 0))
    # side bottom / top band rivets
    for sx in (1, -1):
        for z in (-0.12, 0.12):
            rivet(riv, (sx * (W / 2 + E), 0.035, z), (sx, 0, 0), 0.014)
        for z in (-0.17, 0.0, 0.17):
            rivet(riv, (sx * (W / 2 + E), H - 0.037, z), (sx, 0, 0), 0.014)
    # brass straps front and back
    sp = E * 1.45
    for xs in (-0.27, 0.27):
        for sz in (1, -1):
            bbox(brass, xs - 0.042, xs + 0.042, -0.002, H + 0.004, sz * (D / 2 - 0.01), sz * (D / 2 + sp), 0.005)
            bbox(brass, xs - 0.042, xs + 0.042, H - 0.012, H + 0.004, sz * (D / 2 - T - 0.010),
                 sz * (D / 2 + sp), 0.004)
            for y in (0.035, 0.145, 0.26, 0.375, 0.485):
                rivet(riv, (xs, y, sz * (D / 2 + sp)), (0, 0, sz), 0.017)
    # brass corner brackets
    s, p = 0.115, E * 1.9
    for sx in (1, -1):
        for sz in (1, -1):
            for ya, yb in ((H - s, H + 0.004), (-0.006, s * 0.9)):
                bbox(brass, sx * (W / 2 - s), sx * (W / 2 + p), ya, yb, sz * (D / 2 - T * 0.6), sz * (D / 2 + p), 0.007)
                bbox(brass, sx * (W / 2 - T * 0.6), sx * (W / 2 + p), ya, yb, sz * (D / 2 - s), sz * (D / 2 + p), 0.007)
                ym = (ya + yb) / 2
                rivet(riv, (sx * (W / 2 - s / 2 + 0.008), ym, sz * (D / 2 + p)), (0, 0, sz), 0.021)
                rivet(riv, (sx * (W / 2 + p), ym, sz * (D / 2 - s / 2 + 0.008)), (sx, 0, 0), 0.021)

    # lock plate + staple
    zp = D / 2 + E + 0.012
    bbox(brass, -0.078, 0.078, H - 0.155, H - 0.004, D / 2 - 0.004, zp, 0.007)
    for sx in (-1, 1):
        for y in (H - 0.135, H - 0.028):
            rivet(riv, (sx * 0.058, y, zp), (0, 0, 1), 0.009)
    yc = H - 0.085
    pts = [(0.0, yc + 0.034 * cos(a), zp - 0.004 + 0.034 * sin(a)) for a in [pi * i / 10 for i in range(11)]]
    tube(iron, pts, 0.0095, 8)

    # ring handle mounts
    for sx in (1, -1):
        bbox(iron, sx * (W / 2 - 0.002), sx * (W / 2 + 0.016), 0.295, 0.38, -0.058, 0.058, 0.005)
        cylinder(iron, TR(sx * (W / 2 + 0.026), 0.335, -0.04) * AX((1, 0, 0), (0, 0, 1), (0, -1, 0)), 0.024, 0.08, 10)
        for z in (-0.043, 0.043):
            rivet(riv, (sx * (W / 2 + 0.016), 0.365, z), (sx, 0, 0), 0.008)

    # ---- algae / barnacles ----
    alg = nd.prim("Algae")

    def s_front(u, v, h): return (u, v, D / 2 + 0.003 + h), (0.0, 0.0, 1.0)
    def s_front_band(u, v, h): return (u, v, D / 2 + E + h), (0.0, 0.0, 1.0)
    def s_right(u, v, h): return (W / 2 + 0.003 + h, v, u), (1.0, 0.0, 0.0)
    def s_right_band(u, v, h): return (W / 2 + E + h, v, u), (1.0, 0.0, 0.0)
    def s_left(u, v, h): return (-W / 2 - 0.003 - h, v, u), (-1.0, 0.0, 0.0)
    def s_back(u, v, h): return (u, v, -D / 2 - 0.003 - h), (0.0, 0.0, -1.0)

    frond(alg, s_front, -0.366, 0.072, [(-0.30, 0.13, 0.016, 0.35, 0.0), (0.05, 0.19, 0.019, 0.30, 1.5),
                                         (0.42, 0.11, 0.014, 0.35, 3.0)])
    blob(alg, s_front, -0.36, 0.085, 0.03, squash=0.6)
    blob(alg, s_front_band, 0.368, H - 0.040, 0.042, squash=0.8)
    frond(alg, s_front, 0.368, H - 0.066, [(pi - 0.05, 0.19, 0.019, 0.10, 0.3)], drip=True)
    frond(alg, s_front, 0.342, H - 0.066, [(pi + 0.03, 0.10, 0.014, 0.10, 2.0)], drip=True)
    frond(alg, s_front, 0.397, H - 0.066, [(pi, 0.07, 0.012, 0.08, 4.0)], drip=True)
    blob(alg, s_front, 0.37, 0.12, 0.034)
    blob(alg, s_front, 0.03, 0.10, 0.045, squash=0.6)
    # right side
    blob(alg, s_right_band, 0.18, H - 0.040, 0.045, squash=0.8)
    frond(alg, s_right, 0.19, H - 0.066, [(pi, 0.17, 0.018, 0.10, 1.0)], drip=True)
    frond(alg, s_right, 0.155, H - 0.066, [(pi, 0.08, 0.013, 0.10, 3.0)], drip=True)
    frond(alg, s_right, -0.19, 0.072, [(-0.3, 0.12, 0.015, 0.3, 0.5), (0.2, 0.16, 0.017, 0.3, 2.5)])
    blob(alg, s_right, 0.2, 0.11, 0.04, squash=0.7)
    # left side + back
    frond(alg, s_left, 0.19, 0.072, [(-0.25, 0.15, 0.017, 0.3, 0.2), (0.3, 0.10, 0.014, 0.3, 2.0)])
    blob(alg, s_left, -0.17, 0.13, 0.045)
    frond(alg, s_back, 0.05, 0.072, [(-0.3, 0.14, 0.017, 0.3, 0.9), (0.15, 0.18, 0.018, 0.3, 2.2),
                                      (0.5, 0.10, 0.014, 0.3, 4.0)])
    blob(alg, s_back, -0.1, H - 0.2, 0.05)
    # barnacles on the front, under the pearls
    for (x, y, sc, yaw) in ((-0.377, H - 0.215, 1.1, 0.3), (-0.343, H - 0.262, 0.95, 1.4), (-0.392, H - 0.275, 0.85, 2.2)):
        barnacle(nd, (x, y, D / 2 + 0.002), (0, 0, 1), sc, yaw)
    barnacle(nd, (-W / 2 - 0.002, 0.2, -0.17), (-1, 0, 0), 1.0, 0.4)
    barnacle(nd, (-W / 2 - 0.002, 0.245, -0.135), (-1, 0, 0), 0.75, 1.9)

    # ---- padlock (child node, hangs from the staple) ----
    lock = Node("Padlock", t=(0.0, yc - 0.016, zp + 0.0105),
                q=qmul(quat_axis((0, 0, 1), math.radians(4)), quat_axis((1, 0, 0), math.radians(-5))))
    li, lr = lock.prim("Iron"), lock.prim("Rivet")
    rs = 0.045
    path = [(-rs, -rs - 0.055, 0.0), (-rs, -rs - 0.02, 0.0)]
    path += [(-rs * cos(pi * i / 10), -rs + rs * sin(pi * i / 10), 0.0) for i in range(11)]
    path += [(rs, -rs - 0.02, 0.0), (rs, -rs - 0.055, 0.0)]
    tube(lr, path, 0.0115, 8)
    top = -0.088
    bw, br, cy = 0.088, 0.088, -0.168
    outline = [(bw - 0.01, top), (-bw + 0.01, top), (-bw, top - 0.01)]
    outline += [(br * cos(a), cy + br * sin(a)) for a in [pi + pi * i / 12 for i in range(13)]]
    outline += [(bw, top - 0.01)]
    extrude_poly(li, IDENT, outline, -0.0275, 0.0275, 0.008)
    dk = lock.prim("Dark")
    kh = [(0.017 * cos(2 * pi * i / 10), cy + 0.012 + 0.017 * sin(2 * pi * i / 10)) for i in range(10)]
    poly_fan(dk, IDENT, kh, 0.0282)
    poly_fan(dk, IDENT, [(-0.007, cy + 0.005), (-0.013, cy - 0.04), (0.013, cy - 0.04), (0.007, cy + 0.005)], 0.0283)
    nd.children.append(lock)

    # ---- ring handles (child nodes, pivot on the mount barrel) ----
    for sx, nm in ((1, "Handle_R"), (-1, "Handle_L")):
        hn = Node(nm, t=(sx * (W / 2 + 0.026), 0.335, 0.0), q=quat_axis((0, 0, 1), sx * math.radians(13)))
        rr = 0.088
        ring = [(0.0, -rr + 0.012 + rr * cos(2 * pi * i / 20), rr * sin(2 * pi * i / 20)) for i in range(20)]
        tube(hn.prim("Rivet"), ring, 0.0135, 8, closed=True)
        nd.children.append(hn)
    return nd


# ----------------------------------------------------------------------------
# lid (local origin on the hinge axis: x across, y up, z from hinge to front)
# ----------------------------------------------------------------------------
def build_lid():
    nd = Node("Lid", t=(0.0, Y0 + HINGE_Y, -D / 2), q=quat_axis((1, 0, 0), -LID_OPEN))
    wood, dark, iron, brass, riv = (nd.prim("Wood"), nd.prim("WoodDark"), nd.prim("Iron"),
                                    nd.prim("Brass"), nd.prim("Rivet"))
    dl = pi / LID_N
    hw = LID_A * math.tan(dl / 2)
    lid_bands = [0, 2, 1, 4, 5, 3, 0, 2, 6]
    for k in range(LID_N):
        phi = (k + 0.5) * dl
        rd = lid_rd(phi)
        td = (0.0, cos(phi), sin(phi))
        cen = add(LID_C, mul(rd, LID_A - T / 2))
        plank(wood, AX((1, 0, 0), rd, td, cen), (W / 2 - 0.006, T / 2, hw), 0, 2, lid_bands[k], rng.random(), 0.011)
    plank(wood, TR(0, LIP / 2, T / 2), (W / 2 - 0.006, LIP / 2, T / 2), 0, 1, 3, rng.random())
    plank(wood, TR(0, LIP / 2, D - T / 2), (W / 2 - 0.006, LIP / 2, T / 2), 0, 1, 1, rng.random())

    # inner liner (dark wood), faceted like the planks
    ai = LID_A - T - 0.002
    xi = W / 2 - T
    for k in range(LID_N):
        pm = (k + 0.5) * dl
        v0, v1 = band_v(k % 5)
        nrm = mul(lid_rd(pm), -1.0)
        uo = rng.random()
        rc = ai / cos(dl / 2)
        q = []
        for (x, ph_, vv) in ((-xi, k * dl, v0), (xi, k * dl, v0), (xi, (k + 1) * dl, v1), (-xi, (k + 1) * dl, v1)):
            q.append(dark.v(lid_pt(x, ph_, rc), nrm, (uo + x, vv)))
        dark.quad(*q)
    for z, nz in ((T + 0.002, 1.0), (D - T - 0.002, -1.0)):
        v0, v1 = band_v(2)
        q = [dark.v((x, y, z), (0, 0, nz), (x, v0 if y == 0 else v1)) for x, y in ((-xi, 0.0), (xi, 0.0), (xi, LIP), (-xi, LIP))]
        dark.quad(*q)

    # end caps: stacked horizontal planks
    rcap = R - 0.005
    ys = [0.03, LIP + 0.085, LIP + 0.18, LIP + 0.265, LIP + rcap - 0.002]

    def zrange(y):
        if y <= LIP:
            return 0.004, D - 0.004
        c = sqrt(max(0.0, rcap * rcap - (y - LIP) ** 2))
        return R - c, R + c
    cap_bands = [1, 3, 0, 2]
    for sx in (1, -1):
        for si in range(4):
            ya, yb = ys[si], ys[si + 1]
            for prm, xpos, nx, bandi in ((wood, sx * (W / 2 - 0.004), float(sx), cap_bands[si]),
                                         (dark, sx * (W / 2 - T), float(-sx), cap_bands[si])):
                v0, v1 = band_v(bandi)
                uo = rng.random()
                m = 5
                rows = []
                for j in range(m + 1):
                    t = j / m
                    y = ya + (yb - ya) * t
                    z0, z1 = zrange(y)
                    vv = v1 + (v0 - v1) * t
                    rows.append((prm.v((xpos, y, z0), (nx, 0, 0), (uo + z0, vv)),
                                 prm.v((xpos, y, z1), (nx, 0, 0), (uo + z1, vv))))
                for j in range(m):
                    prm.quad(rows[j][0], rows[j][1], rows[j + 1][1], rows[j + 1][0])
        # underside of the end wall
        q = [wood.v((x, 0.0, z), (0, -1, 0), (z, 0.3 + abs(x) * 0.1)) for x, z in
             ((sx * (W / 2 - T), 0.0), (sx * (W / 2 - 0.004), 0.0), (sx * (W / 2 - 0.004), D), (sx * (W / 2 - T), D))]
        wood.quad(*q)

    frames = lid_frames()
    # iron arch bands (L profile wrapping the end edge) + bottom band of each end
    for sx in (1, -1):
        xa = sx * (W / 2 - 0.075)
        xo = sx * (W / 2 + E)
        runs = [[(xa, R - 0.004), (xa, R + E)],
                [(xa, R + E), (sx * (W / 2 + E - 0.006), R + E)],
                [(sx * (W / 2 + E - 0.006), R + E), (xo, R + E - 0.006)],
                [(xo, R + E - 0.006), (xo, R - 0.078)],
                [(xo, R - 0.078), (sx * (W / 2 - 0.006), R - 0.078)]]
        sweep(iron, frames, runs, (sx * (W / 2 - 0.03), R - 0.03))
        bbox(iron, sx * (W / 2 - 0.010), sx * (W / 2 + E * 0.9), 0.0, LIP + 0.008, 0.004, D - 0.004, 0.004)
        for i in range(6):
            phi = math.radians(12 + i * 31.2)
            rivet(riv, lid_pt(sx * (W / 2 - 0.036), phi, R + E), lid_rd(phi))
        for i in range(7):
            phi = math.radians(14 + i * 25.33)
            rivet(riv, lid_pt(sx * (W / 2 + E), phi, R - 0.036), (sx, 0, 0))
        for z in (R - 0.1, R + 0.1):
            rivet(riv, (sx * (W / 2 + E * 0.9), LIP * 0.5, z), (sx, 0, 0), 0.014)
    # front / back lip bands
    bbox(iron, -W / 2, W / 2, 0.0, LIP + 0.006, D - 0.012, D + E * 0.9, 0.005)
    bbox(iron, -W / 2, W / 2, 0.0, LIP + 0.006, 0.012, -E * 0.9, 0.005)
    for x in (-0.13, 0.13):
        rivet(riv, (x, LIP * 0.5, D + E * 0.9), (0, 0, 1), 0.013)
    # brass straps over the dome
    sp = E * 1.45
    for xs in (-0.27, 0.27):
        runs = [[(xs - 0.042, R - 0.006), (xs - 0.042, R + sp - 0.004), (xs - 0.038, R + sp)],
                [(xs - 0.038, R + sp), (xs + 0.038, R + sp)],
                [(xs + 0.038, R + sp), (xs + 0.042, R + sp - 0.004), (xs + 0.042, R - 0.006)]]
        sweep(brass, frames, runs, (xs, R - 0.02))
        for a in (15, 47, 76, 104, 133, 165):
            phi = math.radians(a)
            rivet(riv, lid_pt(xs, phi, R + sp), lid_rd(phi), 0.017)
        rivet(riv, (xs, LIP * 0.5, D + sp), (0, 0, 1), 0.017)
        rivet(riv, (xs, LIP * 0.5, -sp), (0, 0, -1), 0.017)
        # hinge barrels at the back
        cylinder(iron, TR(xs - 0.06, 0.0, -0.014) * AX((0, 1, 0), (1, 0, 0), (0, 0, -1)), 0.02, 0.12, 10)
    # brass corner brackets on the lid lip
    s, p = 0.115, E * 1.9
    yt = LIP + 0.04
    for sx in (1, -1):
        for zf, zs_, sz in ((D, 1, 1.0), (0.0, -1, -1.0)):
            bbox(brass, sx * (W / 2 - s), sx * (W / 2 + p), 0.0, yt, zf - zs_ * T * 0.6, zf + zs_ * p, 0.007)
            bbox(brass, sx * (W / 2 - T * 0.6), sx * (W / 2 + p), 0.0, yt, zf - zs_ * s, zf + zs_ * p, 0.007)
            rivet(riv, (sx * (W / 2 - s / 2 + 0.008), yt / 2, zf + zs_ * p), (0, 0, sz), 0.021)
            rivet(riv, (sx * (W / 2 + p), yt / 2, zf - zs_ * (s / 2 - 0.008)), (sx, 0, 0), 0.021)

    # hasp plate + hinge barrel on the lid front
    zf = D + E * 0.9
    bbox(brass, -0.08, 0.08, 0.016, LIP + 0.034, zf - 0.006, zf + 0.012, 0.006)
    for x in (-0.055, 0.055):
        rivet(riv, (x, LIP + 0.008, zf + 0.012), (0, 0, 1), 0.012)
    cylinder(iron, TR(-0.062, 0.018, zf + 0.014) * AX((0, 1, 0), (1, 0, 0), (0, 0, -1)), 0.016, 0.124, 10)

    hasp = Node("Hasp", t=(0.0, 0.018, zf + 0.014), q=quat_axis((1, 0, 0), math.radians(30)))
    hi = hasp.prim("Iron")
    ty = -0.118
    outline = [(0.043, 0.0), (-0.043, 0.0), (-0.043, -0.055), (-0.035, -0.10)]
    outline += [(0.035 * cos(a), ty + 0.035 * sin(a)) for a in [math.radians(195 + 30 * i) for i in range(6)]]
    outline += [(0.035, -0.10), (0.043, -0.055)]
    extrude_poly(hi, IDENT, outline, -0.007, 0.007, 0.004)
    hd = hasp.prim("Dark")
    for z, nz in ((0.0076, 1.0), (-0.0076, -1.0)):
        kh = [(0.013 * cos(2 * pi * i / 10), -0.082 + 0.013 * sin(2 * pi * i / 10)) for i in range(10)]
        poly_fan(hd, IDENT, kh, z, nz)
        poly_fan(hd, IDENT, [(-0.006, -0.088), (-0.009, -0.122), (0.009, -0.122), (0.006, -0.088)], z * 1.01, nz)
    nd.children.append(hasp)

    # ---- algae / barnacles on the lid ----
    alg = nd.prim("Algae")
    frond(alg, lid_surf, -0.37, 0.09, [(-0.35, 0.12, 0.016, 0.35, 0.0), (0.0, 0.17, 0.018, 0.3, 1.2),
                                        (0.4, 0.13, 0.015, 0.35, 2.6)])
    blob(alg, lid_surf, -0.365, 0.105, 0.028, squash=0.6)
    blob(alg, lid_surf, 0.37, 0.15, 0.045)
    blob(alg, lid_surf, 0.355, 0.24, 0.03)
    blob(alg, lid_surf, 0.05, 0.70, 0.05, squash=0.7)
    blob(alg, lid_surf, -0.1, 0.42, 0.035)

    def s_end_r(u, v, h): return (W / 2 - 0.004 + 0.003 + h, v, u), (1.0, 0.0, 0.0)
    def s_end_l(u, v, h): return (-W / 2 + 0.004 - 0.003 - h, v, u), (-1.0, 0.0, 0.0)
    frond(alg, s_end_r, R + 0.13, LIP + 0.012, [(-0.45, 0.12, 0.016, 0.3, 0.4), (-0.1, 0.17, 0.018, 0.3, 1.9),
                                                (0.25, 0.10, 0.014, 0.3, 3.3)])
    blob(alg, s_end_l, R - 0.08, LIP + 0.06, 0.04)
    for (x, deg, sc, yaw) in ((0.352, 99, 1.15, 0.2), (0.39, 90, 0.85, 1.3), (0.357, 81, 0.8, 2.6)):
        phi = math.radians(deg)
        pos, n = lid_surf(x, (pi - phi) * R, -0.001)
        barnacle(nd, pos, n, sc, yaw)
    return nd


# ----------------------------------------------------------------------------
# treasure
# ----------------------------------------------------------------------------
def goblet(node, xf, jewel_mats):
    g = node.prim("GobletGold")
    runs = [
        [(0.0, 0.0), (0.056, 0.0)],
        [(0.056, 0.0), (0.060, 0.008), (0.046, 0.017), (0.022, 0.030), (0.017, 0.048), (0.026, 0.060),
         (0.017, 0.072), (0.032, 0.084), (0.064, 0.100), (0.084, 0.125), (0.092, 0.155), (0.096, 0.190),
         (0.101, 0.207)],
        [(0.101, 0.207), (0.091, 0.207)],
    ]
    lathe(g, xf, runs, 16)
    lathe(node.prim("GobletInner"), xf,
          [[(0.091, 0.207), (0.086, 0.190), (0.080, 0.155), (0.068, 0.125), (0.040, 0.106), (0.0, 0.100)]], 16)
    # beaded silver line under the jewels and a rim line
    lathe(node.prim("Silver"), xf, [[(0.0845, 0.126), (0.090, 0.130), (0.0875, 0.136)]], 16)
    lathe(node.prim("Silver"), xf, [[(0.0955, 0.186), (0.100, 0.190), (0.0975, 0.196)]], 16)
    for i in range(6):
        a = 2 * pi * i / 6 + 0.3
        rad = 0.0935
        pos = (rad * cos(a), 0.161, rad * sin(a))
        nrm = norm((cos(a), 0.12, sin(a)))
        jx = xf * TR(*pos) * ALIGN_Y(nrm)
        lathe(g, jx, [[(0.021, -0.003), (0.021, 0.003), (0.016, 0.005)]], 8)
        lathe(node.prim(jewel_mats[i % len(jewel_mats)]), jx, [[(0.016, 0.004), (0.012, 0.010), (0.0, 0.013)]], 8)


def build_treasure():
    nd = Node("Treasure", t=(0.0, Y0, 0.0))
    # heap underlay
    nx, nz = 16, 11
    x1, z1 = W / 2 - T + 0.004, D / 2 - T + 0.004
    P, tris = [], []
    for j in range(nz + 1):
        for i in range(nx + 1):
            x = -x1 + 2 * x1 * i / nx
            z = -z1 + 2 * z1 * j / nz
            P.append((x, heap_h(x, z), z))
    for j in range(nz):
        for i in range(nx):
            a = j * (nx + 1) + i
            tris += [(a, a + 1, a + nx + 2), (a, a + nx + 2, a + nx + 1)]
    smooth_mesh(nd.prim("GoldShadow"), P, tris)

    golds = ["Gold", "Gold", "GoldB"]
    xl, zl = W / 2 - T - 0.054, D / 2 - T - 0.054

    def place_coin(x, z, lift, tilt_max, bottom=False, r=0.048):
        x = clamp(x, -xl, xl)
        z = clamp(z, -zl, zl)
        n = heap_normal(x, z)
        ta = rng.uniform(0, 2 * pi)
        tm = math.tan(rng.uniform(0.0, tilt_max))
        n = norm((n[0] + tm * cos(ta), n[1], n[2] + tm * sin(ta)))
        xf = TR(x, heap_h(x, z) + lift, z) * ALIGN_Y(n) * RY(rng.uniform(0, 2 * pi))
        coin(nd.prim(rng.choice(golds)), xf, r=r, bottom=bottom)

    ncol, nrow = 11, 8
    for row in range(nrow):
        z = -zl + 2 * zl * row / (nrow - 1)
        cols = ncol if row % 2 == 0 else ncol - 1
        for c in range(cols):
            x = (c - (cols - 1) / 2) * (2 * xl / (ncol - 1))
            place_coin(x + rng.uniform(-0.010, 0.010), z + rng.uniform(-0.010, 0.010),
                       rng.uniform(-0.002, 0.008), math.radians(13))
    for i in range(10):
        x = (i - 4.5) * 0.089
        place_coin(x + rng.uniform(-0.008, 0.008), zl, rng.uniform(0.004, 0.012), math.radians(7))
        if i % 2 == 0:
            place_coin(x + 0.04, -zl, rng.uniform(0.004, 0.012), math.radians(7))
    for i in range(5):
        z = (i - 2) * 0.092
        for sx in (-1, 1):
            place_coin(sx * xl, z + rng.uniform(-0.008, 0.008), rng.uniform(0.004, 0.012), math.radians(7))
    for _ in range(30):
        place_coin(rng.gauss(0, 0.25), rng.gauss(0, 0.15), rng.uniform(0.012, 0.024), math.radians(27), True)
    # a few coins standing on edge, half buried
    for (x, z, yaw, lean) in ((0.04, -0.13, 0.3, 0.25), (-0.19, -0.03, -0.7, 0.4), (0.24, -0.15, 0.9, 0.35),
                              (-0.02, 0.235, 0.15, 0.5)):
        xf = TR(x, heap_h(x, z) + 0.03, z) * RY(yaw) * RX(pi / 2 - lean) * TR(0, -0.006, 0)
        coin(nd.prim("Gold"), xf, bottom=True)

    # ---- goblets ----
    gob = Node("Goblets")
    for (bx, bz, axis, yaw, jm) in ((-0.255, -0.10, (-0.44, 0.84, 0.24), 0.4, ["Emerald", "Amethyst"]),
                                    (0.275, -0.09, (0.47, 0.82, 0.27), 1.1, ["Amethyst", "Emerald"])):
        xf = TR(bx, heap_h(bx, bz) - 0.012, bz) * ALIGN_Y(axis) * RY(yaw) * SC(1.12)
        goblet(gob, xf, jm)
    nd.children.append(gob)

    # ---- gems ----
    gm = Node("Gems")

    def place_gem(mat, x, z, g, n, yaw, ex=1.0, ez=1.0, step=False, lift=0.0):
        y = heap_h(x, z) + 0.014 + 0.30 * g + lift
        gem(gm.prim(mat), gm.prim(mat + "Light"), TR(x, y, z) * ALIGN_Y(n) * RY(yaw), g, ex, ez, 8, step)
    place_gem("Ruby", 0.01, 0.03, 0.074, (0.05, 0.72, 0.69), 0.2, 1.25, 1.0, lift=0.012)
    place_gem("Emerald", -0.075, 0.185, 0.058, (-0.1, 0.80, 0.59), 0.5, 1.25, 1.0, True)
    place_gem("Sapphire", 0.365, 0.175, 0.052, (0.25, 0.80, 0.55), 1.0, 1.2, 1.0)
    place_gem("Sapphire", -0.13, -0.11, 0.05, (-0.2, 0.85, 0.48), 0.1, 1.2, 1.0)
    place_gem("Ruby", -0.385, 0.06, 0.052, (-0.3, 0.80, 0.52), 0.7, 1.2, 1.0)
    place_gem("Ruby", 0.405, -0.01, 0.046, (0.4, 0.80, 0.45), 2.0, 1.15, 1.0)
    place_gem("Emerald", 0.13, -0.15, 0.055, (0.1, 0.80, 0.59), 0.3, 1.1, 1.0)
    place_gem("Emerald", -0.40, -0.17, 0.04, (-0.3, 0.85, 0.3), 0.9, 1.2, 1.0, True)
    nd.children.append(gm)

    # ---- pearl strands ----
    pn = Node("Pearls")
    pp = pn.prim("Pearl")
    pr_ = 0.0165

    def hh(x, z, e=0.036): return (x, heap_h(x, z) + e, z)
    loop = []
    for i in range(14):
        a = 2 * pi * i / 14
        loop.append(hh(0.175 + 0.125 * cos(a) + 0.012 * sin(3 * a), 0.135 + 0.078 * sin(a) + 0.008 * cos(2 * a)))
    zo = D / 2 + E * 1.9 + pr_ - 0.001
    ctrl = [hh(-0.15, 0.05), hh(-0.235, 0.13), (-0.305, H + 0.016, 0.262), (-0.355, H + 0.019, 0.322),
            (-0.386, H - 0.018, zo), (-0.392, H - 0.10, zo), (-0.352, H - 0.165, zo), (-0.312, H - 0.10, zo),
            (-0.305, H - 0.018, zo), (-0.292, H + 0.019, 0.322), hh(-0.245, 0.245, 0.04), hh(-0.165, 0.2)]
    for path, closed in ((loop, True), (ctrl, False)):
        pts = resample(catmull(path, closed), pr_ * 2.02)
        if closed and length(sub(pts[-1], pts[0])) < pr_ * 1.5:
            pts = pts[:-1]
        for p in pts:
            sphere(pp, TR(*p) * RY(rng.uniform(0, 3)), pr_, 8, 5)
    nd.children.append(pn)
    return nd


# ----------------------------------------------------------------------------
# sand mound + spilled coins
# ----------------------------------------------------------------------------
def build_sand():
    nd = Node("Sand")
    pr = nd.prim("Sand")
    segs = 60
    ss = [0.0, 0.18, 0.36, 0.52, 0.64, 0.72, 0.79, 0.85, 0.90, 0.94, 0.97, 1.0]
    P = [(0.0, sand_profile(0.0, 0.0, 0.0), 0.0)]
    tris = []
    for j, s in enumerate(ss[1:]):
        for k in range(segs):
            th = 2 * pi * k / segs
            rb = sand_edge(th) * s
            x, z = rb * cos(th), rb * sin(th)
            P.append((x, sand_profile(s, x, z), z))
    for k in range(segs):
        k2 = (k + 1) % segs
        tris.append((0, 1 + k, 1 + k2))
        for j in range(len(ss) - 2):
            a = 1 + j * segs
            b = a + segs
            tris += [(a + k, a + k2, b + k2), (a + k, b + k2, b + k)]
    smooth_mesh(pr, P, tris, [(p[0] * 1.1, p[2] * 1.1) for p in P])
    # a few pebbles
    peb = nd.prim("Pebble")
    for (x, z, r) in ((-0.55, 0.38, 0.02), (0.6, 0.33, 0.016), (0.1, 0.56, 0.013), (-0.62, -0.2, 0.018),
                      (0.66, -0.08, 0.012), (-0.3, 0.55, 0.011)):
        y = sand_y(x, z)
        xf = TR(x, max(y + r * 0.15, r * 0.42), z) * RY(rng.uniform(0, 3))
        lathe(peb, xf, [[(0.0, -r * 0.4), (r * 0.8, -r * 0.25), (r, 0.05 * r), (r * 0.7, 0.42 * r), (0.0, 0.55 * r)]], 7)
    return nd


def build_spilled():
    nd = Node("SpilledCoins")
    spots = [(-0.23, 0.50, 0.3), (0.19, 0.545, 1.0), (0.375, 0.47, 2.0), (-0.665, 0.12, 0.5), (-0.60, 0.20, 1.4),
             (0.665, 0.10, 0.2), (0.63, -0.22, 2.5), (-0.43, 0.70, 0.0), (0.05, 0.61, 0.8), (-0.62, -0.3, 0.1)]
    for i, (x, z, yaw) in enumerate(spots):
        y = sand_y(x, z)
        n = sand_normal(x, z)
        if i == 4:    # one leaning on its neighbour
            n = norm((n[0] + 0.45, n[1], n[2] - 0.2))
            y += 0.012
        xf = TR(x, max(y - 0.002, 0.05 * sqrt(max(0.0, 1 - n[1] * n[1])) + 0.001), z) * ALIGN_Y(n) * RY(yaw)
        coin(nd.prim("Gold" if i % 3 else "GoldB"), xf, r=0.05, h=0.013, segs=14, bottom=True)
    return nd


# ----------------------------------------------------------------------------
# procedural textures (PNG, zlib + struct)
# ----------------------------------------------------------------------------
def noise_layer(w, h, cx, cy, r):
    L = [[r.random() for _ in range(cx)] for _ in range(cy)]
    xs = []
    for x in range(w):
        fx = x * cx / w
        x0 = int(fx)
        t = fx - x0
        xs.append((x0 % cx, (x0 + 1) % cx, t * t * (3 - 2 * t)))
    out = []
    for y in range(h):
        fy = y * cy / h
        y0 = int(fy)
        t = fy - y0
        t = t * t * (3 - 2 * t)
        r0, r1 = L[y0 % cy], L[(y0 + 1) % cy]
        row = [a + (b - a) * t for a, b in zip(r0, r1)]
        out.append([row[x0] + (row[x1] - row[x0]) * tx for (x0, x1, tx) in xs])
    return out


def png_bytes(w, h, rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def b8(x): return 0 if x < 0 else 255 if x > 255 else int(x)


def tex_wood():
    """512x512, eight 64px plank bands (grain along U, tiles in U).  Bands 5-7 are mossy."""
    w = h = 512
    r = random.Random(11)
    g1 = noise_layer(w, h, 4, 80, r)      # long grain streaks
    g2 = noise_layer(w, h, 10, 220, r)    # fine grain
    b1 = noise_layer(w, h, 5, 10, r)      # soft blotches
    m1 = noise_layer(w, h, 7, 20, r)
    m2 = noise_layer(w, h, 96, 96, r)
    dark = (36, 46, 51)
    light = (86, 99, 99)
    moss_d = (50, 74, 34)
    moss_l = (96, 120, 54)
    tints = [(1.0, 1.0, 1.0), (0.90, 0.95, 1.0), (1.08, 1.05, 0.98), (0.95, 1.0, 1.0), (1.05, 1.0, 0.93),
             (0.98, 1.02, 0.96), (0.95, 1.0, 0.94), (0.92, 0.98, 0.9)]
    cov = [0.0, 0.0, 0.0, 0.0, 0.0, 0.20, 0.32, 0.44]
    rows = []
    for y in range(h):
        band = y // 64
        yb = y % 64
        ef = 0.38 + 0.62 * smooth(min(yb, 63 - yb) / 7.0)
        tr, tg, tb = tints[band]
        cv = cov[band]
        bias = 0.30 * (1 - yb / 63.0) - 0.08 if band == 7 else 0.0
        row = bytearray(w * 3)
        G1, G2, B1, M1, M2 = g1[y], g2[y], b1[y], m1[y], m2[y]
        for x in range(w):
            a = G1[x]
            t = 0.28 + 0.55 * B1[x] + 0.22 * (G2[x] - 0.5)
            k = ef
            if a < 0.36:                      # dark grain lines / cracks
                k *= 1.0 - 0.30 * min(1.0, (0.36 - a) / 0.14)
            elif a > 0.66:                    # pale weathered streaks
                t += 0.22 * min(1.0, (a - 0.66) / 0.2)
            cr = (dark[0] + (light[0] - dark[0]) * t) * tr * k
            cg = (dark[1] + (light[1] - dark[1]) * t) * tg * k
            cb = (dark[2] + (light[2] - dark[2]) * t) * tb * k
            mm = 0.86 * M1[x] + 0.14 * M2[x] + bias
            mk = (mm - 0.55) * 1.6
            if mk > 0:                        # faint green weathering everywhere
                cg += 12 * mk
                cb -= 5 * mk
            if cv > 0:                        # real moss on the mossy bands
                q = (mm - (1 - cv) + 0.08) / 0.16
                if q > 0:
                    if q > 1:
                        q = 1.0
                    q = q * q * (3 - 2 * q) * 0.9
                    sm = M2[x]
                    kk = 0.55 + 0.45 * k
                    cr += ((moss_d[0] + (moss_l[0] - moss_d[0]) * sm) * kk - cr) * q
                    cg += ((moss_d[1] + (moss_l[1] - moss_d[1]) * sm) * kk - cg) * q
                    cb += ((moss_d[2] + (moss_l[2] - moss_d[2]) * sm) * kk - cb) * q
            i = x * 3
            row[i] = b8(cr)
            row[i + 1] = b8(cg)
            row[i + 2] = b8(cb)
        rows.append(row)
    return png_bytes(w, h, rows)


def tex_metal(seed, lo, hi, patch, pthresh, speck=0.10):
    w = h = 256
    r = random.Random(seed)
    n1 = noise_layer(w, h, 6, 6, r)
    n2 = noise_layer(w, h, 20, 20, r)
    n3 = noise_layer(w, h, 80, 80, r)
    n4 = noise_layer(w, h, 9, 9, r)
    rows = []
    for y in range(h):
        row = bytearray(w * 3)
        for x in range(w):
            t = 0.55 * n1[y][x] + 0.3 * n2[y][x] + 0.15 * n3[y][x]
            t = clamp((t - 0.3) * 2.5)
            c = [lo[i] + (hi[i] - lo[i]) * t for i in range(3)]
            q = smooth((0.7 * n4[y][x] + 0.3 * n2[y][x] - pthresh) / 0.12) * 0.7
            sh = 0.8 + 0.4 * n3[y][x]
            k = 1.0 - speck + 2 * speck * n3[y][x]
            for i in range(3):
                row[x * 3 + i] = b8((c[i] + (patch[i] * sh - c[i]) * q) * k)
        rows.append(row)
    return png_bytes(w, h, rows)


def tex_sand():
    w = h = 256
    r = random.Random(5)
    n1 = noise_layer(w, h, 5, 5, r)
    n2 = noise_layer(w, h, 40, 40, r)
    n3 = noise_layer(w, h, 128, 128, r)
    rows = []
    for y in range(h):
        row = bytearray(w * 3)
        for x in range(w):
            k = 0.86 + 0.14 * n1[y][x] + 0.10 * (n2[y][x] - 0.5) + 0.16 * (n3[y][x] - 0.5)
            g = n3[y][x]
            if g > 0.9:
                k *= 0.78
            elif g < 0.08:
                k *= 1.1
            row[x * 3] = b8(218 * k)
            row[x * 3 + 1] = b8(188 * k)
            row[x * 3 + 2] = b8(134 * k)
        rows.append(row)
    return png_bytes(w, h, rows)


# ----------------------------------------------------------------------------
# materials (colours given in sRGB, converted to linear factors)
# ----------------------------------------------------------------------------
def lin(c):
    return [round(((v / 12.92) if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4), 5) for v in c]


MATS = {
    "Wood": dict(tex="wood", color=(1, 1, 1), metal=0.0, rough=0.85),
    "WoodDark": dict(tex="wood", color=(0.62, 0.60, 0.60), metal=0.0, rough=0.9),
    "Iron": dict(tex="iron", color=(1, 1, 1), metal=0.35, rough=0.6),
    "Rivet": dict(color=(0.43, 0.44, 0.46), metal=0.45, rough=0.42),
    "Brass": dict(tex="brass", color=(1, 1, 1), metal=0.4, rough=0.45),
    "Gold": dict(color=(1.0, 0.76, 0.15), metal=0.45, rough=0.3, emissive=(0.13, 0.08, 0.0)),
    "GoldB": dict(color=(0.97, 0.66, 0.11), metal=0.45, rough=0.32, emissive=(0.12, 0.065, 0.0)),
    "GoldShadow": dict(color=(0.74, 0.52, 0.10), metal=0.35, rough=0.5),
    "GobletGold": dict(color=(0.86, 0.66, 0.30), metal=0.5, rough=0.32, emissive=(0.06, 0.04, 0.01)),
    "GobletInner": dict(color=(0.46, 0.32, 0.12), metal=0.4, rough=0.45),
    "Silver": dict(color=(0.80, 0.86, 0.88), metal=0.5, rough=0.3),
    "Pearl": dict(color=(0.97, 0.93, 0.86), metal=0.0, rough=0.25, emissive=(0.06, 0.055, 0.05)),
    "Ruby": dict(color=(0.90, 0.05, 0.16), metal=0.1, rough=0.08, emissive=(0.16, 0.0, 0.02)),
    "Emerald": dict(color=(0.06, 0.74, 0.18), metal=0.1, rough=0.08, emissive=(0.0, 0.13, 0.02)),
    "Sapphire": dict(color=(0.10, 0.28, 0.92), metal=0.1, rough=0.08, emissive=(0.01, 0.03, 0.17)),
    "RubyLight": dict(color=(1.0, 0.36, 0.46), metal=0.1, rough=0.06, emissive=(0.20, 0.02, 0.05)),
    "EmeraldLight": dict(color=(0.36, 0.93, 0.46), metal=0.1, rough=0.06, emissive=(0.02, 0.18, 0.04)),
    "SapphireLight": dict(color=(0.38, 0.58, 1.0), metal=0.1, rough=0.06, emissive=(0.03, 0.07, 0.22)),
    "Amethyst": dict(color=(0.88, 0.12, 0.66), metal=0.1, rough=0.1, emissive=(0.16, 0.01, 0.11)),
    "Algae": dict(color=(0.33, 0.47, 0.14), metal=0.0, rough=0.75),
    "Barnacle": dict(color=(0.84, 0.80, 0.72), metal=0.0, rough=0.9),
    "BarnacleHole": dict(color=(0.36, 0.31, 0.27), metal=0.0, rough=0.9),
    "Pebble": dict(color=(0.70, 0.68, 0.62), metal=0.0, rough=0.8),
    "Dark": dict(color=(0.05, 0.05, 0.055), metal=0.0, rough=0.9),
    "Sand": dict(tex="sand", color=(1, 1, 1), metal=0.0, rough=0.95),
}


# ----------------------------------------------------------------------------
# GLB writer
# ----------------------------------------------------------------------------
def write_glb(root, textures, path):
    binbuf = bytearray()
    views, accessors, meshes, nodes, materials, images, gtex = [], [], [], [], [], [], []

    def add_view(data, target=None):
        while len(binbuf) % 4:
            binbuf.append(0)
        v = {"buffer": 0, "byteOffset": len(binbuf), "byteLength": len(data)}
        if target:
            v["target"] = target
        binbuf.extend(data)
        views.append(v)
        return len(views) - 1

    tex_index = {}
    for name, data in textures.items():
        bv = add_view(data)
        images.append({"bufferView": bv, "mimeType": "image/png", "name": name})
        gtex.append({"sampler": 0, "source": len(images) - 1, "name": name})
        tex_index[name] = len(gtex) - 1

    mat_index = {}

    def get_mat(name):
        if name in mat_index:
            return mat_index[name]
        m = MATS[name]
        pbr = {"baseColorFactor": lin(m["color"]) + [1.0], "metallicFactor": m["metal"],
               "roughnessFactor": m["rough"]}
        if "tex" in m:
            pbr["baseColorTexture"] = {"index": tex_index[m["tex"]]}
        d = {"name": name, "pbrMetallicRoughness": pbr}
        if "emissive" in m:
            d["emissiveFactor"] = lin(m["emissive"])
        materials.append(d)
        mat_index[name] = len(materials) - 1
        return mat_index[name]

    def f32(vals):
        data = struct.pack("<%df" % len(vals), *vals)
        return data, struct.unpack("<%df" % len(vals), data)

    def add_node(nd):
        me = len(nodes)
        g = {"name": nd.name}
        nodes.append(g)
        if any(abs(c) > 1e-12 for c in nd.t):
            g["translation"] = [float(c) for c in nd.t]
        if nd.q is not None:
            l = sqrt(sum(c * c for c in nd.q))
            g["rotation"] = [c / l for c in nd.q]
        prims = []
        for mname in sorted(nd.prims):
            pr = nd.prims[mname]
            if not pr.I:
                continue
            nv = len(pr.P)
            flat = [c for p in pr.P for c in p]
            data, rv = f32(flat)
            mn = [min(rv[i::3]) for i in range(3)]
            mx = [max(rv[i::3]) for i in range(3)]
            accessors.append({"bufferView": add_view(data, 34962), "componentType": 5126, "count": nv,
                              "type": "VEC3", "min": mn, "max": mx})
            attrs = {"POSITION": len(accessors) - 1}
            data, _ = f32([c for n in pr.N for c in norm(n)])
            accessors.append({"bufferView": add_view(data, 34962), "componentType": 5126, "count": nv,
                              "type": "VEC3"})
            attrs["NORMAL"] = len(accessors) - 1
            if "tex" in MATS[mname]:
                data, _ = f32([c for uv in pr.UV for c in uv])
                accessors.append({"bufferView": add_view(data, 34962), "componentType": 5126, "count": nv,
                                  "type": "VEC2"})
                attrs["TEXCOORD_0"] = len(accessors) - 1
            if nv <= 65535:
                data, ct = struct.pack("<%dH" % len(pr.I), *pr.I), 5123
            else:
                data, ct = struct.pack("<%dI" % len(pr.I), *pr.I), 5125
            accessors.append({"bufferView": add_view(data, 34963), "componentType": ct, "count": len(pr.I),
                              "type": "SCALAR"})
            prims.append({"attributes": attrs, "indices": len(accessors) - 1, "material": get_mat(mname),
                          "mode": 4})
        if prims:
            meshes.append({"name": nd.name, "primitives": prims})
            g["mesh"] = len(meshes) - 1
        if nd.children:
            g["children"] = [add_node(c) for c in nd.children]
        return me

    root_i = add_node(root)
    while len(binbuf) % 4:
        binbuf.append(0)
    gltf = {
        "asset": {"version": "2.0", "generator": "chest.py (pure python stdlib)"},
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [root_i]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "textures": gtex,
        "images": images,
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binbuf)}],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(binbuf)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(binbuf), 0x004E4942))
        f.write(binbuf)
    return total


def main():
    root = Node("SunkenTreasureChest")
    root.children = [build_sand(), build_spilled(), build_body(), build_lid(), build_treasure()]
    textures = {
        "wood": tex_wood(),
        "iron": tex_metal(21, (84, 90, 98), (140, 146, 152), (140, 96, 68), 0.64, 0.05),
        "brass": tex_metal(33, (140, 102, 40), (194, 152, 64), (106, 96, 56), 0.61, 0.05),
        "sand": tex_sand(),
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chest.glb")
    size = write_glb(root, textures, out)

    def report(nd, depth=0):
        own = sum(len(p.I) // 3 for p in nd.prims.values())
        print("%s%-22s %6d tris (subtree %d)" % ("  " * depth, nd.name, own, nd.tris()))
        for c in nd.children:
            report(c, depth + 1)
    report(root)
    print("wrote %s  %.1f KB  %d triangles" % (out, size / 1024.0, root.tris()))


if __name__ == "__main__":
    main()
