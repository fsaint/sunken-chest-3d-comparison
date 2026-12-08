#!/usr/bin/env python3
"""Sunken pirate treasure chest -> chest.glb (binary glTF 2.0). Standard library only."""
import json
import math
import os
import random
import struct
import zlib

rng = random.Random(1234)
PI = math.pi

# ----------------------------------------------------------------- math helpers
def rot_x(t):
    c, s = math.cos(t), math.sin(t)
    return [[1, 0, 0], [0, c, -s], [0, s, c]]

def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]

def rot_z(t):
    c, s = math.cos(t), math.sin(t)
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]

def mmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]

def mv(M, v):
    return (M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2],
            M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2],
            M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2])

def norm(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (v[0] / l, v[1] / l, v[2] / l)

def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

def basis(d):
    """Rotation matrix mapping local +Y to direction d."""
    d = norm(d)
    h = (1, 0, 0) if abs(d[0]) < 0.9 else (0, 0, 1)
    x = norm(cross(d, h))
    z = cross(x, d)
    return [[x[0], d[0], z[0]], [x[1], d[1], z[1]], [x[2], d[2], z[2]]]

def smoothstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)

# ----------------------------------------------------------------- primitives
# prim = [P, N, UV, I]
def fixwind(pr):
    P, N, UV, I = pr
    for k in range(0, len(I), 3):
        a, b, c = I[k], I[k + 1], I[k + 2]
        fn = cross(sub(P[b], P[a]), sub(P[c], P[a]))
        ns = (N[a][0] + N[b][0] + N[c][0], N[a][1] + N[b][1] + N[c][1], N[a][2] + N[b][2] + N[c][2])
        if fn[0] * ns[0] + fn[1] * ns[1] + fn[2] * ns[2] < 0:
            I[k + 1], I[k + 2] = c, b
    return pr

def xform(pr, M=None, t=(0, 0, 0), s=None):
    P, N, UV, I = pr
    if isinstance(s, (int, float)):
        s = (s, s, s)
    P2, N2 = [], []
    for p, n in zip(P, N):
        if s:
            p = (p[0] * s[0], p[1] * s[1], p[2] * s[2])
            n = norm((n[0] / s[0], n[1] / s[1], n[2] / s[2]))
        if M:
            p = mv(M, p)
            n = mv(M, n)
        P2.append((p[0] + t[0], p[1] + t[1], p[2] + t[2]))
        N2.append(n)
    return [P2, N2, list(UV), list(I)]

def flatten(pr):
    P, N, UV, I = pr
    P2, N2, U2, I2 = [], [], [], []
    for k in range(0, len(I), 3):
        a, b, c = I[k], I[k + 1], I[k + 2]
        fn = norm(cross(sub(P[b], P[a]), sub(P[c], P[a])))
        for j in (a, b, c):
            I2.append(len(P2))
            P2.append(P[j]); N2.append(fn); U2.append(UV[j])
    return [P2, N2, U2, I2]

def smooth_normals(P, I, up=True):
    N = [[0.0, 0.0, 0.0] for _ in P]
    for k in range(0, len(I), 3):
        a, b, c = I[k], I[k + 1], I[k + 2]
        fn = cross(sub(P[b], P[a]), sub(P[c], P[a]))
        if up and fn[1] < 0:
            fn = (-fn[0], -fn[1], -fn[2])
        for j in (a, b, c):
            N[j][0] += fn[0]; N[j][1] += fn[1]; N[j][2] += fn[2]
    return [norm(n) for n in N]

def box(sx, sy, sz, wood=False, uvs=3.0):
    h = (sx / 2, sy / 2, sz / 2)
    size = (sx, sy, sz)
    L = size.index(max(size))
    ou, ov = rng.random(), rng.random()
    P, N, UV, I = [], [], [], []
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for sg in (-1, 1):
            base = len(P)
            for sb, sc in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]
                p[a] = sg * h[a]; p[b] = sb * h[b]; p[c] = sc * h[c]
                n = [0, 0, 0]; n[a] = sg
                P.append(tuple(p)); N.append(tuple(n))
                if wood:
                    if c == L:
                        UV.append((p[c] + ou, p[b] * 2 + ov))
                    else:
                        UV.append((p[b] + ou, p[c] * 2 + ov))
                else:
                    UV.append((p[b] * uvs + ou, p[c] * uvs + ov))
            I += [base, base + 1, base + 2, base, base + 2, base + 3]
    return fixwind([P, N, UV, I])

def lathe(profile, segs, smooth=False):
    """Revolve profile [(r,y)...] around Y. Profile runs top->bottom along the outside."""
    segn = []
    for i in range(len(profile) - 1):
        dr = profile[i + 1][0] - profile[i][0]
        dy = profile[i + 1][1] - profile[i][1]
        l = math.hypot(dr, dy) or 1.0
        segn.append((-dy / l, dr / l))
    rings = []  # (r, y, nr, ny)
    quads = []
    if smooth:
        for i, (r, y) in enumerate(profile):
            ns = []
            if i > 0: ns.append(segn[i - 1])
            if i < len(segn): ns.append(segn[i])
            nr = sum(n[0] for n in ns); ny = sum(n[1] for n in ns)
            l = math.hypot(nr, ny) or 1.0
            rings.append((r, y, nr / l, ny / l))
        quads = [(i, i + 1) for i in range(len(profile) - 1)]
    else:
        for i in range(len(profile) - 1):
            rings.append((profile[i][0], profile[i][1], segn[i][0], segn[i][1]))
            rings.append((profile[i + 1][0], profile[i + 1][1], segn[i][0], segn[i][1]))
            quads.append((2 * i, 2 * i + 1))
    P, N, UV, I = [], [], [], []
    for ri, (r, y, nr, ny) in enumerate(rings):
        for j in range(segs):
            a = 2 * PI * j / segs
            ca, sa = math.cos(a), math.sin(a)
            P.append((r * ca, y, r * sa))
            N.append(norm((nr * ca, ny, nr * sa)))
            UV.append((j / segs, ri / len(rings)))
    for (i0, i1) in quads:
        r0, r1 = rings[i0][0], rings[i1][0]
        for j in range(segs):
            j2 = (j + 1) % segs
            a, b, c, d = i0 * segs + j, i0 * segs + j2, i1 * segs + j2, i1 * segs + j
            if r0 < 1e-9 and r1 < 1e-9:
                continue
            if r0 < 1e-9:
                I += [a, c, d]
            elif r1 < 1e-9:
                I += [a, b, d]
            else:
                I += [a, b, c, a, c, d]
    return fixwind([P, N, UV, I])

