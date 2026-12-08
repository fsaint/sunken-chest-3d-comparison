#!/usr/bin/env python3
"""Sunken pirate treasure chest -> chest.glb

Pure Python 3 standard library: all geometry, procedural PNG textures and the
binary glTF 2.0 container are generated here.  Deterministic (fixed seeds).

Conventions: metres, +Y up, chest front (padlock) faces +Z, origin at the
bottom centre of the sand mound.  The lid is a separate node "Lid" whose
translation lies on the hinge axis and whose rotation opens it by 45 deg.
"""
import json
import math
import os
import random
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_GLB = os.path.join(HERE, "chest.glb")
PI = math.pi

# --------------------------------------------------------------------------
# small vector / matrix helpers
# --------------------------------------------------------------------------


def v_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def v_len(a):
    return math.sqrt(v_dot(a, a))


def v_norm(a):
    l = v_len(a)
    if l < 1e-15:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


def v_lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


I3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def m_apply(M, v):
    return (M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2],
            M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2],
            M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2])


def m_mul(A, B):
    return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return ((1, 0, 0), (0, c, -s), (0, s, c))


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, 0, s), (0, 1, 0), (-s, 0, c))


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0), (s, c, 0), (0, 0, 1))


def frame_y(n, ref=None):
    """Rotation whose local +Y maps to n."""
    Y = v_norm(n)
    if ref is None:
        ref = (0.0, 0.0, 1.0) if abs(Y[2]) < 0.9 else (1.0, 0.0, 0.0)
    X = v_norm(v_cross(Y, ref))
    Z = v_cross(X, Y)
    return ((X[0], Y[0], Z[0]), (X[1], Y[1], Z[1]), (X[2], Y[2], Z[2]))


def smoothstep(a, b, x):
    t = (x - a) / (b - a)
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return t * t * (3 - 2 * t)


def clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def newell(pts):
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return v_norm((nx, ny, nz))


def centroid(pts):
    n = float(len(pts))
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


def sort_poly(pts, hint):
    c = centroid(pts)
    hn = v_norm(hint)
    u = v_norm(v_sub(pts[0], c))
    w = v_cross(hn, u)
    return sorted(pts, key=lambda p: math.atan2(v_dot(v_sub(p, c), w), v_dot(v_sub(p, c), u)))


# --------------------------------------------------------------------------
# geometry container
# --------------------------------------------------------------------------


class Part:
    """Triangle soup with per-vertex normals.  Triangle winding is chosen
    automatically so that it agrees with the supplied vertex normals."""

    def __init__(self):
        self.p = []
        self.n = []
        self.t = []

    def v(self, p, n):
        self.p.append(tuple(p))
        self.n.append(v_norm(n))
        return len(self.p) - 1

    def tri(self, a, b, c):
        pa, pb, pc = self.p[a], self.p[b], self.p[c]
        fn = v_cross(v_sub(pb, pa), v_sub(pc, pa))
        if v_len(fn) < 1e-13:
            return
        vn = v_add(v_add(self.n[a], self.n[b]), self.n[c])
        if v_dot(fn, vn) < 0:
            self.t.append((a, c, b))
        else:
            self.t.append((a, b, c))

    def quad(self, a, b, c, d):
        self.tri(a, b, c)
        self.tri(a, c, d)

    def poly(self, pts, hint=None):
        """Flat shaded planar (convex, ordered) polygon."""
        n = newell(pts)
        if hint is not None and v_dot(n, hint) < 0:
            n = v_mul(n, -1)
        idx = [self.v(p, n) for p in pts]
        for i in range(1, len(pts) - 1):
            self.tri(idx[0], idx[i], idx[i + 1])

    def add(self, other, M=I3, T=(0.0, 0.0, 0.0)):
        base = len(self.p)
        for p, n in zip(other.p, other.n):
            self.p.append(v_add(m_apply(M, p), T))
            self.n.append(v_norm(m_apply(M, n)))
        for a, b, c in other.t:
            self.t.append((a + base, b + base, c + base))
        return self


class Acc:
    """Per-node accumulator: one primitive per material."""

    def __init__(self):
        self.prims = {}

    def add(self, mat, part, M=I3, T=(0.0, 0.0, 0.0), uvscale=1.0, uvoff=(0.0, 0.0)):
        pr = self.prims.setdefault(mat, {"p": [], "n": [], "uv": [], "i": []})
        base = len(pr["p"])
        for p, n in zip(part.p, part.n):
            P = v_add(m_apply(M, p), T)
            N = v_norm(m_apply(M, n))
            pr["p"].append(P)
            pr["n"].append(N)
            ax, ay, az = abs(N[0]), abs(N[1]), abs(N[2])
            if ax >= ay and ax >= az:
                u, v = P[2], P[1]
            elif ay >= az:
                u, v = P[0], P[2]
            else:
                u, v = P[0], P[1]
            pr["uv"].append((u * uvscale + uvoff[0], -v * uvscale + uvoff[1]))
        for a, b, c in part.t:
            pr["i"].extend((a + base, b + base, c + base))

    def tris(self):
        return sum(len(p["i"]) // 3 for p in self.prims.values())


# --------------------------------------------------------------------------
# shape generators (all return Part in local coordinates)
# --------------------------------------------------------------------------


def bevel_box(sx, sy, sz, b):
    h = (sx / 2.0, sy / 2.0, sz / 2.0)
    b = min(b, min(h) * 0.45)
    corners = [(a, c, d) for a in (-1, 1) for c in (-1, 1) for d in (-1, 1)]
    P = {}
    for c in corners:
        for k in range(3):
            P[(c, k)] = tuple(c[j] * (h[j] - (0.0 if j == k else b)) for j in range(3))
    part = Part()
    for k in range(3):
        for s in (-1, 1):
            pts = [P[(c, k)] for c in corners if c[k] == s]
            hint = tuple(float(s) if j == k else 0.0 for j in range(3))
            part.poly(sort_poly(pts, hint), hint)
    for k in range(3):
        i, j = [a for a in range(3) if a != k]
        for si in (-1, 1):
            for sj in (-1, 1):
                pts = []
                for sk in (-1, 1):
                    c = [0, 0, 0]
                    c[k], c[i], c[j] = sk, si, sj
                    c = tuple(c)
                    pts += [P[(c, i)], P[(c, j)]]
                hint = [0.0, 0.0, 0.0]
                hint[i], hint[j] = float(si), float(sj)
                part.poly(sort_poly(pts, hint), tuple(hint))
    for c in corners:
        pts = [P[(c, 0)], P[(c, 1)], P[(c, 2)]]
        part.poly(sort_poly(pts, c), c)
    return part


def box_at(x0, x1, y0, y1, z0, z1, b=0.006):
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    z0, z1 = min(z0, z1), max(z0, z1)
    p = bevel_box(x1 - x0, y1 - y0, z1 - z0, b)
    return Part().add(p, I3, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))


def lathe(profile, seg, sharp=None, a0=0.0, a1=2 * PI):
    """Revolve (r, y) profile around Y.  Profile must be ordered with the
    material on the right of the direction of travel (top -> outside -> bottom)."""
    n = len(profile)
    segn = []
    for i in range(n - 1):
        (r0, y0), (r1, y1) = profile[i], profile[i + 1]
        dr, dy = r1 - r0, y1 - y0
        L = math.hypot(dr, dy) or 1.0
        segn.append((-dy / L, dr / L))
    if sharp is None:
        sharp = [False] * n
    elif sharp is True:
        sharp = [True] * n
    vn = []
    for j in range(n):
        acc = [0.0, 0.0]
        for s in (j - 1, j):
            if 0 <= s < n - 1:
                acc[0] += segn[s][0]
                acc[1] += segn[s][1]
        L = math.hypot(*acc) or 1.0
        vn.append((acc[0] / L, acc[1] / L))
    part = Part()
    cs = [(math.cos(a0 + (a1 - a0) * k / seg), math.sin(a0 + (a1 - a0) * k / seg)) for k in range(seg + 1)]
    for i in range(n - 1):
        rows = []
        for j in (i, i + 1):
            nr, ny = segn[i] if sharp[j] else vn[j]
            r, y = profile[j]
            rows.append([part.v((r * c, y, r * s), (nr * c, ny, nr * s)) for c, s in cs])
        A, B = rows
        for k in range(seg):
            part.quad(A[k], A[k + 1], B[k + 1], B[k])
    return part


def sphere(r, seg=10, rings=6):
    prof = [(r * math.sin(PI * i / rings), r * math.cos(PI * i / rings)) for i in range(rings + 1)]
    return lathe(prof, seg)


