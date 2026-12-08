#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
chest.py - a sunken pirate treasure chest, generated entirely in code.

Builds every vertex, normal, UV, vertex colour and texture procedurally and
writes a binary glTF 2.0 file (chest.glb) byte by byte.  Python 3 standard
library only (math, struct, json, zlib, random).

    python3 chest.py            -> chest.glb next to this file

    (debug only: --out FILE, --yaw DEG and --lid DEG write a turned / re-posed copy elsewhere,
     handy for looking at the back or at the closed pose in a viewer)

Conventions
    * metres, +Y up, the chest front (padlock side) faces +Z
    * origin = bottom centre of the sand mound (ground plane y = 0)
    * scene graph
          TreasureChest
            |- Sand
            |- SpilledCoins
            |- ChestBody
            |    `- Padlock        (pivot = point where the shackle hangs on the staple)
            |- Lid                 (pivot = hinge axis, rotation = 45 deg open; identity = closed)
            |    `- LidHasp        (pivot = hasp hinge pin)
            `- Treasure            (pivot = centre of the chest floor)
    * materials are plain metallic-roughness PBR; wood / iron / brass / sand use
      generated PNG textures (base colour + normal map) embedded in the .glb;
      vertex colours (COLOR_0) carry baked occlusion, grime and tint variation.
"""
import json
import math
import os
import random
import struct
import sys
import time
import zlib
from collections import defaultdict

SEED = 1717
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(HERE, "chest.glb")

# ----------------------------------------------------------------------------
# Dimensions (metres)
# ----------------------------------------------------------------------------
W, D = 1.00, 0.66                 # wooden body: width (x) and depth (z)
HW, HD = W / 2.0, D / 2.0
Y0 = 0.060                        # underside of the body (it sits a little sunk into the sand)
BODY_H = 0.50
Y1 = Y0 + BODY_H                  # top of the wooden walls
WALL = 0.040                      # wall thickness
RC = 0.006                        # tiny rounding of the vertical body corners
RIM_T = 0.010                     # iron cap on top of the walls
YRIM = Y1 + RIM_T                 # top of the body rim
LID_GAP = 0.006                   # gap between rim and closed lid
HINGE_Y = YRIM + LID_GAP          # hinge axis height == underside of the lid
HINGE_BACK = 0.014                # hinge axis sits this far behind the wooden back wall
HINGE_Z = -HD - HINGE_BACK
LID_OPEN_DEG = 45.0
LID_RIM = 0.035                   # straight (vertical) part of the lid cross-section
LID_RY = 0.300                    # rise of the half-ellipse dome
LID_T = 0.032                     # lid shell thickness
LID_ZB = HINGE_BACK               # lid-local z of the back face
LID_ZF = HINGE_BACK + D           # lid-local z of the front face
LID_ZC = HINGE_BACK + HD          # lid-local z of the dome centre

STRAP_X = 0.235                   # brass straps (front/back/lid) are centred at +-this x
T_BAND = 0.015                    # thickness of the iron edge bands
T_CORNER = 0.012                  # vertical corner irons (they tuck under the bands)
T_STRAP = 0.020                   # brass straps
T_PLATE = 0.0245                  # wider end plates of the straps
T_BRACKET = 0.026                 # brass corner brackets
T_LOCK = 0.026                    # brass lock plate on the front
T_LIDRIM = 0.012                  # iron bands along the lid's bottom edges
T_HASP = 0.024                    # brass hasp plate on the lid
STAPLE_Y = 0.485                  # height of the iron staple on the lock plate
SAND_H = 0.082                    # height of the sand mound under/around the chest
COIN_R, COIN_H = 0.045, 0.0125    # chunky doubloons

PI = math.pi
TAU = 2.0 * math.pi


# ----------------------------------------------------------------------------
# Small vector / colour helpers
# ----------------------------------------------------------------------------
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


def length(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def norm(a):
    l = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if l < 1e-20:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(e0, e1, x):
    if e0 == e1:
        return 0.0 if x < e0 else 1.0
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def srgb(r, g, b):
    """sRGB 0..255 -> linear 0..1 tuple (glTF factors and COLOR_0 are linear)."""
    def f(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b))


def gray(v):
    return (v, v, v)


def mulc(a, b):
    return (a[0] * b[0], a[1] * b[1], a[2] * b[2])


WHITE = (1.0, 1.0, 1.0)
UV0 = (0.0, 0.0)


# ----------------------------------------------------------------------------
# Deterministic hash noise (used for geometry wobble and vertex colours)
# ----------------------------------------------------------------------------
def _hash(ix, iy, iz, seed):
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791) ^ (seed * 2654435761)
    h &= 0xFFFFFFFF
    h = ((h ^ (h >> 15)) * 0x2C1B3C6D) & 0xFFFFFFFF
    h = ((h ^ (h >> 12)) * 0x297A2D39) & 0xFFFFFFFF
    h ^= h >> 15
    return h / 4294967296.0


def vnoise(x, y=0.0, z=0.0, seed=0):
    """Smooth value noise in [-1, 1]."""
    ix, iy, iz = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - ix, y - iy, z - iz
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    fz = fz * fz * (3.0 - 2.0 * fz)
    ix, iy, iz = int(ix), int(iy), int(iz)

    def h(a, b, c):
        return _hash(ix + a, iy + b, iz + c, seed)
    x00 = lerp(h(0, 0, 0), h(1, 0, 0), fx)
    x10 = lerp(h(0, 1, 0), h(1, 1, 0), fx)
    x01 = lerp(h(0, 0, 1), h(1, 0, 1), fx)
    x11 = lerp(h(0, 1, 1), h(1, 1, 1), fx)
    return lerp(lerp(x00, x10, fy), lerp(x01, x11, fy), fz) * 2.0 - 1.0


# ----------------------------------------------------------------------------
# Affine transforms
# ----------------------------------------------------------------------------
class Xf:
    """Affine transform: 3x3 matrix (rows) + translation."""
    __slots__ = ("m", "t")

    def __init__(self, m=None, t=(0.0, 0.0, 0.0)):
        self.m = m or ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        self.t = t

    def p(self, v):
        m = self.m
        t = self.t
        return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2] + t[0],
                m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2] + t[1],
                m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2] + t[2])

    def d(self, v):
        m = self.m
        return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
                m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
                m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])

    def n(self, v):
        """Transform a normal (cofactor matrix), normalised."""
        m = self.m
        c0 = (m[0][0], m[1][0], m[2][0])
        c1 = (m[0][1], m[1][1], m[2][1])
        c2 = (m[0][2], m[1][2], m[2][2])
        a = cross(c1, c2)
        b = cross(c2, c0)
        c = cross(c0, c1)
        r = (a[0] * v[0] + b[0] * v[1] + c[0] * v[2],
             a[1] * v[0] + b[1] * v[1] + c[1] * v[2],
             a[2] * v[0] + b[2] * v[1] + c[2] * v[2])
        if self.det() < 0:
            r = (-r[0], -r[1], -r[2])
        return norm(r)

    def det(self):
        m = self.m
        return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
                - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))

    def __mul__(self, o):
        """self * o : apply o first, then self."""
        a, b = self.m, o.m
        m = tuple(tuple(a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] for j in range(3))
                  for i in range(3))
        return Xf(m, self.p(o.t))

    @staticmethod
    def T(x, y, z):
        return Xf(None, (x, y, z))

    @staticmethod
    def S(sx, sy=None, sz=None):
        if sy is None:
            sy = sz = sx
        return Xf(((sx, 0.0, 0.0), (0.0, sy, 0.0), (0.0, 0.0, sz)))

    @staticmethod
    def RX(deg):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return Xf(((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c)))

    @staticmethod
    def RY(deg):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return Xf(((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c)))

    @staticmethod
    def RZ(deg):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return Xf(((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0)))

    @staticmethod
    def basis(ex, ey, ez, o=(0.0, 0.0, 0.0)):
        return Xf(((ex[0], ey[0], ez[0]), (ex[1], ey[1], ez[1]), (ex[2], ey[2], ez[2])), o)

    @staticmethod
    def align_y(n, o=(0.0, 0.0, 0.0), spin=0.0):
        """Rigid frame whose +Y axis is n, placed at o, spun by `spin` degrees about n."""
        n = norm(n)
        ref = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 0.0, 1.0)
        ex = norm(sub(ref, mul(n, dot(ref, n))))
        ez = cross(ex, n)
        return Xf.basis(ex, n, ez, o) * Xf.RY(spin)


# ----------------------------------------------------------------------------
# Geometry container
# ----------------------------------------------------------------------------
def V(p, uv=UV0, c=WHITE, n=None):
    """A corner record: position, uv, colour multiplier (linear), optional explicit normal."""
    return (p, uv, c, n)


class Geo:
    """Triangle soup with per-corner attributes.  Normals are generated later by
    area-weighted smoothing across faces that share a position and whose face
    normals differ by less than the crease angle (unless given explicitly)."""
    __slots__ = ("P", "UV", "C", "N", "CR", "crease")

    def __init__(self, crease=50.0):
        self.P = []
        self.UV = []
        self.C = []
        self.N = []
        self.CR = []
        self.crease = math.cos(math.radians(crease))

    def tri(self, a, b, c):
        pa, pb, pc = a[0], b[0], c[0]
        if pa == pb or pb == pc or pa == pc:
            return
        self.P += (pa, pb, pc)
        self.UV += (a[1], b[1], c[1])
        self.C += (a[2], b[2], c[2])
        self.N += (a[3], b[3], c[3])
        self.CR.append(self.crease)

    def quad(self, a, b, c, d, flip=False):
        if flip:
            a, b, c, d = d, c, b, a
        self.tri(a, b, c)
        self.tri(a, c, d)

    def grid(self, rows, flip=False, wrap_i=False, wrap_j=False):
        """rows[i][j] of corner records; quad (i,j),(i+1,j),(i+1,j+1),(i,j+1)."""
        ni = len(rows)
        nj = len(rows[0])
        for i in range(ni if wrap_i else ni - 1):
            r0 = rows[i]
            r1 = rows[(i + 1) % ni]
            for j in range(nj if wrap_j else nj - 1):
                j1 = (j + 1) % nj
                self.quad(r0[j], r1[j], r1[j1], r0[j1], flip)
        return self

    def add(self, o):
        self.P += o.P
        self.UV += o.UV
        self.C += o.C
        self.N += o.N
        self.CR += o.CR
        return self

    def flip(self):
        for arr in (self.P, self.UV, self.C, self.N):
            for t in range(0, len(arr), 3):
                arr[t + 1], arr[t + 2] = arr[t + 2], arr[t + 1]
        return self

    def xf(self, T):
        self.P = [T.p(p) for p in self.P]
        self.N = [T.n(n) if n is not None else None for n in self.N]
        if T.det() < 0:
            self.flip()
        return self

    def tint(self, c):
        self.C = [(a[0] * c[0], a[1] * c[1], a[2] * c[2]) for a in self.C]
        return self

    def tint_fn(self, f):
        self.C = [mulc(c, f(p)) for p, c in zip(self.P, self.C)]
        return self

    def set_crease(self, deg):
        cr = math.cos(math.radians(deg))
        self.crease = cr
        self.CR = [cr] * len(self.CR)
        return self

    def uv_box(self, su=1.0, sv=1.0, off=(0.0, 0.0)):
        """Box-projected UVs (u follows x, or z on x-facing faces)."""
        P = self.P
        UV = self.UV
        for t in range(0, len(P), 3):
            n = cross(sub(P[t + 1], P[t]), sub(P[t + 2], P[t]))
            ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
            for k in range(3):
                p = P[t + k]
                if ax >= ay and ax >= az:
                    UV[t + k] = (p[2] * su + off[0], p[1] * sv + off[1])
                elif ay >= az:
                    UV[t + k] = (p[0] * su + off[0], p[2] * sv + off[1])
                else:
                    UV[t + k] = (p[0] * su + off[0], p[1] * sv + off[1])
        return self

    def ntris(self):
        return len(self.P) // 3


def orient_like(g, direction):
    """Flip g if its area-weighted mean normal points against `direction`."""
    sx = sy = sz = 0.0
    P = g.P
    for t in range(0, len(P), 3):
        n = cross(sub(P[t + 1], P[t]), sub(P[t + 2], P[t]))
        sx += n[0]
        sy += n[1]
        sz += n[2]
    if sx * direction[0] + sy * direction[1] + sz * direction[2] < 0:
        g.flip()
    return g


def quad_facing(g, a, b, c, d, direction):
    n = cross(sub(b[0], a[0]), sub(c[0], a[0]))
    if dot(n, direction) < 0:
        a, b, c, d = d, c, b, a
    g.quad(a, b, c, d)


def tri_out(g, a, b, c, ref, col=WHITE):
    """Triangle wound so that it faces away from the interior point `ref`."""
    n = cross(sub(b, a), sub(c, a))
    if dot(n, sub(a, ref)) < 0:
        b, c = c, b
    g.tri(V(a, c=col), V(b, c=col), V(c, c=col))


def poly_out(g, pts, ref, col=WHITE):
    for i in range(1, len(pts) - 1):
        tri_out(g, pts[0], pts[i], pts[i + 1], ref, col)


def box_geo(x0, x1, y0, y1, z0, z1, faces="xXyYzZ", crease=40.0):
    g = Geo(crease)

    def q(a, b, c, d, n):
        quad_facing(g, V(a), V(b), V(c), V(d), n)
    if "x" in faces:
        q((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0, 0))
    if "X" in faces:
        q((x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0), (1, 0, 0))
    if "y" in faces:
        q((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (0, -1, 0))
    if "Y" in faces:
        q((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), (0, 1, 0))
    if "z" in faces:
        q((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (0, 0, -1))
    if "Z" in faces:
        q((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 0, 1))
    return g


# ----------------------------------------------------------------------------
# Parametric surfaces the chest is built on
# ----------------------------------------------------------------------------
def seg(a, b, step, bl=0.0, bh=0.0):
    """Subdivide [a, b]; optional chamfer columns bl / bh in from the ends."""
    lo = a + bl
    hi = b - bh
    n = max(1, int(math.ceil((hi - lo) / step - 1e-9)))
    out = [a] if bl > 0 else []
    out.extend(lo + (hi - lo) * k / n for k in range(n + 1))
    if bh > 0:
        out.append(b)
    return out


class RectLoop:
    """Rounded rectangle in the XZ plane, parametrised by arc length u.
    u = 0 at the front centre, increasing towards +X, then round the right side,
    the back and the left side (counter-clockwise seen from above)."""

    def __init__(self, hw, hd, rc):
        self.hw, self.hd, self.rc = hw, hd, rc
        self.arc = 0.5 * PI * rc
        sx, sz, a = hw - rc, hd - rc, self.arc
        self.sx, self.sz = sx, sz
        self.segs = []
        self.arcs = []
        u = [0.0]

        def line(p0, d, n, ln):
            self.segs.append((u[0], u[0] + ln, 0, p0, d, n))
            u[0] += ln

        def arc(c, q):
            self.segs.append((u[0], u[0] + a, 1, c, q, None))
            self.arcs.append((u[0], u[0] + a))
            u[0] += a
        line((0.0, hd), (1, 0), (0, 1), sx)
        arc((sx, sz), 0)
        line((hw, sz), (0, -1), (1, 0), 2 * sz)
        arc((sx, -sz), 1)
        line((sx, -hd), (-1, 0), (0, -1), 2 * sx)
        arc((-sx, -sz), 2)
        line((-hw, -sz), (0, 1), (-1, 0), 2 * sz)
        arc((-sx, sz), 3)
        line((-sx, hd), (1, 0), (0, 1), sx)
        self.L = u[0]
        self.u_fr = sx + a / 2                       # corner mid points
        self.u_br = sx + a + 2 * sz + a / 2
        self.u_bl = sx + 2 * a + 2 * sz + 2 * sx + a / 2
        self.u_fl = self.L - sx - a / 2
        self.walls = [(-sx, sx), (sx + a, sx + a + 2 * sz),
                      (sx + 2 * a + 2 * sz, 3 * sx + 2 * a + 2 * sz),
                      (3 * sx + 3 * a + 2 * sz, 3 * sx + 3 * a + 4 * sz)]

    def u_front(self, x):
        return x

    def u_right(self, z):
        return self.sx + self.arc + (self.sz - z)

    def u_back(self, x):
        return self.sx + 2 * self.arc + 2 * self.sz + (self.sx - x)

    def u_left(self, z):
        return 3 * self.sx + 3 * self.arc + 2 * self.sz + (z + self.sz)

    def at(self, u):
        """-> (x, z, nx, nz)"""
        u = u % self.L
        for (u0, u1, kind, a, b, c) in self.segs:
            if u <= u1:
                if kind == 0:
                    t = u - u0
                    return (a[0] + b[0] * t, a[1] + b[1] * t, float(c[0]), float(c[1]))
                f = (u - u0) / (u1 - u0)
                be = (b + f) * 0.5 * PI
                nx, nz = math.sin(be), math.cos(be)
                return (a[0] + self.rc * nx, a[1] + self.rc * nz, nx, nz)
        s = self.segs[-1]
        return (s[3][0] + s[4][0] * (s[1] - s[0]), s[3][1], 0.0, 1.0)

    def span(self, u0, u1, step, bl=0.0, bh=0.0, arc_n=3):
        """Subdivision of [u0, u1] that respects the corner arcs."""
        lo = u0 + bl
        hi = u1 - bh
        pts = [lo, hi]
        for m in (-1, 0, 1, 2):
            for (a0, a1) in self.arcs:
                for k in range(arc_n + 1):
                    u = a0 + (a1 - a0) * k / arc_n + m * self.L
                    if lo + 1e-6 < u < hi - 1e-6:
                        pts.append(u)
        pts.sort()
        out = [pts[0]]
        for p in pts[1:]:
            gap = p - out[-1]
            if gap < 1e-7:
                continue
            n = max(1, int(math.ceil(gap / step - 1e-9)))
            base = out[-1]
            for k in range(1, n + 1):
                out.append(base + gap * k / n)
        if bl > 0:
            out.insert(0, u0)
        if bh > 0:
            out.append(u1)
        return out


class LidProfile:
    """Lid cross-section in lid-local (z, y): back wall, half-ellipse, front wall,
    parametrised by arc length from the back bottom edge."""

    def __init__(self, zb, depth, hr, ry, n=96):
        R = depth / 2.0
        pts = [(zb, 0.0, -1.0, 0.0)]
        for k in range(n + 1):
            ph = PI * k / n
            z = zb + R - R * math.cos(ph)
            y = hr + ry * math.sin(ph)
            tz, ty = R * math.sin(ph), ry * math.cos(ph)
            l = math.hypot(tz, ty)
            pts.append((z, y, -ty / l, tz / l))
        pts.append((zb + depth, 0.0, 1.0, 0.0))
        self.pts = pts
        self.n = n
        self.S = [0.0]
        for i in range(1, len(pts)):
            self.S.append(self.S[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
        self.L = self.S[-1]

    def s_at_phi(self, deg):
        """Arc length at ellipse angle (0 = back, 90 = top, 180 = front)."""
        x = clamp(deg / 180.0) * self.n
        k = min(self.n - 1, int(x))
        return lerp(self.S[1 + k], self.S[2 + k], x - k)

    def at(self, s):
        """-> (z, y, nz, ny)"""
        s = min(max(s, 0.0), self.L)
        S = self.S
        lo, hi = 0, len(S) - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            if S[m] <= s:
                lo = m
            else:
                hi = m
        d = S[hi] - S[lo]
        t = (s - S[lo]) / d if d > 0 else 0.0
        a, b = self.pts[lo], self.pts[hi]
        nz = a[2] + (b[2] - a[2]) * t
        ny = a[3] + (b[3] - a[3]) * t
        l = math.hypot(nz, ny)
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, nz / l, ny / l)


LOOP = RectLoop(HW, HD, RC)
LIDP = LidProfile(LID_ZB, D, LID_RIM, LID_RY)


def body_map(u, v, w):
    """Body surface: u along the wall loop, v = world height, w = outward offset."""
    x, z, nx, nz = LOOP.at(u)
    return (x + nx * w, v, z + nz * w)


def lid_map(u, v, w):
    """Lid outer shell (lid-local): u = x, v = arc length round the profile, w = outward."""
    z, y, nz, ny = LIDP.at(v)
    return (u, y + ny * w, z + nz * w)


def lid_end_map(side):
    """Lid end cap: s = distance inwards from the outline, v = outline arc length, w = outward (+-x)."""
    def f(s, v, w):
        z, y, nz, ny = LIDP.at(v)
        return (side * (HW + w), y - ny * s, z - nz * s)
    return f


def lid_cap_map(side):
    """Lid end cap, planar: a = lid-local z, b = lid-local y, w = outward (+-x)."""
    def f(a, b, w):
        return (side * (HW + w), b, a)
    return f


def w_dir(fmap, u, v, w=0.0):
    return norm(sub(fmap(u, v, w + 1e-3), fmap(u, v, w)))


def frame_on(fmap, u, v, w, spin=0.0):
    """Rigid frame sitting on a mapped surface: +Y = surface normal, +X ~ u direction."""
    p = fmap(u, v, w)
    n = w_dir(fmap, u, v, w)
    t = sub(fmap(u + 1e-3, v, w), p)
    t = norm(sub(t, mul(n, dot(t, n))))
    return Xf.basis(t, n, cross(t, n), p) * Xf.RY(spin)


# ---- the exact (wobbly) surface of the planks, so things can sit on the wood -----
_prng = random.Random(SEED + 50)
BODY_EDGES = [Y0, Y0 + 0.172, Y0 + 0.337, Y1]
BODY_WT = [[_prng.uniform(0.0008, 0.0032) for _ in range(3)] for _ in range(4)]
LID_NPLANK = 6
LID_WT = [_prng.uniform(0.0008, 0.0032) for _ in range(LID_NPLANK)]
PLANK_WOB = 0.0018
PLANK_BACK = -0.005               # offset of the dark backing surface behind the plank seams


def body_plank(u, v):
    """-> (wall index, plank index, u normalised to the range used when the wall was built)"""
    um = u % LOOP.L
    if um > LOOP.L - LOOP.sx - LOOP.arc:
        um -= LOOP.L
    wi = 0
    for i, (ua, ub) in enumerate(LOOP.walls):
        if ua - LOOP.arc <= um <= ub + LOOP.arc:
            wi = i
            break
    k = 0 if v < BODY_EDGES[1] else (1 if v < BODY_EDGES[2] else 2)
    return wi, k, um


def body_wood_w(u, v):
    wi, k, um = body_plank(u, v)
    return BODY_WT[wi][k] + PLANK_WOB * vnoise(um * 6.0, v * 10.0, 0.0, 100 + wi * 10 + k)


def body_wood_map(u, v, w):
    return body_map(u, v, w + body_wood_w(u, v))


def body_drip_map(u, v, w):
    """Follows the top iron band and runs down onto the planks below it."""
    return body_map(u, v, w + lerp(body_wood_w(u, v), T_BAND + 0.0003, smoothstep(Y1 - 0.094, Y1 - 0.076, v)))


def lid_wood_w(u, v):
    k = min(LID_NPLANK - 1, max(0, int(v / LIDP.L * LID_NPLANK)))
    return LID_WT[k] + PLANK_WOB * vnoise(u * 6.0, v * 10.0, 0.0, 200 + k)


def lid_wood_map(u, v, w):
    return lid_map(u, v, w + lid_wood_w(u, v))


def cap_wood_w(side, z, y):
    return 0.002 + 0.002 * vnoise(z * 6.0, y * 10.0, side * 2.0, 231)


def lid_cap_wood_map(side):
    def f(a, b, w):
        return (side * (HW + w + cap_wood_w(side, a, b)), b, a)
    return f


# ----------------------------------------------------------------------------
# Primitive generators
# ----------------------------------------------------------------------------
def slab(fmap, us, vs, w_top, w_bot=0.0, bevel=0.005, chamfer=(1, 1, 1, 1), skirt=(1, 1, 1, 1),
         uvs=(2.5, 2.5), uvo=(0.0, 0.0), colf=None, wob=None, warp=None, crease=62.0, flip=False, cut=0.0):
    """A chamfered plate lying on a mapped surface.

    us / vs    parameter grid (the outermost columns/rows form the chamfer ring)
    w_top      height of the top face above the surface, w_bot = bottom of the side walls
    chamfer    (u_lo, u_hi, v_lo, v_hi) - lower that border by `bevel`
    skirt      (u_lo, u_hi, v_lo, v_hi) - add a side wall down to w_bot
    colf(u, v, k) -> colour; k = 2 interior, 1 ridge ring, 0 chamfer border, -1 foot of the wall
    wob(u, v)  height wobble, warp(u, v) -> (u, v) in-plane distortion, cut = corner rounding 0..1
    """
    g = Geo(crease)
    nu, nv = len(us), len(vs)
    uc = 0.5 * (us[0] + us[-1])
    vc = 0.5 * (vs[0] + vs[-1])
    e = 1e-4
    p0 = fmap(uc, vc, w_top)
    lh = dot(cross(sub(fmap(uc + e, vc, w_top), p0), sub(fmap(uc, vc + e, w_top), p0)),
             sub(fmap(uc, vc, w_top + e), p0)) < 0
    fl = (lh != flip)
    su, sv = uvs
    ou, ov = uvo
    top = []
    bot = []
    for i in range(nu):
        rt = []
        rb = []
        for j in range(nv):
            u, v = us[i], vs[j]
            if cut and (i == 0 or i == nu - 1) and (j == 0 or j == nv - 1):
                u += (us[1 if i == 0 else nu - 2] - u) * cut
                v += (vs[1 if j == 0 else nv - 2] - v) * cut
            edge = ((i == 0 and chamfer[0]) or (i == nu - 1 and chamfer[1])
                    or (j == 0 and chamfer[2]) or (j == nv - 1 and chamfer[3]))
            near = (not edge) and ((i == 1 and chamfer[0]) or (i == nu - 2 and chamfer[1])
                                   or (j == 1 and chamfer[2]) or (j == nv - 2 and chamfer[3]))
            k = 0 if edge else (1 if near else 2)
            w = w_top - (bevel if edge else 0.0)
            if wob:
                w += wob(u, v)
            uu, vv = warp(u, v) if warp else (u, v)
            c = colf(u, v, k) if colf else WHITE
            rt.append(V(fmap(uu, vv, w), (u * su + ou, v * sv + ov), c))
            if i == 0 or i == nu - 1 or j == 0 or j == nv - 1:
                cb = colf(u, v, -1) if colf else WHITE
                du = -1 if i == 0 else (1 if i == nu - 1 else 0)
                dv = -1 if j == 0 else (1 if j == nv - 1 else 0)
                h = abs(w - w_bot)
                rb.append(V(fmap(uu, vv, w_bot), ((u + du * h) * su + ou, (v + dv * h) * sv + ov), cb))
            else:
                rb.append(None)
        top.append(rt)
        bot.append(rb)
    g.grid(top, flip=fl)
    if skirt[0]:
        for j in range(nv - 1):
            g.quad(bot[0][j + 1], bot[0][j], top[0][j], top[0][j + 1], fl)
    if skirt[1]:
        i = nu - 1
        for j in range(nv - 1):
            g.quad(bot[i][j], bot[i][j + 1], top[i][j + 1], top[i][j], fl)
    if skirt[2]:
        for i in range(nu - 1):
            g.quad(bot[i][0], bot[i + 1][0], top[i + 1][0], top[i][0], fl)
    if skirt[3]:
        j = nv - 1
        for i in range(nu - 1):
            g.quad(bot[i + 1][j], bot[i][j], top[i][j], top[i + 1][j], fl)
    return g


def lathe(profile, segs=16, crease=62.0, uvscale=2.5, cols=None, rmod=None):
    """Revolve a (r, y) profile about +Y.  Walk the profile with the outside on
    your right when going up (bottom -> top on the outside of a solid)."""
    g = Geo(crease)
    rref = max(r for r, _ in profile) or 1.0
    rows = []
    s = 0.0
    for i, (r, y) in enumerate(profile):
        if i:
            s += math.hypot(r - profile[i - 1][0], y - profile[i - 1][1])
        row = []
        for k in range(segs + 1):
            kk = k % segs
            a = TAU * kk / segs
            rr = r * (rmod[kk] if rmod else 1.0)
            row.append(V((rr * math.cos(a), y, rr * math.sin(a)),
                         (k / segs * TAU * rref * uvscale, s * uvscale),
                         cols[i] if cols else WHITE))
        rows.append(row)
    g.grid(rows)
    return g


def sphere_geo(r, segs=8, rings=4):
    prof = []
    for i in range(rings + 1):
        la = -PI / 2 + PI * i / rings
        prof.append((r * math.cos(la), r * math.sin(la)))
    prof[0] = (0.0, -r)
    prof[-1] = (0.0, r)
    g = lathe(prof, segs, crease=80.0)
    g.N = [norm(p) for p in g.P]
    return g


def tube(path, radius, sides=8, closed=False, caps=True, up=None, crease=70.0, uvscale=2.5,
         radii=None, col=WHITE, cols=None):
    """Sweep a circle along a 3D polyline."""
    g = Geo(crease)
    n = len(path)
    tans = []
    for i in range(n):
        if closed:
            a, b = path[(i - 1) % n], path[(i + 1) % n]
        else:
            a, b = path[max(0, i - 1)], path[min(n - 1, i + 1)]
        tans.append(norm(sub(b, a)))
    nrms = []
    if up is not None:
        for t in tans:
            nrms.append(norm(sub(up, mul(t, dot(up, t)))))
    else:
        t = tans[0]
        ref = (1.0, 0.0, 0.0) if abs(t[0]) < 0.9 else (0.0, 1.0, 0.0)
        nv = norm(sub(ref, mul(t, dot(ref, t))))
        for t in tans:
            nv = norm(sub(nv, mul(t, dot(nv, t))))
            nrms.append(nv)
    rows = []
    s = 0.0
    count = n + 1 if closed else n
    for ii in range(count):
        i = ii % n
        if ii > 0:
            s += length(sub(path[i], path[(ii - 1) % n]))
        t, nv = tans[i], nrms[i]
        b = cross(t, nv)
        r = radii[i] if radii else radius
        c = cols[i] if cols else col
        row = []
        for k in range(sides + 1):
            a = TAU * (k % sides) / sides
            ca, sa = math.cos(a), math.sin(a)
            dvec = (nv[0] * ca + b[0] * sa, nv[1] * ca + b[1] * sa, nv[2] * ca + b[2] * sa)
            row.append(V((path[i][0] + dvec[0] * r, path[i][1] + dvec[1] * r, path[i][2] + dvec[2] * r),
                         (s * uvscale, k / sides * TAU * radius * uvscale), c))
        rows.append(row)
    g.grid(rows, flip=True)
    if caps and not closed:
        c0 = V(path[0], (0.0, 0.0), cols[0] if cols else col)
        c1 = V(path[-1], (s * uvscale, 0.0), cols[-1] if cols else col)
        for k in range(sides):
            g.tri(c0, rows[0][k + 1], rows[0][k])
            g.tri(c1, rows[-1][k], rows[-1][k + 1])
    return g


def rivet_geo(r, h, sides=8, uvo=(0.0, 0.0), uvscale=2.5, tone=1.0):
    """Dome-headed rivet sitting on y = 0, axis +Y, explicit smooth normals."""
    g = Geo(80.0)
    base, mid = [], []
    for k in range(sides):
        a = TAU * k / sides
        ca, sa = math.cos(a), math.sin(a)
        base.append(V((r * ca, -0.0015, r * sa), (uvo[0] + r * ca * uvscale, uvo[1] + r * sa * uvscale),
                      gray(0.34 * tone), norm((ca * 0.92, 0.40, sa * 0.92))))
        mid.append(V((0.68 * r * ca, 0.70 * h, 0.68 * r * sa),
                     (uvo[0] + 0.68 * r * ca * uvscale, uvo[1] + 0.68 * r * sa * uvscale),
                     gray(0.84 * tone), norm((ca * 0.50, 0.86, sa * 0.50))))
    apex = V((0.0, h, 0.0), uvo, gray(1.0 * tone), (0.0, 1.0, 0.0))
    for k in range(sides):
        k1 = (k + 1) % sides
        g.quad(base[k], mid[k], mid[k1], base[k1])
        g.tri(mid[k], apex, mid[k1])
    return g


# ---- 2D outline helpers (for extruded plates with holes) ---------------------
def ray_poly(poly, c, ang):
    """Distance from c along direction `ang` to the (farthest) boundary hit of a closed polygon."""
    dx, dy = math.cos(ang), math.sin(ang)
    best = 0.0
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = dx * ey - dy * ex
        if abs(den) < 1e-14:
            continue
        t = ((a[0] - c[0]) * ey - (a[1] - c[1]) * ex) / den
        s = ((a[0] - c[0]) * dy - (a[1] - c[1]) * dx) / den
        if t > 1e-9 and -1e-7 <= s <= 1.0 + 1e-7 and t > best:
            best = t
    return best


def merged_angles(polys, c, max_gap_deg=16.0):
    angs = []
    for poly in polys:
        for p in poly:
            angs.append(math.atan2(p[1] - c[1], p[0] - c[0]) % TAU)
    angs.sort()
    out = []
    for a in angs:
        if not out or a - out[-1] > 1e-4:
            out.append(a)
    if out and (out[0] + TAU) - out[-1] < 1e-4:
        out.pop()
    res = []
    n = len(out)
    gap_max = math.radians(max_gap_deg)
    for i in range(n):
        a = out[i]
        b = out[(i + 1) % n] + (TAU if i == n - 1 else 0.0)
        res.append(a)
        m = int(math.ceil((b - a) / gap_max - 1e-9))
        for k in range(1, m):
            res.append(a + (b - a) * k / m)
    return res


def resample_polar(poly, c, angles):
    out = []
    for a in angles:
        t = ray_poly(poly, c, a)
        out.append((c[0] + t * math.cos(a), c[1] + t * math.sin(a)))
    return out


def poly_inset(poly, d):
    n = len(poly)
    out = []
    for i in range(n):
        p0, p1, p2 = poly[i - 1], poly[i], poly[(i + 1) % n]
        e1 = (p1[0] - p0[0], p1[1] - p0[1])
        e2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*e1) or 1.0
        l2 = math.hypot(*e2) or 1.0
        n1 = (e1[1] / l1, -e1[0] / l1)
        n2 = (e2[1] / l2, -e2[0] / l2)
        bx, by = n1[0] + n2[0], n1[1] + n2[1]
        bl = math.hypot(bx, by) or 1.0
        bx /= bl
        by /= bl
        cosang = max(0.35, bx * n1[0] + by * n1[1])
        out.append((p1[0] - bx * d / cosang, p1[1] - by * d / cosang))
    return out


def prism(outer, z0, z1, bevel=0.004, inner=None, hole_to=None, back=True, crease=50.0, uvscale=2.5,
          colf=None):
    """Extrude a CCW 2D outline from z0 (back) to z1 (front) with bevelled rims.
    inner (same point count, same angular order) cuts a through hole, or a blind
    recess with its floor at z = hole_to.  Returns (solid, recess_floor)."""
    g = Geo(crease)
    floor = Geo(crease)
    n = len(outer)
    ins = poly_inset(outer, bevel) if bevel > 0 else outer
    zs1, zs0 = z1 - bevel, z0 + bevel
    cen = (sum(p[0] for p in outer) / n, sum(p[1] for p in outer) / n)
    per = [0.0]
    for k in range(n):
        a, b = outer[k], outer[(k + 1) % n]
        per.append(per[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))

    def P(pt, z, k=2):
        c = colf(pt[0], pt[1], z, k) if colf else WHITE
        return V((pt[0], pt[1], z), (pt[0] * uvscale, pt[1] * uvscale), c)

    def PS(i, k, z, kk=2):
        pt = outer[k]
        c = colf(pt[0], pt[1], z, kk) if colf else WHITE
        return V((pt[0], pt[1], z), (per[i] * uvscale, z * uvscale), c)
    for k in range(n):
        k1 = (k + 1) % n
        if inner:
            g.quad(P(inner[k], z1, 1), P(ins[k], z1), P(ins[k1], z1), P(inner[k1], z1, 1))
        else:
            g.tri(P(cen, z1), P(ins[k], z1), P(ins[k1], z1))
        if bevel > 0:
            g.quad(P(ins[k], z1, 1), P(outer[k], zs1, 0), P(outer[k1], zs1, 0), P(ins[k1], z1, 1))
        g.quad(PS(k, k, zs1, 0), PS(k, k, zs0, 0), PS(k + 1, k1, zs0, 0), PS(k + 1, k1, zs1, 0))
        if back:
            if bevel > 0:
                g.quad(P(outer[k], zs0, 0), P(ins[k], z0), P(ins[k1], z0), P(outer[k1], zs0, 0))
            if inner and hole_to is None:
                g.quad(P(ins[k], z0), P(inner[k], z0), P(inner[k1], z0), P(ins[k1], z0))
            else:
                g.tri(P(cen, z0), P(ins[k1], z0), P(ins[k], z0))
        if inner:
            zh = z0 if hole_to is None else hole_to
            g.quad(P(inner[k], z1, 1), P(inner[k1], z1, 1), P(inner[k1], zh, -1), P(inner[k], zh, -1))
            if hole_to is not None:
                ci = (sum(p[0] for p in inner) / n, sum(p[1] for p in inner) / n)
                floor.tri(P(ci, zh, -1), P(inner[k], zh, -1), P(inner[k1], zh, -1))
    return g, floor


def ribbon(fmap, path, widths, w_edge=0.0008, w_mid=0.005, col_mid=WHITE, col_edge=gray(0.6), crease=78.0):
    """A soft raised strip (algae frond / slime drip) lying on a mapped surface.
    path: (u, v) centre line, widths: half-width per point (0 closes the tip)."""
    g = Geo(crease)
    n = len(path)
    wmax = max(widths) or 1.0
    L, C, R = [], [], []
    for i in range(n):
        a, b = path[max(0, i - 1)], path[min(n - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        tl = math.hypot(tx, ty) or 1.0
        px, py = -ty / tl, tx / tl
        hw = widths[i]
        u, v = path[i]
        wm = w_edge + (w_mid - w_edge) * min(1.0, hw / wmax) ** 0.6
        L.append(V(fmap(u + px * hw, v + py * hw, w_edge), c=col_edge))
        C.append(V(fmap(u, v, wm), c=col_mid))
        R.append(V(fmap(u - px * hw, v - py * hw, w_edge), c=col_edge))
    for i in range(n - 1):
        g.quad(L[i], L[i + 1], C[i + 1], C[i])
        g.quad(C[i], C[i + 1], R[i + 1], R[i])
    u, v = path[n // 2]
    return orient_like(g, w_dir(fmap, u, v))


def blob(fmap, u0, v0, ru, rv, seed, n=12, w_edge=0.0008, w_mid=0.005, rough=0.3,
         col_mid=WHITE, col_edge=gray(0.6), crease=78.0, rings=2):
    """An irregular low dome (moss / slime patch) on a mapped surface."""
    g = Geo(crease)
    cen = V(fmap(u0, v0, w_mid), c=col_mid)
    r1, r2 = [], []
    for k in range(n):
        a = TAU * k / n
        k_r = 1.0 + rough * vnoise(math.cos(a) * 1.7 + seed * 3.1, math.sin(a) * 1.7, 0.0, seed)
        cu, cv = math.cos(a) * ru * k_r, math.sin(a) * rv * k_r
        r1.append(V(fmap(u0 + cu * 0.55, v0 + cv * 0.55, w_edge + (w_mid - w_edge) * 0.85), c=lerp3(col_edge, col_mid, 0.85)))
        r2.append(V(fmap(u0 + cu, v0 + cv, w_edge), c=col_edge))
    for k in range(n):
        k1 = (k + 1) % n
        if rings == 1:
            g.tri(cen, r2[k], r2[k1])
        else:
            g.tri(cen, r1[k], r1[k1])
            g.quad(r1[k], r2[k], r2[k1], r1[k1])
    return orient_like(g, w_dir(fmap, u0, v0))


def coin_geo(R=0.040, h=0.011, n=12, detail=True, bottom=False, tone=WHITE, fake_rim=False):
    """Coin lying in the XZ plane (axis +Y).  detail=True adds the raised rim; fake_rim=True fakes
    the rim with vertex colours only (for the coins lower down in the pile)."""
    g = Geo(40.0)
    ht = h / 2.0

    def ring(r, y, c):
        return [V((r * math.cos(TAU * k / n), y, r * math.sin(TAU * k / n)), c=mulc(c, tone)) for k in range(n)]
    side_t = ring(R, ht, (0.74, 0.60, 0.40))
    side_b = ring(R, -ht, (0.46, 0.34, 0.19))
    top_o = ring(R, ht, gray(1.0))
    for k in range(n):
        k1 = (k + 1) % n
        g.quad(side_b[k], side_t[k], side_t[k1], side_b[k1])
    if detail:
        r1 = ring(R * 0.79, ht, gray(1.0))
        r2 = ring(R * 0.71, ht - 0.0024, (0.58, 0.50, 0.38))
        cen = V((0.0, ht - 0.0024, 0.0), c=mulc(gray(0.90), tone))
        r2b = ring(R * 0.71, ht - 0.0024, (0.80, 0.76, 0.66))
        for k in range(n):
            k1 = (k + 1) % n
            g.quad(top_o[k], r1[k], r1[k1], top_o[k1])
            g.quad(r1[k], r2[k], r2[k1], r1[k1])
            g.tri(cen, r2b[k1], r2b[k])
    elif fake_rim:
        ra = [V((R * 0.76 * math.cos(TAU * k / n), ht, R * 0.76 * math.sin(TAU * k / n)), c=mulc((0.66, 0.58, 0.44), tone))
              for k in range(n)]
        cen = V((0.0, ht, 0.0), c=mulc(gray(0.86), tone))
        for k in range(n):
            k1 = (k + 1) % n
            g.quad(top_o[k], ra[k], ra[k1], top_o[k1])
            g.tri(cen, ra[k1], ra[k])
    else:
        for k in range(1, n - 1):
            g.tri(top_o[0], top_o[k + 1], top_o[k])
    if bottom:
        bo = ring(R, -ht, gray(0.6))
        for k in range(1, n - 1):
            g.tri(bo[0], bo[k], bo[k + 1])
    return g


# ---- gems ------------------------------------------------------------------
GEM_PAL = {       # (deep, mid, light) - the material base colour is `light`, facets are tinted down
    "GemRed": (srgb(104, 0, 18), srgb(214, 12, 46), srgb(255, 92, 108)),
    "GemGreen": (srgb(0, 84, 24), srgb(20, 176, 56), srgb(116, 240, 128)),
    "GemBlue": (srgb(8, 22, 116), srgb(28, 80, 222), srgb(108, 158, 255)),
    "GemPink": (srgb(116, 0, 80), srgb(226, 34, 158), srgb(255, 128, 208)),
}


def facet_col(rng, pal, bias=0.0):
    deep, mid, light = pal
    t = rng.random()
    if t < 0.15 + bias:
        c = lerp3(mid, light, rng.uniform(0.30, 0.90))
    else:
        c = lerp3(deep, mid, rng.uniform(0.30, 1.0))
    # express relative to the material's (light) base colour
    return (min(1.0, c[0] / light[0]), min(1.0, c[1] / light[1]), min(1.0, c[2] / light[2]))


def gem_brilliant(rng, pal, sx=1.0, sz=1.0, n=8):
    """Round / oval brilliant-style cut, unit girdle radius, table facing +Y."""
    g = Geo(0.5)
    m = 2 * n

    def ring(r, y, count):
        return [(r * sx * math.cos(TAU * k / count), y, r * sz * math.sin(TAU * k / count)) for k in range(count)]
    T = ring(0.56, 0.34, n)
    GU = ring(1.0, 0.035, m)
    GL = ring(1.0, -0.035, m)
    cul = (0.0, -0.66, 0.0)
    ref = (0.0, -0.1, 0.0)
    poly_out(g, T, ref, facet_col(rng, pal, 0.5))
    for i in range(n):
        t0, t1 = T[i], T[(i + 1) % n]
        a, b, c = GU[(2 * i - 1) % m], GU[2 * i], GU[(2 * i + 1) % m]
        tri_out(g, t0, a, b, ref, facet_col(rng, pal))
        tri_out(g, t0, b, c, ref, facet_col(rng, pal))
        tri_out(g, t0, c, t1, ref, facet_col(rng, pal, 0.15))
    for j in range(m):
        j1 = (j + 1) % m
        c = facet_col(rng, pal, -0.1)
        tri_out(g, GU[j], GU[j1], GL[j1], ref, c)
        tri_out(g, GU[j], GL[j1], GL[j], ref, c)
        tri_out(g, GL[j], GL[j1], cul, ref, facet_col(rng, pal, -0.1))
    return g


def gem_emerald(rng, pal, a=1.0, b=0.78, cut=0.30):
    """Step ("emerald") cut, table facing +Y."""
    g = Geo(0.5)

    def outline(sa, sb, y, c=None):
        A, B = a * sa, b * sb
        cc = cut * min(sa, sb) if c is None else c
        return [(A - cc, y, -B), (A, y, -B + cc), (A, y, B - cc), (A - cc, y, B),
                (-A + cc, y, B), (-A, y, B - cc), (-A, y, -B + cc), (-A + cc, y, -B)]
    rings = [outline(0.60, 0.56, 0.30), outline(0.84, 0.82, 0.18), outline(1.0, 1.0, 0.04),
             outline(1.0, 1.0, -0.04), outline(0.74, 0.70, -0.30), outline(0.40, 0.05, -0.52, 0.02)]
    ref = (0.0, -0.1, 0.0)
    poly_out(g, rings[0], ref, facet_col(rng, pal, 0.6))
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(8):
            i1 = (i + 1) % 8
            c = facet_col(rng, pal, 0.1 if k < 2 else -0.1)
            tri_out(g, r0[i], r0[i1], r1[i1], ref, c)
            tri_out(g, r0[i], r1[i1], r1[i], ref, c)
    poly_out(g, rings[-1], ref, facet_col(rng, pal, -0.2))
    return g


# ----------------------------------------------------------------------------
# Procedural textures (PNG encoder + tileable noise)
# ----------------------------------------------------------------------------
# texture palettes (sRGB 0..255) - tuned against the reference renders
WOOD_RAMP = ((17.0, 19.0, 22.0), (54.0, 60.0, 64.0), (86.0, 93.0, 96.0))      # groove, body, worn highlight
IRON_RGB = (106.0, 102.0, 100.0)
RUST_RGB = ((128.0, 92.0, 68.0), (90.0, 68.0, 56.0))
LIME_RGB = (150.0, 152.0, 150.0)
BRASS_RGB = ((150.0, 116.0, 62.0), (204.0, 164.0, 92.0), (100.0, 78.0, 50.0), (96.0, 124.0, 92.0))
SAND_RGB = (202.0, 160.0, 104.0)


def png_encode(width, height, rows, channels=3):
    """rows: list of `height` bytes objects of width*channels each."""
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ctype = {1: 0, 3: 2, 4: 6}[channels]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, ctype, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def tile_noise(wd, ht, nx, ny, rng):
    """Tileable value noise (wd x ht pixels) from an nx x ny lattice; rows of floats in [0, 1]."""
    lat = [[rng.random() for _ in range(nx)] for _ in range(ny)]
    cw, ch = wd // nx, ht // ny
    wx = [(k / cw) ** 2 * (3.0 - 2.0 * (k / cw)) for k in range(cw)]
    wy = [(k / ch) ** 2 * (3.0 - 2.0 * (k / ch)) for k in range(ch)]
    hrows = []
    for row in lat:
        out = []
        for j in range(nx):
            a = row[j]
            d = row[(j + 1) % nx] - a
            out += [a + d * w for w in wx]
        hrows.append(out)
    res = []
    for i in range(ny):
        ra, rb = hrows[i], hrows[(i + 1) % ny]
        for w in wy:
            res.append([a + (b - a) * w for a, b in zip(ra, rb)])
    return res


def fbm_tex(wd, ht, nx, ny, octaves, rng, gain=0.5):
    acc = None
    amp = 1.0
    tot = 0.0
    for _ in range(octaves):
        if nx > wd or ny > ht:
            break
        layer = tile_noise(wd, ht, nx, ny, rng)
        if acc is None:
            acc = layer
        else:
            acc = [[a + b * amp for a, b in zip(ra, rb)] for ra, rb in zip(acc, layer)]
        tot += amp
        amp *= gain
        nx *= 2
        ny *= 2
    inv = 1.0 / tot
    return [[v * inv for v in r] for r in acc]


def normal_map(H, sx, sy):
    """Height field (rows of floats) -> tangent-space normal map rows (glTF / OpenGL convention)."""
    hh, ww = len(H), len(H[0])
    rows = []
    sqrt = math.sqrt
    for r in range(hh):
        cur, up, dn = H[r], H[r - 1], H[(r + 1) % hh]
        lf = cur[-1:] + cur[:-1]
        rt = cur[1:] + cur[:1]
        ba = bytearray(3 * ww)
        i = 0
        for l, rr, u, d in zip(lf, rt, up, dn):
            nx = (l - rr) * sx
            ny = (d - u) * sy
            inv = 127.5 / sqrt(nx * nx + ny * ny + 1.0)
            ba[i] = int(nx * inv + 128.0)
            ba[i + 1] = int(ny * inv + 128.0)
            ba[i + 2] = int(inv + 128.0)
            i += 3
        rows.append(bytes(ba))
    return rows


def _b(v):
    return 255 if v > 255.0 else (0 if v < 0.0 else int(v))


def tex_wood(S, rng):
    """Weathered, dark grey-green plank wood; grain runs along U.  Returns (albedo_png, normal_png)."""
    warp = fbm_tex(S, S, 2, 8, 3, rng)
    warp2 = fbm_tex(S, S, 8, 16, 2, rng)
    tone = fbm_tex(S, S, 2, 4, 4, rng)
    stain = fbm_tex(S, S, 4, 4, 4, rng)
    streak = fbm_tex(S, S, 2, 32, 3, rng)
    fibre = tile_noise(S, S, 32, 256, rng)
    TN = S * 4

    def n1d(n):
        lat = [rng.random() for _ in range(n)]
        out = []
        for i in range(TN):
            x = i * n / TN
            i0 = int(x)
            f = x - i0
            f = f * f * (3.0 - 2.0 * f)
            a, b = lat[i0 % n], lat[(i0 + 1) % n]
            out.append(a + (b - a) * f)
        return out
    a1, a2, a3 = n1d(8), n1d(22), n1d(60)
    broad = [0.60 * a1[i] + 0.40 * a2[i] for i in range(TN)]          # soft, wide bands
    crack = [smoothstep(0.17, 0.04, a3[i]) for i in range(TN)]        # sparse, thin dark cracks
    mask = TN - 1
    dark, mid, light = WOOD_RAMP
    lut = []
    for i in range(256):
        t = i / 255.0
        lut.append(lerp3(dark, mid, t / 0.66) if t < 0.66 else lerp3(mid, light, (t - 0.66) / 0.34))
    lr, lg, lb = [c[0] for c in lut], [c[1] for c in lut], [c[2] for c in lut]
    st_lut = [smoothstep(0.52, 0.76, i / 255.0) for i in range(256)]
    ck_lut = [smoothstep(0.32, 0.55, i / 255.0) for i in range(256)]
    H = []
    rows = []
    for r in range(S):
        r4 = r * 4
        idxs = [(r4 + int(w * 110.0 + w2 * 24.0)) & mask for w, w2 in zip(warp[r], warp2[r])]
        h = [(0.26 + 0.63 * (0.55 * broad[ix] + 0.45 * sk) + 0.10 * f) * (1.0 - 0.80 * crack[ix] * ck_lut[int(sk * 255.0)])
             for ix, sk, f in zip(idxs, streak[r], fibre[r])]
        H.append(h)
        idx = [min(255, int(v * 255.0)) for v in h]
        tm = [0.84 + 0.32 * t for t in tone[r]]
        sg = [st_lut[int(sv * 255.0)] for sv in stain[r]]
        ba = bytearray(3 * S)
        ba[0::3] = bytes([_b(lr[i] * t * (1.0 - 0.07 * g)) for i, t, g in zip(idx, tm, sg)])
        ba[1::3] = bytes([_b(lg[i] * t * (1.0 + 0.03 * g)) for i, t, g in zip(idx, tm, sg)])
        ba[2::3] = bytes([_b(lb[i] * t * (1.0 - 0.11 * g)) for i, t, g in zip(idx, tm, sg)])
        rows.append(bytes(ba))
    return png_encode(S, S, rows), png_encode(S, S, normal_map(H, 1.8, 3.4))


def tex_metal(S, rng, kind):
    """kind = 'iron' (grey with rust and lime deposits) or 'brass' (aged, patinated).
    Returns (albedo_png, height_field)."""
    tone = fbm_tex(S, S, 8, 8, 4, rng)
    blot = fbm_tex(S, S, 4, 4, 5, rng)
    blot2 = fbm_tex(S, S, 4, 4, 4, rng)
    dent = fbm_tex(S, S, 16, 16, 2, rng)
    pit = tile_noise(S, S, S // 2, S // 2, rng)
    rows = []
    H = []
    for r in range(S):
        ba = bytearray(3 * S)
        hrow = []
        i = 0
        for tn, bl, b2, dn, pt in zip(tone[r], blot[r], blot2[r], dent[r], pit[r]):
            if kind == "iron":
                k = 0.78 + 0.44 * tn
                c = (IRON_RGB[0] * k, IRON_RGB[1] * k, IRON_RGB[2] * k)
                m = smoothstep(0.50, 0.82, bl)
                rust = lerp3(RUST_RGB[0], RUST_RGB[1], tn)
                c = lerp3(c, rust, m * 0.66)
                lm = smoothstep(0.62, 0.78, b2) * (1.0 - m)
                c = lerp3(c, LIME_RGB, lm * 0.30)
                if pt < 0.16:
                    c = mul(c, 0.82)
                h = 0.55 * dn + 0.30 * tn + 0.15 * m * pt + (0.0 if pt >= 0.16 else -0.10)
            else:
                c = lerp3(BRASS_RGB[0], BRASS_RGB[1], tn)
                m = smoothstep(0.50, 0.70, bl)
                c = lerp3(c, BRASS_RGB[2], m * 0.70)
                vg = smoothstep(0.66, 0.78, b2)
                c = lerp3(c, BRASS_RGB[3], vg * 0.45)
                if pt < 0.10:
                    c = mul(c, 0.86)
                h = 0.55 * dn + 0.35 * tn + 0.10 * pt
            ba[i] = _b(c[0])
            ba[i + 1] = _b(c[1])
            ba[i + 2] = _b(c[2])
            i += 3
            hrow.append(h)
        rows.append(bytes(ba))
        H.append(hrow)
    return png_encode(S, S, rows), H


def tex_sand(S, rng):
    low = fbm_tex(S, S, 4, 4, 4, rng)
    mid = fbm_tex(S, S, 16, 16, 3, rng)
    rows = []
    H = []
    for r in range(S):
        ba = bytearray(3 * S)
        hrow = []
        i = 0
        for lo, md in zip(low[r], mid[r]):
            sp = rng.random()
            k = (0.84 + 0.22 * lo + 0.10 * md) * (0.93 + 0.14 * sp)
            g2 = rng.random()
            if g2 < 0.018:
                k *= 0.70
            elif g2 > 0.986:
                k *= 1.14
            ba[i] = _b(SAND_RGB[0] * k)
            ba[i + 1] = _b(SAND_RGB[1] * k)
            ba[i + 2] = _b(SAND_RGB[2] * k)
            i += 3
            hrow.append(0.5 * md + 0.5 * sp)
        rows.append(bytes(ba))
        H.append(hrow)
    return png_encode(S, S, rows), png_encode(S, S, normal_map(H, 1.4, 1.4))


def make_textures():
    rng = random.Random(SEED + 101)
    tex = {}
    tex["wood_c"], tex["wood_n"] = tex_wood(512, rng)
    tex["iron_c"], h_iron = tex_metal(256, rng, "iron")
    tex["brass_c"], _ = tex_metal(256, rng, "brass")
    tex["metal_n"] = png_encode(256, 256, normal_map(h_iron, 2.2, 2.2))
    tex["sand_c"], tex["sand_n"] = tex_sand(256, rng)
    return tex


# ----------------------------------------------------------------------------
# Materials
# ----------------------------------------------------------------------------
GOLD = srgb(255, 190, 58)
MATERIALS = [
    # name, dict
    ("Wood", dict(base=WHITE, metal=0.0, rough=0.85, tex="wood_c", nrm="wood_n", nscale=1.0)),
    ("Iron", dict(base=WHITE, metal=0.50, rough=0.60, tex="iron_c", nrm="metal_n", nscale=1.0)),
    ("Brass", dict(base=WHITE, metal=0.60, rough=0.50, tex="brass_c", nrm="metal_n", nscale=0.8)),
    ("Sand", dict(base=WHITE, metal=0.0, rough=0.95, tex="sand_c", nrm="sand_n", nscale=1.0)),
    ("Gold", dict(base=GOLD, metal=0.45, rough=0.34, double=True)),
    ("AntiqueGold", dict(base=srgb(212, 160, 94), metal=0.65, rough=0.40)),
    ("Pearl", dict(base=srgb(255, 230, 204), metal=0.0, rough=0.30)),
    ("GemRed", dict(base=GEM_PAL["GemRed"][2], metal=0.0, rough=0.08, emissive=mul(GEM_PAL["GemRed"][1], 0.25))),
    ("GemGreen", dict(base=GEM_PAL["GemGreen"][2], metal=0.0, rough=0.08, emissive=mul(GEM_PAL["GemGreen"][1], 0.25))),
    ("GemBlue", dict(base=GEM_PAL["GemBlue"][2], metal=0.0, rough=0.08, emissive=mul(GEM_PAL["GemBlue"][1], 0.25))),
    ("GemPink", dict(base=GEM_PAL["GemPink"][2], metal=0.0, rough=0.10, emissive=mul(GEM_PAL["GemPink"][1], 0.25))),
    ("Algae", dict(base=srgb(84, 108, 38), metal=0.0, rough=0.60)),
    ("Barnacle", dict(base=WHITE, metal=0.0, rough=0.9)),
]
MAT_SPEC = dict(MATERIALS)
UV_WOOD = (1.0, 2.0)      # wood texture: 1 m along the grain, 0.5 m across
UV_METAL = (2.5, 2.5)     # metal textures tile every 0.4 m
UV_SAND = 2.0


# ----------------------------------------------------------------------------
# Scene parts
# ----------------------------------------------------------------------------
class Part:
    """One glTF node + mesh.  Geometry is authored in world space unless local=True."""

    def __init__(self, name, translation=(0.0, 0.0, 0.0), rotation=None, local=False):
        self.name = name
        self.t = translation
        self.r = rotation
        self.local = local
        self.geos = {}
        self.children = []

    def add(self, mat, geo, xf=None):
        if xf is not None:
            geo.xf(xf)
        if mat not in self.geos:
            self.geos[mat] = Geo()
        self.geos[mat].add(geo)
        return geo

    def ntris(self):
        return sum(g.ntris() for g in self.geos.values())


def metal_colf(seed, base=0.84, var=0.10, freq=9.0, tint=WHITE):
    """Vertex colours for a metal fitting: dark foot, shaded chamfer, bright worn ridge."""
    def f(u, v, k):
        if k < 0:
            n = 0.40
        elif k == 0:
            n = 0.60
        else:
            n = base + var * vnoise(u * freq, v * freq, 0.0, seed)
            if k == 1:
                n = min(1.0, n + 0.14)
        return (n * tint[0], n * tint[1], n * tint[2])
    return f


STRAP_TINT = (0.48, 0.46, 0.62)       # the straps are a darker, browner bronze than the brackets
PLATE_TINT = (0.72, 0.70, 0.80)


def add_rivets(part, fmap, pts, r=0.017, h=0.011, mat="Iron", rng=None, sides=8, tone=1.0):
    """pts: (u, v, w) positions on a mapped surface."""
    for (u, v, w) in pts:
        uvo = (rng.random(), rng.random()) if rng else (0.3, 0.3)
        part.add(mat, rivet_geo(r, h, sides, uvo, tone=tone), frame_on(fmap, u, v, w))


def with_extra(base, extra, tol=0.02, protect=1):
    """Insert extra subdivision values into an ascending list.  The first / last `protect` values
    are always kept (extras too close to them are skipped); other values that end up closer than
    tol to an inserted one are dropped."""
    n = len(base)
    fixed = list(base[:protect]) + list(base[n - protect:])
    ex = [e for e in extra if base[0] < e < base[-1] and all(abs(e - f) > tol for f in fixed)]
    mid = [b for b in base[protect:n - protect] if all(abs(b - e) > tol for e in ex)]
    return sorted(set(fixed + mid + ex))


# ---- wood ------------------------------------------------------------------
BODY_STRAP_U = {0: [LOOP.u_front(-STRAP_X), LOOP.u_front(STRAP_X)], 2: [LOOP.u_back(STRAP_X), LOOP.u_back(-STRAP_X)]}


def body_ao(u, v):
    """Baked contact shadow on the body planks beside the iron / brass fittings (1 = unshadowed)."""
    wi, _, um = body_plank(u, v)
    ua, ub = LOOP.walls[wi]
    d = min(um - (ua + 0.086), (ub - 0.086) - um)
    for uc in BODY_STRAP_U.get(wi, ()):
        d = min(d, abs(um - uc) - 0.041)
    d = min(d, (Y1 - 0.080) - v, v - (Y0 + 0.066))
    return 0.58 + 0.42 * smoothstep(0.0, 0.035, d)


def lid_ao(u, v):
    d = (HW - 0.088) - abs(u)
    d = min(d, abs(abs(u) - STRAP_X) - 0.041, v - 0.070, (LIDP.L - 0.070) - v)
    return 0.58 + 0.42 * smoothstep(0.0, 0.035, d)


def plank_colf(seed, tint, ao=None, moss_lo=None, moss_hi=None, stains=()):
    """Vertex colours for a plank: dark grooves, lighter worn edges, slow tonal variation, baked
    contact shadows, a green grime gradient between two heights and soft moss stains."""
    def f(u, v, k):
        c = 0.80 + 0.18 * vnoise(u * 3.1, v * 6.3, 0.0, seed)
        if k == 0:
            c *= 0.30
        elif k < 0:
            c *= 0.22
        else:
            if ao:
                c *= ao(u, v)
            if k == 1:
                c *= 1.20
        r, g, b = c * tint[0], c * tint[1], c * tint[2]
        m = 0.0
        if moss_lo is not None:
            m = 0.5 * smoothstep(moss_hi, moss_lo, v) * (0.55 + 0.45 * vnoise(u * 2.7, v * 4.0, 0.0, seed + 5))
        for (su, sv, ru, rv, amt) in stains:
            d = math.hypot((u - su) / ru, (v - sv) / rv)
            if d < 1.0:
                m = max(m, amt * smoothstep(1.0, 0.30, d) * (0.70 + 0.30 * vnoise(u * 9.0, v * 9.0, 0.0, seed + 9)))
        if m > 0.0:
            r *= 1.0 + 0.10 * m
            g *= 1.0 + 0.30 * m
            b *= 1.0 - 0.70 * m
        return (min(1.0, r), min(1.0, g), min(1.0, b))
    return f


def plank_tint(rng):
    k = rng.uniform(0.60, 0.92)
    hue = rng.choice([(1.0, 1.0, 1.0), (1.0, 0.97, 0.92), (0.93, 0.98, 1.0), (0.95, 1.0, 0.95)])
    return (k * hue[0], k * hue[1], k * hue[2])


def add_cols(base, extra, tol=0.025):
    """Add subdivision values where there is no existing one within tol."""
    out = list(base)
    for e in extra:
        if out[0] < e < out[-1] and all(abs(e - b) > tol for b in out):
            out.append(e)
    return sorted(out)


def stain_cols(stains, v_lo, v_hi, u_lo, u_hi):
    """(stains touching the band [v_lo, v_hi] x [u_lo, u_hi], extra u columns that resolve them)"""
    st = [q for q in stains if u_lo < q[0] < u_hi and q[1] + q[3] > v_lo and q[1] - q[3] < v_hi]
    cols = []
    for q in st:
        cols += [q[0] - 0.6 * q[2], q[0], q[0] + 0.6 * q[2]]
    return st, cols


# soft moss stains baked into the plank vertex colours: (u, v, ru, rv, amount)
BODY_STAINS = [
    (LOOP.u_front(0.335), Y0 + 0.115, 0.115, 0.095, 1.0),
    (LOOP.u_front(-0.375), Y0 + 0.095, 0.085, 0.085, 0.9),
    (LOOP.u_front(0.085), Y0 + 0.085, 0.100, 0.060, 0.6),
    (LOOP.u_front(0.345), Y1 - 0.135, 0.075, 0.060, 0.7),
    (LOOP.u_right(0.215), Y0 + 0.120, 0.100, 0.100, 1.0),
    (LOOP.u_right(-0.205), Y0 + 0.110, 0.100, 0.090, 1.0),
    (LOOP.u_right(0.215), Y1 - 0.125, 0.065, 0.055, 0.7),
    (LOOP.u_left(-0.200), Y0 + 0.115, 0.100, 0.095, 1.0),
    (LOOP.u_left(0.170), Y0 + 0.100, 0.090, 0.080, 0.8),
    (LOOP.u_back(0.060), Y0 + 0.110, 0.130, 0.090, 0.9),
    (LOOP.u_back(-0.340), Y0 + 0.100, 0.090, 0.085, 0.9),
]
LID_STAINS = [
    (0.345, LIDP.L - 0.150, 0.085, 0.085, 1.0),
    (0.330, LIDP.s_at_phi(128.0), 0.070, 0.090, 0.7),
    (-0.050, LIDP.s_at_phi(138.0), 0.100, 0.070, 0.8),
    (-0.350, LIDP.L - 0.125, 0.075, 0.075, 0.8),
    (0.090, LIDP.s_at_phi(60.0), 0.110, 0.080, 0.8),
]


# ---- algae helpers -----------------------------------------------------------
ALGAE_MID = (1.0, 1.0, 1.0)
ALGAE_EDGE = (0.42, 0.50, 0.40)
MOSS_MID = (0.40, 0.46, 0.36)
MOSS_EDGE = (0.24, 0.29, 0.22)


def frond_cluster(part, fmap, u0, v0, rng, n=3, height=0.18, vdir=1.0, spread=0.036, width=0.030,
                  w_edge=0.0008, w_mid=0.0065):
    """A little tuft of leafy seaweed blades growing along +v (vdir=+1) or -v (vdir=-1)."""
    for i in range(n):
        ln = height * (1.0 if i == n // 2 else rng.uniform(0.50, 0.85))
        bu = u0 + (i - (n - 1) / 2.0) * spread + rng.uniform(-0.006, 0.006)
        lean = (i - (n - 1) / 2.0) * 0.16 + rng.uniform(-0.10, 0.10)
        phase = rng.uniform(0.0, TAU)
        amp = rng.uniform(0.010, 0.017)
        m = 11
        pts, wid = [], []
        for j in range(m):
            t = j / (m - 1.0)
            u = bu + lean * ln * t + amp * math.sin(phase + t * 8.0) * (0.25 + 0.75 * t)
            v = v0 + vdir * ln * t
            pts.append((u, v))
            blade = (0.55 + 0.45 * t / 0.25) if t < 0.25 else ((1.0 - t) / 0.75) ** 0.8
            wid.append(0.0 if j == m - 1 else width * blade * (0.80 + 0.20 * math.sin(t * 11.0 + phase)))
        tone = rng.uniform(0.72, 1.0)
        part.add("Algae", ribbon(fmap, pts, wid, w_edge, w_mid, mul(ALGAE_MID, tone), mul(ALGAE_EDGE, tone)))


def slime_drips(part, fmap, u0, v0, rng, width=0.10, n=3, drop=0.16, vdir=-1.0, w_mid=0.0075):
    """A slime patch with drips running along vdir (down the wall by default)."""
    part.add("Algae", blob(fmap, u0, v0, width * 0.5, 0.030, rng.randrange(1000), n=12, w_mid=w_mid,
                           rough=0.25, col_mid=ALGAE_MID, col_edge=ALGAE_EDGE))
    for i in range(n):
        bu = u0 + (i - (n - 1) / 2.0) * (width * 0.62 / max(1, n - 1)) + rng.uniform(-0.006, 0.006)
        ln = drop * rng.uniform(0.35, 1.0)
        base_w = rng.uniform(0.011, 0.016)
        m = 8
        pts, wid = [], []
        for j in range(m):
            t = j / (m - 1.0)
            pts.append((bu + 0.004 * math.sin(t * 5.0 + i), v0 + vdir * (0.004 + ln * t)))
            prof = (1.0 - 0.62 * t) + 0.30 * math.exp(-((t - 0.86) / 0.10) ** 2)
            wid.append(0.0 if j == m - 1 else base_w * prof)
        part.add("Algae", ribbon(fmap, pts, wid, 0.001, w_mid * 0.85, ALGAE_MID, ALGAE_EDGE))


def moss_patch(part, fmap, u0, v0, rng, n=5, radius=0.05):
    """A scatter of small, flat, dark moss flecks (they sit on the baked moss stains)."""
    for _ in range(n):
        a = rng.uniform(0.0, TAU)
        d = radius * rng.random() ** 0.7
        r = rng.uniform(0.005, 0.011)
        tone = rng.uniform(0.75, 1.15)
        part.add("Algae", blob(fmap, u0 + math.cos(a) * d * 1.4, v0 + math.sin(a) * d, r * rng.uniform(1.0, 2.2), r,
                               rng.randrange(1000), n=6, w_mid=0.0020, w_edge=0.0004, rough=0.7,
                               col_mid=mul(MOSS_MID, tone), col_edge=mul(MOSS_EDGE, tone), rings=1))


def barnacle_geo(r, h, rng, segs=12):
    """A volcano-shaped barnacle: flared, ridged cone with a small dark crater."""
    prof = [(1.12, -0.10), (1.00, 0.05), (0.80, 0.46), (0.58, 0.84), (0.45, 1.00), (0.35, 0.96), (0.27, 0.70), (0.0, 0.60)]
    lo, hi = srgb(100, 86, 74), srgb(158, 143, 124)
    cols = [mul(lo, 0.55), lo, lerp3(lo, hi, 0.55), hi, hi, srgb(88, 74, 66), srgb(48, 38, 35), srgb(32, 26, 24)]
    rmod = [1.0 + 0.05 * ((k % 2) * 2 - 1) + rng.uniform(-0.03, 0.03) for k in range(segs)]
    return lathe([(pr * r, py * h) for pr, py in prof], segs, crease=75.0, cols=cols, rmod=rmod)


def add_barnacles(part, fmap, spots, rng):
    """spots: (u, v, w, radius)"""
    for (u, v, w, r) in spots:
        g = barnacle_geo(r, r * rng.uniform(0.72, 0.88), rng)
        tilt = Xf.RX(rng.uniform(-10, 10)) * Xf.RZ(rng.uniform(-10, 10))
        part.add("Barnacle", g, frame_on(fmap, u, v, w, rng.uniform(0, 360)) * tilt)


# ============================================================================
# CHEST BODY
# ============================================================================
def build_body(body, rng):
    L = LOOP.L
    # ---- planks: 3 per wall, chamfered so the joints read as dark grooves
    edges = BODY_EDGES
    for wi, (ua, ub) in enumerate(LOOP.walls):
        ex_u = [ua + 0.086, ua + 0.121, ub - 0.121, ub - 0.086]       # contact-shadow columns beside the fittings
        for uc in BODY_STRAP_U.get(wi, ()):
            ex_u += [uc - 0.076, uc - 0.041, uc + 0.041, uc + 0.076]
        us_w = with_extra(seg(ua, ub, 0.16), ex_u, 0.03)
        for k in range(3):
            seed = 100 + wi * 10 + k
            vs = with_extra(seg(edges[k], edges[k + 1], 0.06, 0.009, 0.009),
                            [Y0 + 0.066, Y0 + 0.101, Y1 - 0.115, Y1 - 0.080], 0.015, protect=2)
            st, cols = stain_cols(BODY_STAINS, edges[k], edges[k + 1], ua, ub)
            us = add_cols(us_w, cols)
            geo = slab(body_map, us, vs, BODY_WT[wi][k], w_bot=-0.01, bevel=0.009, chamfer=(0, 0, 1, 1),
                       skirt=(0, 0, 0, 0), uvs=UV_WOOD, uvo=(rng.random(), rng.random()),
                       colf=plank_colf(seed, plank_tint(rng), body_ao, Y0 + 0.02, Y0 + 0.30, st),
                       wob=lambda u, v, s=seed: PLANK_WOB * vnoise(u * 6.0, v * 10.0, 0.0, s),
                       warp=lambda u, v, w_=wi: (u, v + 0.0035 * vnoise(u * 4.0 + w_ * 7.3, v * 2.0, 0.0, 31)))
            body.add("Wood", geo)

    # ---- dark backing just under the planks, so the seams never show daylight
    g = Geo(40.0)
    for (ua, ub) in LOOP.walls:
        nx, nz = LOOP.at(0.5 * (ua + ub))[2:]
        quad_facing(g, V(body_map(ua, Y0, PLANK_BACK), c=gray(0.10)), V(body_map(ub, Y0, PLANK_BACK), c=gray(0.10)),
                    V(body_map(ub, Y1, PLANK_BACK), c=gray(0.10)), V(body_map(ua, Y1, PLANK_BACK), c=gray(0.10)),
                    (nx, 0.0, nz))
    body.add("Wood", g)

    # ---- inside of the box (dark, mostly hidden by the treasure)
    xi, zi, yf = HW - WALL, HD - WALL, Y0 + WALL
    g = Geo(40.0)
    cs = [(-xi, zi), (xi, zi), (xi, -zi), (-xi, -zi)]
    c_top, c_bot = gray(0.42), gray(0.10)
    per = 0.0
    for i in range(4):
        a, b = cs[i], cs[(i + 1) % 4]
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        quad_facing(g,
                    V((a[0], YRIM, a[1]), (per, YRIM * 2), c_top), V((b[0], YRIM, b[1]), (per + ln, YRIM * 2), c_top),
                    V((b[0], yf, b[1]), (per + ln, yf * 2), c_bot), V((a[0], yf, a[1]), (per, yf * 2), c_bot),
                    (-mid[0], 0.0, -mid[1]))
        per += ln
    quad_facing(g, V((-xi, yf, -zi), (0, 0), c_bot), V((xi, yf, -zi), (2 * xi, 0), c_bot),
                V((xi, yf, zi), (2 * xi, 4 * zi), c_bot), V((-xi, yf, zi), (0, 4 * zi), c_bot), (0, 1, 0))
    body.add("Wood", g)

    # ---- iron: rim cap (top of the walls)
    g = Geo(40.0)
    out_c = [(-HW, HD), (HW, HD), (HW, -HD), (-HW, -HD)]
    for i in range(4):
        a, b = out_c[i], out_c[(i + 1) % 4]
        ia, ib = cs[i], cs[(i + 1) % 4]
        nseg = 6
        for s in range(nseg):
            t0, t1 = s / nseg, (s + 1) / nseg
            pa, pb = lerp3((a[0], YRIM, a[1]), (b[0], YRIM, b[1]), t0), lerp3((a[0], YRIM, a[1]), (b[0], YRIM, b[1]), t1)
            qa, qb = lerp3((ia[0], YRIM, ia[1]), (ib[0], YRIM, ib[1]), t0), lerp3((ia[0], YRIM, ia[1]), (ib[0], YRIM, ib[1]), t1)
            ca = gray(0.80 + 0.10 * vnoise(pa[0] * 9, pa[2] * 9, 0.0, 3))
            cb = gray(0.80 + 0.10 * vnoise(pb[0] * 9, pb[2] * 9, 0.0, 3))
            quad_facing(g, V(pa, c=ca), V(pb, c=cb), V(qb, c=gray(0.55)), V(qa, c=gray(0.55)), (0, 1, 0))
    g.uv_box(UV_METAL[0], UV_METAL[1], (0.13, 0.57))
    body.add("Iron", g)

    # ---- iron: top band right round the rim
    def top_warp(u, v):
        return (u, v + 0.0030 * vnoise(u * 9.0, 0.0, 0.0, 41) * clamp((YRIM - v) / 0.05))
    us = LOOP.span(0.0, L, 0.105)
    vs = [Y1 - 0.080, Y1 - 0.073, Y1 - 0.036, YRIM - 0.005, YRIM]
    body.add("Iron", slab(body_map, us, vs, T_BAND, w_bot=0.0, bevel=0.006, chamfer=(0, 0, 1, 1), skirt=(0, 0, 1, 1),
                          uvs=UV_METAL, uvo=(0.11, 0.37), colf=metal_colf(51),
                          wob=lambda u, v: 0.0014 * vnoise(u * 13.0, v * 13.0, 0.0, 52), warp=top_warp))

    # ---- iron: bottom band
    def bot_warp(u, v):
        return (u, v + 0.0030 * vnoise(u * 9.0, 0.0, 0.0, 43) * clamp((v - Y0) / 0.05))
    vs = [Y0 - 0.025, Y0 + 0.022, Y0 + 0.060, Y0 + 0.066]
    body.add("Iron", slab(body_map, us, vs, T_BAND, w_bot=0.0, bevel=0.006, chamfer=(0, 0, 0, 1), skirt=(0, 0, 0, 1),
                          uvs=UV_METAL, uvo=(0.61, 0.83), colf=metal_colf(53, base=0.74),
                          wob=lambda u, v: 0.0014 * vnoise(u * 13.0, v * 13.0, 0.0, 54), warp=bot_warp))

    corners = [LOOP.u_fr, LOOP.u_br, LOOP.u_bl, LOOP.u_fl]
    corner_sign = [(1, 1), (1, -1), (-1, -1), (-1, 1)]
    rivets = []          # (u, v, w, r, h)

    # ---- iron: vertical corner bands
    for ci, ucn in enumerate(corners):
        def cwarp(u, v, uc_=ucn, s_=60 + ci):
            d = u - uc_
            return (u + 0.0038 * vnoise(v * 11.0, d * 9.0, 0.0, s_) * smoothstep(0.0, 0.05, abs(d)), v)
        us = LOOP.span(ucn - 0.090, ucn + 0.090, 0.042, 0.007, 0.007)
        vs = seg(Y0 + 0.03, Y1 - 0.03, 0.075)
        body.add("Iron", slab(body_map, us, vs, T_CORNER, w_bot=0.0, bevel=0.0055, chamfer=(1, 1, 0, 0),
                              skirt=(1, 1, 0, 0), uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                              colf=metal_colf(70 + ci), warp=cwarp,
                              wob=lambda u, v, s_=80 + ci: 0.0013 * vnoise(u * 14.0, v * 14.0, 0.0, s_)))
        for du in (-0.050, 0.050):
            for y in (Y0 + 0.150, Y0 + 0.225, Y0 + 0.300, Y0 + 0.375):
                rivets.append((ucn + du, y + rng.uniform(-0.004, 0.004), T_CORNER - 0.0005, 0.0180, 0.0115))

    # ---- brass: corner brackets (top + bottom), wrapping round the corner
    for ci, ucn in enumerate(corners):
        sxn, szn = corner_sign[ci]
        us = LOOP.span(ucn - 0.122, ucn + 0.122, 0.05, 0.010, 0.010)
        cf = metal_colf(90 + ci, base=0.86)
        # top bracket
        vs = [Y1 - 0.112, Y1 - 0.102, Y1 - 0.050, YRIM + 0.005 - 0.006, YRIM + 0.005]
        body.add("Brass", slab(body_map, us, vs, T_BRACKET, w_bot=0.0, bevel=0.009, chamfer=(1, 1, 1, 1), skirt=(1, 1, 1, 1),
                               uvs=UV_METAL, uvo=(rng.random(), rng.random()), colf=cf, cut=0.55,
                               wob=lambda u, v, s_=95 + ci: 0.0012 * vnoise(u * 12.0, v * 12.0, 0.0, s_)))
        # ... and its L-shaped cap on top of the rim
        yt0, yt1 = YRIM - 0.001, YRIM + 0.005
        a = box_geo(min(sxn * (HW - 0.118), sxn * HW), max(sxn * (HW - 0.118), sxn * HW), yt0, yt1,
                    min(szn * (HD - WALL), szn * HD), max(szn * (HD - WALL), szn * HD), faces="xXYzZ")
        b = box_geo(min(sxn * (HW - WALL), sxn * HW), max(sxn * (HW - WALL), sxn * HW), yt0, yt1,
                    min(szn * (HD - 0.118), szn * (HD - WALL)), max(szn * (HD - 0.118), szn * (HD - WALL)), faces="xXYzZ")
        a.add(b).uv_box(UV_METAL[0], UV_METAL[1], (rng.random(), rng.random())).tint(gray(0.84))
        body.add("Brass", a)
        # bottom bracket
        vs = [Y0 - 0.02, Y0 + 0.03, Y0 + 0.094, Y0 + 0.104]
        body.add("Brass", slab(body_map, us, vs, T_BRACKET, w_bot=0.0, bevel=0.009, chamfer=(1, 1, 0, 1), skirt=(1, 1, 0, 1),
                               uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                               colf=metal_colf(99 + ci, base=0.72, tint=(0.88, 1.0, 0.70)),
                               wob=lambda u, v, s_=105 + ci: 0.0012 * vnoise(u * 12.0, v * 12.0, 0.0, s_)))
        for du in (-0.068, 0.068):
            rivets.append((ucn + du, Y1 - 0.048, T_BRACKET - 0.0005, 0.0210, 0.0135))
            rivets.append((ucn + du, Y0 + 0.062, T_BRACKET - 0.0005, 0.0210, 0.0135))

    # ---- brass: vertical straps, front and back
    strap_us = [LOOP.u_front(-STRAP_X), LOOP.u_front(STRAP_X), LOOP.u_back(STRAP_X), LOOP.u_back(-STRAP_X)]
    for si, ucn in enumerate(strap_us):
        us = [ucn - 0.040, ucn - 0.031, ucn + 0.031, ucn + 0.040]
        vs = seg(Y0 + 0.012, YRIM + 0.002, 0.085, 0.009, 0.009)
        body.add("Brass", slab(body_map, us, vs, T_STRAP, w_bot=0.0, bevel=0.007, chamfer=(1, 1, 1, 1), skirt=(1, 1, 1, 1),
                               uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                               colf=metal_colf(110 + si, base=0.86, tint=STRAP_TINT),
                               wob=lambda u, v, s_=115 + si: 0.0012 * vnoise(u * 12.0, v * 12.0, 0.0, s_)))
        # wider end plate over the top band
        us2 = [ucn - 0.052, ucn - 0.042, ucn + 0.042, ucn + 0.052]
        vs2 = [Y1 - 0.094, Y1 - 0.084, YRIM - 0.004, YRIM + 0.004]
        body.add("Brass", slab(body_map, us2, vs2, T_PLATE, w_bot=0.0, bevel=0.0065, chamfer=(1, 1, 1, 1),
                               skirt=(1, 1, 1, 1), uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                               colf=metal_colf(120 + si, base=0.88, tint=PLATE_TINT), cut=0.6))
        rivets.append((ucn, Y1 - 0.042, T_PLATE - 0.0005, 0.0200, 0.013))
        for y in (Y0 + 0.045, Y0 + 0.150, Y0 + 0.255, Y0 + 0.360):
            rivets.append((ucn, y, T_STRAP - 0.0005, 0.0180, 0.0115))

    # ---- rivets on the bottom band
    for x in (-0.11, 0.0, 0.11):
        rivets.append((LOOP.u_front(x), Y0 + 0.036, T_BAND - 0.0005, 0.014, 0.009))
        rivets.append((LOOP.u_back(x), Y0 + 0.036, T_BAND - 0.0005, 0.014, 0.009))
    for z in (-0.09, 0.09):
        rivets.append((LOOP.u_right(z), Y0 + 0.036, T_BAND - 0.0005, 0.014, 0.009))
        rivets.append((LOOP.u_left(z), Y0 + 0.036, T_BAND - 0.0005, 0.014, 0.009))
    for (u, v, w, r, h) in rivets:
        add_rivets(body, body_map, [(u, v, w)], r, h, rng=rng)

    # ---- brass lock plate + iron staple on the front
    us = [-0.082, -0.068, 0.0, 0.068, 0.082]
    vs = [Y1 - 0.152, Y1 - 0.138, Y1 - 0.070, YRIM - 0.017, YRIM - 0.003]
    body.add("Brass", slab(body_map, us, vs, T_LOCK, w_bot=0.0, bevel=0.007, chamfer=(1, 1, 1, 1), skirt=(1, 1, 1, 1),
                           uvs=UV_METAL, uvo=(0.42, 0.18), colf=metal_colf(130, base=0.90), cut=0.6))
    wl = T_LOCK - 0.0005
    add_rivets(body, body_map, [(-0.060, YRIM - 0.024, wl), (0.060, YRIM - 0.024, wl),
                                (-0.060, Y1 - 0.130, wl), (0.060, Y1 - 0.130, wl)], 0.0095, 0.0062, rng=rng, sides=6)
    path = []
    zc = HD + T_LOCK - 0.004
    for k in range(13):
        a = -PI / 2 - 0.10 + (PI + 0.20) * k / 12.0
        path.append((0.0, STAPLE_Y + 0.058 * math.sin(a), zc + 0.058 * math.cos(a)))
    body.add("Iron", tube(path, 0.011, sides=8, caps=True, up=(1.0, 0.0, 0.0), col=gray(0.92)))

    # ---- ring handles on both ends
    for side in (1, -1):
        ucn = LOOP.u_right(0.0) if side > 0 else LOOP.u_left(0.0)
        us = [ucn - 0.066, ucn - 0.054, ucn, ucn + 0.054, ucn + 0.066]
        vs = [0.374, 0.386, 0.420, 0.454, 0.466]
        body.add("Brass", slab(body_map, us, vs, 0.016, w_bot=0.0, bevel=0.006, chamfer=(1, 1, 1, 1), skirt=(1, 1, 1, 1),
                               uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                               colf=metal_colf(140 + side, base=0.86, tint=PLATE_TINT), cut=0.6))
        add_rivets(body, body_map, [(ucn - 0.052, 0.420, 0.0155), (ucn + 0.052, 0.420, 0.0155)], 0.0095, 0.0062, rng=rng, sides=6)
        px = side * (HW + 0.023)
        sleeve = tube([(px, 0.420, -0.038), (px, 0.420, 0.0), (px, 0.420, 0.038)], 0.0265, sides=10, caps=True,
                      up=(0.0, 1.0, 0.0), col=gray(0.90))
        body.add("Iron", sleeve)
        Rr, rt = 0.092, 0.0155
        ring = []
        nseg = 24
        for k in range(nseg):
            a = TAU * k / nseg
            rr = Rr * (1.0 + 0.025 * math.sin(3 * a + 1.0 + side))
            ring.append((0.0, -Rr + rr * math.cos(a), rr * math.sin(a)))
        g = tube(ring, rt, sides=8, closed=True, up=(1.0, 0.0, 0.0), col=gray(0.88))
        g.tint_fn(lambda p: gray(0.62 + 0.14 * vnoise(p[1] * 30.0, p[2] * 30.0, 0.0, 7)))
        body.add("Iron", g, Xf.T(px, 0.420, 0.0) * Xf.RZ(side * 5.0))

    # ---- hinge barrels on the back
    for xc in (-STRAP_X, STRAP_X):
        path = [(xc - 0.055, HINGE_Y, HINGE_Z), (xc, HINGE_Y, HINGE_Z), (xc + 0.055, HINGE_Y, HINGE_Z)]
        body.add("Iron", tube(path, 0.0135, sides=10, caps=True, up=(0.0, 1.0, 0.0), col=gray(0.85)))

    # ---- sea life: barnacles, algae, moss
    wm = body_wood_map
    add_barnacles(body, wm, [(-0.356, Y1 - 0.124, 0.0, 0.032), (-0.304, Y1 - 0.134, 0.0, 0.028),
                             (-0.342, Y1 - 0.182, 0.0, 0.027), (-0.296, Y1 - 0.186, 0.0, 0.023)], rng)
    frond_cluster(body, wm, LOOP.u_front(-0.340), Y0 + 0.064, rng, n=3, height=0.23)
    slime_drips(body, body_drip_map, LOOP.u_front(0.330), Y1 - 0.060, rng, width=0.105, n=3, drop=0.19)
    slime_drips(body, body_drip_map, LOOP.u_right(0.215), Y1 - 0.055, rng, width=0.085, n=2, drop=0.21)
    frond_cluster(body, wm, LOOP.u_left(0.12), Y0 + 0.064, rng, n=3, height=0.18)
    frond_cluster(body, wm, LOOP.u_back(-0.36), Y0 + 0.064, rng, n=3, height=0.17)
    for (su, sv, ru, rv, amt) in BODY_STAINS:
        moss_patch(body, wm, su, sv, rng, n=int(3 + 3 * amt), radius=0.5 * min(ru, rv))


# ============================================================================
# PADLOCK (child of ChestBody; local origin = top of the shackle where it hangs)
# ============================================================================
PADLOCK_RS = 0.046      # shackle centre-line radius
PADLOCK_RT = 0.013      # shackle tube radius
STAPLE_R, STAPLE_RT = 0.058, 0.011


def padlock_pivot():
    z_rel = 0.029                                   # in front of the lock plate (room for the hasp)
    r_free = (STAPLE_R - STAPLE_RT) - PADLOCK_RT
    dy = math.sqrt(max(0.0, r_free * r_free - z_rel * z_rel))
    return (0.0, STAPLE_Y - dy, HD + T_LOCK + z_rel)


def build_padlock(part, rng):
    rs, rt = PADLOCK_RS, PADLOCK_RT
    leg = 0.070
    # shackle
    path = [(rs, -rs - leg, 0.0), (rs, -rs - leg * 0.5, 0.0)]
    for k in range(13):
        a = PI * k / 12.0
        path.append((rs * math.cos(a), -rs + rs * math.sin(a), 0.0))
    path += [(-rs, -rs - leg * 0.5, 0.0), (-rs, -rs - leg, 0.0)]
    g = tube(path, rt, sides=8, caps=False, up=(0.0, 0.0, 1.0), col=gray(0.92))
    g.tint_fn(lambda p: gray(0.82 + 0.18 * vnoise(p[0] * 40.0, p[1] * 40.0, 0.0, 9)))
    part.add("Iron", g)
    # body: flat top, round belly
    yt = -rs - 0.056
    wb, rcn, straight, belly = 0.180, 0.020, 0.066, 0.104
    ys = yt - straight
    outline = []
    for k in range(17):                                  # bottom arc, left -> right
        a = PI + PI * k / 16.0
        outline.append((wb / 2 * math.cos(a), ys + belly * math.sin(a)))
    for k in range(1, 5):                                # top right corner
        a = (PI / 2) * k / 4.0
        outline.append((wb / 2 - rcn + rcn * math.cos(a), yt - rcn + rcn * math.sin(a)))
    for k in range(0, 4):                                # top left corner
        a = PI / 2 + (PI / 2) * k / 4.0
        outline.append((-wb / 2 + rcn + rcn * math.cos(a), yt - rcn + rcn * math.sin(a)))
    kc = (0.0, yt - 0.080)                               # keyhole centre
    key = [(-0.0165, kc[1] - 0.046), (0.0165, kc[1] - 0.046)]
    rk, cyk = 0.0185, kc[1] + 0.010
    for k in range(13):
        a = math.radians(-52.0) + math.radians(284.0) * k / 12.0
        key.append((rk * math.cos(a), cyk + rk * math.sin(a)))
    angs = merged_angles([outline, key], kc, 15.0)
    o2 = resample_polar(outline, kc, angs)
    i2 = resample_polar(key, kc, angs)

    def colf(x, y, z, k):
        n = 0.80 + 0.14 * vnoise(x * 22.0, y * 22.0, z * 22.0, 12)
        if k == 0:
            n *= 0.80
        elif k == 1:
            n = min(1.0, n + 0.16)
        elif k < 0:
            n = 0.05
        return gray(n)
    solid, floor = prism(o2, -0.028, 0.028, bevel=0.008, inner=i2, hole_to=0.013, colf=colf)
    part.add("Iron", solid)
    part.add("Iron", floor.tint(gray(0.03)))
    # a raised band across the body + two rivets, for a bit of character
    band = box_geo(-wb / 2 - 0.002, wb / 2 + 0.002, yt - 0.034, yt - 0.012, -0.030, 0.0305, faces="xXyYZ")
    band.uv_box(UV_METAL[0], UV_METAL[1], (0.2, 0.7)).tint(gray(0.90))
    part.add("Iron", band)
    for x in (-0.064, 0.064):
        part.add("Iron", rivet_geo(0.0085, 0.0055, 6, (rng.random(), rng.random())),
                 Xf.T(x, yt - 0.023, 0.0305) * Xf.RX(90.0))


# ============================================================================
# LID (lid-local coordinates: origin on the hinge axis, closed pose)
# ============================================================================
def build_lid(lid, rng):
    Lp = LIDP.L
    endmap = {1: lid_end_map(1), -1: lid_end_map(-1)}
    capmap = {1: lid_cap_map(1), -1: lid_cap_map(-1)}

    # ---- planks round the dome
    nplank = LID_NPLANK
    edges = [Lp * k / nplank for k in range(nplank + 1)]
    ex_u = []
    for sg in (-1, 1):
        ex_u += [sg * (HW - 0.088), sg * (HW - 0.123), sg * STRAP_X - 0.076, sg * STRAP_X - 0.041,
                 sg * STRAP_X + 0.041, sg * STRAP_X + 0.076]
    us_pl = with_extra(seg(-HW, HW, 0.16), ex_u, 0.03)
    for k in range(nplank):
        seed = 200 + k
        st, cols = stain_cols(LID_STAINS, edges[k], edges[k + 1], -HW, HW)
        us = add_cols(us_pl, cols)
        vs = with_extra(seg(edges[k], edges[k + 1], 0.05, 0.009, 0.009), [0.070, 0.105, Lp - 0.105, Lp - 0.070],
                        0.015, protect=2)
        geo = slab(lid_map, us, vs, LID_WT[k], w_bot=-0.01, bevel=0.009,
                   chamfer=(0, 0, 1 if k > 0 else 0, 1 if k < nplank - 1 else 0), skirt=(0, 0, 0, 0),
                   uvs=UV_WOOD, uvo=(rng.random(), rng.random()),
                   colf=plank_colf(seed, plank_tint(rng), lid_ao, stains=st),
                   wob=lambda u, v, s=seed: PLANK_WOB * vnoise(u * 6.0, v * 10.0, 0.0, s),
                   warp=lambda u, v: (u, v + 0.0035 * vnoise(u * 4.0, v * 2.0, 0.0, 33) * smoothstep(0.0, 0.05, min(v, Lp - v))))
        lid.add("Wood", geo)

    # ---- dark backing just under the planks (see build_body)
    g = Geo(62.0)
    g.grid([[V(lid_map(u, v, PLANK_BACK), c=gray(0.10)) for v in seg(0.0, Lp, 0.035)] for u in (-HW, HW)])
    lid.add("Wood", orient_like(g, (0.0, 1.0, 0.0)))

    # ---- end caps: three planks each
    R = HD
    rows_y = [(0.0, 0.0), (0.060, 0.0), (0.110, 0.0), (0.118, -0.007), (0.126, 0.0), (0.175, 0.0), (0.220, 0.0),
              (0.228, -0.007), (0.236, 0.0), (0.275, 0.0), (0.305, 0.0)]
    for side in (1, -1):
        g = Geo(62.0)
        tints = [plank_tint(rng) for _ in range(3)]
        uvo = (rng.random(), rng.random())
        rows = []
        for (y, dep) in rows_y:
            if y <= LID_RIM:
                zl, zr = LID_ZB, LID_ZF
            else:
                dz = R * math.sqrt(max(0.0, 1.0 - ((y - LID_RIM) / LID_RY) ** 2))
                zl, zr = LID_ZC - dz, LID_ZC + dz
            pk = 0 if y < 0.118 else (1 if y < 0.228 else 2)
            row = []
            for j in range(6):
                z = lerp(zl, zr, j / 5.0)
                c = 0.84 + 0.16 * vnoise(z * 3.0, y * 6.0, side * 3.0, 230)
                if dep < 0:
                    c *= 0.42
                row.append(V((side * (HW + dep + cap_wood_w(side, z, y)), y, z), (z * UV_WOOD[0] + uvo[0], y * UV_WOOD[1] + uvo[1]),
                             mul(tints[pk], c)))
            rows.append(row)
        g.grid(rows)
        lid.add("Wood", orient_like(g, (side, 0.0, 0.0)))

    # ---- inside of the lid (dark planks with shallow seams)
    us_in = [-(HW - LID_T), -0.25, 0.0, 0.25, HW - LID_T]
    vs_in = []                      # (v, plank index, is_seam)
    for k in range(nplank):
        a, b = edges[k], edges[k + 1]
        vs_in += [(a, k, k > 0), (a + 0.008, k, False), (a + (b - a) / 3.0, k, False),
                  (a + 2.0 * (b - a) / 3.0, k, False), (b - 0.008, k, False)]
    vs_in.append((Lp, nplank - 1, False))
    in_tone = [rng.uniform(0.78, 1.0) for _ in range(nplank)]

    def inner_w(seam):
        return -LID_T + (0.004 if seam else 0.0)
    g = Geo(62.0)
    rows = []
    uvo = (rng.random(), rng.random())
    for u in us_in:
        row = []
        for (v, k, seam) in vs_in:
            deep = math.sin(PI * v / Lp)
            c = lerp(0.50, 0.22, deep) * (0.85 + 0.15 * vnoise(u * 5.0, v * 9.0, 0.0, 240)) * in_tone[k]
            if seam:
                c *= 0.35
            row.append(V(lid_map(u, v, inner_w(seam)), (u * UV_WOOD[0] + uvo[0], v * UV_WOOD[1] + uvo[1]), gray(c)))
        rows.append(row)
    g.grid(rows)
    lid.add("Wood", orient_like(g, (0.0, -1.0, 0.0)))
    for side in (1, -1):
        g = Geo(62.0)
        x = side * (HW - LID_T)
        cen = V((x, 0.0, LID_ZC), (LID_ZC, 0.0), gray(0.30))
        ring = []
        for (v, k, seam) in vs_in:
            p = lid_map(x, v, inner_w(seam))
            ring.append(V(p, (p[2], p[1] * 2.0), gray(lerp(0.32, 0.14, math.sin(PI * v / Lp)))))
        for i in range(len(ring) - 1):
            g.tri(cen, ring[i], ring[i + 1])
        lid.add("Wood", orient_like(g, (-side, 0.0, 0.0)))
    # underside of the shell walls
    g = Geo(40.0)
    g.add(box_geo(-HW, HW, 0.0, 0.0, LID_ZF - LID_T, LID_ZF, faces="y"))
    g.add(box_geo(-HW, HW, 0.0, 0.0, LID_ZB, LID_ZB + LID_T, faces="y"))
    g.add(box_geo(-HW, -HW + LID_T, 0.0, 0.0, LID_ZB + LID_T, LID_ZF - LID_T, faces="y"))
    g.add(box_geo(HW - LID_T, HW, 0.0, 0.0, LID_ZB + LID_T, LID_ZF - LID_T, faces="y"))
    g.uv_box(UV_WOOD[0], UV_WOOD[1], (0.3, 0.1)).tint(gray(0.42))
    lid.add("Wood", g)

    rivets = []          # (map, u, v, w, r, h)

    # ---- iron: arched bands at both ends (wrapping onto the end caps)
    vs_arc = seg(0.0, Lp, 0.046)
    for side in (1, -1):
        base = [HW - 0.088, HW - 0.081, HW - 0.040, HW + T_BAND - 0.006, HW + T_BAND]
        us = base if side > 0 else sorted(-x for x in base)
        ch = (1, 1, 0, 0)
        lid.add("Iron", slab(lid_map, us, vs_arc, T_BAND, w_bot=0.0, bevel=0.006, chamfer=ch, skirt=(1, 1, 1, 1),
                             uvs=UV_METAL, uvo=(rng.random(), rng.random()), colf=metal_colf(250 + side),
                             wob=lambda u, v, s_=252 + side: 0.0014 * vnoise(u * 13.0, v * 13.0, 0.0, s_),
                             warp=lambda u, v, s_=254 + side, sd=side: (u + 0.0035 * vnoise(v * 10.0, 0.0, 0.0, s_) * smoothstep(HW - 0.02, HW - 0.06, sd * u), v)))
        ss = [0.0, 0.040, 0.074, 0.081]
        lid.add("Iron", slab(endmap[side], ss, vs_arc, T_BAND, w_bot=0.0, bevel=0.006, chamfer=(0, 1, 0, 0),
                             skirt=(0, 1, 1, 1), uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                             colf=metal_colf(256 + side),
                             wob=lambda u, v, s_=258 + side: 0.0014 * vnoise(u * 13.0, v * 13.0, 0.0, s_),
                             warp=lambda u, v, s_=260 + side: (u + 0.0035 * vnoise(v * 10.0, 0.0, 0.0, s_) * smoothstep(0.02, 0.06, u), v)))
        # straight strip along the bottom of the end cap
        us_c = seg(LID_ZB + 0.070, LID_ZF - 0.070, 0.11)
        vs_c = [0.0, 0.022, 0.046, 0.052]
        lid.add("Iron", slab(capmap[side], us_c, vs_c, T_LIDRIM, w_bot=0.0, bevel=0.005, chamfer=(0, 0, 0, 1),
                             skirt=(0, 0, 1, 1), uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                             colf=metal_colf(262 + side)))
        for k in range(1, 8):
            v = Lp * k / 8.0
            if 0.11 < v < Lp - 0.11:
                rivets.append((lid_map, side * (HW - 0.044), v, T_BAND - 0.0005, 0.0180, 0.0115))
                rivets.append((endmap[side], 0.040, v, T_BAND - 0.0005, 0.0180, 0.0115))

    # ---- iron: bands along the front and back bottom edges of the lid
    us = seg(-HW + 0.075, HW - 0.075, 0.11)
    lid.add("Iron", slab(lid_map, us, [Lp - 0.070, Lp - 0.063, Lp - 0.030, Lp], T_LIDRIM, w_bot=0.0, bevel=0.005,
                         chamfer=(0, 0, 1, 0), skirt=(0, 0, 1, 1), uvs=UV_METAL, uvo=(0.77, 0.21), colf=metal_colf(270),
                         wob=lambda u, v: 0.0014 * vnoise(u * 13.0, v * 13.0, 0.0, 271),
                         warp=lambda u, v: (u, v + 0.003 * vnoise(u * 9.0, 0.0, 0.0, 272) * clamp((Lp - v) / 0.05))))
    lid.add("Iron", slab(lid_map, us, [0.0, 0.030, 0.063, 0.070], T_LIDRIM, w_bot=0.0, bevel=0.005,
                         chamfer=(0, 0, 0, 1), skirt=(0, 0, 1, 1), uvs=UV_METAL, uvo=(0.27, 0.71), colf=metal_colf(273)))

    # ---- brass: straps over the dome
    for si, xc in enumerate((-STRAP_X, STRAP_X)):
        us = [xc - 0.040, xc - 0.031, xc + 0.031, xc + 0.040]
        lid.add("Brass", slab(lid_map, us, vs_arc, T_STRAP, w_bot=0.0, bevel=0.007, chamfer=(1, 1, 0, 0),
                              skirt=(1, 1, 1, 1), uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                              colf=metal_colf(280 + si, base=0.86, tint=STRAP_TINT),
                              wob=lambda u, v, s_=282 + si: 0.0012 * vnoise(u * 12.0, v * 12.0, 0.0, s_)))
        us2 = [xc - 0.052, xc - 0.042, xc + 0.042, xc + 0.052]
        for vs2 in ([Lp - 0.098, Lp - 0.088, Lp - 0.010, Lp], [0.0, 0.010, 0.088, 0.098]):
            front = vs2[0] > 0.5 * Lp
            lid.add("Brass", slab(lid_map, us2, vs2, T_PLATE, w_bot=0.0, bevel=0.0065,
                                  chamfer=(1, 1, 1, 0) if front else (1, 1, 0, 1), skirt=(1, 1, 1, 1),
                                  uvs=UV_METAL, uvo=(rng.random(), rng.random()),
                                  colf=metal_colf(284 + si, base=0.88, tint=PLATE_TINT)))
        rivets.append((lid_map, xc, Lp - 0.048, T_PLATE - 0.0005, 0.0200, 0.013))
        rivets.append((lid_map, xc, 0.048, T_PLATE - 0.0005, 0.0200, 0.013))
        for k in range(1, 6):
            rivets.append((lid_map, xc, lerp(0.10, Lp - 0.10, (k - 0.0) / 6.0), T_STRAP - 0.0005, 0.0180, 0.0115))

    # ---- brass: corner brackets (4), each wrapping from the shell onto the end cap
    for side in (1, -1):
        for front in (True, False):
            base = [HW - 0.124, HW - 0.114, HW - 0.050, HW + T_BRACKET - 0.009, HW + T_BRACKET]
            us = base if side > 0 else sorted(-x for x in base)
            if front:
                vs = [Lp - 0.108, Lp - 0.099, Lp - 0.045, Lp]
                ch_v = (1, 0)
            else:
                vs = [0.0, 0.045, 0.099, 0.108]
                ch_v = (0, 1)
            cf = metal_colf(290 + side + (5 if front else 0), base=0.86)
            lid.add("Brass", slab(lid_map, us, vs, T_BRACKET, w_bot=0.0, bevel=0.009, chamfer=(1, 1) + ch_v,
                                  skirt=(1, 1, 1, 1), uvs=UV_METAL, uvo=(rng.random(), rng.random()), colf=cf))
            ss = [0.0, 0.050, 0.104, 0.114]
            lid.add("Brass", slab(endmap[side], ss, vs, T_BRACKET, w_bot=0.0, bevel=0.009, chamfer=(0, 1) + ch_v,
                                  skirt=(0, 1, 1, 1), uvs=UV_METAL, uvo=(rng.random(), rng.random()), colf=cf))
            vm = Lp - 0.052 if front else 0.052
            rivets.append((lid_map, side * (HW - 0.062), vm, T_BRACKET - 0.0005, 0.0210, 0.0135))
            rivets.append((endmap[side], 0.056, vm, T_BRACKET - 0.0005, 0.0210, 0.0135))

    # ---- brass plate + hinge knuckles for the hasp, front centre
    us = [-0.094, -0.080, 0.0, 0.080, 0.094]
    vs = [Lp - 0.092, Lp - 0.080, Lp - 0.042, Lp - 0.012, Lp - 0.002]
    lid.add("Brass", slab(lid_map, us, vs, T_HASP, w_bot=0.0, bevel=0.007, chamfer=(1, 1, 1, 1), skirt=(1, 1, 1, 1),
                          uvs=UV_METAL, uvo=(0.52, 0.48), colf=metal_colf(300, base=0.90), cut=0.6))
    rivets.append((lid_map, -0.062, Lp - 0.054, T_HASP - 0.0005, 0.013, 0.0085))
    rivets.append((lid_map, 0.062, Lp - 0.054, T_HASP - 0.0005, 0.013, 0.0085))
    hy, hz = HASP_PIVOT[1], HASP_PIVOT[2]
    for (xa, xb, mat) in ((-0.076, -0.028, "Iron"), (-0.026, 0.026, "Brass"), (0.028, 0.076, "Iron")):
        lid.add(mat, tube([(xa, hy, hz), ((xa + xb) / 2, hy, hz), (xb, hy, hz)], 0.0125, sides=10, caps=True,
                          up=(0.0, 1.0, 0.0), col=gray(0.92)))
    for (m, u, v, w, r, h) in rivets:
        add_rivets(lid, m, [(u, v, w)], r, h, rng=rng)

    # ---- sea life on the lid
    wm = lid_wood_map
    v_top = LIDP.s_at_phi(118.0)
    add_barnacles(lid, wm, [(0.322, v_top, 0.0, 0.036), (0.376, v_top + 0.040, 0.0, 0.030),
                            (0.318, v_top + 0.064, 0.0, 0.027)], rng)
    frond_cluster(lid, wm, -0.345, Lp - 0.066, rng, n=3, height=0.21, vdir=-1.0)
    frond_cluster(lid, lid_cap_wood_map(1), LID_ZB + 0.14, 0.050, rng, n=3, height=0.17)
    for (su, sv, ru, rv, amt) in LID_STAINS:
        moss_patch(lid, wm, su, sv, rng, n=int(3 + 3 * amt), radius=0.5 * min(ru, rv))


HASP_PIVOT = (0.0, 0.006, LID_ZF + T_HASP)    # lid-local position of the hasp hinge pin


def build_hasp(part, rng):
    """Iron hasp tongue, local origin on its hinge pin, hanging along -Y, facing +Z."""
    outline = [(-0.040, 0.004), (-0.052, -0.040), (-0.054, -0.104), (-0.043, -0.140), (-0.017, -0.162),
               (0.0, -0.184), (0.017, -0.162), (0.043, -0.140), (0.054, -0.104), (0.052, -0.040), (0.040, 0.004)]
    kc = (0.0, -0.100)
    rk, cyk = 0.014, kc[1] + 0.012
    key = [(-0.0085, kc[1] - 0.030), (0.0085, kc[1] - 0.030)]
    for k in range(11):
        a = math.radians(-50.0) + math.radians(280.0) * k / 10.0
        key.append((rk * math.cos(a), cyk + rk * math.sin(a)))
    angs = merged_angles([outline, key], kc, 18.0)
    o2 = resample_polar(outline, kc, angs)
    i2 = resample_polar(key, kc, angs)

    def colf(x, y, z, k):
        n = 0.88 + 0.12 * vnoise(x * 25.0, y * 25.0, z * 25.0, 15)
        if k == 0:
            n *= 0.82
        return gray(n)
    solid, _ = prism(o2, 0.002, 0.011, bevel=0.0025, inner=i2, hole_to=None, colf=colf)
    part.add("Iron", solid)
    part.add("Iron", rivet_geo(0.007, 0.0045, 6, (0.4, 0.6)), Xf.T(0.0, -0.030, 0.011) * Xf.RX(90.0))


# ============================================================================
# SAND MOUND + SPILLED COINS
# ============================================================================
def sand_edge_r(th):
    """Mound outline radius: a lumpy super-ellipse, only a little bigger than the chest."""
    c, s = abs(math.cos(th)), abs(math.sin(th))
    p = 4.0
    r = ((c / 0.625) ** p + (s / 0.600) ** p) ** (-1.0 / p)
    return r * (1.0 + 0.055 * math.sin(2 * th + 0.6) + 0.050 * math.sin(3 * th + 2.1)
                + 0.035 * math.sin(5 * th + 4.0) + 0.018 * math.sin(8 * th + 1.0))


def chest_r(th):
    c, s = abs(math.cos(th)), abs(math.sin(th))
    return min(HW / c if c > 1e-9 else 1e9, HD / s if s > 1e-9 else 1e9)


def sand_s(x, z):
    """0 on / inside the chest footprint, 1 at the rim of the mound."""
    r = math.hypot(x, z)
    if r < 1e-9:
        return 0.0
    th = math.atan2(z, x)
    rc = chest_r(th)
    return clamp((r - rc) / (sand_edge_r(th) - rc), 0.0, 1.0)


def sand_h(x, z):
    s = sand_s(x, z)
    if s >= 1.0:
        return 0.0
    prof = (1.0 - s ** 2.3) ** 0.62
    lump = 0.014 * vnoise(x * 4.0, z * 4.0, 0.0, 301) + 0.006 * vnoise(x * 11.0, z * 11.0, 0.0, 302)
    return max(0.0, SAND_H * prof + lump * (1.0 - s ** 3))


def build_sand(sand, rng):
    nseg = 72
    ss = [0.0, 0.16, 0.34, 0.52, 0.68, 0.80, 0.89, 0.95, 0.985, 1.0]
    g = Geo(75.0)

    def vert(x, z, s):
        y = sand_h(x, z) if s < 1.0 else 0.0
        c = (0.80 + 0.20 * smoothstep(0.0, 0.30, s)) * (0.93 + 0.07 * vnoise(x * 5.0, z * 5.0, 0.0, 303))
        c *= 1.0 - 0.18 * smoothstep(0.90, 1.0, s)
        return V((x, y, z), (x * UV_SAND, z * UV_SAND), gray(min(1.0, c)))
    cen = vert(0.0, 0.0, 0.0)
    rows = []
    inner = []
    for m in range(nseg + 1):
        th = TAU * (m % nseg) / nseg
        rc, re = chest_r(th), sand_edge_r(th)
        cx, sz_ = math.cos(th), math.sin(th)
        inner.append(vert(0.55 * rc * cx, 0.55 * rc * sz_, 0.0))
        rows.append([vert((rc + (re - rc) * s) * cx, (rc + (re - rc) * s) * sz_, s) for s in ss])
    for m in range(nseg):
        g.tri(cen, inner[m + 1], inner[m])
        g.quad(inner[m], inner[m + 1], rows[m + 1][0], rows[m][0])
    g.grid(rows)
    sand.add("Sand", orient_like(g, (0.0, 1.0, 0.0)))
    # a few pebbles and shell bits
    for (x, z, r) in [(0.41, 0.50, 0.014), (-0.14, 0.53, 0.010), (0.585, 0.03, 0.011), (-0.585, -0.12, 0.011),
                      (0.20, -0.47, 0.012), (-0.50, 0.44, 0.008)]:
        peb = sphere_geo(1.0, 7, 4)
        y = max(sand_h(x, z) + r * 0.10, r * 0.45)             # never below the ground plane
        peb.xf(Xf.T(x, y, z) * Xf.RY(rng.uniform(0, 360)) * Xf.S(r * 1.35, r * 0.45, r))
        tone = rng.uniform(0.70, 1.0)
        peb.tint(mul(srgb(150, 146, 142), tone))
        sand.add("Barnacle", peb)


def build_spilled(part, rng):
    spots = [(-0.300, 0.455, 0), (0.105, 0.470, 0), (0.270, 0.455, 0), (0.572, 0.190, 0), (-0.570, 0.080, 0),
             (0.555, -0.250, 0), (-0.330, -0.470, 0), (-0.445, 0.470, 1), (-0.400, 0.512, 0), (-0.22, 0.700, 2)]
    for (x, z, kind) in spots:
        R, h = COIN_R, COIN_H
        tone = lerp3(WHITE, (0.96, 0.86, 0.70), rng.random())
        g = coin_geo(R, h, n=14, detail=True, bottom=True, tone=tone)
        if kind == 2 or sand_s(x, z) > 0.93:        # lies on the bare ground beyond the mound
            T = Xf.T(x, h / 2, z) * Xf.RY(rng.uniform(0, 360))
        else:
            e = 0.01
            y = sand_h(x, z)
            n = norm((-(sand_h(x + e, z) - sand_h(x - e, z)) / (2 * e), 1.0, -(sand_h(x, z + e) - sand_h(x, z - e)) / (2 * e)))
            lift = 0.004 if kind == 0 else 0.010
            if kind == 1:    # leaning on its neighbour
                n = norm(add(n, (0.10, 0.0, 0.16)))
            T = Xf.align_y(n, (x, y + lift, z), rng.uniform(0, 360))
        part.add("Gold", g, T)


# ============================================================================
# TREASURE
# ============================================================================
def heap_base(x, z):
    """Height of the coin mound (before individual coins) in world space."""
    fx = x / (HW - WALL + 0.012)
    fz = z / (HD - WALL + 0.012)
    d = max(0.0, 1.0 - fx * fx) * max(0.0, 1.0 - fz * fz)
    return YRIM - 0.014 + 0.096 * d ** 0.75 + 0.010 * vnoise(x * 6.0, z * 6.0, 0.0, 77)


def heap_normal(x, z):
    e = 0.01
    return norm((-(heap_base(x + e, z) - heap_base(x - e, z)) / (2 * e), 1.0,
                 -(heap_base(x, z + e) - heap_base(x, z - e)) / (2 * e)))


def catmull(pts, per_seg=8):
    """Catmull-Rom through pts (tuples of any dimension)."""
    out = []
    n = len(pts)
    for i in range(n - 1):
        p0, p1, p2, p3 = pts[max(0, i - 1)], pts[i], pts[i + 1], pts[min(n - 1, i + 2)]
        for k in range(per_seg):
            t = k / per_seg
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3)
                             for a, b, c, d in zip(p0, p1, p2, p3)))
    out.append(tuple(pts[-1]))
    return out


def resample(path, step):
    out = [path[0]]
    acc = 0.0
    for i in range(1, len(path)):
        a, b = path[i - 1], path[i]
        d = length(sub(b, a))
        while acc + d >= step:
            t = (step - acc) / d
            a = lerp3(a, b, t)
            out.append(a)
            d = length(sub(b, a))
            acc = 0.0
        acc += d
    return out


def goblet_geo(rng, seed):
    prof = [(0.0, 0.0), (0.052, 0.0), (0.055, 0.008), (0.028, 0.020), (0.013, 0.045), (0.013, 0.066), (0.023, 0.076),
            (0.013, 0.088), (0.016, 0.100), (0.050, 0.114), (0.076, 0.140), (0.088, 0.170), (0.0925, 0.177),
            (0.089, 0.184), (0.093, 0.224), (0.100, 0.230), (0.099, 0.240), (0.091, 0.238), (0.084, 0.200),
            (0.068, 0.145), (0.036, 0.121), (0.0, 0.116)]
    cols = []
    for i, (_, y) in enumerate(prof):
        c = 1.0
        if i >= 17:
            c = lerp(0.30, 0.06, (i - 17) / 4.0)       # inside of the cup
        elif y < 0.105:
            c = 0.82
        cols.append(gray(c))
    g = lathe(prof, 18, crease=50.0, cols=cols)
    # soft patina: rose / green tints
    def pat(p):
        n1 = vnoise(p[0] * 20.0, p[1] * 20.0, p[2] * 20.0, seed)
        n2 = vnoise(p[0] * 14.0, p[1] * 14.0, p[2] * 14.0, seed + 3)
        rose, green = max(0.0, n1) * 1.6, max(0.0, n2) * 1.6
        return (1.0 - 0.06 * rose - 0.30 * green, 1.0 - 0.34 * rose - 0.04 * green, 1.0 - 0.22 * rose - 0.40 * green)
    g.tint_fn(pat)
    return g


def build_treasure(tre, rng):
    xi, zi = HW - WALL, HD - WALL
    gold = tre  # alias

    # ---- hero pieces: where they go --------------------------------------------------
    def on_heap(x, z, lift):
        return (x, heap_base(x, z) + lift, z)
    goblets = []      # (foot position, axis, spin)
    for (bowl, axis) in (((-0.262, YRIM + 0.142, -0.105), (-0.42, 0.80, 0.42)),
                         ((0.292, YRIM + 0.138, -0.085), (0.50, 0.85, -0.15))):
        ax = norm(axis)
        foot = sub(bowl, mul(ax, 0.172))
        goblets.append((foot, ax, bowl))
    gems = [
        # material, kind, (x, z), lift, size, (sx, sz), tilt axis-ish normal, spin
        ("GemRed", "brilliant", (0.055, -0.035), 0.050, 0.060, (1.28, 1.0), (0.10, 0.80, 0.55), 20.0),
        ("GemGreen", "emerald", (-0.070, 0.105), 0.040, 0.058, (1.0, 1.0), (-0.12, 0.78, 0.60), 12.0),
        ("GemRed", "brilliant", (-0.235, 0.140), 0.036, 0.047, (1.15, 1.0), (-0.25, 0.85, 0.40), 50.0),
        ("GemBlue", "brilliant", (0.335, 0.105), 0.036, 0.047, (1.22, 1.0), (0.20, 0.80, 0.50), -15.0),
        ("GemGreen", "brilliant", (0.130, -0.168), 0.045, 0.045, (1.20, 1.0), (0.10, 0.75, 0.55), 70.0),
        ("GemBlue", "brilliant", (-0.105, -0.175), 0.040, 0.042, (1.20, 1.0), (-0.20, 0.80, 0.45), -40.0),
        ("GemRed", "brilliant", (0.415, 0.000), 0.036, 0.042, (1.20, 1.0), (0.45, 0.75, 0.35), 35.0),
        ("GemGreen", "emerald", (-0.395, -0.115), 0.034, 0.040, (1.0, 1.0), (-0.35, 0.80, 0.30), 80.0),
    ]

    # ---- coins ---------------------------------------------------------------------
    R, h = COIN_R, COIN_H
    coins = []        # (centre, normal, detail)
    lim_x, lim_z = xi - R + 0.004, zi - R + 0.004

    def tilted(n, max_deg):
        a = rng.uniform(0, TAU)
        t = math.tan(math.radians(rng.uniform(0.0, max_deg)))
        return norm((n[0] + math.cos(a) * t, n[1], n[2] + math.sin(a) * t))
    # lower layer: jittered grid, nearly flat
    nxg, nzg = 12, 7
    for i in range(nxg):
        for j in range(nzg):
            x = -lim_x + (2 * lim_x) * i / (nxg - 1.0) + rng.uniform(-0.016, 0.016)
            z = -lim_z + (2 * lim_z) * j / (nzg - 1.0) + rng.uniform(-0.016, 0.016)
            x, z = clamp(x, -lim_x, lim_x), clamp(z, -lim_z, lim_z)
            coins.append(((x, heap_base(x, z) + 0.003 + rng.uniform(0.0, 0.012), z), tilted(heap_normal(x, z), 15.0), False))
    # upper layer: dart throwing, more tilt
    pts = []
    for i in range(10):                      # a row of coins along each wall first ...
        x = -lim_x + 2 * lim_x * (i + 0.5) / 10.0
        for zs in (-1, 1):
            pts.append((clamp(x + rng.uniform(-0.014, 0.014), -lim_x, lim_x), zs * (lim_z - rng.uniform(0.0, 0.012))))
    for j in range(1, 5):
        z = -lim_z + 2 * lim_z * j / 5.0
        for xs in (-1, 1):
            pts.append((xs * (lim_x - rng.uniform(0.0, 0.012)), z + rng.uniform(-0.014, 0.014)))
    tries = 0                                # ... then fill the middle
    while len(pts) < 100 and tries < 6000:
        tries += 1
        x, z = rng.uniform(-lim_x, lim_x), rng.uniform(-lim_z, lim_z)
        if all((x - p[0]) ** 2 + (z - p[1]) ** 2 >= (1.40 * R) ** 2 for p in pts):
            pts.append((x, z))
    for (x, z) in pts:
        edge = max(abs(x) / lim_x, abs(z) / lim_z)
        coins.append(((x, heap_base(x, z) + 0.021 + rng.uniform(0.0, 0.016), z),
                      tilted(heap_normal(x, z), 30.0 if edge < 0.85 else 14.0), True))

    def keep(c, detail):
        for (foot, ax, bowl) in goblets:
            if length(sub(c, bowl)) < 0.118:
                return False
            # stem / foot: keep coins from poking through the stem
            d = sub(c, foot)
            t = dot(d, ax)
            if 0.03 < t < 0.12 and length(sub(d, mul(ax, t))) < 0.045:
                return False
        if detail:
            for gm in gems:
                gx, gz = gm[2]
                if (c[0] - gx) ** 2 + (c[2] - gz) ** 2 < (gm[4] * 0.80) ** 2:
                    return False
        return True
    coins = [cn for cn in coins if keep(cn[0], cn[2])]
    # a showpiece coin standing on edge behind the big ruby
    coins.append(((0.012, heap_base(0.012, -0.115) + 0.052, -0.115), norm((0.15, 0.30, 0.94)), True))
    for (c, n, detail) in coins:
        tone = lerp3(WHITE, (0.95, 0.84, 0.66), rng.random() ** 1.5)
        depth = clamp((c[1] - (YRIM - 0.02)) / 0.11)
        tone = mulc(tone, lerp3((0.70, 0.58, 0.40), WHITE, depth if detail else 0.75 * depth))
        g = coin_geo(R, h, n=14 if detail else 10, detail=detail, bottom=False, tone=tone, fake_rim=True)
        gold.add("Gold", g, Xf.align_y(n, c, rng.uniform(0, 360)))

    # ---- the mound under the coins (dark, only seen through the gaps)
    g = Geo(70.0)
    nx_, nz_ = 12, 8
    rows = []
    for i in range(nx_ + 1):
        row = []
        for j in range(nz_ + 1):
            x = -xi + 2 * xi * i / nx_
            z = -zi + 2 * zi * j / nz_
            row.append(V((x, heap_base(clamp(x, -lim_x, lim_x), clamp(z, -lim_z, lim_z)) - 0.004, z),
                         c=mul((0.016, 0.011, 0.005), 1.0 + 0.5 * vnoise(x * 30.0, z * 30.0, 0.0, 78))))
        rows.append(row)
    g.grid(rows)
    gold.add("Barnacle", orient_like(g, (0.0, 1.0, 0.0)))        # rough + dark: only seen through the gaps

    def surf_y(x, z):
        """Top of the coin pile at (x, z)."""
        best = heap_base(clamp(x, -lim_x, lim_x), clamp(z, -lim_z, lim_z))
        for (c, n, _) in coins:
            dx, dz = x - c[0], z - c[2]
            if dx * dx + dz * dz > R * R or n[1] < 0.5:
                continue
            ty = c[1] + n[1] * (h / 2)
            y = ty - ((dx - n[0] * h / 2) * n[0] + (dz - n[2] * h / 2) * n[2]) / n[1]
            if y > best:
                best = y
        return best

    # ---- goblets ---------------------------------------------------------------------
    for gi, (foot, ax, bowl) in enumerate(goblets):
        T = Xf.align_y(ax, foot, 20.0 + gi * 77.0)
        tre.add("AntiqueGold", goblet_geo(rng, 400 + gi), T)
        # bead line under the jewel band
        bead = []
        for k in range(18):
            a = TAU * k / 18
            bead.append((0.0935 * math.cos(a), 0.1775, 0.0935 * math.sin(a)))
        tre.add("Pearl", tube(bead, 0.0032, sides=5, closed=True, up=(0.0, 1.0, 0.0), col=srgb(150, 215, 222)), T)
        # cabochons in bezels round the bowl
        for k in range(6):
            a = TAU * (k + 0.5) / 6
            rb = 0.0915
            pos = (rb * math.cos(a), 0.205, rb * math.sin(a))
            F = T * Xf.align_y((math.cos(a), 0.05, math.sin(a)), pos)
            bez = lathe([(0.0280, -0.003), (0.0280, 0.0040), (0.0215, 0.0062)], 8, crease=50.0,
                        cols=[gray(0.7), gray(1.0), gray(0.75)])
            tre.add("AntiqueGold", bez, F)
            matn = "GemPink" if k % 2 == 0 else "GemGreen"
            pal = GEM_PAL[matn]
            dome = lathe([(0.0215, 0.005), (0.0160, 0.0135), (0.0, 0.0170)], 8, crease=80.0,
                         cols=[tuple(min(1.0, pal[1][c] / pal[2][c]) * 0.75 for c in range(3)),
                               tuple(min(1.0, pal[1][c] / pal[2][c]) for c in range(3)), WHITE])
            tre.add(matn, dome, F)

    # ---- big gems --------------------------------------------------------------------
    for (matn, kind, (x, z), lift, size, (sx, sz), nrm, spin) in gems:
        pal = GEM_PAL[matn]
        g = gem_brilliant(rng, pal, sx, sz) if kind == "brilliant" else gem_emerald(rng, pal)
        tre.add(matn, g, Xf.align_y(nrm, on_heap(x, z, lift + 0.006), spin) * Xf.S(size))

    # ---- pearls ----------------------------------------------------------------------
    pr = 0.0145

    def heap_path(xz_pts):
        out = []
        for (x, z) in catmull(xz_pts, 10):
            out.append((x, surf_y(x, z) + pr * 0.80, z))
        # relax heights so the string drapes instead of stepping
        for _ in range(3):
            ys = [p[1] for p in out]
            for i in range(1, len(out) - 1):
                out[i] = (out[i][0], max(ys[i], 0.5 * ys[i] + 0.25 * (ys[i - 1] + ys[i + 1])), out[i][2])
        return out
    zo = HD + T_BAND + pr + 0.001           # hanging in front of the top band
    yr = YRIM + pr * 0.85
    strand1 = heap_path([(-0.130, 0.000), (-0.200, 0.045), (-0.300, 0.068), (-0.358, 0.115), (-0.372, 0.190), (-0.366, 0.262)])
    strand1 += catmull([(-0.366, yr, 0.300), (-0.364, yr - 0.004, HD + 0.006), (-0.362, Y1 - 0.030, zo),
                        (-0.356, Y1 - 0.085, zo + 0.002), (-0.330, Y1 - 0.118, zo + 0.003), (-0.304, Y1 - 0.085, zo + 0.002),
                        (-0.297, Y1 - 0.030, zo), (-0.294, yr - 0.004, HD + 0.006), (-0.290, yr, 0.300)], 8)
    strand1 += heap_path([(-0.284, 0.262), (-0.250, 0.228), (-0.190, 0.215), (-0.135, 0.235), (-0.080, 0.232)])
    loop = []
    for k in range(25):
        a = TAU * k / 24
        rr = 1.0 + 0.10 * math.sin(3 * a + 0.5)
        loop.append((0.140 + 0.100 * rr * math.cos(a), 0.125 + 0.070 * rr * math.sin(a)))
    strand2 = heap_path(loop)
    strand3 = heap_path([(0.340, -0.238), (0.260, -0.258), (0.180, -0.246), (0.100, -0.262), (0.030, -0.250)])
    for si, strand in enumerate((strand1, strand2, strand3)):
        pts3 = resample(strand, pr * 2.02)
        if si == 1:
            pts3 = pts3[:-1] if length(sub(pts3[0], pts3[-1])) < pr * 1.6 else pts3
        for i, p in enumerate(pts3):
            s = pr * (1.0 + 0.06 * math.sin(i * 1.7 + si))
            g = sphere_geo(s, 8, 4)
            tone = lerp3(WHITE, (1.0, 0.93, 0.90), 0.5 + 0.5 * math.sin(i * 2.3 + si * 1.3))
            tre.add("Pearl", g.tint(tone), Xf.T(*p) * Xf.RY(i * 37.0) * Xf.RX(i * 53.0))


# ============================================================================
# Mesh finalisation: smoothing-group normals + vertex welding
# ============================================================================
def finalize(geo, use_uv, use_col):
    P, CR = geo.P, geo.CR
    n3 = len(P)
    nt = n3 // 3
    FN, FU = [], []
    sqrt = math.sqrt
    for t in range(nt):
        a, b, c = P[3 * t], P[3 * t + 1], P[3 * t + 2]
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        l = sqrt(nx * nx + ny * ny + nz * nz)
        FN.append((nx, ny, nz))
        FU.append((nx / l, ny / l, nz / l) if l > 1e-16 else None)
    buckets = defaultdict(list)
    for i, p in enumerate(P):
        if FU[i // 3] is not None:
            buckets[(round(p[0] * 40000.0), round(p[1] * 40000.0), round(p[2] * 40000.0))].append(i)
    N = list(geo.N)
    for corners in buckets.values():
        if len(corners) == 1:
            i = corners[0]
            if N[i] is None:
                N[i] = FU[i // 3]
            continue
        for i in corners:
            if N[i] is not None:
                continue
            t = i // 3
            fu = FU[t]
            cr = CR[t]
            sx = sy = sz = 0.0
            for j in corners:
                tj = j // 3
                fj = FU[tj]
                cj = CR[tj]
                if fu[0] * fj[0] + fu[1] * fj[1] + fu[2] * fj[2] >= (cr if cr > cj else cj) - 1e-9:
                    fn = FN[tj]
                    sx += fn[0]
                    sy += fn[1]
                    sz += fn[2]
            l = sqrt(sx * sx + sy * sy + sz * sz)
            N[i] = (sx / l, sy / l, sz / l) if l > 1e-16 else fu
    index = {}
    VP, VN, VT, VC, I = [], [], [], [], []
    UV, C = geo.UV, geo.C
    for t in range(nt):
        if FU[t] is None:
            continue
        tri = []
        for i in (3 * t, 3 * t + 1, 3 * t + 2):
            p, n = P[i], N[i]
            key = (round(p[0] * 1e5), round(p[1] * 1e5), round(p[2] * 1e5),
                   round(n[0] * 127.0), round(n[1] * 127.0), round(n[2] * 127.0))
            if use_uv:
                uv = UV[i]
                key += (round(uv[0] * 4096.0), round(uv[1] * 4096.0))
            if use_col:
                c = C[i]
                key += (round(c[0] * 255.0), round(c[1] * 255.0), round(c[2] * 255.0))
            j = index.get(key)
            if j is None:
                j = len(VP)
                index[key] = j
                VP.append(p)
                VN.append(n)
                if use_uv:
                    VT.append(UV[i])
                if use_col:
                    VC.append(C[i])
            tri.append(j)
        if tri[0] != tri[1] and tri[1] != tri[2] and tri[0] != tri[2]:
            I += tri
    return VP, VN, VT, VC, I


# ============================================================================
# GLB writer
# ============================================================================
def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.j = {"asset": {"version": "2.0", "generator": "chest.py - procedural, Python standard library only"},
                  "scene": 0, "scenes": [], "nodes": [], "meshes": [], "materials": [], "textures": [],
                  "images": [], "samplers": [], "accessors": [], "bufferViews": [], "buffers": []}
        self.mat_index = {}
        self.tex_index = {}

    def view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        bv = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.bin += data
        self.j["bufferViews"].append(bv)
        return len(self.j["bufferViews"]) - 1

    def accessor(self, view, ctype, count, atype, mn=None, mx=None, normalized=False):
        a = {"bufferView": view, "componentType": ctype, "count": count, "type": atype}
        if normalized:
            a["normalized"] = True
        if mn is not None:
            a["min"] = mn
            a["max"] = mx
        self.j["accessors"].append(a)
        return len(self.j["accessors"]) - 1

    def texture(self, name, png):
        if name in self.tex_index:
            return self.tex_index[name]
        if not self.j["samplers"]:
            self.j["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
        bv = self.view(png)
        self.j["images"].append({"name": name, "mimeType": "image/png", "bufferView": bv})
        self.j["textures"].append({"name": name, "sampler": 0, "source": len(self.j["images"]) - 1})
        self.tex_index[name] = len(self.j["textures"]) - 1
        return self.tex_index[name]

    def material(self, name, spec, textures):
        if name in self.mat_index:
            return self.mat_index[name]
        b = spec["base"]
        pbr = {"baseColorFactor": [round(b[0], 5), round(b[1], 5), round(b[2], 5), 1.0],
               "metallicFactor": spec.get("metal", 0.0), "roughnessFactor": spec.get("rough", 0.8)}
        m = {"name": name, "pbrMetallicRoughness": pbr}
        if spec.get("tex"):
            pbr["baseColorTexture"] = {"index": self.texture(spec["tex"], textures[spec["tex"]])}
        if spec.get("nrm"):
            m["normalTexture"] = {"index": self.texture(spec["nrm"], textures[spec["nrm"]]),
                                  "scale": spec.get("nscale", 1.0)}
        if spec.get("emissive"):
            e = spec["emissive"]
            m["emissiveFactor"] = [round(e[0], 5), round(e[1], 5), round(e[2], 5)]
        if spec.get("double"):
            m["doubleSided"] = True
        self.j["materials"].append(m)
        self.mat_index[name] = len(self.j["materials"]) - 1
        return self.mat_index[name]

    def primitive(self, VP, VN, VT, VC, I, material):
        n = len(VP)
        flat = [c for p in VP for c in p]
        pv = self.view(struct.pack("<%df" % (3 * n), *flat), 34962)
        mn = [f32(min(p[i] for p in VP)) for i in range(3)]
        mx = [f32(max(p[i] for p in VP)) for i in range(3)]
        attrs = {"POSITION": self.accessor(pv, 5126, n, "VEC3", mn, mx)}
        nflat = [f32(c) for nn in VN for c in nn]
        attrs["NORMAL"] = self.accessor(self.view(struct.pack("<%df" % (3 * n), *nflat), 34962), 5126, n, "VEC3")
        if VT:
            tflat = [c for uv in VT for c in uv]
            attrs["TEXCOORD_0"] = self.accessor(self.view(struct.pack("<%df" % (2 * n), *tflat), 34962), 5126, n, "VEC2")
        if VC:
            cflat = []
            for c in VC:
                cflat += (min(255, max(0, int(c[0] * 255.0 + 0.5))), min(255, max(0, int(c[1] * 255.0 + 0.5))),
                          min(255, max(0, int(c[2] * 255.0 + 0.5))), 255)
            attrs["COLOR_0"] = self.accessor(self.view(struct.pack("<%dB" % (4 * n), *cflat), 34962), 5121, n, "VEC4",
                                             normalized=True)
        if n <= 65535:
            iv = self.view(struct.pack("<%dH" % len(I), *I), 34963)
            ia = self.accessor(iv, 5123, len(I), "SCALAR")
        else:
            iv = self.view(struct.pack("<%dI" % len(I), *I), 34963)
            ia = self.accessor(iv, 5125, len(I), "SCALAR")
        return {"attributes": attrs, "indices": ia, "material": material, "mode": 4}

    def write(self, path):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.j["buffers"] = [{"byteLength": len(self.bin)}]
        j = {k: v for k, v in self.j.items() if not (isinstance(v, list) and not v)}
        js = json.dumps(j, separators=(",", ":"), allow_nan=False).encode("utf-8")
        js += b" " * ((4 - len(js) % 4) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with open(path, "wb") as f:
            f.write(struct.pack("<4sII", b"glTF", 2, total))
            f.write(struct.pack("<I4s", len(js), b"JSON"))
            f.write(js)
            f.write(struct.pack("<I4s", len(self.bin), b"BIN\x00"))
            f.write(self.bin)
        return total


def emit(glb, part, textures, stats):
    """Recursively add a Part as a node (+ mesh).  Returns the node index."""
    prims = []
    tris = 0
    for (mname, spec) in MATERIALS:
        geo = part.geos.get(mname)
        if geo is None or not geo.P:
            continue
        if not part.local and part.t != (0.0, 0.0, 0.0):
            geo.xf(Xf.T(-part.t[0], -part.t[1], -part.t[2]))
        use_uv = bool(spec.get("tex") or spec.get("nrm"))
        use_col = any(c != WHITE for c in geo.C)
        VP, VN, VT, VC, I = finalize(geo, use_uv, use_col)
        if not I:
            continue
        prims.append(glb.primitive(VP, VN, VT, VC, I, glb.material(mname, spec, textures)))
        tris += len(I) // 3
        stats["verts"] += len(VP)
        stats["mat_tris"][mname] += len(I) // 3
    unknown = [m for m in part.geos if m not in MAT_SPEC]
    if unknown:
        raise ValueError("unknown material(s): %s" % unknown)
    node = {"name": part.name}
    if prims:
        glb.j["meshes"].append({"name": part.name, "primitives": prims})
        node["mesh"] = len(glb.j["meshes"]) - 1
    if part.t != (0.0, 0.0, 0.0):
        node["translation"] = [part.t[0], part.t[1], part.t[2]]
    if part.r is not None:
        node["rotation"] = list(part.r)
    idx = len(glb.j["nodes"])
    glb.j["nodes"].append(node)
    stats["node_tris"][part.name] = tris
    kids = [emit(glb, ch, textures, stats) for ch in part.children]
    if kids:
        node["children"] = kids
    return idx


# ============================================================================
# Validation of the written file (structure, bounds, alignment)
# ============================================================================
def validate(path):
    with open(path, "rb") as f:
        data = f.read()
    magic, ver, total = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and ver == 2 and total == len(data), "bad GLB header"
    jl, jt = struct.unpack_from("<I4s", data, 12)
    assert jt == b"JSON" and jl % 4 == 0
    j = json.loads(data[20:20 + jl].decode("utf-8"))
    bl, bt = struct.unpack_from("<I4s", data, 20 + jl)
    assert bt == b"BIN\x00" and bl % 4 == 0 and 20 + jl + 8 + bl == total
    blob_ = data[28 + jl:]
    assert j["buffers"][0]["byteLength"] == bl
    csize = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    fmt = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}
    for bv in j["bufferViews"]:
        assert bv["byteOffset"] % 4 == 0 and bv["byteOffset"] + bv["byteLength"] <= bl

    def read(ai):
        a = j["accessors"][ai]
        bv = j["bufferViews"][a["bufferView"]]
        cnt = a["count"] * ncomp[a["type"]]
        assert cnt * csize[a["componentType"]] <= bv["byteLength"], "accessor exceeds bufferView"
        assert (bv["byteOffset"] + a.get("byteOffset", 0)) % csize[a["componentType"]] == 0
        return struct.unpack_from("<%d%s" % (cnt, fmt[a["componentType"]]), blob_, bv["byteOffset"]), a
    tris = 0
    for mesh in j["meshes"]:
        for pr in mesh["primitives"]:
            pos, pa = read(pr["attributes"]["POSITION"])
            n = pa["count"]
            for i in range(3):
                col = pos[i::3]
                assert abs(min(col) - pa["min"][i]) < 1e-12 and abs(max(col) - pa["max"][i]) < 1e-12, "min/max mismatch"
            assert all(math.isfinite(v) for v in pos)
            nrm, na = read(pr["attributes"]["NORMAL"])
            assert na["count"] == n
            for i in range(0, len(nrm), 3):
                l = nrm[i] * nrm[i] + nrm[i + 1] * nrm[i + 1] + nrm[i + 2] * nrm[i + 2]
                assert 0.98 < l < 1.02, "non-unit normal"
            for key in ("TEXCOORD_0", "COLOR_0"):
                if key in pr["attributes"]:
                    _, xa = read(pr["attributes"][key])
                    assert xa["count"] == n
            idx, _ = read(pr["indices"])
            assert len(idx) % 3 == 0 and max(idx) == n - 1, "bad index buffer"
            tris += len(idx) // 3
            assert 0 <= pr["material"] < len(j["materials"])
    for im in j.get("images", []):
        bv = j["bufferViews"][im["bufferView"]]
        assert blob_[bv["byteOffset"]:bv["byteOffset"] + 8] == b"\x89PNG\r\n\x1a\n"
    names = [nd["name"] for nd in j["nodes"]]
    assert "Lid" in names and "rotation" in j["nodes"][names.index("Lid")]
    return tris, j


# ============================================================================
# main
# ============================================================================
def main(argv=None):
    """`python3 chest.py` writes chest.glb.  Optional debug switches for inspecting the asset:
    --out FILE (write elsewhere), --yaw DEG (turn the whole asset), --lid DEG (lid opening)."""
    args = list(sys.argv[1:] if argv is None else argv)
    out_path, yaw, lid_deg = OUT_PATH, 0.0, LID_OPEN_DEG
    while args:
        a = args.pop(0)
        if a == "--out" and args:
            out_path = os.path.abspath(args.pop(0))
        elif a == "--yaw" and args:
            yaw = float(args.pop(0))
        elif a == "--lid" and args:
            lid_deg = float(args.pop(0))
        else:
            raise SystemExit("usage: chest.py [--out FILE] [--yaw DEG] [--lid DEG]")
    t0 = time.time()
    textures = make_textures()
    t_tex = time.time() - t0

    root = Part("TreasureChest")
    if yaw:
        root.r = (0.0, math.sin(math.radians(yaw) / 2.0), 0.0, math.cos(math.radians(yaw) / 2.0))
    sand = Part("Sand")
    spilled = Part("SpilledCoins")
    body = Part("ChestBody")
    padlock = Part("Padlock", translation=padlock_pivot(), rotation=None, local=True)
    q = math.radians(-lid_deg) / 2.0
    lid = Part("Lid", translation=(0.0, HINGE_Y, HINGE_Z), rotation=(math.sin(q), 0.0, 0.0, math.cos(q)), local=True)
    hasp = Part("LidHasp", translation=HASP_PIVOT, local=True)
    treasure = Part("Treasure", translation=(0.0, Y0 + WALL, 0.0))
    root.children = [sand, spilled, body, lid, treasure]
    body.children = [padlock]
    lid.children = [hasp]
    # the padlock hangs slightly askew
    a = math.radians(4.0) / 2.0
    padlock.r = (0.0, 0.0, math.sin(a), math.cos(a))

    build_sand(sand, random.Random(SEED + 1))
    build_spilled(spilled, random.Random(SEED + 2))
    build_body(body, random.Random(SEED + 3))
    build_padlock(padlock, random.Random(SEED + 4))
    build_lid(lid, random.Random(SEED + 5))
    build_hasp(hasp, random.Random(SEED + 6))
    build_treasure(treasure, random.Random(SEED + 7))
    t_geo = time.time() - t0 - t_tex

    glb = GLB()
    stats = {"verts": 0, "mat_tris": defaultdict(int), "node_tris": {}}
    root_idx = emit(glb, root, textures, stats)
    glb.j["scenes"].append({"name": "Scene", "nodes": [root_idx]})
    size = glb.write(out_path)
    tris, j = validate(out_path)

    print("wrote %s  (%.1f KB)" % (out_path, size / 1024.0))
    print("triangles: %d   vertices: %d   nodes: %d   materials: %d   textures: %d"
          % (tris, stats["verts"], len(j["nodes"]), len(j["materials"]), len(j.get("textures", []))))
    print("per node:     " + ", ".join("%s=%d" % kv for kv in stats["node_tris"].items()))
    print("per material: " + ", ".join("%s=%d" % kv for kv in stats["mat_tris"].items()))
    print("time: textures %.1fs, geometry %.1fs, total %.1fs" % (t_tex, t_geo, time.time() - t0))


if __name__ == "__main__":
    main()