def sphere(r, segs=10, rings=6):
    return lathe([(r * math.sin(PI * i / rings), r * math.cos(PI * i / rings)) for i in range(rings + 1)], segs, True)

def dome(r, segs=8):
    return lathe([(0, 0.62 * r), (0.62 * r, 0.47 * r), (r, 0.0)], segs, True)

def cyl(r, h, segs=12):
    return lathe([(0, h / 2), (r, h / 2), (r, -h / 2), (0, -h / 2)], segs)

def coin(r=0.042, h=0.011, segs=12):
    return lathe([(0, 0.6 * h), (0.6 * r, 0.6 * h), (0.7 * r, h), (r, h), (r, 0), (0, 0)], segs)

def gem(segs=8):
    return flatten(lathe([(0, 0.38), (0.58, 0.38), (1, 0.06), (1, -0.04), (0, -0.7)], segs))

def torus(R, r, n=20, m=8, arc=2 * PI):
    P, N, UV, I = [], [], [], []
    closed = arc >= 2 * PI - 1e-6
    na = n if closed else n + 1
    for i in range(na):
        a = arc * i / n
        for j in range(m):
            b = 2 * PI * j / m
            P.append(((R + r * math.cos(b)) * math.cos(a), r * math.sin(b), (R + r * math.cos(b)) * math.sin(a)))
            N.append((math.cos(b) * math.cos(a), math.sin(b), math.cos(b) * math.sin(a)))
            UV.append((i / n * 2, j / m))
    for i in range(n):
        i2 = (i + 1) % na if closed else i + 1
        for j in range(m):
            j2 = (j + 1) % m
            a, b, c, d = i * m + j, i * m + j2, i2 * m + j2, i2 * m + j
            I += [a, b, c, a, c, d]
    return fixwind([P, N, UV, I])

def arc_slab(r0, r1, a0, a1, x0, x1, n, wood=False):
    """Curved slab around the X axis: y = r sin(a), z = r cos(a)."""
    P, N, UV, I = [], [], [], []
    ou, ov = rng.random(), rng.random()
    us = 1.0 if wood else 3.0

    def q(pts, nrm, uv):
        b = len(P)
        for p, u in zip(pts, uv):
            P.append(p); N.append(nrm if not isinstance(nrm, list) else nrm[len(P) - 1 - b]); UV.append(u)
        I.extend([b, b + 1, b + 2, b, b + 2, b + 3])

    def pt(x, r, a):
        return (x, r * math.sin(a), r * math.cos(a))

    for i in range(n):
        A, B = a0 + (a1 - a0) * i / n, a0 + (a1 - a0) * (i + 1) / n
        nA, nB = (0, math.sin(A), math.cos(A)), (0, math.sin(B), math.cos(B))
        # outer
        q([pt(x0, r1, A), pt(x1, r1, A), pt(x1, r1, B), pt(x0, r1, B)], [nA, nA, nB, nB],
          [(x0 * us + ou, A * r1 * 2 * us + ov), (x1 * us + ou, A * r1 * 2 * us + ov),
           (x1 * us + ou, B * r1 * 2 * us + ov), (x0 * us + ou, B * r1 * 2 * us + ov)])
        # inner
        mA, mB = (0, -nA[1], -nA[2]), (0, -nB[1], -nB[2])
        q([pt(x0, r0, A), pt(x1, r0, A), pt(x1, r0, B), pt(x0, r0, B)], [mA, mA, mB, mB],
          [(x0 * us + ou, A * r1 * 2 * us + ov + .3), (x1 * us + ou, A * r1 * 2 * us + ov + .3),
           (x1 * us + ou, B * r1 * 2 * us + ov + .3), (x0 * us + ou, B * r1 * 2 * us + ov + .3)])
        # sides
        for x, sg in ((x0, -1), (x1, 1)):
            pts = [pt(x, r0, A), pt(x, r1, A), pt(x, r1, B), pt(x, r0, B)]
            q(pts, (sg, 0, 0), [(p[2] * us + ou, p[1] * 2 * us + ov) for p in pts])
    for a, sg in ((a0, -1), (a1, 1)):
        nn = (0, sg * math.cos(a), -sg * math.sin(a))
        pts = [pt(x0, r0, a), pt(x1, r0, a), pt(x1, r1, a), pt(x0, r1, a)]
        q(pts, nn, [(p[0] * us + ou, math.hypot(p[1], p[2]) * 2 * us + ov) for p in pts])
    return fixwind([P, N, UV, I])

def ribbon(path, widths, mapper):
    """Flat strip in a 2D (u,v) space, mapped to 3D by mapper(u,v)->(pos,normal)."""
    P, N, UV, I = [], [], [], []
    n = len(path)
    for i in range(n):
        a = path[max(0, i - 1)]; b = path[min(n - 1, i + 1)]
        tu, tv = b[0] - a[0], b[1] - a[1]
        l = math.hypot(tu, tv) or 1.0
        pu, pv = -tv / l, tu / l
        for sg in (-1, 1):
            p, nn = mapper(path[i][0] + sg * pu * widths[i], path[i][1] + sg * pv * widths[i])
            P.append(p); N.append(nn); UV.append((0, 0))
    for i in range(n - 1):
        a = 2 * i
        I += [a, a + 1, a + 3, a, a + 3, a + 2]
    return fixwind([P, N, UV, I])

# ----------------------------------------------------------------- scene store
parts = {}  # node -> material -> [P,N,UV,I]