def cylinder(r, h, seg=12):
    return lathe([(0, h / 2), (r, h / 2), (r, -h / 2), (0, -h / 2)], seg, sharp=True)


def torus(Rm, rm, seg=24, side=8, a0=0.0, a1=2 * PI):
    """Ring around the Y axis (lies in the XZ plane)."""
    part = Part()
    rows = []
    for i in range(seg + 1):
        u = a0 + (a1 - a0) * i / seg
        cu, su = math.cos(u), math.sin(u)
        row = []
        for j in range(side + 1):
            w = 2 * PI * j / side
            cw, sw = math.cos(w), math.sin(w)
            p = ((Rm + rm * cw) * cu, rm * sw, (Rm + rm * cw) * su)
            row.append(part.v(p, (cw * cu, sw, cw * su)))
        rows.append(row)
    for i in range(seg):
        for j in range(side):
            part.quad(rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1])
    return part


def arc_slab(r0, r1, a0, a1, x0, x1, nseg, cy=0.0, cz=0.0):
    """Curved slab: (z, y) = (cz + r cos a, cy + r sin a), r in [r0, r1], a in [a0, a1], x in [x0, x1]."""
    part = Part()
    angs = [a0 + (a1 - a0) * i / nseg for i in range(nseg + 1)]

    def P(x, r, a):
        return (x, cy + r * math.sin(a), cz + r * math.cos(a))

    for r, sgn in ((r1, 1.0), (r0, -1.0)):
        rows = []
        for x in (x0, x1):
            rows.append([part.v(P(x, r, a), (0.0, sgn * math.sin(a), sgn * math.cos(a))) for a in angs])
        for k in range(nseg):
            part.quad(rows[0][k], rows[0][k + 1], rows[1][k + 1], rows[1][k])
    for x, sgn in ((x0, -1.0), (x1, 1.0)):
        inner = [part.v(P(x, r0, a), (sgn, 0, 0)) for a in angs]
        outer = [part.v(P(x, r1, a), (sgn, 0, 0)) for a in angs]
        for k in range(nseg):
            part.quad(inner[k], inner[k + 1], outer[k + 1], outer[k])
    for a, sgn in ((a0, -1.0), (a1, 1.0)):
        tang = (0.0, math.cos(a) * sgn, -math.sin(a) * sgn)
        part.poly([P(x0, r0, a), P(x1, r0, a), P(x1, r1, a), P(x0, r1, a)], tang)
    return part


def extrude(poly, depth, bevel=0.0):
    """Extrude a convex XY polygon along +Z from 0 to depth (optional bevel)."""
    part = Part()
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)

    def ring(off, z):
        out = []
        for (x, y) in poly:
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy) or 1.0
            k = max(0.0, d - off) / d
            out.append((cx + dx * k, cy + dy * k, z))
        return out

    if bevel > 0:
        layers = [ring(bevel, depth), ring(0, depth - bevel), ring(0, bevel), ring(bevel, 0)]
    else:
        layers = [ring(0, depth), ring(0, 0)]
    part.poly(layers[0], (0, 0, 1))
    part.poly(layers[-1], (0, 0, -1))
    n = len(poly)
    for L1, L2 in zip(layers, layers[1:]):
        for i in range(n):
            j = (i + 1) % n
            q = [L1[i], L1[j], L2[j], L2[i]]
            m = centroid(q)
            part.poly(q, (m[0] - cx, m[1] - cy, 0.0))
    return part


def ribbon(points, normals, widths):
    part = Part()
    n = len(points)
    prev = None
    for i in range(n):
        a = points[max(0, i - 1)]
        b = points[min(n - 1, i + 1)]
        tng = v_norm(v_sub(b, a))
        side = v_norm(v_cross(normals[i], tng))
        l = part.v(v_add(points[i], v_mul(side, widths[i])), normals[i])
        r = part.v(v_sub(points[i], v_mul(side, widths[i])), normals[i])
        if prev:
            part.quad(prev[0], prev[1], r, l)
        prev = (l, r)
    return part


def heightfield(fn, x0, x1, z0, z1, nx, nz, eps=0.004):
    part = Part()
    grid = []
    for j in range(nz + 1):
        z = z0 + (z1 - z0) * j / nz
        row = []
        for i in range(nx + 1):
            x = x0 + (x1 - x0) * i / nx
            y = fn(x, z)
            dx = (fn(x + eps, z) - fn(x - eps, z)) / (2 * eps)
            dz = (fn(x, z + eps) - fn(x, z - eps)) / (2 * eps)
            row.append(part.v((x, y, z), (-dx, 1.0, -dz)))
        grid.append(row)
    for j in range(nz):
        for i in range(nx):
            part.quad(grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i])
    return part


def gem(outline, table=0.5, crown=0.45, girdle=0.06, pav=0.8, size=1.0):
    """Faceted gem; outline = list of (x, z) points around the girdle."""
    part = Part()
    n = len(outline)
    top = [(x * table, crown + girdle / 2, z * table) for x, z in outline]
    gt = [(x, girdle / 2, z) for x, z in outline]
    gb = [(x, -girdle / 2, z) for x, z in outline]
    pm = [(x * 0.45, -pav * 0.55, z * 0.45) for x, z in outline]
    mid = []
    for i in range(n):
        a, b = outline[i], outline[(i + 1) % n]
        mid.append(((a[0] + b[0]) * 0.47, crown * 0.42 + girdle / 2, (a[1] + b[1]) * 0.47))
    cul = (0.0, -pav, 0.0)
    part.poly(top, (0, 1, 0))
    for i in range(n):
        j = (i + 1) % n
        h = (i - 1) % n
        for q in ([top[i], top[j], mid[i]], [mid[h], mid[i], top[i]], [mid[i], gt[i], gt[j]], [gt[i], mid[h], mid[i]],
                  [gt[i], gt[j], gb[j], gb[i]], [gb[i], gb[j], pm[j], pm[i]], [pm[i], pm[j], cul]):
            part.poly(q, centroid(q))
    out = Part()
    return out.add(part, ((size, 0, 0), (0, size, 0), (0, 0, size)))


# --------------------------------------------------------------------------
# procedural textures (PNG written by hand)
# --------------------------------------------------------------------------


def png_bytes(w, h, rgb):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def noise_layer(w, h, cx, cy, rng):
    g = [[rng.random() for _ in range(cx)] for _ in range(cy)]

    def axis(n, c):
        out = []
        for i in range(n):
            f = i * c / n
            k = int(f)
            t = f - k
            out.append((k % c, (k + 1) % c, t * t * (3 - 2 * t)))
        return out

    xs, ys = axis(w, cx), axis(h, cy)
    out = [0.0] * (w * h)
    for y, (j0, j1, fy) in enumerate(ys):
        r0, r1 = g[j0], g[j1]
        base = y * w
        for x, (i0, i1, fx) in enumerate(xs):
            a = r0[i0] + (r0[i1] - r0[i0]) * fx
            b = r1[i0] + (r1[i1] - r1[i0]) * fx
            out[base + x] = a + (b - a) * fy
    return out


def fbm(w, h, cx, cy, octaves, rng, gain=0.5):
    total = [0.0] * (w * h)
    amp = 1.0
    for o in range(octaves):
        layer = noise_layer(w, h, cx << o, cy << o, rng)
        total = [t + amp * l for t, l in zip(total, layer)]
        amp *= gain
    lo, hi = min(total), max(total)
    return [(t - lo) / (hi - lo) for t in total]


def mix(c1, c2, t):
    return (c1[0] + (c2[0] - c1[0]) * t, c1[1] + (c2[1] - c1[1]) * t, c1[2] + (c2[2] - c1[2]) * t)


def put(buf, i, c):
    buf[i * 3] = int(clamp(c[0], 0, 255))
    buf[i * 3 + 1] = int(clamp(c[1], 0, 255))
    buf[i * 3 + 2] = int(clamp(c[2], 0, 255))


