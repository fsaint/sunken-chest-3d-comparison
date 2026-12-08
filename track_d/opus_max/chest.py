#!/usr/bin/env python3
"""Sunken pirate treasure chest -- procedural glTF 2.0 (.glb) generator.

Pure Python 3 standard library: the geometry, the textures (PNG written with
zlib + struct) and the binary glTF container are all produced by hand.

    python3 chest.py            -> chest.glb next to this file

Deterministic (all randomness is seeded).  Conventions: glTF +Y up, the
chest front (padlock side) faces +Z, units are metres, origin = bottom centre
of the sand mound.  The lid is a separate node "Lid" whose translation lies
on the hinge axis and whose rotation holds the ~45 degree opening.
"""
import math
import struct
import json
import zlib
import random
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(HERE, "chest.glb")
TAU = 2.0 * math.pi

# =====================================================================
# small vector helpers (tuples)
# =====================================================================


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def vlen(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def norm(a):
    l = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


def madd(*terms):
    """madd(p, (v, s), (w, t)...) -> p + v*s + w*t"""
    x, y, z = terms[0]
    for v, s in terms[1:]:
        x += v[0] * s
        y += v[1] * s
        z += v[2] * s
    return (x, y, z)


def lerp(a, b, t):
    return a + (b - a) * t


def vlerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def rot_axis(axis, ang):
    """3x3 rotation matrix (tuple of rows) about a unit axis."""
    x, y, z = norm(axis)
    c, s = math.cos(ang), math.sin(ang)
    C = 1.0 - c
    return ((c + x * x * C, x * y * C - z * s, x * z * C + y * s),
            (y * x * C + z * s, c + y * y * C, y * z * C - x * s),
            (z * x * C - y * s, z * y * C + x * s, c + z * z * C))


def mat_mul(A, B):
    return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def mat_vec(M, v):
    return (M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2],
            M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2],
            M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2])


def mat_cols(x, y, z):
    """Matrix whose columns are the given axes (local -> world)."""
    return ((x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2]))


IDENT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def frame_from_normal(n, hint=(0.0, 1.0, 0.0)):
    """Orthonormal (t, b, n) with n given; t roughly perpendicular to hint."""
    n = norm(n)
    if abs(dot(n, hint)) > 0.95:
        hint = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 0.0, 1.0)
    t = norm(cross(hint, n))
    b = cross(n, t)
    return t, b, n


def mat_from_normal(n, spin=0.0, hint=(0.0, 1.0, 0.0)):
    """Rotation taking local +Y to n (local X/Z spun by 'spin' about n)."""
    t, b, nn = frame_from_normal(n, hint)
    c, s = math.cos(spin), math.sin(spin)
    x = add(mul(t, c), mul(b, s))
    z = cross(x, nn)
    return mat_cols(x, nn, z)


def srgb_to_lin(c):
    c = c / 255.0 if c > 1.0 else c
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_rgb(r, g, b):
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b))


# =====================================================================
# deterministic value noise
# =====================================================================


class Noise3:
    """Cheap 3D value noise + fbm, seeded."""

    def __init__(self, seed):
        rng = random.Random(seed)
        self.p = list(range(256))
        rng.shuffle(self.p)
        self.p += self.p
        self.v = [rng.random() * 2.0 - 1.0 for _ in range(256)]

    def _h(self, i, j, k):
        p = self.p
        return self.v[p[p[p[i & 255] + (j & 255)] + (k & 255)]]

    def __call__(self, x, y, z=0.0):
        ix, iy, iz = math.floor(x), math.floor(y), math.floor(z)
        fx, fy, fz = x - ix, y - iy, z - iz
        ux, uy, uz = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy), fz * fz * (3 - 2 * fz)
        h = self._h
        a = lerp(h(ix, iy, iz), h(ix + 1, iy, iz), ux)
        b = lerp(h(ix, iy + 1, iz), h(ix + 1, iy + 1, iz), ux)
        c = lerp(h(ix, iy, iz + 1), h(ix + 1, iy, iz + 1), ux)
        d = lerp(h(ix, iy + 1, iz + 1), h(ix + 1, iy + 1, iz + 1), ux)
        return lerp(lerp(a, b, uy), lerp(c, d, uy), uz)

    def fbm(self, x, y, z=0.0, octaves=4, gain=0.5, lac=2.0):
        s, a, f, tot = 0.0, 1.0, 1.0, 0.0
        for _ in range(octaves):
            s += a * self(x * f, y * f, z * f)
            tot += a
            a *= gain
            f *= lac
        return s / tot


# =====================================================================
# mesh container
# =====================================================================


class Mesh:
    """Triangle soup with per-vertex position / normal / uv / colour."""

    def __init__(self):
        self.P, self.N, self.T, self.C, self.I = [], [], [], [], []
        self.has_color = False

    def v(self, p, n, t=(0.0, 0.0), c=None):
        self.P.append(p)
        self.N.append(n)
        self.T.append(t)
        if c is not None:
            self.has_color = True
            if len(c) == 3:
                c = (c[0], c[1], c[2], 1.0)
        self.C.append(c)
        return len(self.P) - 1

    def tri(self, a, b, c):
        self.I.extend((a, b, c))

    def quad(self, a, b, c, d):
        self.I.extend((a, b, c, a, c, d))

    def extend(self, o):
        off = len(self.P)
        self.P += o.P
        self.N += o.N
        self.T += o.T
        self.C += o.C
        if o.has_color:
            self.has_color = True
        self.I += [i + off for i in o.I]
        return self

    def xform(self, M=IDENT, t=(0.0, 0.0, 0.0), s=1.0):
        """In place: p -> M*(s*p) + t (M must be a rotation)."""
        self.P = [add(mat_vec(M, mul(p, s)), t) for p in self.P]
        self.N = [norm(mat_vec(M, n)) for n in self.N]
        return self

    def scale3(self, sx, sy, sz):
        """Non-uniform scale about the origin with correct normals."""
        self.P = [(p[0] * sx, p[1] * sy, p[2] * sz) for p in self.P]
        self.N = [norm((n[0] / sx, n[1] / sy, n[2] / sz)) for n in self.N]
        return self

    def paint(self, c):
        self.has_color = True
        c = c if len(c) == 4 else (c[0], c[1], c[2], 1.0)
        self.C = [c] * len(self.P)
        return self

    def fix_winding(self):
        """Make every triangle wind counter-clockwise around its vertex normals."""
        P, N, I = self.P, self.N, self.I
        for k in range(0, len(I), 3):
            a, b, c = I[k], I[k + 1], I[k + 2]
            fn = cross(sub(P[b], P[a]), sub(P[c], P[a]))
            nn = add(add(N[a], N[b]), N[c])
            if dot(fn, nn) < 0.0:
                I[k + 1], I[k + 2] = c, b

    def ntris(self):
        return len(self.I) // 3


# =====================================================================
# 2D polygon helpers
# =====================================================================


def poly_area(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return 0.5 * s


def ensure_ccw(pts):
    return pts if poly_area(pts) > 0 else pts[::-1]


def offset_poly(pts, d):
    """Offset a CCW polygon outward by d (negative d = inset), miter joins."""
    n = len(pts)
    out = []
    for i in range(n):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        l0 = math.hypot(x1 - x0, y1 - y0) or 1e-9
        l1 = math.hypot(x2 - x1, y2 - y1) or 1e-9
        n0 = ((y1 - y0) / l0, -(x1 - x0) / l0)
        n1 = ((y2 - y1) / l1, -(x2 - x1) / l1)
        k = max(0.25, 1.0 + n0[0] * n1[0] + n0[1] * n1[1])
        out.append((x1 + (n0[0] + n1[0]) * d / k, y1 + (n0[1] + n1[1]) * d / k))
    return out


def round_poly(pts, radius, seg=3):
    """Replace each corner of a closed polygon by a circular fillet.
    radius may be a number or a per-vertex list (0 = keep sharp)."""
    n = len(pts)
    out = []
    for i in range(n):
        r = radius[i] if isinstance(radius, (list, tuple)) else radius
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        if r <= 0:
            out.append(p1)
            continue
        d0 = (p0[0] - p1[0], p0[1] - p1[1])
        d1 = (p2[0] - p1[0], p2[1] - p1[1])
        l0, l1 = math.hypot(*d0), math.hypot(*d1)
        if l0 < 1e-9 or l1 < 1e-9:
            out.append(p1)
            continue
        d0 = (d0[0] / l0, d0[1] / l0)
        d1 = (d1[0] / l1, d1[1] / l1)
        cosang = clamp(d0[0] * d1[0] + d0[1] * d1[1], -1.0, 1.0)
        ang = math.acos(cosang)
        if ang > math.pi - 1e-3 or ang < 1e-3:
            out.append(p1)
            continue
        tlen = r / math.tan(ang / 2.0)
        tlen = min(tlen, 0.45 * l0, 0.45 * l1)
        rr = tlen * math.tan(ang / 2.0)
        a = (p1[0] + d0[0] * tlen, p1[1] + d0[1] * tlen)
        b = (p1[0] + d1[0] * tlen, p1[1] + d1[1] * tlen)
        bis = (d0[0] + d1[0], d0[1] + d1[1])
        bl = math.hypot(*bis)
        bis = (bis[0] / bl, bis[1] / bl)
        cdist = rr / math.sin(ang / 2.0)
        c = (p1[0] + bis[0] * cdist, p1[1] + bis[1] * cdist)
        a0 = math.atan2(a[1] - c[1], a[0] - c[0])
        a1 = math.atan2(b[1] - c[1], b[0] - c[0])
        da = a1 - a0
        while da > math.pi:
            da -= TAU
        while da < -math.pi:
            da += TAU
        for k in range(seg + 1):
            t = a0 + da * k / seg
            out.append((c[0] + rr * math.cos(t), c[1] + rr * math.sin(t)))
    return out


def poly_simple(pts):
    """True if no two non-adjacent edges of the closed polygon intersect."""
    n = len(pts)

    def cr(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = pts[j], pts[(j + 1) % n]
            if max(a[0], b[0]) < min(c[0], d[0]) or max(c[0], d[0]) < min(a[0], b[0]):
                continue
            if max(a[1], b[1]) < min(c[1], d[1]) or max(c[1], d[1]) < min(a[1], b[1]):
                continue
            d1, d2 = cr(a, b, c), cr(a, b, d)
            d3, d4 = cr(c, d, a), cr(c, d, b)
            if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
                return False
    return True


def dedupe(pts, tol=1e-6):
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append(p)
    while len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


BEVEL_FIXES = [0]


def triangulate(pts):
    """Ear clipping for a simple CCW polygon -> list of index triples.
    Collinear / duplicate vertices are skipped (they lie on edges)."""
    n = len(pts)
    if n < 3:
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    sc = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    eps = 1e-9 * sc * sc
    idx = list(range(n))
    tris = []

    def cr(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    guard = 0
    while len(idx) > 3 and guard < 50000:
        guard += 1
        m = len(idx)
        dropped = False
        for k in range(m):
            if abs(cr(pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % m]])) <= eps:
                idx.pop(k)
                dropped = True
                break
        if dropped:
            continue
        best = None
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = pts[i0], pts[i1], pts[i2]
            area = cr(a, b, c)
            if area <= eps:
                continue
            ok = True
            for j in idx:
                if j == i0 or j == i1 or j == i2:
                    continue
                p = pts[j]
                if cr(a, b, p) > eps and cr(b, c, p) > eps and cr(c, a, p) > eps:
                    ok = False
                    break
            if ok:
                best = k
                break
        if best is None:      # numerical trouble: clip the most convex corner
            best = max(range(m), key=lambda k: cr(pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % m]]))
        tris.append((idx[best - 1], idx[best], idx[(best + 1) % m]))
        idx.pop(best)
    if len(idx) == 3 and abs(cr(pts[idx[0]], pts[idx[1]], pts[idx[2]])) > eps:
        tris.append(tuple(idx))
    return tris