def add(node, mat, pr, M=None, t=(0, 0, 0), s=None):
    if M or s or t != (0, 0, 0):
        pr = xform(pr, M, t, s)
    d = parts.setdefault(node, {}).setdefault(mat, [[], [], [], []])
    base = len(d[0])
    d[0] += pr[0]; d[1] += pr[1]; d[2] += pr[2]
    d[3] += [i + base for i in pr[3]]

def rivet(node, pos, d, r=0.017, mat='iron'):
    add(node, mat, dome(r), basis(d), pos)

def plane_mapper(o, ux, vx, n, off):
    def f(u, v):
        return ((o[0] + ux[0] * u + vx[0] * v + n[0] * off,
                 o[1] + ux[1] * u + vx[1] * v + n[1] * off,
                 o[2] + ux[2] * u + vx[2] * v + n[2] * off), n)
    return f

def frond(node, mapper, u0, v0, L, w0, lean=0.0, ph=0.0, d=1, n=8):
    path, wid = [], []
    for i in range(n):
        s = i / (n - 1)
        path.append((u0 + lean * s * L + 0.018 * math.sin(s * 5 + ph) * s, v0 + d * L * s))
        wid.append(w0 * (1 - s) ** 0.6 + 0.002)
    add(node, 'algae', ribbon(path, wid, mapper))

def tuft(node, mapper, u0, v0, scale=1.0, seed=0):
    r = random.Random(seed)
    for k, (du, L, lean) in enumerate(((-0.03, 0.14, -0.25), (0.0, 0.22, 0.05), (0.035, 0.16, 0.3))):
        frond(node, mapper, u0 + du * scale, v0, L * scale * r.uniform(0.85, 1.15), 0.02 * scale, lean, r.uniform(0, 6))
    path = [(u0 - 0.06 * scale, v0), (u0, v0), (u0 + 0.06 * scale, v0)]
    add(node, 'algae', ribbon(path, [0.004, 0.02 * scale, 0.004], mapper))

def drip(node, mapper, u0, v0, width=0.14, seed=0):
    r = random.Random(seed)
    n = 7
    path = [(u0 + width * i / (n - 1), v0 + 0.006 * math.sin(i * 1.7)) for i in range(n)]
    wid = [0.012 + 0.028 * math.sin(PI * i / (n - 1)) for i in range(n)]
    add(node, 'algae', ribbon(path, wid, mapper))
    for k in range(3):
        frond(node, mapper, u0 + width * (0.22 + 0.28 * k), v0, r.uniform(0.07, 0.22), 0.02, 0, r.uniform(0, 6), d=-1)

# ----------------------------------------------------------------- dimensions
W, D, H = 1.0, 0.62, 0.50
Y0 = 0.05
YT = Y0 + H            # 0.55
T = 0.04
E = 0.014              # iron band proud distance
RIM = 0.012            # iron rim on top of walls
HX, HZ = W / 2, D / 2

# ----------------------------------------------------------------- sand
SRX, SRZ = 0.92, 0.74

def sand_outline(th):
    return 1 + 0.09 * math.sin(3 * th + 1.0) + 0.05 * math.sin(5 * th + 2.5)

def sand_height(x, z):
    th = math.atan2(z / SRZ, x / SRX)
    rho = math.hypot(x / SRX, z / SRZ) / sand_outline(th)
    if rho >= 1:
        return 0.0
    f = 1 - rho ** 4
    return (0.08 + 0.008 * math.sin(x * 9 + 1) * math.cos(z * 11) + 0.004 * math.sin(x * 23 + z * 17)) * f

def build_sand():
    P, UV, I = [(0, sand_height(0, 0), 0)], [(0, 0)], []
    rings, segs = 14, 56
    for i in range(1, rings + 1):
        f = (i / rings) ** 0.8
        for j in range(segs):
            th = 2 * PI * j / segs
            o = sand_outline(th) * f
            x, z = SRX * o * math.cos(th), SRZ * o * math.sin(th)
            y = sand_height(x, z) if i < rings else 0.0
            P.append((x, y, z)); UV.append((x * 1.5, z * 1.5))
    for j in range(segs):
        I += [0, 1 + j, 1 + (j + 1) % segs]
    for i in range(rings - 1):
        for j in range(segs):
            a = 1 + i * segs + j; b = 1 + i * segs + (j + 1) % segs
            c = b + segs; d = a + segs
            I += [a, b, c, a, c, d]
    N = smooth_normals(P, I)
    add('Sand', 'sand', fixwind([P, N, UV, I]))
    # a few pebbles
    r = random.Random(5)
    for k in range(7):
        a = r.uniform(0, 2 * PI); d = r.uniform(0.75, 0.9)
        x, z = SRX * d * math.cos(a), SRZ * d * math.sin(a)
        add('Sand', 'pebble', sphere(1, 8, 4), None, (x, sand_height(x, z), z),
            (r.uniform(.012, .022), r.uniform(.006, .01), r.uniform(.012, .02)))