def tex_wood(rng, S=512):
    streak = fbm(S, S, 3, 40, 3, rng)
    warp = fbm(S, S, 3, 8, 3, rng)
    low = fbm(S, S, 3, 3, 4, rng)
    spot = fbm(S, S, 10, 10, 3, rng)
    buf = bytearray(S * S * 3)
    dark = (36, 44, 46)
    light = (104, 116, 110)
    moss = (98, 114, 48)
    stain = (96, 78, 60)
    for i in range(S * S):
        v = (i // S) / S
        t = 0.12 + 0.8 * streak[i] + (rng.random() - 0.5) * 0.07
        g = (v * 30.0 + warp[i] * 1.6 + streak[i] * 0.6) % 1.0
        d = abs(g - 0.5) * 2.0
        t -= smoothstep(0.9, 1.0, d) * 0.2
        c = mix(dark, light, clamp(t))
        m = smoothstep(0.7, 0.85, low[i])
        if m > 0:
            c = mix(c, moss, m * (0.4 + 0.3 * rng.random()))
        s = smoothstep(0.72, 0.84, spot[i])
        if s > 0:
            c = mix(c, stain, s * 0.55)
        put(buf, i, c)
    return S, S, buf


def tex_iron(rng, S=256):
    mot = fbm(S, S, 4, 4, 4, rng)
    rust = fbm(S, S, 5, 5, 5, rng, 0.6)
    buf = bytearray(S * S * 3)
    a, b = (70, 72, 78), (138, 138, 140)
    rc1, rc2 = (100, 66, 44), (132, 88, 56)
    for i in range(S * S):
        c = mix(a, b, clamp(0.15 + 0.8 * mot[i] + (rng.random() - 0.5) * 0.1))
        r = smoothstep(0.6, 0.8, rust[i] * 0.8 + mot[i] * 0.2)
        if r > 0:
            c = mix(c, mix(rc1, rc2, rng.random()), r * 0.65)
        if rng.random() < 0.01:
            c = mix(c, (40, 38, 38), 0.6)
        put(buf, i, c)
    return S, S, buf


def tex_brass(rng, S=256):
    mot = fbm(S, S, 4, 4, 4, rng)
    tarn = fbm(S, S, 5, 5, 4, rng)
    verd = fbm(S, S, 6, 6, 3, rng)
    buf = bytearray(S * S * 3)
    a, b = (150, 112, 58), (214, 172, 98)
    dark = (100, 78, 46)
    green = (104, 132, 92)
    for i in range(S * S):
        c = mix(a, b, clamp(0.1 + 0.85 * mot[i] + (rng.random() - 0.5) * 0.08))
        t = smoothstep(0.62, 0.85, tarn[i])
        if t > 0:
            c = mix(c, dark, t * 0.45)
        g = smoothstep(0.78, 0.9, verd[i])
        if g > 0:
            c = mix(c, green, g * 0.6)
        put(buf, i, c)
    return S, S, buf


def tex_sand(rng, S=256):
    low = fbm(S, S, 4, 4, 4, rng)
    buf = bytearray(S * S * 3)
    a, b = (186, 160, 116), (228, 206, 162)
    for i in range(S * S):
        c = mix(a, b, clamp(0.2 + 0.7 * low[i] + (rng.random() - 0.5) * 0.25))
        r = rng.random()
        if r < 0.025:
            c = mix(c, (110, 96, 80), 0.6)
        elif r < 0.045:
            c = mix(c, (250, 246, 236), 0.6)
        put(buf, i, c)
    return S, S, buf


def tex_coins(rng, S=512):
    buf = bytearray(bytes((84, 54, 8)) * (S * S))
    L = (-0.55, -0.83)
    for k in range(560):
        cx, cy = rng.uniform(0, S), rng.uniform(0, S)
        R = rng.uniform(19, 28)
        ang = rng.uniform(0, PI)
        sq = rng.uniform(0.5, 1.0)
        ca, sa = math.cos(ang), math.sin(ang)
        tone = rng.uniform(0.86, 1.08)
        face = (236 * tone, 182 * tone, 56 * tone)
        for py in range(int(cy - R) - 1, int(cy + R) + 2):
            for px in range(int(cx - R) - 1, int(cx + R) + 2):
                dx, dy = px - cx, py - cy
                u = dx * ca + dy * sa
                w = (-dx * sa + dy * ca) / sq
                dd = math.hypot(u, w)
                d = dd / R
                if d > 1.0:
                    continue
                if d > 0.95:
                    c = (110, 72, 12)
                elif d > 0.78:
                    lam = 0.5 + 0.5 * ((dx * L[0] + dy * L[1]) / (math.hypot(dx, dy) + 1e-6))
                    c = mix((168, 112, 18), (255, 232, 130), lam)
                elif d > 0.72:
                    c = (150, 100, 16)
                else:
                    lam = 0.5 + 0.5 * ((dx * L[0] + dy * L[1]) / (R * 0.72))
                    c = mix(face, (255, 214, 96), clamp(lam * 0.5))
                put(buf, (py % S) * S + (px % S), c)
    return S, S, buf


# --------------------------------------------------------------------------
# chest dimensions
# --------------------------------------------------------------------------
W = 1.0
HW = W / 2
D = 0.66
HD = D / 2
Y0 = 0.035          # chest bottom (slightly sunk into the sand)
H = 0.50
TOP = Y0 + H        # top of the wooden walls
T = 0.045           # plank thickness
BT = 0.016          # iron band thickness
BW = 0.065          # iron band width
LB = TOP + 0.01     # lid bottom
HS = 0.06           # lid skirt height
R = HD              # lid dome radius
CY = LB + HS        # dome centre height
HINGE = (0.0, LB, -HD - 0.012)
LID_ANGLE = math.radians(45.0)

UV = {"Wood": 1.0, "Iron": 3.0, "Brass": 3.0, "Sand": 1.4, "GoldHeap": 1.7}


def put_part(acc, mat, part, M=I3, T_=(0, 0, 0), rng=None):
    off = (rng.random(), rng.random()) if rng else (0.0, 0.0)
    acc.add(mat, part, M, T_, UV.get(mat, 1.0), off)


RIVET = lathe([(0.0, 0.011), (0.0075, 0.009), (0.0125, 0.003), (0.0135, -0.002)], 7)


def rivet(acc, pos, normal, scale=1.0, T_off=(0, 0, 0)):
    M = frame_y(normal)
    if scale != 1.0:
        M = tuple(tuple(c * scale for c in row) for row in M)
    acc.add("Iron", RIVET, M, v_add(pos, T_off), UV["Iron"])


def barnacle(acc, pos, normal, s, rng):
    prof = [(0.0, 0.010), (0.006, 0.014), (0.010, 0.024), (0.014, 0.024), (0.020, 0.012), (0.026, 0.002), (0.026, -0.004)]
    prof = [(r * s, y * s) for r, y in prof]
    M = m_mul(frame_y(normal), rot_y(rng.uniform(0, 2 * PI)))
    acc.add("Barnacle", lathe(prof, 9, sharp=[False, False, True, True, False, False, False]), M, pos)


def seaweed(acc, surf, u0, v0, height, blades, rng, width=0.016):
    """surf(u, v) -> (point, normal) on a surface.  Blades grow toward +v."""
    width *= 1.35
    for b in range(blades):
        hgt = height * (1.0 if b == blades // 2 else rng.uniform(0.6, 0.9))
        lean = ((b - (blades - 1) / 2.0) * 0.45 if blades > 1 else 0.0) + rng.uniform(-0.12, 0.12)
        ph = rng.uniform(0, 2 * PI)
        amp = rng.uniform(0.008, 0.02)
        n = 14
        pts, nrm, wid = [], [], []
        for i in range(n + 1):
            t = i / n
            v = v0 + t * hgt
            u = u0 + (b - (blades - 1) / 2.0) * 0.006 + lean * (t ** 1.3) * hgt + amp * math.sin(ph + t * 9.0)
            p, nn = surf(u, v)
            pts.append(p)
            nrm.append(nn)
            wid.append(width * (0.55 + 0.45 * math.sin(t * PI * 0.85 + 0.25)) * (1 - t ** 3) * (0.85 + 0.3 * math.sin(t * 13 + ph)))
        acc.add("Algae", ribbon(pts, nrm, wid))


def drip(acc, surf, u0, v_top, length, rng, width=0.026):
    n = 16
    pts, nrm, wid = [], [], []
    ph = rng.uniform(0, 6)
    for i in range(n + 1):
        t = i / n
        p, nn = surf(u0 + 0.006 * math.sin(t * 7 + ph), v_top - t * length)
        pts.append(p)
        nrm.append(nn)
        bulb = math.exp(-((t - 0.88) / 0.09) ** 2) * 0.6
        w = width * ((1 - t) ** 0.6 * (0.75 + 0.25 * math.sin(t * 11 + ph)) + bulb)
        if t > 0.97:
            w *= 0.4
        wid.append(w)
    acc.add("Algae", ribbon(pts, nrm, wid))


def front_surf(z_face, sign=1.0):
    """Surface on the body front/back face; u = x, v = y.  Follows bands."""
    def f(u, v):
        off = 0.003
        if v > TOP - BW - 0.004 or v < Y0 + BW + 0.004:
            off = BT + 0.003
        if abs(abs(u) - 0.24) < 0.04:
            off = max(off, 0.027)
        return (u, v, sign * (z_face + off)), (0.0, 0.0, sign)
    return f


def side_surf(sign=1.0):
    def f(u, v):
        off = 0.003
        if v > TOP - BW - 0.004 or v < Y0 + BW + 0.004:
            off = BT + 0.003
        return (sign * (HW + off), v, u), (sign, 0.0, 0.0)
    return f


# --------------------------------------------------------------------------
# sand mound
# --------------------------------------------------------------------------
SAND_RX, SAND_RZ = 0.88, 0.66
_srng = random.Random(7)
SAND_PH = [_srng.uniform(0, 2 * PI) for _ in range(6)]
SAND_RECT = (HW + 0.03, HD + 0.03)
SAND_H = 0.062


def sand_R(th):
    c, s = math.cos(th), math.sin(th)
    base = 1.0 / math.sqrt((c / SAND_RX) ** 2 + (s / SAND_RZ) ** 2)
    return base * (1 + 0.07 * math.sin(3 * th + SAND_PH[0]) + 0.05 * math.sin(5 * th + SAND_PH[1])
                   + 0.03 * math.sin(8 * th + SAND_PH[2]))


def rect_hit(th):
    c, s = abs(math.cos(th)), abs(math.sin(th))
    a = SAND_RECT[0] / c if c > 1e-9 else 1e9
    b = SAND_RECT[1] / s if s > 1e-9 else 1e9
    return min(a, b)


def sand_h(x, z):
    th = math.atan2(z, x)
    r = math.hypot(x, z)
    Rb, rc = sand_R(th), rect_hit(th)
    if r <= rc:
        base, bank = 1.0, 1.0
    elif r >= Rb:
        return 0.0
    else:
        t = (r - rc) / (Rb - rc)
        base = (1 - t ** 2.0) ** 0.75
        bank = math.exp(-(t / 0.2) ** 2)
    rip = 0.006 * math.sin(x * 13 + SAND_PH[3]) * math.sin(z * 11 + SAND_PH[4]) + 0.003 * math.sin(x * 31 + z * 23)
    return max(0.0, SAND_H * base + 0.022 * bank + rip * base)


def build_sand():
    acc = Acc()
    part = Part()
    segs = 72
    ins = [0.0, 0.45, 0.8, 1.0]
    outs = [i / 14.0 for i in range(1, 15)]
    rows = []
    eps = 0.004

    def vert(x, z):
        y = sand_h(x, z)
        dx = (sand_h(x + eps, z) - sand_h(x - eps, z)) / (2 * eps)
        dz = (sand_h(x, z + eps) - sand_h(x, z - eps)) / (2 * eps)
        return part.v((x, y, z), (-dx, 1.0, -dz))

    for s in ins[1:] + [None] * len(outs):
        pass
    center = vert(0.0, 0.0)
    radii = []
    for k in range(segs):
        th = 2 * PI * k / segs
        rc, Rb = rect_hit(th), sand_R(th)
        rr = [rc * s for s in ins[1:]] + [rc + (Rb - rc) * (1 - (1 - t) ** 1.5) for t in outs]
        radii.append((th, rr))
    nring = len(radii[0][1])
    for th, rr in radii:
        rows.append([vert(r * math.cos(th), r * math.sin(th)) for r in rr])
    for k in range(segs):
        k2 = (k + 1) % segs
        part.tri(center, rows[k][0], rows[k2][0])
        for j in range(nring - 1):
            part.quad(rows[k][j], rows[k][j + 1], rows[k2][j + 1], rows[k2][j])
    acc.add("Sand", part, I3, (0, 0, 0), UV["Sand"])
    # a few pebbles
    prng = random.Random(11)
    peb = sphere(1.0, 8, 5)
    for (x, z) in ((-0.78, 0.22), (0.62, 0.52), (0.05, 0.62), (-0.35, -0.55), (0.82, -0.3)):
        s = prng.uniform(0.012, 0.022)
        M = m_mul(rot_y(prng.uniform(0, 6)), ((s * 1.4, 0, 0), (0, s * 0.6, 0), (0, 0, s)))
        acc.add("Pebble", peb, M, (x, max(sand_h(x, z) + s * 0.2, s * 0.62), z))
    return acc


# --------------------------------------------------------------------------
# chest body
# --------------------------------------------------------------------------


def corner_pieces(acc, mat, sx, sz, y0, y1, inner, outer, L, b=0.005):
    front = box_at(sx * (HW - L), sx * (HW + outer), y0, y1, sz * (HD + inner), sz * (HD + outer), b)
    side = box_at(sx * (HW + inner), sx * (HW + outer), y0, y1, sz * (HD - L), sz * (HD + inner), b)
    acc.add(mat, front, I3, (0, 0, 0), UV[mat])
    acc.add(mat, side, I3, (0, 0, 0), UV[mat])


def build_body(rng):
    acc = Acc()
    ph = H / 3.0
    # ---- planks
    for i in range(3):
        yc = Y0 + (i + 0.5) * ph
        hg = ph - 0.007
        for zs in (1, -1):
            p = bevel_box(W, hg, T, 0.012)
            put_part(acc, "Wood", p, rot_z(rng.uniform(-0.006, 0.006)),
                     (rng.uniform(-0.003, 0.003), yc, zs * (HD - T / 2 + rng.uniform(-0.002, 0.001))), rng)
        for xs in (1, -1):
            p = bevel_box(T, hg, D - 2 * T + 0.002, 0.012)
            put_part(acc, "Wood", p, rot_x(rng.uniform(-0.006, 0.006)),
                     (xs * (HW - T / 2 + rng.uniform(-0.002, 0.001)), yc, 0.0), rng)
    put_part(acc, "Wood", bevel_box(W - 2 * T, T, D - 2 * T, 0.005), I3, (0, Y0 + T / 2, 0), rng)
    # ---- iron: top rim (outer band + cap on wall top) and bottom rim
    for (y0, y1) in ((TOP - BW, TOP + 0.01), (Y0, Y0 + BW)):
        for zs in (1, -1):
            acc.add("Iron", box_at(-HW - BT, HW + BT, y0, y1, zs * HD, zs * (HD + BT)), I3, (0, 0, 0), UV["Iron"])
        for xs in (1, -1):
            acc.add("Iron", box_at(xs * HW, xs * (HW + BT), y0, y1, -HD, HD), I3, (0, 0, 0), UV["Iron"])
    for zs in (1, -1):
        acc.add("Iron", box_at(-HW, HW, TOP - 0.004, TOP + 0.008, zs * (HD - T - 0.004), zs * HD, 0.003), I3, (0, 0, 0), UV["Iron"])
    for xs in (1, -1):
        acc.add("Iron", box_at(xs * (HW - T - 0.004), xs * HW, TOP - 0.004, TOP + 0.008, -HD + T, HD - T, 0.003), I3, (0, 0, 0), UV["Iron"])
    # ---- vertical iron corner bands + brass corner brackets
    BT2 = 0.02
    for sx in (1, -1):
        for sz in (1, -1):
            corner_pieces(acc, "Iron", sx, sz, Y0 + 0.002, TOP + 0.006, 0.0, BT2, 0.075)
            corner_pieces(acc, "Brass", sx, sz, TOP - 0.092, TOP + 0.014, 0.006, 0.03, 0.11, 0.007)
            corner_pieces(acc, "Brass", sx, sz, Y0 - 0.004, Y0 + 0.092, 0.006, 0.03, 0.11, 0.007)
            # rivets on the corner bands
            n = 5
            for k in range(n):
                y = Y0 + 0.14 + (H - 0.28) * k / (n - 1)
                rivet(acc, (sx * (HW - 0.034), y, sz * (HD + BT2)), (0, 0, sz))
                rivet(acc, (sx * (HW + BT2), y, sz * (HD - 0.036)), (sx, 0, 0))
            for yb in (TOP - 0.039, Y0 + 0.044):
                rivet(acc, (sx * (HW - 0.062), yb, sz * (HD + 0.03)), (0, 0, sz), 1.15)
                rivet(acc, (sx * (HW + 0.03), yb, sz * (HD - 0.062)), (sx, 0, 0), 1.15)
    # ---- brass vertical straps front and back
    for zs in (1, -1):
        for cx in (-0.24, 0.24):
            acc.add("Brass", box_at(cx - 0.037, cx + 0.037, Y0 + 0.004, TOP + 0.004, zs * (HD + 0.004), zs * (HD + 0.025), 0.006), I3, (0, 0, 0), UV["Brass"])
            for k in range(6):
                y = Y0 + 0.045 + (H - 0.09) * k / 5
                rivet(acc, (cx, y, zs * (HD + 0.025)), (0, 0, zs))
    # ---- side ring handles
    for xs in (1, -1):
        yh = TOP - 0.115
        acc.add("Iron", box_at(xs * (HW + BT - 0.002), xs * (HW + BT + 0.03), yh - 0.03, yh + 0.03, -0.045, 0.045, 0.008), I3, (0, 0, 0), UV["Iron"])
        acc.add("Iron", box_at(xs * (HW + BT + 0.006), xs * (HW + BT + 0.045), yh - 0.016, yh + 0.016, -0.018, 0.018, 0.006), I3, (0, 0, 0), UV["Iron"])
        ring = torus(0.07, 0.014, 26, 8)
        M = m_mul(rot_y(0.0), rot_z(PI / 2))           # ring plane -> YZ
        M = m_mul(rot_z(xs * 0.12), M)                  # hang slightly away from wall
        acc.add("Iron", ring, M, (xs * (HW + BT + 0.034), yh - 0.07, 0.0), UV["Iron"])
        for zz in (-0.03, 0.03):
            rivet(acc, (xs * (HW + BT + 0.03), yh, zz), (xs, 0, 0), 0.8)
    # ---- padlock (front)
    zf = HD + BT
    acc.add("Brass", box_at(-0.065, 0.065, TOP - 0.125, TOP + 0.012, HD + 0.004, HD + 0.026, 0.008), I3, (0, 0, 0), UV["Brass"])
    for xx in (-0.042, 0.042):
        rivet(acc, (xx, TOP - 0.02, HD + 0.026), (0, 0, 1))
        rivet(acc, (xx, TOP - 0.1, HD + 0.026), (0, 0, 1))
    staple_y = TOP - 0.075
    staple = torus(0.028, 0.006, 16, 6)
    acc.add("Iron", staple, rot_z(PI / 2), (0.0, staple_y, HD + 0.026), UV["Iron"])
    sh_c = staple_y - 0.042
    shackle = torus(0.042, 0.011, 18, 8, 0.0, PI)       # in XZ plane, half ring
    Msh = rot_x(-PI / 2)                                 # XZ -> XY, upper half
    acc.add("Iron", shackle, Msh, (0.0, sh_c, HD + 0.038), UV["Iron"])
    for xx in (-0.042, 0.042):
        acc.add("Iron", cylinder(0.011, 0.04, 8), I3, (xx, sh_c - 0.02, HD + 0.038), UV["Iron"])
    body_top = sh_c - 0.03
    poly = [(-0.078, 0.0), (0.078, 0.0), (0.08, -0.05)]
    for k in range(1, 12):
        a = -PI * k / 12
        poly.append((0.08 * math.cos(a), -0.05 + 0.085 * math.sin(a)))
    poly.append((-0.08, -0.05))
    lockbody = extrude(poly, 0.05, 0.008)
    acc.add("Iron", lockbody, I3, (0.0, body_top, HD + 0.013), UV["Iron"])
    kz = HD + 0.013 + 0.0505
    hole = [(0.012 * math.cos(2 * PI * k / 10), 0.012 * math.sin(2 * PI * k / 10)) for k in range(10)]
    acc.add("Dark", extrude(hole, 0.002), I3, (0.0, body_top - 0.055, kz - 0.001))
    acc.add("Dark", extrude([(-0.006, 0.0), (0.006, 0.0), (0.011, -0.035), (-0.011, -0.035)], 0.002), I3, (0.0, body_top - 0.058, kz - 0.001))
    # ---- hinge barrels & leaves (back)
    for hx in (-0.3, 0.3):
        cyl = cylinder(0.017, 0.09, 12)
        acc.add("Iron", cyl, rot_z(PI / 2), (hx, HINGE[1], HINGE[2]), UV["Iron"])
        acc.add("Iron", box_at(hx - 0.04, hx + 0.04, TOP - 0.11, TOP + 0.004, -HD - 0.006, -HD - 0.022, 0.004), I3, (0, 0, 0), UV["Iron"])
        rivet(acc, (hx, TOP - 0.07, -HD - 0.022), (0, 0, -1), 0.8)
    # ---- barnacles
    for (x, y, s) in ((-0.39, TOP - 0.215, 1.0), (-0.355, TOP - 0.19, 0.85), (-0.37, TOP - 0.255, 0.9), (0.47, Y0 + 0.2, 0.7)):
        barnacle(acc, (x, y, HD + 0.002), (0, 0, 1), s, rng)
    barnacle(acc, (HW + 0.002, Y0 + 0.16, -0.2), (1, 0, 0), 0.9, rng)
    barnacle(acc, (HW + 0.002, Y0 + 0.19, -0.17), (1, 0, 0), 0.7, rng)
    # ---- algae
    fs = front_surf(HD)
    seaweed(acc, fs, -0.36, Y0 + 0.07, 0.24, 3, rng)
    seaweed(acc, fs, 0.13, Y0 + 0.07, 0.12, 2, rng, 0.012)
    drip(acc, fs, 0.36, TOP + 0.004, 0.21, rng)
    drip(acc, fs, 0.395, TOP + 0.004, 0.11, rng, 0.018)
    ss = side_surf(1.0)
    drip(acc, ss, 0.2, TOP + 0.004, 0.18, rng)
    seaweed(acc, ss, -0.1, Y0 + 0.07, 0.14, 2, rng, 0.012)
    sl = side_surf(-1.0)
    seaweed(acc, sl, 0.1, Y0 + 0.07, 0.2, 3, rng)
    bs = front_surf(HD, -1.0)
    seaweed(acc, bs, 0.1, Y0 + 0.07, 0.18, 2, rng)
    return acc


# --------------------------------------------------------------------------
# lid (built closed in chest space, then shifted so the hinge is the origin)
# --------------------------------------------------------------------------


def build_lid(rng):
    acc = Acc()
    neg = v_mul(HINGE, -1)

    def add(mat, part, M=I3, T_=(0, 0, 0), r=None):
        off = (r.random(), r.random()) if r else (0.0, 0.0)
        acc.add(mat, part, M, v_add(T_, neg), UV.get(mat, 1.0), off)

    # skirt planks front/back
    for zs in (1, -1):
        add("Wood", box_at(-HW + T, HW - T, LB, CY + 0.002, zs * (R - T), zs * R, 0.008), r=rng)
    # dome staves
    ns = 5
    gap = 0.012
    for k in range(ns):
        a0 = PI * k / ns + gap / 2
        a1 = PI * (k + 1) / ns - gap / 2
        rr = R + rng.uniform(-0.002, 0.002)
        add("Wood", arc_slab(rr - T, rr, a0, a1, -HW + T, HW - T, 4, CY, 0.0), r=rng)
    add("WoodDark", arc_slab(R - T + 0.012, R - 0.012, 0.0, PI, -HW + T + 0.002, HW - T - 0.002, 20, CY, 0.0))
    # end caps (3 horizontal planks each)
    def halfw(y):
        if y <= CY:
            return R
        return math.sqrt(max(0.0, R * R - (y - CY) ** 2))

    levels = [LB, CY + 0.07, CY + 0.2, CY + R]
    for xs in (1, -1):
        for i in range(3):
            ya, yb = levels[i] + 0.003, levels[i + 1] - 0.003
            right, left = [], []
            steps = 8
            for s in range(steps + 1):
                y = ya + (yb - ya) * s / steps
                hw_ = halfw(y) - 0.002
                right.append((hw_, y))
                left.append((-hw_, y))
            pts = right + left[::-1]
            if i == 2:
                pts = [p for p in pts if p[0] > 0.001 or p[0] < -0.001] or pts
                pts.insert(len(right) - 1, (0.0, yb))
            # dedupe near-identical points
            clean = []
            for p in pts:
                if not clean or math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) > 1e-4:
                    clean.append(p)
            if math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) < 1e-4:
                clean.pop()
            # polygon in (z, y) -> extrude along x
            slab = extrude(clean, T)
            # map local (x=z, y=y, z=x) : rotation swapping axes x<->z (det -1 fixed by flipping)
            M = ((0, 0, 1), (0, 1, 0), (1, 0, 0))
            part = Part()
            for p, n in zip(slab.p, slab.n):
                part.v(m_apply(M, p), m_apply(M, n))
            for a, b, c in slab.t:
                part.tri(a, b, c)
            xoff = (HW - T) if xs > 0 else -HW
            add("Wood", part, I3, (xoff, 0, 0), r=rng)
    # iron: end ring bands (flat on end face) + dome wrap bands
    for xs in (1, -1):
        xa, xb = xs * HW, xs * (HW + BT)
        add("Iron", arc_slab(R - 0.055, R + BT, 0.0, PI, min(xa, xb), max(xa, xb), 28, CY, 0.0))
        for zs in (1, -1):
            add("Iron", box_at(xa, xb, LB, CY, zs * (R - 0.055), zs * (R + BT), 0.004))
        add("Iron", box_at(xa, xb, LB, LB + 0.045, -R + 0.055, R - 0.055, 0.004))
        wa, wb = xs * (HW - 0.06), xs * (HW + BT - 0.001)
        add("Iron", arc_slab(R, R + BT - 0.001, 0.0, PI, min(wa, wb), max(wa, wb), 28, CY, 0.0))
        for zs in (1, -1):
            add("Iron", box_at(wa, wb, LB, CY, zs * R, zs * (R + BT - 0.001), 0.004))
        # rivets around the end ring
        for k in range(9):
            a = PI * (k + 0.5) / 9
            p = (xs * (HW + BT), CY + (R - 0.022) * math.sin(a), (R - 0.022) * math.cos(a))
            rivet(acc, v_add(p, neg), (xs, 0, 0))
        for zs in (1, -1):
            rivet(acc, v_add((xs * (HW + BT), LB + 0.03, zs * (R - 0.022)), neg), (xs, 0, 0))
    # iron front / back lower bands
    for zs in (1, -1):
        add("Iron", box_at(-HW + 0.06, HW - 0.06, LB + 0.002, LB + 0.052, zs * R, zs * (R + 0.014), 0.004))
    # brass straps over the dome
    for cx in (-0.24, 0.24):
        add("Brass", arc_slab(R, R + 0.022, 0.0, PI, cx - 0.037, cx + 0.037, 24, CY, 0.0))
        for zs in (1, -1):
            add("Brass", box_at(cx - 0.037, cx + 0.037, LB + 0.001, CY, zs * R, zs * (R + 0.022), 0.005))
        for k in range(7):
            a = PI * (k + 0.5) / 7
            p = (cx, CY + (R + 0.022) * math.sin(a), (R + 0.022) * math.cos(a))
            rivet(acc, v_add(p, neg), (0, math.sin(a), math.cos(a)))
        for zs in (1, -1):
            rivet(acc, v_add((cx, LB + 0.03, zs * (R + 0.022)), neg), (0, 0, zs))
    # brass corner brackets on the lid
    for sx in (1, -1):
        for sz in (1, -1):
            fr = box_at(sx * (HW - 0.11), sx * (HW + 0.026), LB - 0.002, CY + 0.004, sz * (R + 0.006), sz * (R + 0.026), 0.007)
            sd = box_at(sx * (HW + 0.006), sx * (HW + 0.026), LB - 0.002, CY + 0.004, sz * (R - 0.11), sz * (R + 0.006), 0.007)
            add("Brass", fr)
            add("Brass", sd)
            rivet(acc, v_add((sx * (HW - 0.062), LB + 0.034, sz * (R + 0.026)), neg), (0, 0, sz), 1.1)
            rivet(acc, v_add((sx * (HW + 0.026), LB + 0.034, sz * (R - 0.062)), neg), (sx, 0, 0), 1.1)
    # hasp on the front
    add("Brass", box_at(-0.055, 0.055, LB + 0.002, CY + 0.012, R + 0.012, R + 0.03, 0.006))
    for xx in (-0.032, 0.032):
        rivet(acc, v_add((xx, CY - 0.008, R + 0.03), neg), (0, 0, 1), 0.9)
    add("Iron", cylinder(0.013, 0.07, 10), rot_z(PI / 2), (0.0, LB + 0.004, R + 0.036))
    hp = [(-0.032, 0.0), (0.032, 0.0), (0.032, -0.1)]
    for k in range(1, 8):
        a = -PI * k / 8
        hp.append((0.032 * math.cos(a), -0.1 + 0.03 * math.sin(a)))
    hp.append((-0.032, -0.1))
    add("Iron", extrude(hp, 0.01, 0.003), I3, (0.0, LB + 0.004, R + 0.03))
    add("Dark", extrude([(-0.008, 0.0), (0.008, 0.0), (0.008, -0.04), (-0.008, -0.04)], 0.002), I3, (0.0, LB - 0.06, R + 0.0395))
    add("Dark", extrude([(0.013 * math.cos(2 * PI * k / 10), 0.013 * math.sin(2 * PI * k / 10)) for k in range(10)], 0.002), I3, (0.0, LB - 0.055, R + 0.0395))
    # hinge leaves on the lid back
    for hx in (-0.3, 0.3):
        add("Iron", box_at(hx - 0.04, hx + 0.04, LB + 0.004, CY + 0.03, -R - 0.006, -R - 0.024, 0.004))
    # barnacles + algae on the dome
    def dome(u, v, off=0.024):
        a = v / R
        n = (0.0, math.sin(a), math.cos(a))
        return (u, CY + (R + off) * math.sin(a), (R + off) * math.cos(a)), n

    def dome_lo(u, v):
        return dome(u, v, 0.003)

    bacc = Acc()
    for (x, a, s) in ((0.36, 1.85, 1.0), (0.4, 1.95, 0.8), (0.33, 2.0, 0.75)):
        n = (0.0, math.sin(a), math.cos(a))
        barnacle(bacc, (x, CY + (R - 0.001) * math.sin(a), (R - 0.001) * math.cos(a)), n, s, rng)
    seaweed(bacc, dome_lo, -0.36, 0.06, 0.2, 3, rng)
    seaweed(bacc, dome_lo, 0.1, 0.55, 0.16, 2, rng, 0.012)
    seaweed(bacc, dome_lo, 0.37, 0.12, 0.12, 2, rng, 0.012)

    def lid_end(u, v):
        return (HW + BT + 0.003, v, u), (1.0, 0.0, 0.0)

    def lid_end_l(u, v):
        return (-HW - 0.003, v, u), (-1.0, 0.0, 0.0)

    seaweed(bacc, lambda u, v: ((HW + 0.003, v, u), (1.0, 0.0, 0.0)), -0.1, CY - 0.0, 0.2, 3, rng)
    seaweed(bacc, lambda u, v: ((-HW - 0.003, v, u), (-1.0, 0.0, 0.0)), 0.05, CY, 0.17, 2, rng)
    for mat, pr in bacc.prims.items():
        part = Part()
        part.p = pr["p"]
        part.n = pr["n"]
        part.t = [tuple(pr["i"][i:i + 3]) for i in range(0, len(pr["i"]), 3)]
        add(mat, part)
    return acc