def rect_pts(u0, v0, u1, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def clip_poly(pts, a, b, c):
    """Sutherland-Hodgman: keep the part where a*x + b*y <= c."""
    out = []
    n = len(pts)
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        dp = a * p[0] + b * p[1] - c
        dq = a * q[0] + b * q[1] - c
        if dp <= 0:
            out.append(p)
        if (dp < 0 < dq) or (dq < 0 < dp):
            t = dp / (dp - dq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return dedupe(out)


# =====================================================================
# primitive builders
# =====================================================================


def extrude(m, prof, O, U, V, Wd, w0, w1, bevel=0.0, smooth=40.0, cap0=True, cap1=True,
            uvfn=None, uvs=1.0, color=None):
    """Extrude a 2D profile (coords along U,V from origin O) along Wd from w0 to w1.
    Wd should be cross(U, V).  w0/w1 may be callables f(u, v) for sheared ends.
    bevel > 0 adds a chamfer ring at both ends shaded like a rounded edge."""
    prof = ensure_ccw(dedupe(list(prof)))
    n = len(prof)
    if bevel > 0:
        while bevel > 1e-4 and not poly_simple(offset_poly(prof, -bevel)):
            bevel *= 0.5
            BEVEL_FIXES[0] += 1
        if bevel <= 1e-4:
            bevel = 0.0
    en = []
    for i in range(n):
        a, b = prof[i], prof[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dx, dy) or 1e-9
        en.append((dy / l, -dx / l))
    ct = math.cos(math.radians(smooth))
    vstart, vend = [], []
    for i in range(n):
        n0, n1 = en[i - 1], en[i]
        if n0[0] * n1[0] + n0[1] * n1[1] >= ct:
            s = (n0[0] + n1[0], n0[1] + n1[1])
            l = math.hypot(*s) or 1e-9
            s = (s[0] / l, s[1] / l)
            vend.append(s)
            vstart.append(s)
        else:
            vend.append(n0)
            vstart.append(n1)
    per = [0.0]
    for i in range(n):
        a, b = prof[i], prof[(i + 1) % n]
        per.append(per[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))

    def Wf(ws, u, v):
        return ws(u, v) if callable(ws) else ws

    if bevel > 0:
        ins = offset_poly(prof, -bevel)
        rings = [(ins, w0, 0.0, -1), (prof, w0, bevel, 0), (prof, w1, -bevel, 0), (ins, w1, 0.0, 1)]
    else:
        rings = [(prof, w0, 0.0, 0), (prof, w1, 0.0, 0)]

    def P3(u, v, w):
        return (O[0] + U[0] * u + V[0] * v + Wd[0] * w,
                O[1] + U[1] * u + V[1] * v + Wd[1] * w,
                O[2] + U[2] * u + V[2] * v + Wd[2] * w)

    def N3(a, b, c):
        return norm((U[0] * a + V[0] * b + Wd[0] * c,
                     U[1] * a + V[1] * b + Wd[1] * c,
                     U[2] * a + V[2] * b + Wd[2] * c))

    for i in range(n):
        j = (i + 1) % n
        nA, nB = vstart[i], vend[j]
        prev = None
        for (pts, ws, wo, kind) in rings:
            ua, va = pts[i]
            ub, vb = pts[j]
            wa = Wf(ws, prof[i][0], prof[i][1]) + wo
            wb = Wf(ws, prof[j][0], prof[j][1]) + wo
            if kind == 0:
                na, nb = N3(nA[0], nA[1], 0.0), N3(nB[0], nB[1], 0.0)
            else:
                na = N3(nA[0] * 0.35, nA[1] * 0.35, kind)
                nb = N3(nB[0] * 0.35, nB[1] * 0.35, kind)
            if uvfn:
                ta = uvfn(ua, va, wa, per[i], 'side')
                tb = uvfn(ub, vb, wb, per[i + 1], 'side')
            else:
                ta, tb = (wa * uvs, per[i] * uvs), (wb * uvs, per[i + 1] * uvs)
            ia = m.v(P3(ua, va, wa), na, ta, color)
            ib = m.v(P3(ub, vb, wb), nb, tb, color)
            if prev:
                m.quad(prev[0], prev[1], ib, ia)
            prev = (ia, ib)
    for (pts, ws, wo, kind), cap, sgn in ((rings[0], cap0, -1), (rings[-1], cap1, 1)):
        if not cap:
            continue
        tris = triangulate(pts)
        nn = N3(0.0, 0.0, sgn)
        base = []
        for k, (u, v) in enumerate(pts):
            w = Wf(ws, prof[k][0], prof[k][1]) + wo
            t = uvfn(u, v, w, 0.0, 'cap') if uvfn else (u * uvs, v * uvs)
            base.append(m.v(P3(u, v, w), nn, t, color))
        for a, b, c in tris:
            if sgn > 0:
                m.tri(base[a], base[b], base[c])
            else:
                m.tri(base[a], base[c], base[b])
    return m


def lathe(m, prof, nseg, smooth=50.0, color=None, M=IDENT, O=(0.0, 0.0, 0.0), uscale=1.0,
          vscale=1.0, a0=0.0, a1=TAU):
    """Revolve an (r, y) profile about +Y.  Profile normal = (dy, -dr)."""
    n = len(prof)
    en = []
    for i in range(n - 1):
        (r0, y0), (r1, y1) = prof[i], prof[i + 1]
        dr, dy = r1 - r0, y1 - y0
        l = math.hypot(dr, dy) or 1e-9
        en.append((dy / l, -dr / l))
    ct = math.cos(math.radians(smooth))
    per = [0.0]
    for i in range(n - 1):
        per.append(per[-1] + math.hypot(prof[i + 1][0] - prof[i][0], prof[i + 1][1] - prof[i][1]))
    angs = [a0 + (a1 - a0) * k / nseg for k in range(nseg + 1)]
    cs = [(math.cos(a), math.sin(a)) for a in angs]

    def vn(i, end):
        e = en[i]
        o = i - 1 if not end else i + 1
        if 0 <= o < n - 1 and e[0] * en[o][0] + e[1] * en[o][1] >= ct:
            s = (e[0] + en[o][0], e[1] + en[o][1])
            l = math.hypot(*s) or 1e-9
            return (s[0] / l, s[1] / l)
        return e

    for i in range(n - 1):
        (r0, y0), (r1, y1) = prof[i], prof[i + 1]
        na, nb = vn(i, False), vn(i, True)
        ra, rb = [], []
        for k, (c, s) in enumerate(cs):
            u = k / nseg * uscale
            pa = add(O, mat_vec(M, (r0 * c, y0, -r0 * s)))
            pb = add(O, mat_vec(M, (r1 * c, y1, -r1 * s)))
            nA = mat_vec(M, (na[0] * c, na[1], -na[0] * s))
            nB = mat_vec(M, (nb[0] * c, nb[1], -nb[0] * s))
            ra.append(m.v(pa, norm(nA), (u, per[i] * vscale), color))
            rb.append(m.v(pb, norm(nB), (u, per[i + 1] * vscale), color))
        for k in range(nseg):
            if r0 < 1e-7:
                m.tri(ra[k], rb[k], rb[k + 1])
            elif r1 < 1e-7:
                m.tri(ra[k], rb[k], ra[k + 1])
            else:
                m.quad(ra[k], rb[k], rb[k + 1], ra[k + 1])
    return m


def sphere(m, center, r, nseg=8, nring=6, color=None, sy=1.0):
    prof = [(r * math.sin(math.pi * i / nring), -r * sy * math.cos(math.pi * i / nring))
            for i in range(nring + 1)]
    return lathe(m, prof, nseg, smooth=89.0, color=color, O=center)


def tube(m, path, radius, nseg=8, closed=False, cap=True, color=None, radii=None, uscale=1.0):
    """Sweep a circle along a 3D polyline using parallel-transport frames."""
    npts = len(path)
    tans = []
    for i in range(npts):
        if closed:
            t = sub(path[(i + 1) % npts], path[i - 1])
        else:
            t = sub(path[min(i + 1, npts - 1)], path[max(i - 1, 0)])
        tans.append(norm(t))
    nrm = frame_from_normal(tans[0])[0]
    frames = []
    for i in range(npts):
        t = tans[i]
        nrm = norm(sub(nrm, mul(t, dot(nrm, t))))
        frames.append((nrm, cross(t, nrm)))
    rings = []
    count = npts + (1 if closed else 0)
    arc = 0.0
    for ii in range(count):
        i = ii % npts
        if ii > 0:
            arc += vlen(sub(path[i], path[(ii - 1) % npts]))
        nn, bb = frames[i]
        r = radii[i] if radii else radius
        ring = []
        for k in range(nseg + 1):
            a = TAU * k / nseg
            d = add(mul(nn, math.cos(a)), mul(bb, math.sin(a)))
            ring.append(m.v(add(path[i], mul(d, r)), d, (arc * uscale, k / nseg), color))
        rings.append(ring)
    for ii in range(count - 1):
        A, B = rings[ii], rings[ii + 1]
        for k in range(nseg):
            m.quad(A[k], B[k], B[k + 1], A[k + 1])
    if cap and not closed:
        for idx, sgn in ((0, -1.0), (npts - 1, 1.0)):
            nn, bb = frames[idx]
            t = mul(tans[idx], sgn)
            r = radii[idx] if radii else radius
            c = m.v(path[idx], t, (0.5, 0.5), color)
            ring = [m.v(add(path[idx], mul(add(mul(nn, math.cos(TAU * k / nseg)), mul(bb, math.sin(TAU * k / nseg))), r)),
                        t, (0.5, 0.5), color) for k in range(nseg)]
            for k in range(nseg):
                m.tri(c, ring[k], ring[(k + 1) % nseg])
    return m


def torus(m, center, M, R, r, nu=24, nv=8, color=None, a0=0.0, a1=TAU):
    """Torus in the local XY plane (axis = local Z), placed by rotation M."""
    full = abs(a1 - a0 - TAU) < 1e-9
    nsteps = nu
    pts = []
    for i in range(nsteps + (0 if full else 1)):
        a = a0 + (a1 - a0) * i / nsteps
        pts.append(add(center, mat_vec(M, (R * math.cos(a), R * math.sin(a), 0.0))))
    return tube(m, pts, r, nv, closed=full, cap=not full, color=color)


def face_normals_smooth(m, start=0):
    """Recompute smooth vertex normals for vertices >= start by face accumulation."""
    acc = {}
    P, I = m.P, m.I
    for k in range(0, len(I), 3):
        a, b, c = I[k], I[k + 1], I[k + 2]
        if a < start and b < start and c < start:
            continue
        fn = cross(sub(P[b], P[a]), sub(P[c], P[a]))
        for v in (a, b, c):
            if v >= start:
                o = acc.get(v, (0.0, 0.0, 0.0))
                acc[v] = add(o, fn)
    for v, n in acc.items():
        if vlen(n) > 1e-12:
            m.N[v] = norm(n)


def gem_brilliant(m, n, rx, rz, crown, table, pav, girdle, base_rgb, rng, sparkle=0.35):
    """Faceted round/oval brilliant, girdle in the XZ plane, table up (+Y).  Flat shaded."""
    g = girdle * 0.5
    half = math.pi / n

    def ring(rad, y, off):
        return [(rad * rx * math.cos(TAU * i / n + off), y, rad * rz * math.sin(TAU * i / n + off)) for i in range(n)]
    G = ring(1.0, g, 0.0)
    B = ring(1.0, -g, 0.0)
    C = ring(0.84, g + crown * 0.55, half)
    T = ring(table, g + crown, 0.0)
    Q = ring(0.52, -g - pav * 0.55, half)
    cul = (0.0, -g - pav, 0.0)
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.append((G[i], C[i], G[j]))
        faces.append((C[i], C[j], G[j]))
        faces.append((C[i], T[j], C[j]))
        faces.append((C[i], T[i], T[j]))
        faces.append((G[i], G[j], B[j], B[i]))
        faces.append((B[i], B[j], Q[i]))
        faces.append((Q[i], B[j], Q[j]))
        faces.append((Q[i], Q[j], cul))
    faces.append(tuple(T))
    _emit_flat(m, faces, base_rgb, rng, sparkle)


def gem_emerald(m, a, b, corner, crown, pav, girdle, base_rgb, rng, sparkle=0.35):
    """Step-cut (emerald cut) octagonal gem, long axis X, table up."""
    g = girdle * 0.5
    oct8 = [(-a + corner, -b), (a - corner, -b), (a, -b + corner), (a, b - corner),
            (a - corner, b), (-a + corner, b), (-a, b - corner), (-a, -b + corner)]

    def ring3(pts, y):
        return [(p[0], y, p[1]) for p in pts]
    rings_up = [ring3(oct8, g), ring3(offset_poly(oct8, -0.18 * b), g + crown * 0.55),
                ring3(offset_poly(oct8, -0.38 * b), g + crown)]
    rings_dn = [ring3(oct8, -g), ring3(offset_poly(oct8, -0.25 * b), -g - pav * 0.45),
                ring3(offset_poly(oct8, -0.55 * b), -g - pav * 0.8)]
    keel_x = a - b
    last = rings_dn[-1]
    keel = [(clamp(p[0], -keel_x, keel_x), -g - pav, 0.0) for p in last]
    faces = []
    for r0, r1 in zip(rings_up[:-1], rings_up[1:]):
        for i in range(8):
            j = (i + 1) % 8
            faces.append((r0[i], r0[j], r1[j], r1[i]))
    faces.append(tuple(rings_up[-1][::-1]))
    for i in range(8):
        j = (i + 1) % 8
        faces.append((rings_up[0][i], rings_dn[0][i], rings_dn[0][j], rings_up[0][j]))
    seq = rings_dn + [keel]
    for r0, r1 in zip(seq[:-1], seq[1:]):
        for i in range(8):
            j = (i + 1) % 8
            faces.append((r0[i], r1[i], r1[j], r0[j]))
    _emit_flat(m, faces, base_rgb, rng, sparkle)


def _emit_flat(m, faces, base_rgb, rng, sparkle):
    """Emit polygons (planar, convex) with flat normals, outward-oriented away from
    the local origin, each facet with a slightly different tint (fake dispersion)."""
    for f in faces:
        pts = list(f)
        # drop duplicate consecutive points (degenerate keel quads)
        q = []
        for p in pts:
            if not q or vlen(sub(p, q[-1])) > 1e-9:
                q.append(p)
        if len(q) > 2 and vlen(sub(q[0], q[-1])) < 1e-9:
            q.pop()
        if len(q) < 3:
            continue
        nrm = (0.0, 0.0, 0.0)
        for i in range(1, len(q) - 1):
            nrm = add(nrm, cross(sub(q[i], q[0]), sub(q[i + 1], q[0])))
        if vlen(nrm) < 1e-12:
            continue
        cen = mul(add(add(q[0], q[1]), q[-1]), 1.0 / 3.0)
        if dot(nrm, cen) < 0:
            q = q[::-1]
            nrm = mul(nrm, -1.0)
        nrm = norm(nrm)
        k = 0.35 + 0.65 * rng.random() ** 0.6
        if nrm[1] > 0.3 and rng.random() < sparkle:
            w = rng.uniform(0.35, 0.7)
            c = tuple(clamp(base_rgb[i] * (1 - w) + w) for i in range(3)) + (1.0,)
        else:
            c = (base_rgb[0] * k, base_rgb[1] * k, base_rgb[2] * k, 1.0)
        idx = [m.v(p, nrm, (0.5, 0.5), c) for p in q]
        for i in range(1, len(idx) - 1):
            m.tri(idx[0], idx[i], idx[i + 1])


def subdivide_tris(pts, tris, levels):
    """Midpoint-subdivide a 2D triangulation; returns (pts, tris)."""
    pts = list(pts)
    for _ in range(levels):
        cache = {}
        out = []

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                pa, pb = pts[a], pts[b]
                pts.append(((pa[0] + pb[0]) * 0.5, (pa[1] + pb[1]) * 0.5))
                cache[key] = len(pts) - 1
            return cache[key]
        for a, b, c in tris:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            out += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
        tris = out
    return pts, tris


def decal(m, poly, surf, thick=0.004, edge=0.35, subdiv=2, color=None, sink=0.003,
          bump=None, uvscale=4.0):
    """Thin raised slab following a surface.  poly: CCW polygon in surface coords
    (s, t); surf(s, t) -> (point, unit normal).  Edges are bevelled down."""
    poly = ensure_ccw(list(poly))
    tris = triangulate(poly)
    pts, tris = subdivide_tris(poly, tris, subdiv)
    ecount = {}
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            k = (min(e), max(e))
            ecount[k] = ecount.get(k, 0) + 1
    bverts = set()
    bedges = []
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            if ecount[(min(e), max(e))] == 1:
                bverts.update(e)
                bedges.append(e)
    start = len(m.P)
    vid = {}
    base = {}
    for i, (s, t) in enumerate(pts):
        p, nn = surf(s, t)
        h = thick * (edge if i in bverts else 1.0)
        if bump and i not in bverts:
            h *= bump(s, t)
        base[i] = (p, nn)
        col = color(s, t) if callable(color) else color
        vid[i] = m.v(add(p, mul(nn, h)), nn, (s * uvscale, t * uvscale), col)
    for a, b, c in tris:
        m.tri(vid[a], vid[b], vid[c])
    face_normals_smooth(m, start)
    # side walls
    for a, b in bedges:
        pa, na = base[a]
        pb, nb = base[b]
        ta, tb = add(pa, mul(na, thick * edge)), add(pb, mul(nb, thick * edge))
        ba, bb = sub(pa, mul(na, sink)), sub(pb, mul(nb, sink))
        out = norm(cross(sub(pb, pa), add(na, nb)))
        ca_ = color(*pts[a]) if callable(color) else color
        cb_ = color(*pts[b]) if callable(color) else color
        i0 = m.v(ta, out, (0, 0), ca_)
        i1 = m.v(tb, out, (0, 0), cb_)
        i2 = m.v(bb, out, (0, 0), cb_)
        i3 = m.v(ba, out, (0, 0), ca_)
        m.quad(i0, i3, i2, i1)
    return m


def plane_surf(O, S, T):
    """Surface mapping for a flat face: p = O + S*s + T*t, normal = S x T."""
    nn = norm(cross(S, T))

    def f(s, t):
        return (madd(O, (S, s), (T, t)), nn)
    return f


# =====================================================================
# textures (pure python -> PNG)
# =====================================================================


def png_encode(w, h, ch, data):
    """Encode 8-bit grey/GA/RGB/RGBA pixels as PNG, adaptive per-row filters."""
    ctype = {1: 0, 2: 4, 3: 2, 4: 6}[ch]
    stride = w * ch
    raw = bytearray()
    prev = bytes(stride)
    for y in range(h):
        row = bytes(data[y * stride:(y + 1) * stride])
        cand = [(0, row)]
        sub_f = bytes([(row[i] - (row[i - ch] if i >= ch else 0)) & 255 for i in range(stride)])
        up_f = bytes([(row[i] - prev[i]) & 255 for i in range(stride)])
        avg_f = bytes([(row[i] - (((row[i - ch] if i >= ch else 0) + prev[i]) >> 1)) & 255 for i in range(stride)])
        cand += [(1, sub_f), (2, up_f), (3, avg_f)]
        best = min(cand, key=lambda c: sum(b if b < 128 else 256 - b for b in c[1]))
        raw.append(best[0])
        raw += best[1]
        prev = row

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload +
                struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def noise_layer(w, h, fx, fy, seed):
    """Tileable smooth value noise in [0,1] with fx x fy lattice cells."""
    rng = random.Random(seed)
    grid = [[rng.random() for _ in range(fx)] for _ in range(fy)]
    cols = []
    for x in range(w):
        gx = x * fx / w
        ix = int(gx)
        t = gx - ix
        cols.append((ix % fx, (ix + 1) % fx, t * t * (3 - 2 * t)))
    out = []
    for y in range(h):
        gy = y * fy / h
        iy = int(gy)
        t = gy - iy
        t = t * t * (3 - 2 * t)
        r0, r1 = grid[iy % fy], grid[(iy + 1) % fy]
        row = [a + (b - a) * t for a, b in zip(r0, r1)]
        out.extend([row[i0] + (row[i1] - row[i0]) * tx for i0, i1, tx in cols])
    return out


def fbm_layer(w, h, fx, fy, octaves, seed, gain=0.5):
    acc = None
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        L = noise_layer(w, h, fx << o, fy << o, seed + 101 * o)
        acc = [amp * l for l in L] if acc is None else [a + amp * l for a, l in zip(acc, L)]
        tot += amp
        amp *= gain
    inv = 1.0 / tot
    return [a * inv for a in acc]


def normal_map(w, h, height, strength):
    """Tangent-space (OpenGL / glTF convention) normal map from a height list."""
    out = bytearray(w * h * 3)
    for y in range(h):
        ru = ((y - 1) % h) * w
        rd = ((y + 1) % h) * w
        rc = y * w
        for x in range(w):
            xl, xr = (x - 1) % w, (x + 1) % w
            dx = (height[rc + xr] - height[rc + xl]) * strength
            dy = (height[rd + x] - height[ru + x]) * strength
            inv = 1.0 / math.sqrt(dx * dx + dy * dy + 1.0)
            o = (rc + x) * 3
            out[o] = int((-dx * inv * 0.5 + 0.5) * 255 + 0.5)
            out[o + 1] = int((dy * inv * 0.5 + 0.5) * 255 + 0.5)
            out[o + 2] = int((inv * 0.5 + 0.5) * 255 + 0.5)
    return out


def _px(v):
    return 0 if v <= 0 else 255 if v >= 255 else int(v + 0.5)


WOOD_BANDS = 4


def tex_wood(W=1024, Hh=512, seed=11):
    big = fbm_layer(W, Hh, 4, 4, 3, seed)
    warp = fbm_layer(W, Hh, 5, 16, 3, seed + 1)
    fib = noise_layer(W, Hh, 128, 256, seed + 2)
    fib2 = noise_layer(W, Hh, 40, 96, seed + 3)
    blot = fbm_layer(W, Hh, 6, 8, 3, seed + 4)
    scr = noise_layer(W, Hh, 20, 192, seed + 5)
    stain = fbm_layer(W, Hh, 3, 8, 3, seed + 6)
    rng = random.Random(seed)
    bh = Hh // WOOD_BANDS
    freqs = [rng.uniform(5.0, 8.0) for _ in range(WOOD_BANDS)]
    phase = [rng.random() for _ in range(WOOD_BANDS)]
    tones = [rng.uniform(-0.12, 0.12) for _ in range(WOOD_BANDS)]
    knots = []
    for b in range(WOOD_BANDS):
        for _ in range(rng.choice((0, 1, 1, 2))):
            knots.append((rng.uniform(0, W), b * bh + rng.uniform(0.3, 0.7) * bh, rng.uniform(10, 18)))
    col = bytearray(W * Hh * 3)
    hgt = [0.0] * (W * Hh)
    dark = (50, 60, 62)
    light = (94, 106, 104)
    for y in range(Hh):
        b = y // bh
        vb = (y - b * bh + 0.5) / bh
        e = min(vb, 1.0 - vb)
        edge = smoothstep(0.0, 0.09, e)
        fq, ph, tn = freqs[b], phase[b], tones[b]
        kn = [k for k in knots if abs(k[1] - y) < 3 * k[2]]
        for x in range(W):
            i = y * W + x
            gv = vb * fq + warp[i] * 2.4 + ph
            kd = 0.0
            for kx, ky, kr in kn:
                dxk = x - kx
                if dxk > W / 2:
                    dxk -= W
                elif dxk < -W / 2:
                    dxk += W
                dd = (dxk * dxk) / (kr * kr * 6.0) + ((y - ky) ** 2) / (kr * kr)
                if dd < 9.0:
                    infl = math.exp(-dd)
                    gv += infl * 1.6
                    kd = max(kd, infl)
            f = gv - math.floor(gv)
            tri = abs(f - 0.5) * 2.0
            line = smoothstep(0.6, 0.97, tri)
            t = clamp(big[i] * 1.6 - 0.3 + tn)
            k = (0.93 + 0.12 * fib[i]) * (1.0 - 0.16 * line) * (0.93 + 0.14 * fib2[i])
            k *= (0.55 + 0.45 * edge)
            k *= 1.0 - 0.55 * smoothstep(0.55, 0.95, kd)
            r = (dark[0] + (light[0] - dark[0]) * t) * k
            g = (dark[1] + (light[1] - dark[1]) * t) * k
            bb = (dark[2] + (light[2] - dark[2]) * t) * k
            s = smoothstep(0.62, 0.78, scr[i]) * edge
            if s > 0:
                r += (132 - r) * 0.3 * s
                g += (138 - g) * 0.3 * s
                bb += (130 - bb) * 0.3 * s
            st = smoothstep(0.6, 0.75, stain[i])
            if st > 0:
                r += (96 - r) * 0.35 * st
                g += (78 - g) * 0.35 * st
                bb += (60 - bb) * 0.35 * st
            a = smoothstep(0.64, 0.8, blot[i]) * smoothstep(0.3, 0.7, fib2[i])
            if a > 0:
                r += (74 - r) * 0.5 * a
                g += (98 - g) * 0.5 * a
                bb += (56 - bb) * 0.5 * a
            o = i * 3
            col[o] = _px(r)
            col[o + 1] = _px(g)
            col[o + 2] = _px(bb)
            hgt[i] = (0.55 * edge - 0.22 * line + 0.18 * fib[i] + 0.1 * fib2[i]
                      - 0.25 * kd + 0.1 * s)
    return col, normal_map(W, Hh, hgt, 5.0)


def tex_metal(kind, S=256, seed=21):
    """Iron (rusty) or brass (tarnished): albedo, ORM (metal/rough), normal."""
    mot = fbm_layer(S, S, 4, 4, 4, seed)
    patch = fbm_layer(S, S, 5, 5, 4, seed + 1)
    pit = noise_layer(S, S, 64, 64, seed + 2)
    fine = noise_layer(S, S, 128, 128, seed + 3)
    spots = fbm_layer(S, S, 8, 8, 3, seed + 4)
    col = bytearray(S * S * 3)
    orm = bytearray(S * S * 3)
    hgt = [0.0] * (S * S)
    for i in range(S * S):
        m = mot[i]
        if kind == "iron":
            base = (50 + 46 * m, 52 + 46 * m, 58 + 46 * m)
            rm = smoothstep(0.6, 0.74, patch[i]) * (0.55 + 0.45 * pit[i])
            rc = (94 + 24 * pit[i], 66 + 14 * pit[i], 50 + 8 * pit[i])
            wear = smoothstep(0.7, 0.8, spots[i]) * (1 - rm)
            r = base[0] + (rc[0] - base[0]) * rm + 26 * wear
            g = base[1] + (rc[1] - base[1]) * rm + 26 * wear
            b = base[2] + (rc[2] - base[2]) * rm + 28 * wear
            k = 0.9 + 0.2 * fine[i]
            rough = 0.42 + 0.45 * rm + 0.1 * fine[i] - 0.15 * wear
            metal = 0.85 - 0.75 * rm
            hgt[i] = 0.35 * m + 0.4 * rm * pit[i] + 0.25 * fine[i]
        else:
            base = (158 + 48 * m, 124 + 40 * m, 64 + 22 * m)
            tm = smoothstep(0.5, 0.78, patch[i]) * 0.85
            tc = (118 + 20 * pit[i], 96 + 16 * pit[i], 58 + 8 * pit[i])
            vm = smoothstep(0.72, 0.82, spots[i]) * tm
            r = base[0] + (tc[0] - base[0]) * tm
            g = base[1] + (tc[1] - base[1]) * tm
            b = base[2] + (tc[2] - base[2]) * tm
            r += (92 - r) * vm * 0.8
            g += (122 - g) * vm * 0.8
            b += (98 - b) * vm * 0.8
            k = 0.92 + 0.16 * fine[i]
            rough = 0.3 + 0.4 * tm + 0.08 * fine[i]
            metal = 0.9 - 0.5 * tm - 0.3 * vm
            hgt[i] = 0.3 * m + 0.25 * tm * pit[i] + 0.15 * fine[i]
        o = i * 3
        col[o], col[o + 1], col[o + 2] = _px(r * k), _px(g * k), _px(b * k)
        orm[o], orm[o + 1], orm[o + 2] = 255, _px(clamp(rough) * 255), _px(clamp(metal) * 255)
    return col, orm, normal_map(S, S, hgt, 3.0)


def tex_sand(S=512, seed=31):
    big = fbm_layer(S, S, 4, 4, 4, seed)
    mid = noise_layer(S, S, 48, 48, seed + 1)
    grain = noise_layer(S, S, 256, 256, seed + 2)
    rip = fbm_layer(S, S, 3, 6, 2, seed + 3)
    rng = random.Random(seed)
    col = bytearray(S * S * 3)
    hgt = [0.0] * (S * S)
    for i in range(S * S):
        x = i % S
        t = big[i]
        g = grain[i]
        k = 0.86 + 0.2 * mid[i] + 0.16 * (g - 0.5)
        r = (204 + 34 * t) * k
        gg = (170 + 30 * t) * k
        b = (114 + 28 * t) * k
        o = i * 3
        col[o], col[o + 1], col[o + 2] = _px(r), _px(gg), _px(b)
        rp = math.sin((x / S) * TAU * 6 + rip[i] * 9.0)
        hgt[i] = 0.5 * g + 0.25 * mid[i] + 0.12 * rp
    # speckles and tiny pebbles
    for _ in range(S * S // 60):
        x, y = rng.randrange(S), rng.randrange(S)
        o = (y * S + x) * 3
        if rng.random() < 0.5:
            c = (rng.uniform(70, 110), rng.uniform(60, 95), rng.uniform(50, 80))
        else:
            c = (rng.uniform(225, 250), rng.uniform(215, 240), rng.uniform(190, 220))
        col[o], col[o + 1], col[o + 2] = _px(c[0]), _px(c[1]), _px(c[2])
    for _ in range(40):
        cx, cy, rr = rng.randrange(S), rng.randrange(S), rng.uniform(1.5, 4.0)
        tone = rng.choice(((150, 150, 145), (205, 200, 190), (120, 110, 100), (230, 225, 215)))
        for yy in range(int(cy - rr - 1), int(cy + rr + 2)):
            for xx in range(int(cx - rr - 1), int(cx + rr + 2)):
                d = math.hypot(xx - cx, yy - cy) / rr
                if d < 1.0:
                    j = (yy % S) * S + (xx % S)
                    sh = 0.8 + 0.3 * (1 - d)
                    o = j * 3
                    col[o], col[o + 1], col[o + 2] = _px(tone[0] * sh), _px(tone[1] * sh), _px(tone[2] * sh)
                    hgt[j] += 1.2 * math.sqrt(1 - d * d)
    return col, normal_map(S, S, hgt, 2.2)


def tex_coin(S=128):
    """Doubloon face: raised rim, slightly domed field and a thin inner ring."""
    col = bytearray(S * S * 3)
    hgt = [0.0] * (S * S)
    for y in range(S):
        for x in range(S):
            u = (x + 0.5) / S * 2 - 1
            v = (y + 0.5) / S * 2 - 1
            r = math.hypot(u, v)
            if r > 0.8:
                h = 1.0 - 0.5 * smoothstep(0.93, 1.0, r)
            elif r > 0.72:
                h = 0.3 + 0.7 * smoothstep(0.72, 0.8, r)
            else:
                h = 0.3 + 0.2 * (1.0 - (r / 0.72) ** 2)
                h += 0.22 * max(0.0, 1.0 - abs(r - 0.5) / 0.025)
            i = y * S + x
            hgt[i] = h
            k = 0.8 + 0.25 * h
            o = i * 3
            col[o], col[o + 1], col[o + 2] = _px(250 * k), _px(196 * k), _px(64 * k)
    return col, normal_map(S, S, hgt, 5.0)


# =====================================================================
# layout (metres)
# =====================================================================

BW = 0.96            # wooden box width  (x)
BD = 0.64            # wooden box depth  (z)
BH = 0.48            # body height
WT = 0.035           # plank / wall thickness
Y0 = 0.055           # bottom of the chest (sunk a little into the sand)
Y1 = Y0 + BH         # rim height
HW, HD = BW / 2, BD / 2
BAND_T = 0.014       # iron band thickness
BAND_W = 0.068       # iron band width
LIP = 0.010          # band lip above the rim
STRAP_X = 0.215      # brass strap centres (+-x)
STRAP_W = 0.056
LR = BD / 2          # lid dome radius
LS = 0.05            # lid straight skirt height
HZ = 0.024           # hinge axis distance behind the back face
LY0 = 2 * LIP        # lid wood starts this far above the hinge axis (lid lip sits on body lip)
LZ0, LZ1 = HZ, HZ + BD          # lid wood z-range in lid space
LZC = HZ + BD / 2               # lid cylinder axis (lid space)
LYC = LY0 + LS
HINGE = (0.0, Y1, -HD - HZ)     # hinge axis point in body/world space
LID_OPEN_DEG = 45.0
TEX_LEN = 1.2        # metres of grain covered by the wood texture width


class Model:
    """(node, material) -> Mesh registry."""

    def __init__(self):
        self.parts = {}

    def mesh(self, node, mat):
        key = (node, mat)
        if key not in self.parts:
            self.parts[key] = Mesh()
        return self.parts[key]


def plank_uv(rng, w_origin, across, band=None, flip=None, off=None):
    band = rng.randrange(WOOD_BANDS) if band is None else band
    off = rng.random() if off is None else off
    flip = (rng.random() < 0.5) if flip is None else flip

    def f(u, v, w, per, kind):
        s = (w - w_origin) / TEX_LEN + off
        a = clamp(across(u, v))
        if flip:
            a = 1.0 - a
        return (s, (band + 0.02 + 0.96 * a) / WOOD_BANDS)
    return f


def rivet(m, p, n, r=0.0125, h=0.0085, nseg=8, spin=0.0):
    prof = [(r, -0.003), (r * 0.8, h * 0.66), (0.0, h)]
    lathe(m, prof, nseg, smooth=70.0, M=mat_from_normal(n, spin), O=p, uscale=0.2, vscale=2.0)


def coin(m, c, nrm, r=0.037, th=0.011, nseg=14, spin=0.0, tint=None, bevel=0.0):
    """Gold doubloon: faces UV-mapped onto the coin texture, rounded edge shading."""
    M = mat_from_normal(nrm, spin)
    hh = th * 0.5
    up = mat_vec(M, (0.0, 1.0, 0.0))
    dn = mul(up, -1.0)
    col = tint
    ct = m.v(add(c, mul(up, hh)), up, (0.5, 0.5), col)
    cb = m.v(add(c, mul(up, -hh)), dn, (0.5, 0.5), col)
    rt, rb, st, sb, bt, bb = [], [], [], [], [], []
    rr = r - bevel
    for k in range(nseg + 1):
        a = TAU * k / nseg
        ca, sa = math.cos(a), math.sin(a)
        d = mat_vec(M, (ca, 0.0, sa))
        uvr = (0.5 + 0.5 * ca, 0.5 + 0.5 * sa)
        uvs_ = (0.5 + 0.46 * ca, 0.5 + 0.46 * sa)
        rt.append(m.v(add(c, add(mul(up, hh), mul(d, rr))), up, uvr, col))
        rb.append(m.v(add(c, add(mul(up, -hh), mul(d, rr))), dn, (0.5 + 0.5 * ca, 0.5 - 0.5 * sa), col))
        if bevel > 0:
            n1 = norm(add(d, mul(up, 1.2)))
            n2 = norm(add(d, mul(up, -1.2)))
            bt.append(m.v(add(c, add(mul(up, hh), mul(d, rr))), n1, uvr, col))
            bb.append(m.v(add(c, add(mul(up, -hh), mul(d, rr))), n2, uvr, col))
            st.append(m.v(add(c, add(mul(up, hh - bevel), mul(d, r))), d, uvs_, col))
            sb.append(m.v(add(c, add(mul(up, -hh + bevel), mul(d, r))), d, uvs_, col))
        else:
            st.append(m.v(add(c, add(mul(up, hh), mul(d, r))), norm(add(d, mul(up, 0.6))), uvs_, col))
            sb.append(m.v(add(c, add(mul(up, -hh), mul(d, r))), norm(add(d, mul(up, -0.6))), uvs_, col))
    for k in range(nseg):
        m.tri(ct, rt[k + 1], rt[k])
        m.tri(cb, rb[k], rb[k + 1])
        m.quad(st[k], sb[k], sb[k + 1], st[k + 1])
        if bevel > 0:
            m.quad(bt[k], st[k], st[k + 1], bt[k + 1])
            m.quad(sb[k], bb[k], bb[k + 1], sb[k + 1])


def barnacle(m, p, n, size, rng, nseg=9):
    """Volcano-shaped barnacle with a dark crater, vertex coloured."""
    hgt = size * rng.uniform(1.0, 1.35)
    prof = [(0.0, -0.004), (size, -0.004), (size * 0.98, hgt * 0.12), (size * 0.8, hgt * 0.55),
            (size * 0.55, hgt * 0.9), (size * 0.47, hgt), (size * 0.38, hgt * 0.96),
            (size * 0.25, hgt * 0.6), (0.0, hgt * 0.5)]
    tmp = Mesh()
    lathe(tmp, prof, nseg, smooth=55.0)
    plates = [rng.uniform(0.8, 1.05) for _ in range(6)]
    for i, q in enumerate(tmp.P):
        rr = math.hypot(q[0], q[2])
        inner = (rr < size * 0.44 and q[1] > hgt * 0.4)
        if inner:
            c = (0.20, 0.17, 0.15)
        else:
            a = (math.atan2(q[2], q[0]) % TAU) / TAU * 6.0
            k = plates[int(a) % 6] * (0.86 + 0.14 * (q[1] / hgt))
            if (a % 1.0) < 0.1:
                k *= 0.82
            c = (0.86 * k, 0.82 * k, 0.74 * k)
        tmp.C[i] = (c[0], c[1], c[2], 1.0)
    tmp.has_color = True
    tmp.xform(mat_from_normal(n, rng.uniform(0, TAU)), p)
    m.extend(tmp)


def leaf_tint(rng, k=1.0):
    t = rng.uniform(0.72, 1.0) * k
    return (t, t * rng.uniform(0.95, 1.05), t * rng.uniform(0.8, 0.95), 1.0)


def blade_shade(rng, s0, t0, length):
    """Seaweed blade colour: dark olive at the base, lighter and yellower at the tip."""
    base = rng.uniform(0.85, 1.0)

    def f(s, t):
        u = clamp(math.hypot(s - s0, t - t0) / length)
        k = base * (0.55 + 0.45 * u)
        return (k * (0.95 + 0.15 * u), k, k * (0.85 - 0.15 * u), 1.0)
    return f


def frond_poly(length, width, waves, rng, curl=0.0, steps=12):
    """Wavy seaweed blade outline along +t (base at origin), CCW."""
    left, right = [], []
    ph = rng.uniform(0, TAU)
    for i in range(steps + 1):
        t = i / steps
        cx = math.sin(t * waves * math.pi + ph) * width * 0.6 * t + curl * t * t
        cy = t * length
        wdt = width * (0.55 + 0.45 * math.sin(math.pi * min(1.0, t * 1.15))) * (1.0 - t ** 3) + 0.002
        wdt *= 1.0 + 0.25 * math.sin(t * 13.0 + ph)
        left.append((cx - wdt * 0.5, cy))
        right.append((cx + wdt * 0.5, cy))
    tip = (curl + math.sin(waves * math.pi + ph) * width * 0.6, length + width * 0.25)
    return right + [tip] + left[::-1]


def drip_poly(width, base, drips, rng, top=0.0, step=0.004):
    """Slime band hanging down from y=top: width along s, tongues downwards (CCW)."""
    n = max(8, int(width / step))
    pts = [(0.0, top), (width, top)]
    bottom = []
    for i in range(n + 1):
        s = width - width * i / n
        d = base * (0.8 + 0.4 * math.sin(s * 70.0 + 1.3))
        for (x0, w0, L) in drips:
            t = (s - x0) / w0
            if abs(t) < 1.0:
                d += L * math.sqrt(1.0 - t * t) ** 0.7
        bottom.append((s, top - d))
    return [pts[0]] + [pts[1]] + bottom[:]


def blob_poly(radius, rng, n=18, rough=0.3, sx=1.0):
    nz = Noise3(rng.randrange(1 << 30))
    out = []
    for i in range(n):
        a = TAU * i / n
        rr = radius * (1.0 + rough * nz(math.cos(a) * 1.5, math.sin(a) * 1.5, 0.3))
        out.append((rr * math.cos(a) * sx, rr * math.sin(a)))
    return out


# =====================================================================
# chest body
# =====================================================================

X_, Y_, Z_ = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
ORIGIN = (0.0, 0.0, 0.0)


def band_loop(m, prof_oy, hw, hd, uvs=2.0):
    """Sweep an (outward-offset, y) profile around a hw x hd box with mitred corners."""
    pf = [(y, hd + o) for (o, y) in prof_oy]
    extrude(m, pf, ORIGIN, Y_, Z_, X_, lambda u, v: -(hw + v - hd), lambda u, v: hw + v - hd,
            cap0=False, cap1=False, uvs=uvs)
    pb = [(y, -(hd + o)) for (o, y) in prof_oy]
    extrude(m, pb, ORIGIN, Y_, Z_, X_, lambda u, v: -(hw - v - hd), lambda u, v: hw - v - hd,
            cap0=False, cap1=False, uvs=uvs)
    pr = [(hw + o, y) for (o, y) in prof_oy]
    extrude(m, pr, ORIGIN, X_, Y_, Z_, lambda u, v: -(hd + u - hw), lambda u, v: hd + u - hw,
            cap0=False, cap1=False, uvs=uvs)
    pl = [(-(hw + o), y) for (o, y) in prof_oy]
    extrude(m, pl, ORIGIN, X_, Y_, Z_, lambda u, v: -(hd - u - hw), lambda u, v: hd - u - hw,
            cap0=False, cap1=False, uvs=uvs)


def corner_L(hw, hd, leg, t, sx, sz, r_out=0.013, e=0.004, seg=3):
    """Plan-view (x, z) L profile hugging the (sx, sz) vertical box edge."""
    base = [(hw - leg, hd - e), (hw - e, hd - e), (hw - e, hd - leg), (hw + t, hd - leg),
            (hw + t, hd + t), (hw - leg, hd + t)]
    radii = [0.0, 0.0, 0.0, 0.0065, r_out, 0.0065]
    pts = round_poly(base, radii, seg)
    return [(z * sz, x * sx) for (x, z) in pts]   # (u=z, v=x) for U=Z, V=X, W=Y


def shade_wood(m, inner_fn, inner_k=0.42, ao=None):
    """Vertex colours on wood: dark brownish inside, optional ambient-occlusion term."""
    m.has_color = True
    for i, (p, n) in enumerate(zip(m.P, m.N)):
        c = (inner_k, inner_k * 0.88, inner_k * 0.78) if inner_fn(p, n) else (1.0, 1.0, 1.0)
        k = ao(p, n) if ao else 1.0
        m.C[i] = (c[0] * k, c[1] * k, c[2] * k, 1.0)


def face_surf(face, off):
    """Planar surface mapping on a body face; s runs left->right as seen from outside."""
    if face == "front":
        return plane_surf((0.0, 0.0, HD + off), X_, Y_)
    if face == "back":
        return plane_surf((0.0, 0.0, -(HD + off)), mul(X_, -1.0), Y_)
    if face == "right":
        return plane_surf((HW + off, 0.0, 0.0), mul(Z_, -1.0), Y_)
    return plane_surf((-(HW + off), 0.0, 0.0), Z_, Y_)


def build_body(model, rng):
    N = "ChestBody"
    wood = model.mesh(N, "Wood")
    iron = model.mesh(N, "Iron")
    brass = model.mesh(N, "Brass")
    dark = model.mesh(N, "Dark")
    algae = model.mesh(N, "Algae")
    barn = model.mesh(N, "Barnacle")

    # ---------------- planks: 3 per wall
    hs = [0.168, 0.152, 0.160]
    ys = [Y0]
    for h in hs:
        ys.append(ys[-1] + h * BH / sum(hs))
    rb = 0.010
    for i in range(3):
        ya, yb = ys[i], ys[i + 1]
        acr = (lambda u, v, ya=ya, yb=yb: (u - ya) / (yb - ya))
        acr_side = (lambda u, v, ya=ya, yb=yb: (v - ya) / (yb - ya))
        prof = round_poly([(ya, HD - WT), (yb, HD - WT), (yb, HD), (ya, HD)], [0.0, 0.0, rb, rb], 2)
        extrude(wood, prof, ORIGIN, Y_, Z_, X_, -HW, HW, bevel=0.004, uvfn=plank_uv(rng, -HW, acr))
        prof = round_poly([(ya, -HD), (yb, -HD), (yb, -HD + WT), (ya, -HD + WT)], [rb, rb, 0.0, 0.0], 2)
        extrude(wood, prof, ORIGIN, Y_, Z_, X_, -HW, HW, bevel=0.004, uvfn=plank_uv(rng, -HW, acr))
        prof = round_poly([(HW - WT, ya), (HW, ya), (HW, yb), (HW - WT, yb)], [0.0, rb, rb, 0.0], 2)
        extrude(wood, prof, ORIGIN, X_, Y_, Z_, -HD + WT, HD - WT, bevel=0.004,
                uvfn=plank_uv(rng, -HD, acr_side))
        prof = round_poly([(-HW, ya), (-HW + WT, ya), (-HW + WT, yb), (-HW, yb)], [rb, 0.0, 0.0, rb], 2)
        extrude(wood, prof, ORIGIN, X_, Y_, Z_, -HD + WT, HD - WT, bevel=0.004,
                uvfn=plank_uv(rng, -HD, acr_side))

    def inner(p, n):
        if abs(n[2]) > 0.7:
            return n[2] * p[2] < 0
        if abs(n[0]) > 0.7:
            return n[0] * p[0] < 0
        return False

    def ao(p, n):
        return 0.72 + 0.28 * smoothstep(Y0, Y0 + 0.2, p[1])
    shade_wood(wood, inner, 0.32, ao)

    # ---------------- iron: vertical corner bands
    for sx in (1, -1):
        for sz in (1, -1):
            extrude(iron, corner_L(HW, HD, BAND_W, BAND_T, sx, sz), ORIGIN, Z_, X_, Y_,
                    Y0 + 0.01, Y1 - 0.01, bevel=0.003, uvs=2.0)
    # top band (wraps over the rim) and bottom band
    top_prof = round_poly([(-0.004, Y1 - BAND_W), (BAND_T, Y1 - BAND_W), (BAND_T, Y1 + LIP),
                           (-WT - 0.006, Y1 + LIP), (-WT - 0.006, Y1 - 0.022), (-WT + 0.004, Y1 - 0.022),
                           (-WT + 0.004, Y1 - 0.004), (-0.004, Y1 - 0.004)],
                          [0.0, 0.004, 0.008, 0.005, 0.003, 0.0, 0.0, 0.0], 3)
    band_loop(iron, top_prof, HW, HD)
    bot_prof = round_poly([(-0.004, Y0 - 0.006), (BAND_T, Y0 - 0.006), (BAND_T, Y0 + BAND_W),
                           (-0.004, Y0 + BAND_W)], [0.0, 0.004, 0.004, 0.0], 3)
    band_loop(iron, bot_prof, HW, HD)

    # ---------------- brass straps (front + back)
    so, sw = BAND_T + 0.007, 0.009
    strap = [(Y0 - 0.004, -0.003), (Y0 - 0.004, so), (Y0 + BAND_W + 0.003, so), (Y0 + BAND_W + 0.016, sw),
             (Y1 - BAND_W - 0.016, sw), (Y1 - BAND_W - 0.003, so), (Y1 + LIP - 0.001, so),
             (Y1 + LIP - 0.001, -0.003)]
    strap = round_poly(strap, [0.0, 0.003, 0.006, 0.006, 0.006, 0.006, 0.004, 0.0], 2)
    for sz in (1, -1):
        prof = [(y, sz * (HD + o)) for (y, o) in strap]
        for sx in (1, -1):
            xc = sx * STRAP_X
            extrude(brass, prof, ORIGIN, Y_, Z_, X_, xc - STRAP_W / 2, xc + STRAP_W / 2, bevel=0.004, uvs=2.5)
            nrm = (0.0, 0.0, float(sz))
            for y in (Y0 + BAND_W * 0.5, Y0 + 0.15, Y0 + 0.24, Y0 + 0.33, Y1 - BAND_W * 0.5 + 0.004):
                on_band = y < Y0 + BAND_W or y > Y1 - BAND_W
                rivet(iron, (xc, y, sz * (HD + (so if on_band else sw))), nrm)

    # ---------------- brass corner brackets (8)
    bl, bt = 0.105, BAND_T + 0.012
    for sx in (1, -1):
        for sz in (1, -1):
            prof = corner_L(HW, HD, bl, bt, sx, sz, r_out=0.016)
            for (ya, yb) in ((Y1 - bl, Y1 + LIP + 0.003), (Y0 - 0.006, Y0 + bl)):
                extrude(brass, prof, ORIGIN, Z_, X_, Y_, ya, yb, bevel=0.005, uvs=2.5)
                ym = (ya + yb) * 0.5
                rivet(iron, (sx * (HW - bl * 0.48), ym, sz * (HD + bt)), (0.0, 0.0, float(sz)), r=0.012)
                rivet(iron, (sx * (HW + bt), ym, sz * (HD - bl * 0.48)), (float(sx), 0.0, 0.0), r=0.012)

    # ---------------- rivets on corner bands / bands
    for sx in (1, -1):
        for sz in (1, -1):
            for y in (Y0 + 0.165, Y0 + 0.24, Y0 + 0.315):
                rivet(iron, (sx * (HW - BAND_W * 0.5 + 0.004), y, sz * (HD + BAND_T)), (0.0, 0.0, float(sz)))
                rivet(iron, (sx * (HW + BAND_T), y, sz * (HD - BAND_W * 0.5 + 0.004)), (float(sx), 0.0, 0.0))
    yb_top = Y1 - BAND_W * 0.5 + 0.004
    for x in (-0.33, -0.11, 0.11, 0.33):
        for sz in (1, -1):
            if sz > 0 and abs(x) < 0.12:
                continue
            rivet(iron, (x, yb_top, sz * (HD + BAND_T)), (0.0, 0.0, float(sz)))
            rivet(iron, (x, Y0 + BAND_W * 0.5, sz * (HD + BAND_T)), (0.0, 0.0, float(sz)))
    for z in (-0.17, 0.0, 0.17):
        for sx in (1, -1):
            rivet(iron, (sx * (HW + BAND_T), yb_top, z), (float(sx), 0.0, 0.0))
            rivet(iron, (sx * (HW + BAND_T), Y0 + BAND_W * 0.5, z), (float(sx), 0.0, 0.0))

    # ---------------- padlock plate, staple and padlock
    pz0 = HD + BAND_T - 0.004
    pz1 = HD + BAND_T + 0.009
    plate = round_poly(rect_pts(-0.06, Y1 - 0.128, 0.06, Y1 + 0.004), 0.012, 3)
    extrude(brass, plate, ORIGIN, X_, Y_, Z_, pz0, pz1, bevel=0.003, uvs=2.5)
    for x in (-0.042, 0.042):
        for y in (Y1 - 0.11, Y1 - 0.016):
            rivet(iron, (x, y, pz1), Z_, r=0.0085, h=0.006)
    ys_ = Y1 - 0.072
    staple_M = mat_cols(Z_, Y_, mul(X_, -1.0))
    torus(iron, (0.0, ys_, pz1 - 0.002), staple_M, 0.026, 0.0065, nu=10, nv=8,
          a0=-math.pi / 2, a1=math.pi / 2)
    lock_iron, lock_dark = Mesh(), Mesh()
    zs = pz1 + 0.0115                     # shackle plane (passes through the staple)
    sh_r = 0.031
    sh_top = ys_ + 0.011
    sh_c = sh_top - sh_r
    body_top = sh_c - 0.045
    path = [(-sh_r, body_top + 0.01, zs)]
    for k in range(13):
        a = math.pi - math.pi * k / 12
        path.append((sh_r * math.cos(a), sh_c + sh_r * math.sin(a), zs))
    path.append((sh_r, body_top + 0.01, zs))
    tube(lock_iron, path, 0.0085, nseg=10)
    lw, lh = 0.082, 0.145
    lock = [(-lw, body_top), (-lw, body_top - lh * 0.45)]
    for k in range(1, 12):
        a = math.pi + math.pi * k / 12
        lock.append((lw * math.cos(a) * 1.0, body_top - lh * 0.45 + (lh * 0.55) * math.sin(a)))
    lock += [(lw, body_top - lh * 0.45), (lw, body_top)]
    lock = round_poly(lock, [0.02, 0.0] + [0.0] * 11 + [0.0, 0.02], 3)
    lz0, lz1 = zs - 0.024, zs + 0.027
    extrude(lock_iron, lock, ORIGIN, X_, Y_, Z_, lz0, lz1, bevel=0.009, uvs=3.0)
    kh = [(0.008, -0.045)]
    for k in range(15):
        a = -math.radians(58) + math.radians(296) * k / 14
        kh.append((0.015 * math.cos(a), 0.008 + 0.015 * math.sin(a)))
    kh.append((-0.008, -0.045))
    kc = body_top - lh * 0.42
    decal(lock_dark, kh, plane_surf((0.0, kc, lz1), X_, Y_), thick=0.0012, edge=1.0, subdiv=0, sink=0.001)
    pivot = (0.0, sh_top - 0.0085, zs)
    tilt = rot_axis(X_, math.radians(-13.0))
    for src_m, dst in ((lock_iron, iron), (lock_dark, dark)):
        src_m.P = [sub(p, pivot) for p in src_m.P]
        src_m.xform(tilt, pivot)
        dst.extend(src_m)

    # ---------------- ring handles on both sides
    for sx in (1, -1):
        ym = Y1 - 0.145
        mp = round_poly(rect_pts(-0.048, ym - 0.036, 0.048, ym + 0.036), 0.01, 2)
        prof = [(z, y) for (z, y) in mp]
        # plate: extrude along +-X; profile in (u=z, v=y) with U=Z, V=Y, W=-X  (Z x Y = -X)
        W = (-1.0, 0.0, 0.0)
        x0, x1 = sx * (HW - 0.003), sx * (HW + 0.013)
        extrude(iron, prof, ORIGIN, Z_, Y_, W, -max(x0, x1), -min(x0, x1), bevel=0.003, uvs=3.0)
        for z in (-0.032, 0.032):
            rivet(iron, (sx * (HW + 0.013), ym, z), (float(sx), 0.0, 0.0), r=0.0085, h=0.006)
        xo = sx * (HW + 0.013)
        sM = mat_cols((float(sx), 0.0, 0.0), Y_, (0.0, 0.0, float(sx)))
        torus(iron, (xo - sx * 0.002, ym + 0.002, 0.0), sM, 0.02, 0.0065, nu=10, nv=8,
              a0=-math.pi / 2, a1=math.pi / 2)
        Rr = 0.08
        tilt = math.radians(7.0)
        rc = (xo + sx * (0.012 + Rr * math.sin(tilt)), ym + 0.008 - Rr * math.cos(tilt), 0.0)
        rM = mat_mul(rot_axis(Z_, sx * tilt), mat_cols(Z_, Y_, (-1.0, 0.0, 0.0)))
        torus(iron, rc, rM, Rr, 0.0125, nu=20, nv=7)

    # ---------------- hinges (body halves)
    for xh in (-0.30, 0.30):
        leaf = round_poly(rect_pts(xh - 0.042, Y1 - 0.118, xh + 0.042, Y1 - 0.004), [0.012, 0.012, 0.0, 0.0], 2)
        # back face: extrude along -Z; profile (u=x, v=y) with U=X, V=Y -> W=+Z, so mirror x
        prof = [(-x, y) for (x, y) in leaf]
        extrude(iron, prof, ORIGIN, mul(X_, -1.0), Y_, mul(Z_, -1.0), HD + BAND_T - 0.004, HD + BAND_T + 0.009,
                bevel=0.003, uvs=3.0)
        for y in (Y1 - 0.095, Y1 - 0.04):
            rivet(iron, (xh, y, -(HD + BAND_T + 0.009)), (0.0, 0.0, -1.0), r=0.0085, h=0.006)
        tube(iron, [(xh - 0.017, HINGE[1], HINGE[2]), (xh + 0.017, HINGE[1], HINGE[2])], 0.0125, nseg=10)

    # ---------------- barnacles (front left, under the top band)
    for (x, y, s) in ((-0.362, Y1 - 0.168, 0.022), (-0.33, Y1 - 0.193, 0.018), (-0.37, Y1 - 0.21, 0.017)):
        barnacle(barn, (x, y, HD), Z_, s, rng)
    for (z, y, s) in ((-0.2, Y0 + 0.1, 0.016), (-0.17, Y0 + 0.118, 0.012)):
        barnacle(barn, (-HW, y, z), (-1.0, 0.0, 0.0), s, rng)

    # ---------------- algae: seaweed fronds, slime drips and moss
    tufts = [
        # (face, base s, base t, [(len, width, waves, lean)])
        ("front", -0.355, Y0 + BAND_W - 0.012,
         [(0.21, 0.03, 1.6, 0.16), (0.16, 0.026, 1.3, -0.14), (0.12, 0.024, 1.1, 0.48)]),
        ("left", 0.06, Y0 + BAND_W - 0.012, [(0.17, 0.028, 1.4, 0.15), (0.12, 0.022, 1.2, -0.3)]),
        ("right", 0.1, Y0 + BAND_W - 0.012, [(0.11, 0.024, 1.2, -0.2), (0.08, 0.02, 1.0, 0.3)]),
    ]
    for face, s0, t0, blades in tufts:
        surf = face_surf(face, 0.0)
        for k, (L, wdt, wv, ang) in enumerate(blades):
            poly = frond_poly(L, wdt, wv, rng, curl=0.02 * (1 if ang > 0 else -1))
            ca, sa = math.cos(ang), math.sin(ang)
            poly = [(s0 + x * ca - y * sa, t0 + x * sa + y * ca) for (x, y) in poly]
            decal(algae, poly, surf, thick=0.0035 + 0.0012 * k, subdiv=0, edge=1.0,
                  color=blade_shade(rng, s0, t0, L))
    # slime over the top band + drips running down the planks below it
    drip_sets = [
        ("front", 0.275, 0.12, [(0.02, 0.012, 0.07), (0.055, 0.01, 0.13), (0.09, 0.011, 0.05)]),
        ("right", -0.24, 0.11, [(0.025, 0.012, 0.11), (0.07, 0.01, 0.06)]),
        ("back", -0.1, 0.14, [(0.03, 0.012, 0.09), (0.1, 0.012, 0.06)]),
    ]
    for face, s0, wdt, drips in drip_sets:
        poly = drip_poly(wdt, 0.012, drips, rng, top=0.0)
        poly = [(s0 + s, Y1 - BAND_W + 0.004 + t) for (s, t) in poly]
        decal(algae, poly, face_surf(face, 0.0), thick=0.004, subdiv=0, edge=1.0, color=leaf_tint(rng, 0.8))
        poly2 = drip_poly(wdt, BAND_W + LIP - 0.03, [(wdt * 0.3, 0.012, 0.03), (wdt * 0.7, 0.01, 0.05)],
                          rng, top=0.0)
        poly2 = [(s0 + s, max(Y1 + LIP - 0.003 + t, Y1 - BAND_W + 0.002)) for (s, t) in poly2]
        decal(algae, poly2, face_surf(face, BAND_T), thick=0.0035, subdiv=0, edge=1.0, color=leaf_tint(rng, 0.8))
    # moss blobs low on the planks
    for face, s, t, r in (("front", 0.33, Y0 + 0.095, 0.026), ("front", -0.08, Y0 + 0.09, 0.02),
                          ("right", 0.12, Y0 + 0.11, 0.026), ("left", -0.15, Y0 + 0.2, 0.024)):
        poly = [(s + x, t + y * 0.7) for (x, y) in blob_poly(r, rng, n=16, rough=0.35, sx=1.6)]
        decal(model.mesh(N, "Moss"), poly, face_surf(face, 0.0), thick=0.0018, subdiv=0, edge=1.0)


# =====================================================================
# lid (lid space: hinge axis = origin, lid modelled closed, front = +z)
# =====================================================================

LID_LEN = 2 * LS + math.pi * LR      # outer cross-section curve length


def lid_pt(s, off=0.0):
    """Point (y, z) on the lid cross-section curve at arc parameter s, offset outward."""
    if s <= LS:
        return (LY0 + s, LZ1 + off)
    if s >= LS + math.pi * LR:
        return (LYC - (s - LS - math.pi * LR), LZ0 - off)
    a = (s - LS) / LR
    return (LYC + (LR + off) * math.sin(a), LZC + (LR + off) * math.cos(a))


def lid_nrm(s):
    if s <= LS:
        return (0.0, 1.0)  # (ny, nz) -> +z
    if s >= LS + math.pi * LR:
        return (0.0, -1.0)
    a = (s - LS) / LR
    return (math.sin(a), math.cos(a))


def lid_s_of(y, z):
    if y <= LYC:
        return (y - LY0) if z > LZC else LID_LEN - (y - LY0)
    a = math.atan2(y - LYC, z - LZC)
    return LS + a * LR


def lid_curve_samples(s0, s1, step=0.03):
    """Sample s in [s0, s1] including the skirt/arc junctions."""
    ks = {s0, s1}
    for j in (LS, LS + math.pi * LR):
        if s0 < j < s1:
            ks.add(j)
    n = max(1, int(math.ceil((s1 - s0) / step)))
    for i in range(1, n):
        ks.add(s0 + (s1 - s0) * i / n)
    return sorted(ks)


def lid_surf(x0=0.0, s_off=0.0, off=0.0):
    """Decal mapping on the dome: (a, b) -> x = x0 + a, curve parameter s = s_off + b."""
    def f(a, b):
        s = s_off + b
        y, z = lid_pt(s, off)
        ny, nz = lid_nrm(s)
        return ((x0 + a, y, z), (0.0, ny, nz))
    return f


def build_lid(model, rng):
    N = "Lid"
    wood = model.mesh(N, "Wood")
    iron = model.mesh(N, "Iron")
    brass = model.mesh(N, "Brass")
    dark = model.mesh(N, "Dark")
    algae = model.mesh(N, "Algae")
    barn = model.mesh(N, "Barnacle")

    # ---------------- dome slats (run along x)
    nsl = 6
    edges = [LID_LEN * i / nsl for i in range(nsl + 1)]
    g = 0.0015
    for i in range(nsl):
        sa, sb = edges[i] + g, edges[i + 1] - g
        ss = lid_curve_samples(sa, sb, 0.03)
        outer = [lid_pt(s, 0.0) for s in ss]
        inner = [lid_pt(s, -WT) for s in ss[::-1]]
        poly = outer + inner
        radii = [0.0] * len(poly)
        radii[0] = radii[len(outer) - 1] = 0.009
        radii[len(outer)] = radii[-1] = 0.0
        poly = round_poly(poly, radii, 2)
        acr = (lambda u, v, sa=sa, sb=sb: (lid_s_of(u, v) - sa) / (sb - sa))
        extrude(wood, poly, ORIGIN, Y_, Z_, X_, -HW, HW, bevel=0.004, uvfn=plank_uv(rng, -HW, acr))

    # ---------------- end caps (D boards, 3 planks each, grain along z)
    dpoly = [(LY0, LZ0 + WT)]
    for s in lid_curve_samples(0.0, LID_LEN, 0.03):
        y, z = lid_pt(s, -WT)
        dpoly.append((y, z))
    dpoly = [(LY0, LZ1 - WT)] + dpoly[1:-1] + [(LY0, LZ0 + WT)]
    dpoly = ensure_ccw(dpoly)
    top = LYC + LR - WT
    cuts = [LY0, LY0 + (top - LY0) * 0.34, LY0 + (top - LY0) * 0.68, top + 0.01]
    for sx in (1, -1):
        for k in range(3):
            ya, yb = cuts[k], cuts[k + 1]
            pc = clip_poly(dpoly, 1.0, 0.0, yb)
            pc = clip_poly(pc, -1.0, 0.0, -ya)
            if len(pc) < 3:
                continue
            radii = []
            n = len(pc)
            for j in range(n):
                p0, p1, p2 = pc[j - 1], pc[j], pc[(j + 1) % n]
                d0 = (p1[0] - p0[0], p1[1] - p0[1])
                d1 = (p2[0] - p1[0], p2[1] - p1[1])
                l0, l1 = math.hypot(*d0) or 1e-9, math.hypot(*d1) or 1e-9
                c = (d0[0] * d1[0] + d0[1] * d1[1]) / (l0 * l1)
                radii.append(0.0045 if c < 0.85 else 0.0)
            pc = round_poly(pc, radii, 2)
            acr = (lambda u, v, ya=ya, yb=yb: (u - ya) / (min(yb, top) - ya))
            uvf0 = plank_uv(rng, LZ0, acr)

            def uvf(u, v, w, per, kind, f=uvf0):
                return f(u, v, v, per, kind)
            x0, x1 = (HW - WT, HW) if sx > 0 else (-HW, -HW + WT)
            extrude(wood, pc, ORIGIN, Y_, Z_, X_, x0, x1, bevel=0.003, uvfn=uvf)

    def inner(p, n):
        d = (-p[0], LYC - p[1], LZC - p[2])
        return dot(n, d) > 0.2 * vlen(d)

    shade_wood(wood, inner, 0.28)

    # ---------------- iron D frames on the end caps
    outer = [lid_pt(s, BAND_T) for s in lid_curve_samples(0.0, LID_LEN, 0.04)]
    outer[0] = (LIP + 0.002, outer[0][1])
    outer[-1] = (LIP + 0.002, outer[-1][1])
    inn = [lid_pt(s, BAND_T - BAND_W) for s in lid_curve_samples(0.0, LID_LEN, 0.04)][::-1]
    inn[0] = (LIP + 0.002, inn[0][1])
    inn[-1] = (LIP + 0.002, inn[-1][1])
    frame = outer + inn
    radii = [0.0] * len(frame)
    frame = round_poly(frame, radii, 1)
    for sx in (1, -1):
        x0, x1 = (HW - 0.03, HW + BAND_T) if sx > 0 else (-HW - BAND_T, -HW + 0.03)
        extrude(iron, frame, ORIGIN, Y_, Z_, X_, x0, x1, bevel=0.0035, uvs=2.0)
        for k in range(9):
            s = LS + math.pi * LR * (0.5 + k) / 9
            y, z = lid_pt(s, BAND_T - BAND_W * 0.5)
            rivet(iron, (sx * (HW + BAND_T), y, z), (float(sx), 0.0, 0.0))

    # ---------------- lid bottom band (loop) with lip under the wood
    lp = round_poly([(-0.004, LY0 + BAND_W - 0.01), (BAND_T, LY0 + BAND_W - 0.01), (BAND_T, LIP),
                     (-WT - 0.006, LIP), (-WT - 0.006, LY0 + 0.012), (-WT + 0.004, LY0 + 0.012),
                     (-WT + 0.004, LY0 + 0.004), (-0.004, LY0 + 0.004)],
                    [0.0, 0.006, 0.004, 0.004, 0.003, 0.0, 0.0, 0.0], 3)
    tmp = Mesh()
    band_loop(tmp, lp, HW, HD)
    tmp.xform(IDENT, (0.0, 0.0, LZC))
    iron.extend(tmp)
    for x in (-0.33, -0.11, 0.11, 0.33):
        if abs(x) < 0.12:
            continue
        rivet(iron, (x, LY0 + BAND_W * 0.5 - 0.008, LZ1 + BAND_T), Z_)

    # ---------------- brass straps over the dome
    so, sw = BAND_T + 0.007, 0.009
    sb0 = (LY0 + BAND_W - 0.01) - LY0      # band top in s on the front skirt

    def hoff(s):
        d = min(s, LID_LEN - s)
        if d < sb0 + 0.002:
            return so
        if d > sb0 + 0.016:
            return sw
        return so + (sw - so) * (d - sb0 - 0.002) / 0.014
    s_lo, s_hi = -(LY0 - LIP) + 0.002, LID_LEN + (LY0 - LIP) - 0.002
    ss = sorted(set(lid_curve_samples(0.0, LID_LEN, 0.04) +
                    [sb0 + 0.002, sb0 + 0.016, LID_LEN - sb0 - 0.002, LID_LEN - sb0 - 0.016]))
    ss = [s_lo] + ss + [s_hi]

    def pt_ext(s, off):
        if s < 0:
            y, z = lid_pt(0.0, off)
            return (y + s, z)
        if s > LID_LEN:
            y, z = lid_pt(LID_LEN, off)
            return (y - (s - LID_LEN), z)
        return lid_pt(s, off)
    outer = [pt_ext(s, hoff(max(0.0, min(LID_LEN, s)))) for s in ss]
    inner_c = [pt_ext(s, -0.003) for s in ss[::-1]]
    sp = outer + inner_c
    radii = [0.0] * len(sp)
    radii[0] = radii[len(outer) - 1] = 0.006
    sp = round_poly(sp, radii, 2)
    for sx in (1, -1):
        xc = sx * STRAP_X
        extrude(brass, sp, ORIGIN, Y_, Z_, X_, xc - STRAP_W / 2, xc + STRAP_W / 2, bevel=0.004, uvs=2.5)
        for s in [0.03, LID_LEN - 0.03] + [LS + math.pi * LR * f for f in (0.17, 0.39, 0.61, 0.83)]:
            y, z = lid_pt(s, hoff(s))
            ny, nz = lid_nrm(s)
            rivet(iron, (xc, y, z), (0.0, ny, nz))

    # ---------------- brass corner brackets at the lid's bottom corners
    bl, bt = 0.105, BAND_T + 0.012
    for sx in (1, -1):
        for sz in (1, -1):
            tmp = Mesh()
            prof = corner_L(HW, HD, bl, bt, sx, sz, r_out=0.016)
            extrude(tmp, prof, ORIGIN, Z_, X_, Y_, LIP - 0.003, LY0 + 0.095, bevel=0.005, uvs=2.5)
            tmp.xform(IDENT, (0.0, 0.0, LZC))
            brass.extend(tmp)
            ym = (LIP + LY0 + 0.095) * 0.5
            rivet(iron, (sx * (HW - bl * 0.48), ym, LZC + sz * (HD + bt)), (0.0, 0.0, float(sz)), r=0.012)
            rivet(iron, (sx * (HW + bt), ym, LZC + sz * (HD - bl * 0.48)), (float(sx), 0.0, 0.0), r=0.012)

    # ---------------- hinge halves on the lid
    for xh in (-0.30, 0.30):
        for dx in (-0.036, 0.036):
            tube(iron, [(xh + dx - 0.017, 0.0, 0.0), (xh + dx + 0.017, 0.0, 0.0)], 0.0125, nseg=10)
        leaf = round_poly(rect_pts(xh - 0.053, -0.006, xh + 0.053, LY0 + 0.1), [0.0, 0.0, 0.014, 0.014], 2)
        prof = [(-x, y) for (x, y) in leaf]
        extrude(iron, prof, ORIGIN, mul(X_, -1.0), Y_, mul(Z_, -1.0),
                -(LZ0 - BAND_T + 0.004), -(LZ0 - BAND_T - 0.009), bevel=0.003, uvs=3.0)
        for x in (xh - 0.034, xh + 0.034):
            rivet(iron, (x, LY0 + 0.075, LZ0 - BAND_T - 0.009), (0.0, 0.0, -1.0), r=0.0085, h=0.006)

    # ---------------- hasp: brass plate + knuckle + hanging iron hasp with slot
    hz0, hz1 = LZ1 + BAND_T - 0.004, LZ1 + BAND_T + 0.008
    plate = round_poly(rect_pts(-0.05, LIP + 0.004, 0.05, LY0 + 0.1), [0.004, 0.004, 0.014, 0.014], 2)
    extrude(brass, plate, ORIGIN, X_, Y_, Z_, hz0, hz1, bevel=0.003, uvs=2.5)
    for x in (-0.032, 0.032):
        rivet(iron, (x, LY0 + 0.078, hz1), Z_, r=0.0085, h=0.006)
    kz = hz1 + 0.006
    tube(brass, [(-0.034, LIP + 0.004, kz), (0.034, LIP + 0.004, kz)], 0.0105, nseg=10)
    hasp = [(-0.027, LIP + 0.004), (-0.027, LIP - 0.085)]
    for k in range(1, 10):
        a = math.pi + math.pi * k / 10
        hasp.append((0.027 * math.cos(a), LIP - 0.085 + 0.027 * math.sin(a)))
    hasp += [(0.027, LIP - 0.085), (0.027, LIP + 0.004)]
    extrude(iron, hasp, ORIGIN, X_, Y_, Z_, kz - 0.0045, kz + 0.0045, bevel=0.0025, uvs=3.0)
    slot = [(0.006, -0.03)]
    for k in range(13):
        a = -math.radians(50) + math.radians(280) * k / 12
        slot.append((0.0105 * math.cos(a), 0.008 + 0.0105 * math.sin(a)))
    slot.append((-0.006, -0.03))
    decal(dark, slot, plane_surf((0.0, LIP - 0.062, kz + 0.0045), X_, Y_), thick=0.0012, edge=1.0,
          subdiv=0, sink=0.001)

    # ---------------- barnacles on the dome, algae
    for (x, f, s) in ((0.31, 0.25, 0.024), (0.348, 0.29, 0.019), (0.322, 0.33, 0.015)):
        sp_ = LS + math.pi * LR * f
        y, z = lid_pt(sp_, 0.0)
        ny, nz = lid_nrm(sp_)
        barnacle(barn, (x, y, z), (0.0, ny, nz), s, rng)
    for (x0, s0, blades) in ((-0.36, 0.085, [(0.2, 0.032, 1.5, 0.12), (0.15, 0.026, 1.2, -0.25),
                                              (0.11, 0.024, 1.1, 0.45)]),
                             (0.39, 0.09, [(0.13, 0.026, 1.3, -0.15), (0.09, 0.02, 1.0, 0.3)])):
        surf = lid_surf(x0, s0)
        for k, (L, wdt, wv, ang) in enumerate(blades):
            poly = frond_poly(L, wdt, wv, rng, curl=0.02 * (1 if ang > 0 else -1))
            ca, sa = math.cos(ang), math.sin(ang)
            poly = [(x * ca - y * sa, x * sa + y * ca) for (x, y) in poly]
            decal(algae, poly, surf, thick=0.0035 + 0.0012 * k, subdiv=1, color=blade_shade(rng, 0.0, 0.0, L))
    # frond on the right end cap, growing up from the band near the back
    surf = plane_surf((HW, 0.0, 0.0), mul(Z_, -1.0), Y_)
    for k, (L, wdt, wv, ang) in enumerate(((0.15, 0.03, 1.4, 0.2), (0.11, 0.024, 1.2, -0.2))):
        poly = frond_poly(L, wdt, wv, rng, curl=0.015)
        ca, sa = math.cos(ang), math.sin(ang)
        b0 = (-(LZ0 + 0.2), LY0 + BAND_W - 0.02)
        poly = [(b0[0] + x * ca - y * sa, b0[1] + x * sa + y * ca) for (x, y) in poly]
        decal(algae, poly, surf, thick=0.0035 + 0.0012 * k, subdiv=0, edge=1.0,
              color=blade_shade(rng, b0[0], b0[1], L))
    for (x0, s0, r) in ((0.05, 0.35, 0.03), (-0.2, 0.62, 0.025), (0.4, 0.5, 0.028)):
        poly = blob_poly(r, rng, n=16, rough=0.35, sx=1.5)
        decal(model.mesh(N, "Moss"), poly, lid_surf(x0, LS + math.pi * LR * s0), thick=0.0018, subdiv=1)


# =====================================================================
# treasure: coin heap, goblets, gems, pearls
# =====================================================================


class HeightMap:
    """Support surface used to stack coins / place props on the heap."""

    def __init__(self, x0, x1, z0, z1, res, fn):
        self.x0, self.z0, self.res = x0, z0, res
        self.nx = int((x1 - x0) / res) + 1
        self.nz = int((z1 - z0) / res) + 1
        self.h = [[fn(x0 + i * res, z0 + j * res) for i in range(self.nx)] for j in range(self.nz)]

    def get(self, x, z):
        i = (x - self.x0) / self.res
        j = (z - self.z0) / self.res
        if i < 0 or j < 0 or i > self.nx - 1 or j > self.nz - 1:
            return None
        i0, j0 = min(int(i), self.nx - 2), min(int(j), self.nz - 2)
        fi, fj = i - i0, j - j0
        h = self.h
        a = h[j0][i0] + (h[j0][i0 + 1] - h[j0][i0]) * fi
        b = h[j0 + 1][i0] + (h[j0 + 1][i0 + 1] - h[j0 + 1][i0]) * fi
        return a + (b - a) * fj

    def stamp(self, x, z, r, fn):
        """h = max(h, fn(dx, dz)) for cells within radius r."""
        i0 = max(0, int((x - r - self.x0) / self.res))
        i1 = min(self.nx - 1, int((x + r - self.x0) / self.res) + 1)
        j0 = max(0, int((z - r - self.z0) / self.res))
        j1 = min(self.nz - 1, int((z + r - self.z0) / self.res) + 1)
        for j in range(j0, j1 + 1):
            dz = self.z0 + j * self.res - z
            row = self.h[j]
            for i in range(i0, i1 + 1):
                dx = self.x0 + i * self.res - x
                if dx * dx + dz * dz <= r * r:
                    v = fn(dx, dz)
                    if v > row[i]:
                        row[i] = v


IX0, IX1 = -HW + WT, HW - WT        # interior
IZ0, IZ1 = -HD + WT, HD - WT
heap_noise = Noise3(5)


def heap_base(x, z):
    nx = x / (IX1 + 0.01)
    nz = (z - 0.03) / (IZ1 - IZ0) * 2.0
    a = max(0.0, 1.0 - nx * nx) ** 0.85
    b = max(0.0, 1.0 - nz * nz) ** 0.8
    return Y1 - 0.014 + 0.118 * a * b + 0.012 * heap_noise.fbm(x * 7.0, z * 7.0, 0.0, 2)


def place_coin_on(hm, x, z, r, th, rng, max_tilt=0.55, jitter=0.12, lift=0.0):
    """Rest a coin on the height map: returns (centre, normal) and stamps it."""
    spin = rng.uniform(0, TAU)
    samp = [(0.0, 0.0)] + [(0.92 * r * math.cos(spin + k * TAU / 8), 0.92 * r * math.sin(spin + k * TAU / 8))
                           for k in range(8)] + \
           [(0.5 * r * math.cos(spin + 0.4 + k * TAU / 4), 0.5 * r * math.sin(spin + 0.4 + k * TAU / 4))
            for k in range(4)]
    pts = []
    for dx, dz in samp:
        h = hm.get(x + dx, z + dz)
        if h is not None:
            pts.append((dx, dz, h))
    sxx = sum(p[0] * p[0] for p in pts) or 1e-9
    szz = sum(p[1] * p[1] for p in pts) or 1e-9
    mh = sum(p[2] for p in pts) / len(pts)
    a = sum(p[0] * (p[2] - mh) for p in pts) / sxx
    b = sum(p[1] * (p[2] - mh) for p in pts) / szz
    a += rng.gauss(0.0, jitter)
    b += rng.gauss(0.0, jitter)
    sl = math.hypot(a, b)
    if sl > max_tilt:
        a, b = a * max_tilt / sl, b * max_tilt / sl
    c = max(p[2] - a * p[0] - b * p[1] for p in pts) + lift
    n = norm((-a, 1.0, -b))
    centre = add((x, c, z), mul(n, th * 0.5))
    hm.stamp(x, z, r * 1.02, lambda dx, dz: c + a * dx + b * dz + th)
    return centre, n


GEM_HUES = {"red": (0.82, 0.015, 0.05), "green": (0.04, 0.55, 0.1), "blue": (0.05, 0.12, 0.85),
            "pink": (0.75, 0.04, 0.48)}


def goblet(m_gold, m_band, m_gems, base, axis, rng, scale=1.0, spin=0.0):
    prof = [(0.0, 0.0), (0.05, 0.0), (0.053, 0.006), (0.047, 0.015), (0.024, 0.027), (0.013, 0.04),
            (0.011, 0.058), (0.02, 0.066), (0.011, 0.075), (0.011, 0.088), (0.03, 0.1), (0.054, 0.118),
            (0.067, 0.145), (0.072, 0.172), (0.076, 0.198), (0.071, 0.203), (0.066, 0.196),
            (0.062, 0.168), (0.052, 0.138), (0.028, 0.116), (0.0, 0.11)]
    prof = [(r * scale, y * scale) for (r, y) in prof]
    M = mat_from_normal(axis, spin)
    cup = Mesh()
    lathe(cup, prof, 18, smooth=48.0)
    for i, (p, n) in enumerate(zip(cup.P, cup.N)):
        inner = (n[0] * p[0] + n[2] * p[2]) < 0 and p[1] > 0.1 * scale
        k = 0.5 if inner else 1.0
        cup.C[i] = (k, k * 0.95, k * 0.9, 1.0)
    cup.has_color = True
    cup.xform(M, base)
    m_gold.extend(cup)
    # beaded band and jewels around the cup
    ring_y, ring_r = 0.128 * scale, 0.0615 * scale
    bead = Mesh()
    torus(bead, (0.0, ring_y, 0.0), mat_cols(X_, Z_, mul(Y_, -1.0)), ring_r, 0.0045 * scale, nu=22, nv=4)
    bead.xform(M, base)
    m_band.extend(bead)
    for k in range(6):
        a = TAU * k / 6 + 0.3
        yy = 0.165 * scale
        rr = 0.0705 * scale
        p_local = (rr * math.cos(a), yy, -rr * math.sin(a))
        n_local = norm((math.cos(a), 0.15, -math.sin(a)))
        gm = Mesh()
        sphere(gm, (0.0, 0.0, 0.0), 0.0125 * scale, nseg=8, nring=4, sy=0.6)
        gm.xform(mat_from_normal(n_local), p_local)
        gm.xform(M, base)
        key = "green" if k % 2 == 0 else "pink"
        gm.paint(GEM_HUES[key])
        m_gems[key].extend(gm)
        bz = Mesh()
        torus(bz, (0.0, 0.0, 0.0), mat_cols(X_, Z_, mul(Y_, -1.0)), 0.0138 * scale, 0.0028 * scale, nu=10, nv=3)
        bz.xform(mat_from_normal(n_local), p_local)
        bz.xform(M, base)
        m_gold.extend(bz)


def pearl_strand(m, pts, r, closed=False):
    """Place pearls evenly along a Catmull-Rom spline through pts."""
    P = list(pts)
    if closed:
        ctrl = [P[-1]] + P + [P[0], P[1]]
    else:
        ctrl = [P[0]] + P + [P[-1]]
    dense = []
    for i in range(1, len(ctrl) - 2):
        p0, p1, p2, p3 = ctrl[i - 1], ctrl[i], ctrl[i + 1], ctrl[i + 2]
        for k in range(12):
            t = k / 12
            t2, t3 = t * t, t * t * t
            dense.append(tuple(0.5 * ((2 * p1[c]) + (-p0[c] + p2[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2 +
                                      (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3) for c in range(3)))
    dense.append(ctrl[-2])
    step = 2.06 * r
    acc = 0.0
    out = [dense[0]]
    for a, b in zip(dense[:-1], dense[1:]):
        seg = vlen(sub(b, a))
        while acc + seg >= step:
            t = (step - acc) / seg
            a = vlerp(a, b, t)
            seg = vlen(sub(b, a))
            out.append(a)
            acc = 0.0
        acc += seg
    if closed and len(out) > 2 and vlen(sub(out[-1], out[0])) < step * 0.7:
        out.pop()
    for p in out:
        sphere(m, p, r, nseg=8, nring=4)
    return out


def build_treasure(model, rng):
    N = "Treasure"
    gold = model.mesh(N, "Gold")
    heap = gold
    gob = model.mesh(N, "Goblet")
    pearl = model.mesh(N, "Pearl")
    gems = {"red": model.mesh(N, "GemRed"), "green": model.mesh(N, "GemGreen"),
            "blue": model.mesh(N, "GemBlue"), "pink": model.mesh(N, "GemPink")}

    # heap base surface (dark gold, seen between coins)
    nx, nz = 30, 20
    x0, x1, z0, z1 = IX0 - 0.004, IX1 + 0.004, IZ0 - 0.004, IZ1 + 0.004
    grid = []
    for j in range(nz + 1):
        row = []
        for i in range(nx + 1):
            x = x0 + (x1 - x0) * i / nx
            z = z0 + (z1 - z0) * j / nz
            row.append(heap.v((x, heap_base(x, z) - 0.004, z), Y_, (x / 0.078, z / 0.078),
                              (0.42, 0.36, 0.3, 1.0)))
        grid.append(row)
    start = len(heap.P) - (nx + 1) * (nz + 1)
    for j in range(nz):
        for i in range(nx):
            heap.quad(grid[j][i], grid[j + 1][i], grid[j + 1][i + 1], grid[j][i + 1])
    face_normals_smooth(heap, start)
    records = []

    # height map incl. the rim lip so coins can hang over the front edge
    def support(x, z):
        if IX0 <= x <= IX1 and IZ0 <= z <= IZ1:
            return heap_base(x, z)
        return Y1 + LIP
    hm = HeightMap(-HW - BAND_T, HW + BAND_T, -HD - BAND_T, HD + BAND_T, 0.006, support)

    # coins: a jittered hex layer that covers the heap, then a random top layer
    tints = [(1.0, 0.95, 0.86), (1.0, 1.0, 1.0), (0.96, 0.9, 0.78), (1.0, 0.97, 0.92)]
    ncoins = 0
    ra = 0.04
    d = 1.74 * ra
    cands = []
    j = 0
    z = IZ0 + 0.55 * ra
    while z < IZ1 + 0.2 * ra:
        x = IX0 + 0.55 * ra + (j % 2) * d * 0.5
        while x < IX1 + 0.2 * ra:
            cands.append((x + rng.uniform(-0.22, 0.22) * d, z + rng.uniform(-0.22, 0.22) * d, False))
            x += d
        z += d * 0.866
        j += 1
    rng.shuffle(cands)
    extra = 40
    for item in cands + [None] * extra:
        if item is None:
            # second layer: fill the lowest of a few random spots (no towers)
            best = None
            for _ in range(6):
                x = rng.uniform(-0.36, 0.36)
                z = rng.uniform(-0.17, 0.26)
                dh = hm.get(x, z) - heap_base(x, z)
                if best is None or dh < best[0]:
                    best = (dh, x, z)
            x, z, steep = best[1], best[2], rng.random() < 0.1
        else:
            x, z, steep = item
        r = rng.uniform(0.037, 0.043)
        th = 0.011
        x = clamp(x, IX0 + 0.75 * r, IX1 - 0.75 * r)
        z = clamp(z, IZ0 + 0.75 * r, IZ1 - 0.75 * r)
        c, n = place_coin_on(hm, x, z, r, th, rng, max_tilt=1.4 if steep else 0.5,
                             jitter=0.55 if steep else 0.12)
        v0 = len(gold.P)
        coin(gold, c, n, r=r, th=th, nseg=12, spin=rng.uniform(0, TAU), tint=rng.choice(tints))
        records.append((v0, len(gold.P), c, r, th))
        ncoins += 1
    # coins resting on the front rim / spilling over it
    for (x, z) in ((-0.06, HD - 0.004), (0.36, HD - 0.01), (0.12, HD + 0.002), (-0.44, 0.1)):
        r = 0.04
        c, n = place_coin_on(hm, x, z, r, 0.011, rng, max_tilt=0.5, jitter=0.1)
        coin(gold, c, n, r=r, th=0.011, nseg=14, spin=rng.uniform(0, TAU), tint=rng.choice(tints))
        ncoins += 1

    # goblets (tilted, half buried in coins)
    goblet(gob, pearl, gems, (-0.21, Y1 + 0.03, -0.05), norm((-0.62, 0.66, 0.32)), rng, scale=1.2, spin=0.4)
    goblet(gob, pearl, gems, (0.22, Y1 + 0.03, -0.065), norm((0.6, 0.66, 0.36)), rng, scale=1.15, spin=1.1)

    # big faceted gems
    def place_gem(kind, x, z, tnorm, size, cut="brilliant", sink=0.45, spin=0.0, oval=1.0):
        h = hm.get(x, z)
        g = Mesh()
        if cut == "brilliant":
            gem_brilliant(g, 12, size * oval, size, crown=size * 0.42, table=0.55, pav=size * 0.95,
                          girdle=size * 0.08, base_rgb=GEM_HUES[kind], rng=rng, sparkle=0.3)
        else:
            gem_emerald(g, size * 1.25, size * 0.95, size * 0.32, crown=size * 0.45, pav=size * 0.8,
                        girdle=size * 0.1, base_rgb=GEM_HUES[kind], rng=rng, sparkle=0.3)
        Mg = mat_from_normal(tnorm, spin)
        g.xform(Mg, (x, h + size * (1.0 - sink) * 0.6, z))
        gems[kind].extend(g)
        R = size * 1.1
        hm.stamp(x, z, R, lambda dx, dz: h + size * 0.75 * (1.0 - (dx * dx + dz * dz) / (R * R)))
    place_gem("red", 0.02, 0.1, norm((0.0, 0.72, 0.7)), 0.058, oval=1.25, spin=0.3)
    place_gem("green", -0.13, 0.2, norm((0.12, 0.6, 0.8)), 0.04, cut="emerald", spin=0.2)
    place_gem("red", -0.3, 0.17, norm((-0.25, 0.8, 0.55)), 0.038, spin=1.0)
    place_gem("blue", -0.12, -0.08, norm((0.15, 0.82, 0.45)), 0.042, spin=0.5)
    place_gem("green", 0.12, -0.1, norm((0.0, 0.85, 0.5)), 0.038, cut="emerald", spin=-0.4)
    place_gem("blue", 0.2, 0.2, norm((0.2, 0.62, 0.75)), 0.044, oval=1.2, spin=0.9)
    place_gem("red", 0.4, 0.17, norm((0.45, 0.7, 0.5)), 0.034, spin=2.0)
    place_gem("blue", -0.4, 0.21, norm((-0.3, 0.75, 0.6)), 0.032, spin=0.1)
    place_gem("green", 0.3, -0.19, norm((0.2, 0.9, 0.35)), 0.03, spin=0.7)
    place_gem("red", -0.02, -0.19, norm((0.0, 0.9, 0.4)), 0.032, spin=1.4)

    # pearl strands
    pr = 0.0125

    def on_heap(x, z, extra=0.0):
        return (x, hm.get(x, z) + pr * 0.85 + extra, z)
    zf = HD + BAND_T + pr + 0.001
    strand_a = [on_heap(-0.05, 0.06), on_heap(-0.15, 0.1), on_heap(-0.24, 0.2), on_heap(-0.3, 0.27, 0.004),
                (-0.33, Y1 + LIP + pr, HD - 0.004), (-0.345, Y1 - 0.02, zf), (-0.335, Y1 - 0.075, zf),
                (-0.31, Y1 - 0.118, HD + pr + 0.004), (-0.285, Y1 - 0.078, zf), (-0.272, Y1 - 0.02, zf),
                (-0.262, Y1 + LIP + pr, HD - 0.004), on_heap(-0.22, 0.24, 0.003), on_heap(-0.12, 0.27)]
    pearl_strand(pearl, strand_a, pr)
    loop = []
    for k in range(10):
        a = TAU * k / 10
        x = 0.13 + 0.072 * math.cos(a) + 0.01 * math.sin(3 * a)
        z = 0.085 + 0.045 * math.sin(a) + 0.008 * math.cos(2 * a)
        loop.append(on_heap(x, z))
    pearl_strand(pearl, loop, pr, closed=True)
    pearl_strand(pearl, [on_heap(-0.05, -0.15), on_heap(0.05, -0.2), on_heap(0.16, -0.18), on_heap(0.23, -0.12)], pr)

    # fake occlusion: coins buried under later coins/gems get darker
    for (v0, v1, c, r, th) in records:
        cov = 0.0
        for (dx, dz) in ((0.0, 0.0), (0.5 * r, 0.0), (-0.5 * r, 0.0), (0.0, 0.5 * r), (0.0, -0.5 * r)):
            h = hm.get(c[0] + dx, c[2] + dz)
            if h is not None and h > c[1] + th * 0.5 + 0.004:
                cov += 0.2
        k = 1.0 - 0.5 * cov
        for i in range(v0, v1):
            q = gold.C[i]
            gold.C[i] = (q[0] * k, q[1] * k, q[2] * k, 1.0)
    return hm, ncoins


# =====================================================================
# sand mound + spilled coins
# =====================================================================

SAND_RX, SAND_RZ, SAND_P, SAND_ZOFF = 0.86, 0.66, 3.0, 0.05
SAND_H = 0.08
sand_nz = Noise3(77)
sand_fine = Noise3(78)


def sand_outline(th):
    c, s = math.cos(th), math.sin(th)
    return 1.0 + 0.10 * sand_nz(c * 1.2 + 3.0, s * 1.2 + 7.0, 0.5) + 0.05 * sand_nz(c * 3.0, s * 3.0, 2.0)


def sand_xz(rho, th):
    c, s = math.cos(th), math.sin(th)
    k = rho * sand_outline(th)
    x = SAND_RX * k * math.copysign(abs(c) ** (2.0 / SAND_P), c)
    z = SAND_RZ * k * math.copysign(abs(s) ** (2.0 / SAND_P), s)
    return x, z + SAND_ZOFF


def sand_rho(x, z):
    zz = z - SAND_ZOFF
    k = ((abs(x) / SAND_RX) ** SAND_P + (abs(zz) / SAND_RZ) ** SAND_P) ** (1.0 / SAND_P)
    if k < 1e-9:
        return 0.0
    th = math.atan2(math.copysign((abs(zz) / (SAND_RZ * k)) ** (SAND_P / 2), zz),
                    math.copysign((abs(x) / (SAND_RX * k)) ** (SAND_P / 2), x))
    return k / sand_outline(th)


def sand_height(x, z, rho=None):
    if rho is None:
        rho = sand_rho(x, z)
    if rho >= 1.0:
        return 0.0
    base = SAND_H * (1.0 - smoothstep(0.6, 1.0, rho) ** 1.3)
    dx = max(abs(x) - (HW + BAND_T), 0.0)
    dz = max(abs(z) - (HD + BAND_T), 0.0)
    d = math.hypot(dx, dz)
    want = Y0 + 0.013
    bump = max(0.0, want - base) * (1.0 - smoothstep(0.0, 0.16, d)) * (1.0 - smoothstep(0.86, 1.0, rho))
    ripple = 0.009 * sand_fine.fbm(x * 5.0, z * 5.0, 0.0, 3) * (1.0 - smoothstep(0.75, 1.0, rho))
    return max(0.0, base + bump + ripple)


def build_sand(model, rng):
    sand = model.mesh("Sand", "Sand")
    rhos = [0.0, 0.12, 0.24, 0.36, 0.46, 0.55, 0.63, 0.7, 0.76, 0.81, 0.855, 0.895, 0.93, 0.96, 0.985, 1.0]
    na = 72
    rows = []
    for rho in rhos:
        row = []
        for j in range(na):
            th = TAU * j / na
            x, z = sand_xz(rho, th)
            y = sand_height(x, z, rho) if rho < 1.0 else 0.0
            row.append(sand.v((x, y, z), Y_, (x * 1.6, z * 1.6)))
        rows.append(row)
    for i in range(len(rhos) - 1):
        for j in range(na):
            j2 = (j + 1) % na
            if i == 0:
                sand.tri(rows[0][j], rows[1][j2], rows[1][j])
            else:
                sand.quad(rows[i][j], rows[i][j2], rows[i + 1][j2], rows[i + 1][j])
    face_normals_smooth(sand, 0)
    sand.has_color = True
    for i, p in enumerate(sand.P):
        dx = max(abs(p[0]) - (HW + BAND_T), 0.0)
        dz = max(abs(p[2]) - (HD + BAND_T), 0.0)
        k = 0.62 + 0.38 * smoothstep(0.0, 0.2, math.hypot(dx, dz))
        sand.C[i] = (k, k * 0.98, k * 0.95, 1.0)
    # flat underside
    c = sand.v((0.0, 0.0, SAND_ZOFF), (0.0, -1.0, 0.0), (0.0, 0.0))
    ring = [sand.v(sand.P[rows[-1][j]], (0.0, -1.0, 0.0), sand.T[rows[-1][j]]) for j in range(na)]
    for j in range(na):
        sand.tri(c, ring[j], ring[(j + 1) % na])

    # spilled coins
    gold = model.mesh("SpilledCoins", "Gold")
    tints = [(1.0, 0.95, 0.86), (1.0, 1.0, 1.0), (0.96, 0.9, 0.78)]

    def sand_n(x, z):
        e = 0.01
        hx = sand_height(x + e, z) - sand_height(x - e, z)
        hz = sand_height(x, z + e) - sand_height(x, z - e)
        return norm((-hx, 2 * e, -hz))
    spots = [(-0.46, 0.52, 0.15, 0.0), (-0.1, 0.6, 0.1, 0.0), (0.12, 0.56, 0.12, 0.0), (0.19, 0.6, 0.35, 0.004),
             (0.7, 0.33, 0.12, 0.0), (-0.7, -0.02, 0.2, 0.0), (0.58, -0.36, 0.15, 0.0), (-0.29, 0.63, 0.45, -0.006)]
    for (x, z, tilt, lift) in spots:
        n = sand_n(x, z)
        n = norm(add(n, (rng.uniform(-tilt, tilt), 0.0, rng.uniform(-tilt, tilt))))
        r = rng.uniform(0.036, 0.04)
        h = sand_height(x, z)
        v0 = len(gold.P)
        coin(gold, (x, h + 0.0055 + lift + r * 0.25 * max(0.0, 1.0 - n[1]) * 2, z), n, r=r, th=0.011,
             nseg=20, spin=rng.uniform(0, TAU), tint=rng.choice(tints), bevel=0.0018)
        low = min(p[1] for p in gold.P[v0:])
        if low < 0.0015:
            gold.P[v0:] = [(p[0], p[1] + 0.0015 - low, p[2]) for p in gold.P[v0:]]
    # a few half-buried pebbles
    peb = model.mesh("Sand", "Pebble")
    for (x, z, s) in ((-0.62, 0.3, 0.016), (-0.2, 0.66, 0.012), (0.48, 0.52, 0.014), (0.74, 0.05, 0.011),
                      (-0.5, -0.4, 0.015), (0.3, -0.48, 0.012), (0.02, 0.7, 0.009)):
        tone = rng.choice(((0.55, 0.53, 0.5), (0.78, 0.75, 0.7), (0.45, 0.42, 0.38), (0.86, 0.84, 0.8)))
        pm = Mesh()
        sphere(pm, (0.0, 0.0, 0.0), s, nseg=8, nring=5)
        pm.scale3(rng.uniform(1.0, 1.5), 0.55, rng.uniform(0.8, 1.2))
        pm.paint(tone)
        pm.xform(rot_axis(Y_, rng.uniform(0, TAU)), (x, sand_height(x, z) + s * 0.12, z))
        low = min(p[1] for p in pm.P)
        if low < 0.0005:
            pm.P = [(p[0], p[1] + 0.0005 - low, p[2]) for p in pm.P]
        peb.extend(pm)
    # one coin leaning against the front of the chest
    lean = math.radians(22.0)
    n = (0.0, math.sin(lean), math.cos(lean))
    upd = (0.0, math.cos(lean), -math.sin(lean))
    r = 0.039
    zb = HD + BAND_T + 0.007 + 2 * r * math.sin(lean)
    xb = 0.34
    base = (xb, sand_height(xb, zb) - 0.004, zb)
    c = add(add(base, mul(upd, r)), mul(n, 0.0056))
    coin(gold, c, n, r=r, th=0.011, nseg=20, spin=0.7, tint=(1.0, 0.96, 0.88), bevel=0.0018)


# =====================================================================
# materials + glTF/GLB writer
# =====================================================================


def make_materials():
    """Returns (materials{name: json-with-texture-keys}, textures{key: png bytes})."""
    t = time.time()
    wood_c, wood_n = tex_wood()
    iron_c, iron_orm, iron_n = tex_metal("iron", seed=21)
    brass_c, brass_orm, brass_n = tex_metal("brass", seed=41)
    sand_c, sand_n = tex_sand()
    coin_c, coin_n = tex_coin()
    pngs = {
        "wood": png_encode(1024, 512, 3, wood_c), "wood_n": png_encode(1024, 512, 3, wood_n),
        "iron": png_encode(256, 256, 3, iron_c), "iron_orm": png_encode(256, 256, 3, iron_orm),
        "iron_n": png_encode(256, 256, 3, iron_n),
        "brass": png_encode(256, 256, 3, brass_c), "brass_orm": png_encode(256, 256, 3, brass_orm),
        "brass_n": png_encode(256, 256, 3, brass_n),
        "sand": png_encode(512, 512, 3, sand_c), "sand_n": png_encode(512, 512, 3, sand_n),
        "coin": png_encode(128, 128, 3, coin_c), "coin_n": png_encode(128, 128, 3, coin_n),
    }
    print("  textures: %.1fs, %d KB" % (time.time() - t, sum(len(v) for v in pngs.values()) // 1024))

    def pbr(color=(1, 1, 1), metal=0.0, rough=0.8, tex=None, mr=None, nrm=None, nscale=1.0, emis=None):
        d = {"pbrMetallicRoughness": {"baseColorFactor": [color[0], color[1], color[2], 1.0],
                                      "metallicFactor": metal, "roughnessFactor": rough}}
        if tex:
            d["pbrMetallicRoughness"]["baseColorTexture"] = {"index": tex}
        if mr:
            d["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": mr}
        if nrm:
            d["normalTexture"] = {"index": nrm, "scale": nscale}
        if emis:
            d["emissiveFactor"] = list(emis)
        return d
    mats = {
        "Wood": pbr(rough=0.88, tex="wood", nrm="wood_n", nscale=1.0),
        "Iron": pbr(metal=1.0, rough=1.0, tex="iron", mr="iron_orm", nrm="iron_n", nscale=0.8),
        "Brass": pbr(metal=1.0, rough=1.0, tex="brass", mr="brass_orm", nrm="brass_n", nscale=0.6),
        "Dark": pbr(color=(0.012, 0.01, 0.009), rough=0.9),
        "Algae": pbr(color=lin_rgb(90, 128, 46), rough=0.55),
        "Moss": pbr(color=lin_rgb(64, 78, 42), rough=0.95),
        "Barnacle": pbr(rough=0.8),
        "Gold": pbr(metal=1.0, rough=0.3, tex="coin", nrm="coin_n", nscale=0.9),
        "GoldHeap": pbr(color=lin_rgb(128, 84, 22), metal=1.0, rough=0.55),
        "Goblet": pbr(color=lin_rgb(236, 172, 74), metal=1.0, rough=0.36),
        "GemRed": pbr(rough=0.04, emis=lin_rgb(60, 0, 10)),
        "GemGreen": pbr(rough=0.04, emis=lin_rgb(0, 45, 8)),
        "GemBlue": pbr(rough=0.04, emis=lin_rgb(3, 10, 60)),
        "GemPink": pbr(rough=0.06, emis=lin_rgb(45, 3, 34)),
        "Pearl": pbr(color=lin_rgb(242, 234, 218), rough=0.22),
        "Sand": pbr(rough=0.96, tex="sand", nrm="sand_n", nscale=0.9),
        "Pebble": pbr(rough=0.7),
    }
    return mats, pngs


def clean_mesh(m):
    m.fix_winding()
    P, I = m.P, m.I
    out = []
    for k in range(0, len(I), 3):
        a, b, c = I[k], I[k + 1], I[k + 2]
        if a == b or b == c or a == c:
            continue
        if vlen(cross(sub(P[b], P[a]), sub(P[c], P[a]))) < 1e-12:
            continue
        out.extend((a, b, c))
    m.I = out
    m.N = [norm(n) if vlen(n) > 1e-9 else (0.0, 1.0, 0.0) for n in m.N]


def write_glb(path, model, mats, pngs, node_tree):
    buf = bytearray()
    views, accessors = [], []

    def add_view(data, target=None):
        while len(buf) % 4:
            buf.append(0)
        off = len(buf)
        buf.extend(data)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            v["target"] = target
        views.append(v)
        return len(views) - 1

    def add_acc(data, ctype, count, typ, mn=None, mx=None, normalized=False, target=34962):
        a = {"bufferView": add_view(data, target), "componentType": ctype, "count": count, "type": typ}
        if mn is not None:
            a["min"], a["max"] = mn, mx
        if normalized:
            a["normalized"] = True
        accessors.append(a)
        return len(accessors) - 1

    # images / textures
    images, textures, tex_index = [], [], {}
    used = set()
    for md in mats.values():
        pm = md["pbrMetallicRoughness"]
        for k in ("baseColorTexture", "metallicRoughnessTexture"):
            if k in pm:
                used.add(pm[k]["index"])
        if "normalTexture" in md:
            used.add(md["normalTexture"]["index"])
    for key in sorted(used):
        images.append({"name": key, "mimeType": "image/png", "bufferView": add_view(pngs[key])})
        textures.append({"sampler": 0, "source": len(images) - 1, "name": key})
        tex_index[key] = len(textures) - 1

    mat_names = sorted({mat for (_, mat) in model.parts})
    materials = []
    for name in mat_names:
        md = json.loads(json.dumps(mats[name]))
        pm = md["pbrMetallicRoughness"]
        for k in ("baseColorTexture", "metallicRoughnessTexture"):
            if k in pm:
                pm[k]["index"] = tex_index[pm[k]["index"]]
        if "normalTexture" in md:
            md["normalTexture"]["index"] = tex_index[md["normalTexture"]["index"]]
        md["name"] = name
        materials.append(md)
    mat_idx = {n: i for i, n in enumerate(mat_names)}

    meshes, mesh_of_node, tri_total = [], {}, 0
    node_names = sorted({node for (node, _) in model.parts})
    for node in node_names:
        prims = []
        for (nd, mat), m in sorted(model.parts.items()):
            if nd != node or not m.I:
                continue
            clean_mesh(m)
            n = len(m.P)
            flat = [c for p in m.P for c in p]
            f32 = lambda v: struct.unpack("<f", struct.pack("<f", v))[0]
            mn = [f32(min(p[i] for p in m.P)) for i in range(3)]
            mx = [f32(max(p[i] for p in m.P)) for i in range(3)]
            attrs = {"POSITION": add_acc(struct.pack("<%df" % len(flat), *flat), 5126, n, "VEC3", mn, mx)}
            flat = [c for q in m.N for c in q]
            attrs["NORMAL"] = add_acc(struct.pack("<%df" % len(flat), *flat), 5126, n, "VEC3")
            flat = [c for q in m.T for c in q]
            attrs["TEXCOORD_0"] = add_acc(struct.pack("<%df" % len(flat), *flat), 5126, n, "VEC2")
            if m.has_color:
                cols = []
                for c in m.C:
                    c = c or (1.0, 1.0, 1.0, 1.0)
                    cols.extend(int(clamp(v) * 255 + 0.5) for v in c)
                attrs["COLOR_0"] = add_acc(bytes(cols), 5121, n, "VEC4", normalized=True)
            if n < 65535:
                idata = struct.pack("<%dH" % len(m.I), *m.I)
                ict = 5123
            else:
                idata = struct.pack("<%dI" % len(m.I), *m.I)
                ict = 5125
            ind = add_acc(idata, ict, len(m.I), "SCALAR", target=34963)
            prims.append({"attributes": attrs, "indices": ind, "material": mat_idx[mat], "mode": 4})
            tri_total += len(m.I) // 3
        meshes.append({"name": node + "Mesh", "primitives": prims})
        mesh_of_node[node] = len(meshes) - 1

    nodes = []

    def emit(spec):
        idx = len(nodes)
        nd = {"name": spec["name"]}
        nodes.append(nd)
        if spec["name"] in mesh_of_node:
            nd["mesh"] = mesh_of_node[spec["name"]]
        if "translation" in spec:
            nd["translation"] = list(spec["translation"])
        if "rotation" in spec:
            nd["rotation"] = list(spec["rotation"])
        kids = [emit(c) for c in spec.get("children", [])]
        if kids:
            nd["children"] = kids
        return idx
    root = emit(node_tree)

    while len(buf) % 4:
        buf.append(0)
    gltf = {
        "asset": {"version": "2.0", "generator": "chest.py (pure-python procedural generator)"},
        "scene": 0,
        "scenes": [{"name": "SunkenTreasureChest", "nodes": [root]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "textures": textures,
        "images": images,
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(buf)}],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(js) % 4:
        js += b" "
    total = 12 + 8 + len(js) + 8 + len(buf)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(buf), 0x004E4942))
        f.write(bytes(buf))
    return tri_total, total


def main():
    t0 = time.time()
    model = Model()
    build_body(model, random.Random(101))
    build_lid(model, random.Random(202))
    hm, ncoins = build_treasure(model, random.Random(303))
    build_sand(model, random.Random(404))
    print("  geometry: %.1fs (%d heap coins)" % (time.time() - t0, ncoins))
    mats, pngs = make_materials()
    half = math.radians(LID_OPEN_DEG) * 0.5
    tree = {"name": "SunkenTreasureChest", "children": [
        {"name": "Sand"},
        {"name": "SpilledCoins"},
        {"name": "ChestBody", "children": [
            {"name": "Lid", "translation": HINGE, "rotation": (-math.sin(half), 0.0, 0.0, math.cos(half))},
            {"name": "Treasure"},
        ]},
    ]}
    tris, size = write_glb(OUT_PATH, model, mats, pngs, tree)
    per = {}
    for (node, mat), m in model.parts.items():
        per[node] = per.get(node, 0) + m.ntris()
    print("  wrote %s: %d triangles, %.1f KB, %.1fs" % (OUT_PATH, tris, size / 1024.0, time.time() - t0))
    for k in sorted(per):
        print("    %-14s %6d tris" % (k, per[k]))


if __name__ == "__main__":
    main()