# ----------------------------------------------------------------- chest body
def build_body():
    nd = 'ChestBody'
    ph = H / 3
    # wooden planks
    for k in range(3):
        y = Y0 + ph * (k + 0.5)
        for sg in (-1, 1):
            add(nd, 'wood', box(W - 0.01, ph - 0.012, T, True), None, (0, y, sg * (HZ - T / 2 + rng.uniform(-0.004, 0.003))))
            add(nd, 'wood', box(T, ph - 0.012, D - 2 * T + 0.01, True), None, (sg * (HX - T / 2 + rng.uniform(-0.004, 0.003)), y, 0))
    # dark backing behind plank gaps, floor
    add(nd, 'dark', box(W - 0.03, H - 0.01, D - 0.03), None, (0, Y0 + H / 2 - 0.02, 0))
    add(nd, 'wood', box(W - 0.01, 0.05, D - 0.01, True), None, (0, 0.035, 0))
    # iron horizontal bands (top and bottom) and top rim
    for (yc, hh) in ((YT - 0.035, 0.07), (0.07, 0.10)):
        for sg in (-1, 1):
            add(nd, 'iron', box(W + 2 * E, hh, E), None, (0, yc, sg * (HZ + E / 2)))
            add(nd, 'iron', box(E, hh, D + 2 * E), None, (sg * (HX + E / 2), yc, 0))
    for sg in (-1, 1):
        add(nd, 'iron', box(W + 2 * E, RIM, T + E), None, (0, YT + RIM / 2, sg * (HZ - T / 2 + E / 2)))
        add(nd, 'iron', box(T + E, RIM, D - 2 * T), None, (sg * (HX - T / 2 + E / 2), YT + RIM / 2, 0))
    # iron corner verticals
    e2 = 0.011
    vw = 0.075
    for sx in (-1, 1):
        for sz in (-1, 1):
            add(nd, 'iron', box(vw, H - 0.02, e2), None, (sx * (HX - vw / 2 + e2), Y0 + H / 2, sz * (HZ + e2 / 2)))
            add(nd, 'iron', box(e2, H - 0.02, vw), None, (sx * (HX + e2 / 2), Y0 + H / 2, sz * (HZ - vw / 2 + e2)))
            for y in (0.19, 0.27, 0.35, 0.43):
                rivet(nd, (sx * (HX - 0.03), y, sz * (HZ + E)), (0, 0, sz))
                rivet(nd, (sx * (HX + E), y, sz * (HZ - 0.03)), (sx, 0, 0))
    # brass straps front and back
    SX = 0.23
    for sx in (-1, 1):
        for sz in (-1, 1):
            add(nd, 'brass', box(0.08, H + 0.012, 0.022), None, (sx * SX, Y0 + H / 2 + 0.006, sz * (HZ + 0.011)))
            for y in (0.10, 0.21, 0.32, 0.43, 0.52):
                rivet(nd, (sx * SX, y, sz * (HZ + 0.022)), (0, 0, sz), 0.016)
        # strap top cap over the rim
        for sz in (-1, 1):
            add(nd, 'brass', box(0.08, 0.008, T + 0.022), None, (sx * SX, YT + RIM + 0.002, sz * (HZ - T / 2 + 0.011)))
    # rivets along top band (front/back) and sides
    for sz in (-1, 1):
        for x in (-0.11, 0.11):
            if sz == 1 and abs(x) < 0.09:
                continue
            rivet(nd, (x, YT - 0.035, sz * (HZ + E)), (0, 0, sz), 0.014)
        for x in (-0.34, -0.11, 0.11, 0.34):
            rivet(nd, (x, 0.085, sz * (HZ + E)), (0, 0, sz), 0.014)
    for sx in (-1, 1):
        for z in (-0.1, 0.1):
            rivet(nd, (sx * (HX + E), YT - 0.035, z), (sx, 0, 0), 0.014)
            rivet(nd, (sx * (HX + E), 0.085, z), (sx, 0, 0), 0.014)
    # brass corner brackets
    bt, bl = 0.024, 0.125
    for sx in (-1, 1):
        for sz in (-1, 1):
            for (ya, yb) in ((YT - 0.085, YT + RIM + 0.004), (0.03, 0.125)):
                yc, hh = (ya + yb) / 2, yb - ya
                add(nd, 'brass', box(bl + bt, hh, bt), None, (sx * (HX - bl / 2 + bt / 2), yc, sz * (HZ + bt / 2)))
                add(nd, 'brass', box(bt, hh, bl), None, (sx * (HX + bt / 2), yc, sz * (HZ - bl / 2)))
                rivet(nd, (sx * (HX - 0.05), yc - 0.003, sz * (HZ + bt)), (0, 0, sz), 0.02)
                rivet(nd, (sx * (HX + bt), yc - 0.003, sz * (HZ - 0.06)), (sx, 0, 0), 0.02)
            # top cap of bracket
            add(nd, 'brass', box(bl + bt, 0.006, T + bt), None, (sx * (HX - bl / 2 + bt / 2), YT + RIM + 0.004, sz * (HZ - T / 2 + bt / 2)))
            add(nd, 'brass', box(T + bt, 0.006, bl), None, (sx * (HX - T / 2 + bt / 2), YT + RIM + 0.004, sz * (HZ - bl / 2)))
    # padlock plate, staple, padlock
    zf = HZ + E
    add(nd, 'brass', box(0.16, 0.14, 0.022), None, (0, 0.475, zf + 0.008))
    for sx in (-1, 1):
        rivet(nd, (sx * 0.058, 0.525, zf + 0.019), (0, 0, 1), 0.011)
    add(nd, 'iron', torus(0.03, 0.011, 16, 8), rot_z(PI / 2), (0, 0.468, zf + 0.04))
    pz = zf + 0.05
    Mp = rot_z(0.07)
    def padd(mat, pr, M=None, t=(0, 0, 0), s=None):
        pr = xform(pr, M, t, s)
        add(nd, mat, pr, Mp, (0.0, 0.425, pz))   # padlock local origin = shackle centre
    padd('iron', torus(0.052, 0.015, 20, 8), rot_x(PI / 2))
    padd('padlock', box(0.19, 0.10, 0.07), None, (0, -0.08, 0))
    padd('padlock', cyl(0.095, 0.07, 20), rot_x(PI / 2), (0, -0.13, 0), (1, 1, 0.55))
    padd('black', cyl(0.019, 0.01, 12), rot_x(PI / 2), (0, -0.10, 0.032))
    padd('black', box(0.016, 0.045, 0.01), None, (0, -0.125, 0.032))
    for sx in (-1, 1):
        padd('iron', dome(0.011), basis((0, 0, 1)), (sx * 0.075, -0.045, 0.035))
    # ring handles
    for sx in (-1, 1):
        xo = sx * (HX + E)
        add(nd, 'iron', box(0.014, 0.075, 0.13), None, (xo + sx * 0.005, 0.40, 0))
        add(nd, 'iron', cyl(0.021, 0.075, 10), rot_x(PI / 2), (xo + sx * 0.026, 0.40, 0))
        for z in (-0.05, 0.05):
            rivet(nd, (xo + sx * 0.012, 0.40, z), (sx, 0, 0), 0.01)
        add(nd, 'iron', torus(0.085, 0.016, 24, 8), mmul(rot_z(sx * 0.12), rot_z(PI / 2)), (xo + sx * 0.04, 0.40 - 0.08, 0))
    # barnacles
    for (x, y, r) in ((-0.375, 0.42, 0.03), (-0.335, 0.385, 0.026), (-0.38, 0.365, 0.024)):
        barnacle(nd, (x, y, HZ), (0, 0, 1), r)
    barnacle(nd, (HX, 0.2, -0.17), (1, 0, 0), 0.026)
    barnacle(nd, (HX, 0.165, -0.135), (1, 0, 0), 0.02)
    # algae
    mf = plane_mapper((0, 0, HZ), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.005)
    mfo = plane_mapper((0, 0, HZ), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.018)
    tuft(nd, mf, -0.37, 0.125, 1.0, 1)
    drip(nd, mfo, 0.30, YT - 0.03, 0.13, 2)
    tuft(nd, mf, 0.36, 0.125, 0.6, 7)
    for sx in (-1, 1):
        ms = plane_mapper((sx * HX, 0, 0), (0, 0, -sx), (0, 1, 0), (sx, 0, 0), 0.005)
        mso = plane_mapper((sx * HX, 0, 0), (0, 0, -sx), (0, 1, 0), (sx, 0, 0), 0.018)
        drip(nd, mso, -0.2 if sx > 0 else 0.03, YT - 0.03, 0.12, 3 + sx)
        tuft(nd, ms, 0.17 * sx, 0.125, 0.7, 5 + sx)
    mb = plane_mapper((0, 0, -HZ), (-1, 0, 0), (0, 1, 0), (0, 0, -1), 0.005)
    tuft(nd, mb, 0.05, 0.125, 1.0, 9)