# --------------------------------------------------------------------------
# treasure
# --------------------------------------------------------------------------
IX, IZ = HW - T, HD - T     # inner half extents


def heap_h(x, z):
    hx = max(0.0, 1 - (abs(x) / 0.47) ** 3)
    hz = max(0.0, 1 - (abs(z) / 0.30) ** 3)
    d = (hx * hz) ** 0.6
    n = 0.012 * math.sin(x * 23 + 1.3) * math.sin(z * 19 + 0.4) + 0.008 * math.sin(x * 41 + z * 37)
    return TOP - 0.02 + 0.15 * d + n * d


def heap_n(x, z, e=0.004):
    dx = (heap_h(x + e, z) - heap_h(x - e, z)) / (2 * e)
    dz = (heap_h(x, z + e) - heap_h(x, z - e)) / (2 * e)
    return v_norm((-dx, 1.0, -dz))


COIN_R = 0.034
COIN_T = 0.009


def coin_part(seg=11):
    r, t = COIN_R, COIN_T
    prof = [(0.0, t * 0.8), (r * 0.76, t * 0.8), (r * 0.84, t), (r, t * 0.92), (r, t * 0.08), (r * 0.84, 0.0), (0.0, 0.0)]
    return lathe(prof, seg, sharp=True)


COIN = None


def place_coin(acc, pos, normal, spin, extra=I3):
    M = m_mul(frame_y(normal), m_mul(rot_y(spin), extra))
    acc.add("Gold", COIN, M, pos)


def goblet_parts():
    s = 1.2
    inner = [(0.0, 0.116), (0.036, 0.119), (0.054, 0.133), (0.063, 0.16), (0.068, 0.198)]
    prof = [(0.068, 0.198), (0.076, 0.2), (0.077, 0.186), (0.073, 0.155), (0.064, 0.128), (0.047, 0.108), (0.026, 0.096),
            (0.013, 0.088), (0.011, 0.078), (0.011, 0.07), (0.021, 0.064), (0.021, 0.056), (0.01, 0.048),
            (0.009, 0.03), (0.018, 0.019), (0.048, 0.009), (0.055, 0.005), (0.055, 0.0), (0.0, 0.0)]
    sharp = [False] * len(prof)
    for i in (0, 1, 2, 10, 11, 15, 16, 17, 18):
        sharp[i] = True
    prof = [(r * s, y * s) for r, y in prof]
    inner = [(r * s, y * s) for r, y in inner]
    cup = lathe(prof, 20, sharp)
    cup_in = lathe(inner, 20, [False, False, False, False, True])
    band = torus(0.0735 * s, 0.0035 * s, 28, 4)
    band_part = Part().add(band, I3, (0, 0.152 * s, 0))
    jewels = {"Emerald": Part(), "Amethyst": Part(), "Goblet": Part()}
    for k in range(6):
        a = 2 * PI * k / 6 + 0.3
        rr = 0.0715 * s
        ycen = 0.17 * s
        p = (rr * math.cos(a), ycen, rr * math.sin(a))
        n = (math.cos(a), 0.12, math.sin(a))
        M = frame_y(n)
        jewels["Emerald" if k % 2 == 0 else "Amethyst"].add(sphere(0.0135, 8, 5), M, p)
        jewels["Goblet"].add(torus(0.0145, 0.0035, 10, 3), M, v_add(p, v_mul(v_norm(n), -0.003)))
    cup.add(jewels.pop("Goblet"))
    jewels["GobletInner"] = cup_in
    return cup, band_part, jewels, s