def barnacle(node, pos, d, r):
    pr = lathe([(0.28, 0.25), (0.36, 0.85), (0.55, 0.8), (1.0, 0.0)], 9)
    add(node, 'barnacle', pr, basis(d), pos, r)
    add(node, 'black', cyl(0.3, 0.1, 9), basis(d), (pos[0] + d[0] * r * 0.3, pos[1] + d[1] * r * 0.3, pos[2] + d[2] * r * 0.3), r)

# ----------------------------------------------------------------- lid (local: hinge at origin, z 0..D)
LR = D / 2          # lid outer radius
LID_Y = YT + RIM

def build_lid():
    nd = 'Lid'
    c = (0, 0, HZ)   # arc centre in lid space

    def arc(mat, r0, r1, a0, a1, x0, x1, n, wood=False):
        add(nd, mat, arc_slab(r0, r1, a0, a1, x0, x1, n, wood), None, c)

    def radial(x, a, r):
        return (x, r * math.sin(a), HZ + r * math.cos(a)), (0, math.sin(a), math.cos(a))

    # curved planks
    npl = 6
    for k in range(npl):
        a0 = PI * k / npl + 0.014
        a1 = PI * (k + 1) / npl - 0.014
        j = rng.uniform(-0.004, 0.003)
        arc('wood', LR - 0.04 + j, LR - 0.004 + j, a0, a1, -HX + 0.03, HX - 0.03, 4, True)
    arc('dark', LR - 0.05, LR - 0.02, 0.0, PI, -HX + 0.035, HX - 0.035, 12)
    for sx in (-1, 1):
        xa, xb = sorted((sx * (HX - 0.045), sx * (HX - 0.01)))
        arc('wood', 0.002, LR - 0.02, 0, PI, xa, xb, 16, True)
        # plank grooves on the end cap
        for (yy, hw) in ((0.085, 0.225), (0.17, 0.18)):
            add(nd, 'dark', box(0.004, 0.006, 2 * hw), None, (sx * (HX - 0.009), yy, HZ))
        # iron arch + bottom bar
        xa, xb = sorted((sx * (HX - 0.05), sx * (HX + E)))
        arc('iron', LR - 0.085, LR + E, 0, PI, xa, xb, 18)
        add(nd, 'iron', box(xb - xa, 0.065, D - 0.1), None, ((xa + xb) / 2, 0.0325, HZ))
        for k in range(7):
            a = PI * (k + 0.5) / 7
            p, n = radial(sx * (HX - 0.018), a, LR + E)
            rivet(nd, p, n, 0.016)
            p, n = radial(sx * (HX + E), a, LR - 0.035)
            rivet(nd, p, (sx, 0, 0), 0.016)
        for z in (HZ - 0.1, HZ + 0.1):
            rivet(nd, (sx * (HX + E), 0.032, z), (sx, 0, 0), 0.014)
    # front and back lip bands
    for (zc, sz) in ((D - 0.012, 1), (0.012, -1)):
        add(nd, 'iron', box(W + 2 * E - 0.002, 0.065, 0.024 + 2 * E), None, (0, 0.0325, zc + sz * E * 0.5))
        for x in (-0.36, -0.1, 0.1, 0.36):
            if sz == 1 and abs(x) < 0.12:
                continue
            rivet(nd, (x, 0.034, zc + sz * (0.012 + 1.5 * E)), (0, 0, sz), 0.014)
    zfront = D + E * 2 - 0.002
    # brass straps over the lid
    SX = 0.23
    for sx in (-1, 1):
        arc('brass', LR - 0.01, LR + 0.022, 0, PI, sx * SX - 0.04, sx * SX + 0.04, 14)
        add(nd, 'brass', box(0.08, 0.07, 0.01), None, (sx * SX, 0.035, zfront + 0.004))
        add(nd, 'brass', box(0.08, 0.07, 0.01), None, (sx * SX, 0.035, -(E * 2 - 0.002) - 0.004))
        for k in range(6):
            a = PI * (k + 0.5) / 6
            p, n = radial(sx * SX, a, LR + 0.022)
            rivet(nd, p, n, 0.016)
        rivet(nd, (sx * SX, 0.03, zfront + 0.009), (0, 0, 1), 0.015)
    # brass corner brackets
    bt, bl = 0.024, 0.125
    for sx in (-1, 1):
        for (zo, sz) in ((zfront, 1), (-(E * 2 - 0.002), -1)):
            add(nd, 'brass', box(bl + bt, 0.085, bt * 0.6), None, (sx * (HX - bl / 2 + bt / 2), 0.0425, zo + sz * bt * 0.3))
            zc = zo - sz * (bl / 2 - bt * 0.6)
            add(nd, 'brass', box(bt, 0.085, bl), None, (sx * (HX + bt / 2), 0.0425, zc))
            add(nd, 'brass', box(bl + bt, 0.01, 0.06), None, (sx * (HX - bl / 2 + bt / 2), 0.088, zo - sz * 0.022))
            rivet(nd, (sx * (HX - 0.05), 0.042, zo + sz * bt * 0.6), (0, 0, sz), 0.02)
            rivet(nd, (sx * (HX + bt), 0.042, zc), (sx, 0, 0), 0.02)
    # hasp
    add(nd, 'brass', box(0.17, 0.075, 0.016), None, (0, 0.04, zfront + 0.008))
    for sx in (-1, 1):
        rivet(nd, (sx * 0.06, 0.055, zfront + 0.016), (0, 0, 1), 0.011)
    add(nd, 'iron', cyl(0.016, 0.13, 10), rot_z(PI / 2), (0, 0.005, zfront + 0.022))
    add(nd, 'steel', box(0.08, 0.135, 0.012), None, (0, -0.062, zfront + 0.022))
    add(nd, 'steel', cyl(0.04, 0.012, 16), rot_x(PI / 2), (0, -0.13, zfront + 0.022))
    add(nd, 'black', cyl(0.013, 0.014, 10), rot_x(PI / 2), (0, -0.1, zfront + 0.022))
    add(nd, 'black', box(0.011, 0.04, 0.014), None, (0, -0.122, zfront + 0.022))
    # barnacles on top
    for (x, a, r) in ((0.34, 1.75, 0.03), (0.385, 1.6, 0.024), (0.33, 1.52, 0.022)):
        p, n = radial(x, a, LR - 0.004)
        barnacle(nd, p, n, r)
    # algae on the lid surface
    def lm(u, v):
        a = v / LR
        return radial(u, a, LR + 0.004)
    tuft(nd, lm, -0.36, 0.08, 0.9, 11)
    tuft(nd, lm, 0.37, 0.085, 0.6, 12)
    for k in range(5):  # mossy smear
        frond(nd, lm, 0.33 + 0.02 * k, 0.1, 0.1 + 0.03 * (k % 3), 0.012, 0.1 * (k - 2), k)
    for sx in (-1, 1):
        ms = plane_mapper((sx * (HX - 0.01), 0, HZ), (0, 0, -sx), (0, 1, 0), (sx, 0, 0), 0.004)
        tuft(nd, ms, -0.08 * sx, 0.065, 0.75, 20 + sx)