def build_treasure(rng):
    global COIN
    COIN = coin_part()
    acc = Acc()
    # --- heap surface (textured with coins) + skirt down to below the rim
    hf = heightfield(heap_h, -IX, IX, -IZ, IZ, 30, 20)
    acc.add("GoldHeap", hf, I3, (0, 0, 0), UV["GoldHeap"])
    # --- gems (placed first so coins can avoid them)
    def ring_outline(n, rx, rz, rot=0.0):
        return [(rx * math.cos(2 * PI * k / n + rot), rz * math.sin(2 * PI * k / n + rot)) for k in range(n)]

    def emerald_outline(a, b, c):
        return [(a, b - c), (a - c, b), (-a + c, b), (-a, b - c), (-a, -b + c), (-a + c, -b), (a - c, -b), (a, -b + c)]

    gems = [
        ("Ruby", ring_outline(10, 1.0, 0.8), 0.085, (0.0, 0.07), 0.5, 0.3),
        ("Emerald", emerald_outline(1.0, 0.75, 0.25), 0.068, (-0.12, 0.19), 0.6, -0.2),
        ("Ruby", ring_outline(10, 1.0, 0.85), 0.06, (-0.33, 0.13), 0.55, 0.6),
        ("Sapphire", ring_outline(10, 1.0, 0.8), 0.062, (0.24, 0.19), 0.5, -0.4),
        ("Emerald", emerald_outline(1.0, 0.8, 0.3), 0.05, (0.07, -0.12), 0.35, 0.9),
        ("Sapphire", ring_outline(10, 1.0, 0.85), 0.05, (-0.16, -0.05), 0.4, 1.2),
        ("Ruby", ring_outline(10, 1.0, 0.8), 0.05, (0.39, 0.06), 0.5, -0.9),
        ("Emerald", ring_outline(8, 1.0, 0.9), 0.04, (0.2, -0.02), 0.45, 0.2),
    ]
    occupied = []
    for mat, outline, size, (x, z), tilt, yaw in gems:
        g = gem(outline, size=size)
        n = v_norm(v_add(heap_n(x, z), (0.0, 0.0, tilt)))
        M = m_mul(frame_y(n), rot_y(yaw))
        y = heap_h(x, z) + size * 0.32
        acc.add(mat, g, M, (x, y, z))
        occupied.append((x, z, size * 0.9))
    # --- goblets
    cup, band, jewels, s = goblet_parts()
    piv = (0.0, 0.13 * s, 0.0)
    for (x, z, axis, spin, lift) in ((-0.27, -0.03, (-0.5, 0.6, 0.75), 0.4, 0.06), (0.29, -0.05, (0.55, 0.62, 0.68), 1.3, 0.065)):
        M = m_mul(frame_y(axis), rot_y(spin))
        pos = (x, heap_h(x, z) + lift, z)
        T_ = v_sub(pos, m_apply(M, piv))
        acc.add("Goblet", cup, M, T_)
        acc.add("Pearl", band, M, T_)
        for mat, jp in jewels.items():
            acc.add(mat, jp, M, T_)
        occupied.append((x, z, 0.1))
    # --- coins on the heap
    placed = 0
    tries = 0
    while placed < 80 and tries < 5000:
        tries += 1
        x = rng.uniform(-IX + 0.03, IX - 0.03)
        z = rng.uniform(-IZ + 0.03, IZ - 0.01)
        if any(math.hypot(x - ox, z - oz) < r for ox, oz, r in occupied):
            continue
        n = heap_n(x, z)
        tilt = rng.uniform(0.0, 0.5) if rng.random() < 0.8 else rng.uniform(0.7, 1.2)
        tax = rng.uniform(0, 2 * PI)
        tilt_m = m_mul(rot_y(tax), rot_x(tilt))
        y = heap_h(x, z) - COIN_T * 0.3 + (COIN_R * 0.5 * math.sin(tilt) if tilt > 0.6 else 0.0)
        place_coin(acc, (x, y, z), n, rng.uniform(0, 2 * PI), tilt_m)
        occupied.append((x, z, COIN_R * 0.75))
        placed += 1
    # coins spilling over the front rim
    for (x, ang) in ((-0.05, 0.5), (0.12, 0.7), (0.3, 0.45), (-0.2, 0.6)):
        place_coin(acc, (x, TOP + 0.016, HD - 0.01), (0, math.cos(ang), math.sin(ang)), rng.uniform(0, 6))
    # --- pearl strands
    PR = 0.0135
    pearl = sphere(PR, 8, 5)

    def strand(ctrl, closed=False):
        pts = ctrl + (ctrl[:3] if closed else [])
        if not closed:
            pts = [ctrl[0]] + ctrl + [ctrl[-1]]
        samples = []
        for i in range(1, len(pts) - 2):
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
            for k in range(40):
                t = k / 40.0
                t2, t3 = t * t, t * t * t
                samples.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                            + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in range(3)))
        out = [samples[0]]
        acc_d = 0.0
        for a, b in zip(samples, samples[1:]):
            acc_d += v_len(v_sub(b, a))
            if acc_d >= PR * 2.08:
                out.append(b)
                acc_d = 0.0
        return out

    def on_heap(x, z, lift=PR * 0.75):
        return (x, heap_h(x, z) + lift, z)

    zf = HD + 0.025 + PR + 0.002
    s1 = [on_heap(-0.4, -0.12), on_heap(-0.4, 0.05), on_heap(-0.4, 0.2), (-0.41, TOP + 0.03, HD - 0.01),
          (-0.415, TOP - 0.03, zf), (-0.40, TOP - 0.1, zf), (-0.36, TOP - 0.145, zf), (-0.32, TOP - 0.1, zf),
          (-0.31, TOP - 0.03, zf), (-0.30, TOP + 0.03, HD - 0.01), on_heap(-0.26, 0.2), on_heap(-0.18, 0.12),
          on_heap(-0.08, 0.17), on_heap(-0.03, 0.24)]
    s2 = [on_heap(0.12 + 0.13 * math.cos(2 * PI * k / 9), 0.13 + 0.075 * math.sin(2 * PI * k / 9)) for k in range(9)]
    for path, closed in ((s1, False), (s2, True)):
        for p in strand(path, closed):
            x, y, z = p
            if abs(x) < IX and abs(z) < IZ:
                y = max(y, heap_h(x, z) + PR * 0.6)
            acc.add("Pearl", pearl, I3, (x, y, z))
    return acc


def build_spilled(rng):
    acc = Acc()
    spots = [(-0.66, 0.42, 0.0), (-0.18, 0.55, 0.15), (0.12, 0.5, 0.0), (0.33, 0.56, 0.2),
             (0.74, 0.34, 0.1), (0.82, -0.08, 0.0), (-0.84, -0.05, 0.25), (-0.45, 0.62, 0.0)]
    for (x, z, tilt) in spots:
        e = 0.005
        n = v_norm((-(sand_h(x + e, z) - sand_h(x - e, z)) / (2 * e), 1.0, -(sand_h(x, z + e) - sand_h(x, z - e)) / (2 * e)))
        place_coin(acc, (x, max(sand_h(x, z) - 0.002, COIN_R * math.sin(tilt + 0.25) + 0.002), z), n, rng.uniform(0, 6), m_mul(rot_y(rng.uniform(0, 6)), rot_x(tilt)))
    # small stack + one leaning on the chest front
    for k in range(3):
        place_coin(acc, (0.62 + k * 0.003, max(sand_h(0.62, 0.44) - 0.002, 0.0) + k * COIN_T * 1.02, 0.44 + k * 0.002), (0, 1, 0), rng.uniform(0, 6))
    place_coin(acc, (-0.12, sand_h(-0.12, HD + 0.05) + COIN_R * 0.85, HD + 0.045), (0, 0.25, 1.0), 0.3)
    return acc