# ----------------------------------------------------------------- treasure
def heap(x, z):
    fx = max(0.0, 1 - (x / 0.47) ** 2)
    fz = max(0.0, 1 - (z / 0.28) ** 2)
    return 0.515 + 0.12 * fx * fz + 0.01 * math.sin(x * 14) * math.cos(z * 17)

def build_treasure():
    nd = 'Treasure'
    r = random.Random(77)
    # heap surface
    nx, nz = 18, 12
    P, UV, I = [], [], []
    for i in range(nx + 1):
        for j in range(nz + 1):
            x = -0.46 + 0.92 * i / nx; z = -0.27 + 0.54 * j / nz
            P.append((x, heap(x, z), z)); UV.append((x, z))
    for i in range(nx):
        for j in range(nz):
            a = i * (nz + 1) + j; b = a + 1; c = a + nz + 2; d = a + nz + 1
            I += [a, b, c, a, c, d]
    add(nd, 'heap', fixwind([P, smooth_normals(P, I), UV, I]))
    # coins
    for k in range(125):
        x = r.uniform(-0.42, 0.42); z = r.uniform(-0.235, 0.235)
        tilt = r.uniform(0, 0.5); az = r.uniform(0, 2 * PI)
        d = (math.sin(tilt) * math.cos(az), math.cos(tilt), math.sin(tilt) * math.sin(az))
        add(nd, 'gold', coin(), basis(d), (x, heap(x, z) + r.uniform(0.0, 0.016), z))
    for (x, z, ax) in ((-0.02, -0.14, 0.3), (0.16, -0.05, 1.2), (-0.2, 0.12, 2.0)):  # standing coins
        d = (math.cos(ax), 0.25, math.sin(ax))
        add(nd, 'gold', coin(), basis(d), (x, heap(x, z) + 0.035, z))
    # gems
    gems = [('gem_red', 0.03, 0.03, 0.075, 8, 0.5, 0.4), ('gem_green', -0.1, 0.17, 0.058, 6, 0.6, 2.0),
            ('gem_blue', 0.3, 0.13, 0.055, 8, 0.6, 1.0), ('gem_red', -0.36, 0.1, 0.055, 8, 0.7, 2.6),
            ('gem_green', 0.13, -0.12, 0.055, 6, 0.5, 4.0), ('gem_blue', -0.14, -0.1, 0.05, 8, 0.6, 5.0),
            ('gem_red', 0.4, -0.03, 0.05, 8, 0.7, 0.0), ('gem_green', -0.4, -0.15, 0.04, 6, 0.6, 3.0),
            ('gem_blue', 0.18, 0.2, 0.035, 8, 0.4, 1.5)]
    for (m, x, z, rad, sg, tilt, az) in gems:
        d = (math.sin(tilt) * math.cos(az), math.cos(tilt), math.sin(tilt) * math.sin(az))
        add(nd, m, gem(sg), mmul(basis(d), rot_y(az)), (x, heap(x, z) + rad * 0.45, z), (rad * 1.25, rad, rad))
    # goblets
    prof = [(0, 0.105), (0.04, 0.11), (0.068, 0.135), (0.078, 0.2), (0.086, 0.2), (0.089, 0.16), (0.078, 0.115),
            (0.048, 0.088), (0.02, 0.078), (0.016, 0.045), (0.028, 0.022), (0.06, 0.008), (0.06, 0.0), (0, 0)]
    for (pos, M) in (((-0.28, 0.505, -0.1), mmul(rot_y(-0.5), rot_z(0.75))),
                     ((0.3, 0.50, -0.08), mmul(rot_y(0.6), rot_z(-0.85)))):
        def gadd(mat, pr, M2=None, t=(0, 0, 0), s=None):
            add(nd, mat, xform(pr, M2, t, s), M, pos)
        gadd('goblet', lathe(prof, 18, True))
        gadd('pearl', torus(0.079, 0.006, 18, 6), None, (0, 0.118, 0))
        for k in range(7):
            a = 2 * PI * k / 7
            gadd('gem_green' if k % 2 == 0 else 'gem_pink', sphere(0.016, 8, 5), None,
                 (0.084 * math.cos(a), 0.16, 0.084 * math.sin(a)))
            gadd('gold', torus(0.018, 0.004, 10, 5), basis((math.cos(a), 0, math.sin(a))),
                 (0.088 * math.cos(a), 0.16, 0.088 * math.sin(a)))
    # pearl strands
    pr_ = 0.015
    def strand(pts):
        for p in pts:
            add(nd, 'pearl', sphere(pr_, 9, 6), None, p)
    pts = []
    cx, zr = -0.325, HZ + 0.036
    for k in range(13):       # hanging over the front
        a = PI * (k + 0.5) / 13
        pts.append((cx - 0.085 * math.cos(a), 0.585 - 0.15 * math.sin(a) ** 0.8, zr))
    for k in range(19):       # lying on the rim and the heap
        a = PI * (k + 0.5) / 19
        x = cx + 0.085 * math.cos(a); z = zr - 0.24 * math.sin(a)
        y = heap(x, z) + pr_ + 0.012 if z < HZ - T else YT + RIM + pr_
        pts.append((x, max(y, 0.0), z))
    strand(pts)
    pts = []
    for k in range(26):       # loop lying on the heap
        a = 2 * PI * k / 26
        x = 0.2 + 0.13 * math.cos(a); z = 0.11 + 0.1 * math.sin(a)
        pts.append((x, heap(x, z) + pr_ + 0.014, z))
    strand(pts)
    # spilled coins on the sand
    nd = 'SpilledCoins'
    for (x, z) in ((-0.27, 0.5), (0.12, 0.53), (0.33, 0.56), (-0.7, 0.2), (0.74, 0.18), (-0.5, 0.52), (0.68, -0.25), (-0.66, -0.3)):
        tilt = r.uniform(0.05, 0.3); az = r.uniform(0, 2 * PI)
        d = (math.sin(tilt) * math.cos(az), math.cos(tilt), math.sin(tilt) * math.sin(az))
        add(nd, 'gold', coin(0.05, 0.013, 14), basis(d), (x, sand_height(x, z) + 0.004, z))