# --------------------------------------------------------------------------
# glTF writer
# --------------------------------------------------------------------------


class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors = [], []

    def view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        bv = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.bin += data
        self.views.append(bv)
        return len(self.views) - 1

    def acc_floats(self, vals, ncomp, typ, minmax=False):
        flat = [c for v in vals for c in v]
        data = struct.pack("<%df" % len(flat), *flat)
        a = {"bufferView": self.view(data, 34962), "componentType": 5126, "count": len(vals), "type": typ}
        if minmax:
            f32 = struct.unpack("<%df" % len(flat), data)
            a["min"] = [min(f32[i::ncomp]) for i in range(ncomp)]
            a["max"] = [max(f32[i::ncomp]) for i in range(ncomp)]
        self.accessors.append(a)
        return len(self.accessors) - 1

    def acc_indices(self, idx):
        if max(idx) < 65536:
            data, ct = struct.pack("<%dH" % len(idx), *idx), 5123
        else:
            data, ct = struct.pack("<%dI" % len(idx), *idx), 5125
        self.accessors.append({"bufferView": self.view(data, 34963), "componentType": ct, "count": len(idx), "type": "SCALAR",
                               "min": [min(idx)], "max": [max(idx)]})
        return len(self.accessors) - 1


def srgb_to_lin(c):
    return [round(((x / 255.0 + 0.055) / 1.055) ** 2.4 if x / 255.0 > 0.04045 else x / 255.0 / 12.92, 4) for x in c]


def main():
    rng = random.Random(1234)
    trng = random.Random(99)

    textures = {
        "wood": tex_wood(trng),
        "iron": tex_iron(trng),
        "brass": tex_brass(trng),
        "sand": tex_sand(trng),
        "coins": tex_coins(trng),
    }

    # name: (base colour sRGB 0-255 or None, texture, metallic, roughness, emissive linear, doubleSided)
    MATS = {
        "Wood": ((255, 255, 255), "wood", 0.0, 0.85, None, False),
        "WoodDark": ((90, 90, 90), "wood", 0.0, 0.9, None, False),
        "Iron": ((255, 255, 255), "iron", 0.55, 0.62, None, False),
        "Brass": ((255, 255, 255), "brass", 0.8, 0.38, None, False),
        "Gold": ((255, 196, 58), None, 0.85, 0.26, (0.10, 0.06, 0.0), False),
        "GoldHeap": ((255, 255, 255), "coins", 0.7, 0.36, (0.06, 0.035, 0.0), False),
        "Goblet": ((226, 170, 96), None, 0.9, 0.3, (0.03, 0.018, 0.0), False),
        "GobletInner": ((120, 82, 36), None, 0.7, 0.45, None, False),
        "Ruby": ((220, 16, 52), None, 0.0, 0.3, (0.12, 0.0, 0.015), False),
        "Emerald": ((24, 200, 52), None, 0.0, 0.3, (0.0, 0.09, 0.01), False),
        "Sapphire": ((30, 70, 235), None, 0.0, 0.3, (0.0, 0.015, 0.12), False),
        "Amethyst": ((220, 40, 190), None, 0.15, 0.1, (0.15, 0.0, 0.12), False),
        "Pearl": ((246, 236, 220), None, 0.05, 0.22, (0.04, 0.035, 0.03), False),
        "Sand": ((255, 255, 255), "sand", 0.0, 0.95, None, False),
        "Pebble": ((140, 136, 128), None, 0.0, 0.8, None, False),
        "Algae": ((104, 140, 48), None, 0.0, 0.7, None, True),
        "Barnacle": ((222, 212, 192), None, 0.0, 0.9, None, False),
        "Dark": ((14, 11, 9), None, 0.0, 0.9, None, False),
    }

    nodes_src = [
        ("Sand", build_sand()),
        ("ChestBody", build_body(rng)),
        ("Lid", build_lid(rng)),
        ("Treasure", build_treasure(rng)),
        ("SpilledCoins", build_spilled(rng)),
    ]

    g = GLB()
    tex_index, images, gl_textures = {}, [], []
    used_mats = []
    for _, acc in nodes_src:
        for m in acc.prims:
            if m not in used_mats:
                used_mats.append(m)
    for m in used_mats:
        tex = MATS[m][1]
        if tex and tex not in tex_index:
            w, h, buf = textures[tex]
            bv = g.view(png_bytes(w, h, buf))
            images.append({"name": tex, "bufferView": bv, "mimeType": "image/png"})
            gl_textures.append({"sampler": 0, "source": len(images) - 1})
            tex_index[tex] = len(gl_textures) - 1
    materials, mat_index = [], {}
    for m in used_mats:
        col, tex, met, rough, emi, ds = MATS[m]
        pbr = {"baseColorFactor": srgb_to_lin(col) + [1.0], "metallicFactor": met, "roughnessFactor": rough}
        if tex:
            pbr["baseColorTexture"] = {"index": tex_index[tex]}
        mat = {"name": m, "pbrMetallicRoughness": pbr}
        if emi:
            mat["emissiveFactor"] = list(emi)
        if ds:
            mat["doubleSided"] = True
        mat_index[m] = len(materials)
        materials.append(mat)

    meshes, nodes = [], []
    total = 0
    for name, acc in nodes_src:
        prims = []
        for m, pr in acc.prims.items():
            if not pr["i"]:
                continue
            total += len(pr["i"]) // 3
            prims.append({
                "attributes": {
                    "POSITION": g.acc_floats(pr["p"], 3, "VEC3", True),
                    "NORMAL": g.acc_floats(pr["n"], 3, "VEC3"),
                    "TEXCOORD_0": g.acc_floats(pr["uv"], 2, "VEC2"),
                },
                "indices": g.acc_indices(pr["i"]),
                "material": mat_index[m],
            })
        meshes.append({"name": name, "primitives": prims})
        node = {"name": name, "mesh": len(meshes) - 1}
        nodes.append(node)
        print("%-13s %6d tris" % (name, acc.tris()))
    # hierarchy: root -> Sand, ChestBody(-> Lid), Treasure, SpilledCoins
    nd = {n["name"]: i for i, n in enumerate(nodes)}
    nodes[nd["Lid"]]["translation"] = [round(c, 6) for c in HINGE]
    half = -LID_ANGLE / 2
    nodes[nd["Lid"]]["rotation"] = [round(math.sin(half), 7), 0.0, 0.0, round(math.cos(half), 7)]
    nodes[nd["ChestBody"]]["children"] = [nd["Lid"]]
    nodes.append({"name": "SunkenTreasureChest",
                  "children": [nd["Sand"], nd["ChestBody"], nd["Treasure"], nd["SpilledCoins"]]})
    root = len(nodes) - 1

    while len(g.bin) % 4:
        g.bin.append(0)
    gltf = {
        "asset": {"version": "2.0", "generator": "chest.py (python stdlib, hand-written glTF)"},
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [root]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": g.accessors,
        "bufferViews": g.views,
        "buffers": [{"byteLength": len(g.bin)}],
    }
    if images:
        gltf["images"] = images
        gltf["textures"] = gl_textures
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
    js = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(js) % 4:
        js += b" "
    total_len = 12 + 8 + len(js) + 8 + len(g.bin)
    with open(OUT_GLB, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(g.bin), 0x004E4942))
        f.write(bytes(g.bin))
    print("total %d triangles, %.1f KB -> %s" % (total, total_len / 1024.0, OUT_GLB))


if __name__ == "__main__":
    main()