# ----------------------------------------------------------------- textures
def _hash(ix, iy, seed):
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    return ((n ^ (n >> 16)) & 0xffff) / 65535.0

def vnoise(x, y, px, py, seed):
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy)
    a = _hash(ix % px, iy % py, seed); b = _hash((ix + 1) % px, iy % py, seed)
    c = _hash(ix % px, (iy + 1) % py, seed); d = _hash((ix + 1) % px, (iy + 1) % py, seed)
    return (a + (b - a) * fx) * (1 - fy) + (c + (d - c) * fx) * fy

def png(w, h, fn):
    raw = bytearray()
    for j in range(h):
        raw.append(0)
        for i in range(w):
            c = fn(i / w, j / h)
            raw += bytes(max(0, min(255, int(v * 255 + 0.5))) for v in c)
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b''))

def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))

def tex_wood(u, v):
    g = 0.55 * vnoise(u * 10, v * 40, 10, 40, 1) + 0.45 * vnoise(u * 24, v * 96, 24, 96, 2)
    lo = vnoise(u * 4, v * 4, 4, 4, 3)
    c = mix((0.10, 0.14, 0.15), (0.27, 0.33, 0.32), smoothstep(0.2, 0.8, g))
    c = mix(c, (0.20, 0.27, 0.30), 0.3 * lo)
    m = smoothstep(0.62, 0.9, 0.7 * vnoise(u * 5, v * 5, 5, 5, 4) + 0.3 * vnoise(u * 16, v * 16, 16, 16, 5))
    return mix(c, (0.22, 0.32, 0.10), 0.7 * m)

def tex_blot(c1, c2, seed, lo=0.5, hi=0.72):
    def f(u, v):
        n = 0.65 * vnoise(u * 6, v * 6, 6, 6, seed) + 0.35 * vnoise(u * 18, v * 18, 18, 18, seed + 1)
        fine = vnoise(u * 48, v * 48, 48, 48, seed + 2)
        c = mix(c1, c2, smoothstep(lo, hi, n))
        k = 0.88 + 0.24 * fine
        return (c[0] * k, c[1] * k, c[2] * k)
    return f

def tex_sand(u, v):
    n = vnoise(u * 64, v * 64, 64, 64, 9); lo = vnoise(u * 6, v * 6, 6, 6, 10)
    k = 0.86 + 0.2 * n + 0.08 * lo
    return (0.86 * k, 0.74 * k, 0.53 * k)

TEXTURES = [
    ('wood', 256, tex_wood),
    ('iron', 128, tex_blot((0.46, 0.47, 0.50), (0.50, 0.33, 0.22), 20, 0.52, 0.75)),
    ('brass', 128, tex_blot((0.72, 0.52, 0.2), (0.42, 0.36, 0.18), 30, 0.5, 0.8)),
    ('sand', 128, tex_sand),
]

# name: (rgb, metallic, roughness, texture index or None, emissive, doubleSided)
MATERIALS = {
    'wood': ((1, 1, 1), 0.0, 0.85, 0, None, False),
    'dark': ((0.07, 0.08, 0.08), 0.0, 0.95, None, None, False),
    'iron': ((1, 1, 1), 0.55, 0.6, 1, None, False),
    'steel': ((0.62, 0.63, 0.66), 0.6, 0.5, None, None, False),
    'padlock': ((0.85, 0.82, 0.8), 0.55, 0.6, 1, None, False),
    'brass': ((1, 1, 1), 0.65, 0.45, 2, None, False),
    'sand': ((1, 1, 1), 0.0, 0.95, 3, None, False),
    'pebble': ((0.62, 0.6, 0.55), 0.0, 0.8, None, None, False),
    'gold': ((1.0, 0.60, 0.07), 0.55, 0.35, None, (0.05, 0.025, 0.0), False),
    'heap': ((0.5, 0.3, 0.04), 0.5, 0.5, None, None, False),
    'goblet': ((0.8, 0.5, 0.2), 0.6, 0.4, None, None, True),
    'pearl': ((0.96, 0.91, 0.84), 0.0, 0.25, None, None, False),
    'gem_red': ((0.75, 0.01, 0.06), 0.1, 0.22, None, (0.08, 0.0, 0.005), False),
    'gem_green': ((0.02, 0.5, 0.06), 0.1, 0.22, None, (0.0, 0.06, 0.005), False),
    'gem_blue': ((0.03, 0.1, 0.8), 0.1, 0.22, None, (0.0, 0.01, 0.09), False),
    'gem_pink': ((0.75, 0.03, 0.45), 0.1, 0.2, None, (0.06, 0.0, 0.04), False),
    'algae': ((0.2, 0.33, 0.05), 0.0, 0.8, None, None, True),
    'barnacle': ((0.82, 0.77, 0.68), 0.0, 0.9, None, None, False),
    'black': ((0.02, 0.02, 0.02), 0.0, 0.9, None, None, False),
}

# ----------------------------------------------------------------- glb writer
def write_glb(path):
    buf = bytearray()
    views, accessors, meshes, nodes = [], [], [], []

    def view(data, target=None):
        while len(buf) % 4:
            buf.append(0)
        v = {'buffer': 0, 'byteOffset': len(buf), 'byteLength': len(data)}
        if target:
            v['target'] = target
        buf.extend(data)
        views.append(v)
        return len(views) - 1

    def accessor(data, ctype, count, typ, target, mn=None, mx=None):
        a = {'bufferView': view(data, target), 'componentType': ctype, 'count': count, 'type': typ}
        if mn is not None:
            a['min'] = mn; a['max'] = mx
        accessors.append(a)
        return len(accessors) - 1

    matnames = list(MATERIALS)
    used = []
    node_tf = {
        'Sand': {}, 'ChestBody': {}, 'Treasure': {}, 'SpilledCoins': {},
        'Lid': {'translation': [0.0, LID_Y, -HZ],
                'rotation': [math.sin(-PI / 8), 0.0, 0.0, math.cos(-PI / 8)]},
    }
    tris = 0
    for name in ('Sand', 'ChestBody', 'Lid', 'Treasure', 'SpilledCoins'):
        prims = []
        for mat, (P, N, UV, I) in parts[name].items():
            f32 = struct.Struct('<3f')
            pos = b''.join(f32.pack(*p) for p in P)
            # min/max from the float32-rounded values
            fl = struct.unpack('<%df' % (3 * len(P)), pos)
            mn = [min(fl[k::3]) for k in range(3)]; mx = [max(fl[k::3]) for k in range(3)]
            ap = accessor(pos, 5126, len(P), 'VEC3', 34962, mn, mx)
            an = accessor(b''.join(f32.pack(*norm(n)) for n in N), 5126, len(N), 'VEC3', 34962)
            au = accessor(b''.join(struct.pack('<2f', *u) for u in UV), 5126, len(UV), 'VEC2', 34962)
            if len(P) < 65535:
                ai = accessor(struct.pack('<%dH' % len(I), *I), 5123, len(I), 'SCALAR', 34963)
            else:
                ai = accessor(struct.pack('<%dI' % len(I), *I), 5125, len(I), 'SCALAR', 34963)
            if mat not in used:
                used.append(mat)
            prims.append({'attributes': {'POSITION': ap, 'NORMAL': an, 'TEXCOORD_0': au},
                          'indices': ai, 'material': used.index(mat), 'mode': 4})
            tris += len(I) // 3
        meshes.append({'name': name + 'Mesh', 'primitives': prims})
        nd = {'name': name, 'mesh': len(meshes) - 1}
        nd.update(node_tf[name])
        nodes.append(nd)
    nodes.append({'name': 'TreasureChest', 'children': list(range(len(nodes)))})

    images, textures = [], []
    for (tname, size, fn) in TEXTURES:
        images.append({'name': tname, 'mimeType': 'image/png', 'bufferView': view(png(size, size, fn))})
        textures.append({'sampler': 0, 'source': len(images) - 1})
    mats = []
    for m in used:
        col, met, rough, tex, emi, ds = MATERIALS[m]
        pbr = {'baseColorFactor': [col[0], col[1], col[2], 1.0], 'metallicFactor': met, 'roughnessFactor': rough}
        if tex is not None:
            pbr['baseColorTexture'] = {'index': tex}
        d = {'name': m, 'pbrMetallicRoughness': pbr}
        if emi:
            d['emissiveFactor'] = list(emi)
        if ds:
            d['doubleSided'] = True
        mats.append(d)
    while len(buf) % 4:
        buf.append(0)
    gltf = {
        'asset': {'version': '2.0', 'generator': 'chest.py (pure python)'},
        'scene': 0, 'scenes': [{'name': 'Scene', 'nodes': [len(nodes) - 1]}],
        'nodes': nodes, 'meshes': meshes, 'materials': mats,
        'textures': textures, 'images': images,
        'samplers': [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}],
        'accessors': accessors, 'bufferViews': views, 'buffers': [{'byteLength': len(buf)}],
    }
    js = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    js += b' ' * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(buf)
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, total))
        f.write(struct.pack('<I4s', len(js), b'JSON')); f.write(js)
        f.write(struct.pack('<I4s', len(buf), b'BIN\x00')); f.write(bytes(buf))
    return tris, total

if __name__ == '__main__':
    build_sand()
    build_body()
    build_lid()
    build_treasure()
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'chest.glb')
    tris, size = write_glb(out)
    print('wrote %s: %d triangles, %d bytes' % (out, tris, size))
