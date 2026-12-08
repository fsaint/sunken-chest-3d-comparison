"""
chest.py -- Sunken pirate treasure chest, built procedurally for Blender 5.x (headless).

Run:
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P chest.py

Optional arguments after "--":
    --debug DIR     also write check renders / generated textures into DIR
    --no-render     build + export only (skip preview.png)

Outputs (next to this file):
    chest.glb       the real-time asset (+Y up, textures packed)
    preview.png     1024x1024 three-quarter preview render

Conventions
    Blender units = metres, Z up, the chest front faces -Y, width along X.
    Asset origin = bottom centre of the sand mound (world origin, ground plane z = 0): the model
    is built around the chest's centre and then shifted so that the centre of the mound's
    footprint lands exactly on the origin (see ASSET_SHIFT); nothing reaches below z = 0.
    The object "Lid" has its origin on the hinge axis (parallel to X).  Its mesh is modelled
    CLOSED; the object is exported rotated -45 deg about X (= half open).
    rotation.x = 0 closes the lid, more negative opens it further.
    "Padlock", "Handle_L" and "Handle_R" have their origins on their pivots as well.

Everything is deterministic (fixed seeds) and uses only bpy / bmesh / mathutils / numpy.
"""

import bpy
import bmesh
import json
import math
import os
import random
import struct
import sys
import time
import zlib
from math import sin, cos, asin, pi, radians, sqrt, atan2, hypot, ceil

import numpy as np
from mathutils import Vector, Matrix
from mathutils import geometry as mu_geo

HERE = os.path.dirname(os.path.abspath(__file__))
GLB_PATH = os.path.join(HERE, "chest.glb")
PREVIEW_PATH = os.path.join(HERE, "preview.png")
SEED = 20261207

_argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
DEBUG_DIR = _argv[_argv.index("--debug") + 1] if "--debug" in _argv else None
NO_RENDER = "--no-render" in _argv

V = Vector
ASSET_SHIFT = Vector((0.0, 0.0, 0.0))   # set by build_scene(): model space -> asset space (re-centring on the sand)

# ----------------------------------------------------------------------------------------------
#  Dimensions (metres)
# ----------------------------------------------------------------------------------------------
W, D, H = 1.00, 0.66, 0.62        # chest body: width (X), depth (Y), height (Z)
Z0 = 0.065                        # underside of the body above the ground (it sits in the sand)
ZT = Z0 + H                       # top of the body rim == closing plane of the lid
T = 0.045                         # body wall thickness
TL = 0.040                        # lid wall thickness
R = D / 2                         # outer radius of the half-cylinder lid
SK = 0.055                        # straight "skirt" of the lid below the dome
HB = 0.022                        # hinge axis sits this far behind the back wall
HINGE = V((0.0, D / 2 + HB, ZT))  # lid pivot (model space, i.e. before ASSET_SHIFT)
LID_OPEN_DEG = 45.0
# lid-local coordinates (origin = HINGE, lid modelled closed)
LYF = -(D + HB)                   # front outer wall
LYB = -HB                         # back outer wall
LYC = -(D / 2 + HB)               # dome axis
FR = 0.013                        # iron frames stand this proud of the wood
XS = 0.22                         # |x| of the brass straps
COIN_R, COIN_T = 0.043, 0.0115
PEARL_R = 0.0155

WOOD_ROWS = 8                     # plank strips stacked in the wood texture
PAL_ROWS = 8                      # gradient strips in the palette texture
P_RED, P_GREEN, P_BLUE, P_MAGENTA, P_GOLD, P_ALGAE, P_BARN, P_ANTIQUE = range(8)
IRON_UV = 2.2                     # texture repeats per metre (box mapped metals)
BRASS_UV = 2.2


def lerp(a, b, t):
    return a + (b - a) * t


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb(r, g, b):
    """sRGB 0-255 -> linear RGBA tuple for shader sockets."""
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), 1.0)


def pal_uv(row, u):
    """UV of shade u (0 dark .. 1 light) in gradient strip `row` of the palette texture."""
    return (min(0.985, max(0.015, u)), (row + 0.5) / PAL_ROWS)


# ----------------------------------------------------------------------------------------------
#  Mesh construction helpers
# ----------------------------------------------------------------------------------------------
def newell(pts):
    """Area-weighted normal of a polygon (|n| = area)."""
    nx = ny = nz = 0.0
    k = len(pts)
    for i in range(k):
        a = pts[i]
        b = pts[(i + 1) % k]
        nx += (a.y - b.y) * (a.z + b.z)
        ny += (a.z - b.z) * (a.x + b.x)
        nz += (a.x - b.x) * (a.y + b.y)
    return V((nx * 0.5, ny * 0.5, nz * 0.5))


class Part:
    """A chunk of polygons: verts, faces (index tuples) and per-corner UVs."""

    def __init__(self, verts=None, faces=None, uvs=None):
        self.verts = list(verts) if verts else []
        self.faces = [tuple(f) for f in faces] if faces else []
        self.uvs = uvs if uvs is not None else [[(0.0, 0.0)] * len(f) for f in self.faces]

    def xf(self, M):
        self.verts = [M @ v for v in self.verts]
        return self

    def merge(self, other):
        base = len(self.verts)
        self.verts.extend(other.verts)
        self.faces.extend(tuple(base + i for i in f) for f in other.faces)
        self.uvs.extend(other.uvs)
        return self

    def _flip_face(self, k):
        self.faces[k] = tuple(reversed(self.faces[k]))
        self.uvs[k] = list(reversed(self.uvs[k]))

    def flip(self):
        for k in range(len(self.faces)):
            self._flip_face(k)
        return self

    def centroid(self):
        c = V((0.0, 0.0, 0.0))
        for v in self.verts:
            c += v
        return c / max(1, len(self.verts))

    def orient(self, inside=None, flip=False):
        """Flip the whole part so its faces point away from `inside` (flux test).  For closed
        shells any reference point works (the flux is 3 x volume)."""
        ref = self.centroid() if inside is None else V(inside)
        flux = 0.0
        for f in self.faces:
            pts = [self.verts[i] for i in f]
            c = V((0.0, 0.0, 0.0))
            for p in pts:
                c += p
            flux += newell(pts).dot(c / len(pts) - ref)
        if (flux < 0.0) != flip:
            self.flip()
        return self

    def orient_each(self, inside, flip=False):
        """Orient every face individually away from (or with flip: towards) a point."""
        ref = V(inside)
        for k, f in enumerate(self.faces):
            pts = [self.verts[i] for i in f]
            c = V((0.0, 0.0, 0.0))
            for p in pts:
                c += p
            if (newell(pts).dot(c / len(pts) - ref) < 0.0) != flip:
                self._flip_face(k)
        return self

    def orient_each_dir(self, d):
        d = V(d)
        for k, f in enumerate(self.faces):
            if newell([self.verts[i] for i in f]).dot(d) < 0.0:
                self._flip_face(k)
        return self

    def box_uv(self, scale=2.0, off=(0.0, 0.0)):
        """Tri-planar style UVs from positions (for tiling textures)."""
        uvs = []
        for f in self.faces:
            pts = [self.verts[i] for i in f]
            n = newell(pts)
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            if ax >= ay and ax >= az:
                uv = [(p.y, p.z) for p in pts]
            elif ay >= az:
                uv = [(p.x, p.z) for p in pts]
            else:
                uv = [(p.x, p.y) for p in pts]
            uvs.append([(u * scale + off[0], v * scale + off[1]) for u, v in uv])
        self.uvs = uvs
        return self

    def planar_uv(self, scale=2.0, off=(0.0, 0.0)):
        self.uvs = [[(self.verts[i].x * scale + off[0], self.verts[i].y * scale + off[1]) for i in f]
                    for f in self.faces]
        return self

    def const_uv(self, uv):
        self.uvs = [[uv] * len(f) for f in self.faces]
        return self


class Builder:
    """Collects Parts (with materials) and turns them into one Blender mesh object."""

    def __init__(self, name):
        self.name = name
        self.verts, self.faces, self.fmat, self.fsmooth, self.fuv, self.mats = [], [], [], [], [], []
        self.groups = []            # (label, vertex count after the group) -- only used for reports

    def add(self, part, mat, smooth=True):
        if mat not in self.mats:
            self.mats.append(mat)
        mi = self.mats.index(mat)
        remap = {}
        for k, f in enumerate(part.faces):
            nf = []
            for i in f:
                j = remap.get(i)
                if j is None:
                    j = remap[i] = len(self.verts)
                    self.verts.append(part.verts[i])
                nf.append(j)
            self.faces.append(tuple(nf))
            self.fmat.append(mi)
            self.fsmooth.append(bool(smooth))
            self.fuv.append(part.uvs[k])
        return self

    def tri_count(self):
        return sum(len(f) - 2 for f in self.faces)

    def to_object(self, collection, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata([tuple(v) for v in self.verts], [], self.faces)
        mesh.update(calc_edges=True)
        if mesh.validate(verbose=False):
            print("WARNING: mesh.validate() modified", self.name)
        for m in self.mats:
            mesh.materials.append(m)
        mesh.polygons.foreach_set("material_index", self.fmat)
        mesh.polygons.foreach_set("use_smooth", self.fsmooth)
        uvl = mesh.uv_layers.new(name="UVMap")
        uvl.data.foreach_set("uv", [c for f in self.fuv for uv in f for c in uv])
        mesh.update()
        set_weighted_normals(mesh)
        obj = bpy.data.objects.new(self.name, mesh)
        obj.location = location
        obj.rotation_euler = rotation
        collection.objects.link(obj)
        return obj


def set_weighted_normals(mesh, angle_deg=50.0):
    """Custom split normals: area weighted, smoothing only across edges flatter than angle_deg.
    Gives chamfers a rounded look while keeping the big faces flat (like a Weighted Normal
    modifier, but without needing one)."""
    npoly = len(mesh.polygons)
    nloop = len(mesh.loops)
    pn = np.empty(npoly * 3, dtype=np.float32)
    mesh.polygons.foreach_get("normal", pn)
    pn = pn.reshape(-1, 3).tolist()
    pa = np.empty(npoly, dtype=np.float32)
    mesh.polygons.foreach_get("area", pa)
    pa = pa.tolist()
    lt = np.empty(npoly, dtype=np.int32)
    mesh.polygons.foreach_get("loop_total", lt)
    sm = np.empty(npoly, dtype=bool)
    mesh.polygons.foreach_get("use_smooth", sm)
    sm = sm.tolist()
    lv = np.empty(nloop, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", lv)
    lv = lv.tolist()
    lpoly = np.repeat(np.arange(npoly), lt).tolist()
    vfaces = [[] for _ in range(len(mesh.vertices))]
    for li in range(nloop):
        vfaces[lv[li]].append(lpoly[li])
    cthr = cos(radians(angle_deg))
    out = []
    for li in range(nloop):
        f = lpoly[li]
        n = pn[f]
        if not sm[f]:
            out.append(n)
            continue
        ax = ay = az = 0.0
        for g in vfaces[lv[li]]:
            m = pn[g]
            if sm[g] and n[0] * m[0] + n[1] * m[1] + n[2] * m[2] >= cthr:
                w = pa[g]
                ax += m[0] * w
                ay += m[1] * w
                az += m[2] * w
        ln = sqrt(ax * ax + ay * ay + az * az)
        out.append((ax / ln, ay / ln, az / ln) if ln > 1e-12 else n)
    mesh.normals_split_custom_set(out)


def frame(p, n, up=(0.0, 0.0, 1.0)):
    """4x4 matrix: local x = viewer's right, local y = up, local z = outward normal n, at p."""
    n = V(n).normalized()
    a = V(up).cross(n)
    if a.length < 1e-5:
        a = V((1.0, 0.0, 0.0))
        a = (a - n * a.dot(n)).normalized()
    else:
        a.normalize()
    b = n.cross(a)
    return Matrix(((a.x, b.x, n.x, p[0]), (a.y, b.y, n.y, p[1]), (a.z, b.z, n.z, p[2]), (0.0, 0.0, 0.0, 1.0)))


def orient_matrix(pos, normal, yaw=0.0):
    """Place something whose local +Z should point along `normal`."""
    q = V((0.0, 0.0, 1.0)).rotation_difference(V(normal).normalized())
    return Matrix.Translation(V(pos)) @ q.to_matrix().to_4x4() @ Matrix.Rotation(yaw, 4, 'Z')


def loft(sections, closed_profile=False, closed_path=False, cap_start=False, cap_end=False, uv=None):
    """Quads between consecutive sections (lists of points).  uv(i, j) -> (u, v) for section i,
    profile point j (indices may run one past the end for the wrap-around quads)."""
    ns = len(sections)
    npts = len(sections[0])
    verts = [V(p) for sec in sections for p in sec]
    faces, uvs = [], []
    zero = (0.0, 0.0)
    for i in range(ns if closed_path else ns - 1):
        i2 = (i + 1) % ns
        for j in range(npts if closed_profile else npts - 1):
            j2 = (j + 1) % npts
            faces.append((i * npts + j, i * npts + j2, i2 * npts + j2, i2 * npts + j))
            uvs.append([uv(i, j), uv(i, j + 1), uv(i + 1, j + 1), uv(i + 1, j)] if uv else [zero] * 4)
    if cap_start:
        order = list(range(npts - 1, -1, -1))
        faces.append(tuple(order))
        uvs.append([uv(0, j) if uv else zero for j in order])
    if cap_end:
        b = (ns - 1) * npts
        faces.append(tuple(b + j for j in range(npts)))
        uvs.append([uv(ns - 1, j) if uv else zero for j in range(npts)])
    return Part(verts, faces, uvs)


def poly_area2d(pts):
    a = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        a += x0 * y1 - x1 * y0
    return a * 0.5


def inset_outline(pts, c):
    """Mitred inward offset of a CCW 2D outline."""
    n = len(pts)
    out = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        d1 = (p1[0] - p0[0], p1[1] - p0[1])
        d2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = hypot(*d1) or 1.0
        l2 = hypot(*d2) or 1.0
        n1 = (-d1[1] / l1, d1[0] / l1)
        n2 = (-d2[1] / l2, d2[0] / l2)
        den = max(0.3, 1.0 + n1[0] * n2[0] + n1[1] * n2[1])
        out.append((p1[0] + c * (n1[0] + n2[0]) / den, p1[1] + c * (n1[1] + n2[1]) / den))
    return out


def prism(outline, z0, z1, chamfer=0.0, cap0=True, cap1=True):
    """Extrude a 2D outline along local +Z from z0 to z1 with chamfered cap edges."""
    pts = list(outline)
    if poly_area2d(pts) < 0.0:
        pts.reverse()
    rings = []
    if chamfer > 0.0:
        ins = inset_outline(pts, chamfer)
        rings = [(ins, z0), (pts, z0 + chamfer), (pts, z1 - chamfer), (ins, z1)]
    else:
        rings = [(pts, z0), (pts, z1)]
    n = len(pts)
    verts = [V((x, y, z)) for ring, z in rings for (x, y) in ring]
    faces = []
    for r in range(len(rings) - 1):
        for j in range(n):
            j2 = (j + 1) % n
            faces.append((r * n + j, r * n + j2, (r + 1) * n + j2, (r + 1) * n + j))
    if cap0:
        faces.append(tuple(range(n - 1, -1, -1)))
    if cap1:
        b = (len(rings) - 1) * n
        faces.append(tuple(b + j for j in range(n)))
    return Part(verts, faces)


def rect_outline(w, h, corner=0.0, cx=0.0, cy=0.0):
    hw, hh, k = w / 2, h / 2, corner
    if k <= 0.0:
        return [(cx - hw, cy - hh), (cx + hw, cy - hh), (cx + hw, cy + hh), (cx - hw, cy + hh)]
    return [(cx - hw + k, cy - hh), (cx + hw - k, cy - hh), (cx + hw, cy - hh + k), (cx + hw, cy + hh - k),
            (cx + hw - k, cy + hh), (cx - hw + k, cy + hh), (cx - hw, cy + hh - k), (cx - hw, cy - hh + k)]


def arc2d(cx, cy, r, a0, a1, n, ry=None):
    ry = r if ry is None else ry
    return [(cx + r * cos(lerp(a0, a1, k / n)), cy + ry * sin(lerp(a0, a1, k / n))) for k in range(n + 1)]


def lathe(profile, segs, phase=0.0, ridge=None, shade=None, row=None):
    """Revolve an (r, z) profile about local Z.  r == 0 collapses to a single pole vertex.
    shade/row: per-profile-point palette shade -> smooth colour gradients along the profile."""
    verts, rings = [], []
    for k, pr in enumerate(profile):
        r, z = pr[0], pr[1]
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append(V((0.0, 0.0, z)))
        else:
            ids = []
            for j in range(segs):
                a = phase + 2.0 * pi * j / segs
                rr = r * (ridge(j, k) if ridge else 1.0)
                ids.append(len(verts))
                verts.append(V((rr * cos(a), rr * sin(a), z)))
            rings.append(ids)

    def uvk(k):
        return pal_uv(row, shade[k]) if shade is not None else (0.0, 0.0)

    faces, uvs = [], []
    for k in range(len(profile) - 1):
        A, Bn = rings[k], rings[k + 1]
        if len(A) == 1 and len(Bn) == 1:
            continue
        for j in range(segs):
            j2 = (j + 1) % segs
            if len(A) == 1:
                faces.append((A[0], Bn[j2], Bn[j]))
                uvs.append([uvk(k), uvk(k + 1), uvk(k + 1)])
            elif len(Bn) == 1:
                faces.append((A[j], A[j2], Bn[0]))
                uvs.append([uvk(k), uvk(k), uvk(k + 1)])
            else:
                faces.append((A[j], A[j2], Bn[j2], Bn[j]))
                uvs.append([uvk(k), uvk(k), uvk(k + 1), uvk(k + 1)])
    return Part(verts, faces, uvs)


def tube(path, radius, segs=8, closed=False, cap=True, normal0=None):
    """Sweep a circle along a polyline (parallel-transport frames)."""
    n = len(path)
    tans = []
    for i in range(n):
        if closed:
            t = path[(i + 1) % n] - path[i - 1]
        else:
            t = path[min(i + 1, n - 1)] - path[max(i - 1, 0)]
        tans.append(t.normalized())
    t0 = tans[0]
    h = V(normal0) if normal0 is not None else (V((0, 0, 1)) if abs(t0.z) < 0.9 else V((1, 0, 0)))
    nrm = (h - t0 * h.dot(t0)).normalized()
    secs = []
    for i in range(n):
        if i > 0:
            nrm = tans[i - 1].rotation_difference(tans[i]) @ nrm
            nrm = (nrm - tans[i] * nrm.dot(tans[i])).normalized()
        b = tans[i].cross(nrm)
        secs.append([path[i] + (nrm * cos(2 * pi * j / segs) + b * sin(2 * pi * j / segs)) * radius
                     for j in range(segs)])
    return loft(secs, closed_profile=True, closed_path=closed,
                cap_start=cap and not closed, cap_end=cap and not closed)


def icosphere_template(subdiv):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    verts = [v.co.copy() for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


def catmull(points, per_seg=14):
    P = [V(p) for p in points]
    P = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(per_seg):
            t = k / per_seg
            out.append(0.5 * ((2 * p1) + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (3 * p1 - p0 - 3 * p2 + p3) * t * t * t))
    out.append(P[-2])
    return out


def resample(poly, spacing):
    out = [poly[0]]
    acc, need = 0.0, spacing
    for i in range(1, len(poly)):
        a, b = poly[i - 1], poly[i]
        seg = (b - a).length
        while seg > 0.0 and acc + seg >= need:
            out.append(a.lerp(b, (need - acc) / seg))
            need += spacing
        acc += seg
    return out


# ----------------------------------------------------------------------------------------------
#  Surfaces that things get attached to: (a, s, d) -> point,  a/s = metres on the surface,
#  d = distance out from the surface
# ----------------------------------------------------------------------------------------------
def surf_front(a, s, d=0.0):
    return V((a, -D / 2 - d, s))


def surf_back(a, s, d=0.0):
    return V((a, D / 2 + d, s))


def surf_right(a, s, d=0.0):
    return V((W / 2 + d, a, s))


def surf_left(a, s, d=0.0):
    return V((-W / 2 - d, a, s))


def surf_lid(a, s, d=0.0):
    """Outer surface of the (closed) lid in lid-local space.  a = x, s = arc length measured
    from the front spring line: s < 0 front skirt, 0..pi*R dome, > pi*R back skirt."""
    L = pi * R
    if s < 0.0:
        return V((a, LYF - d, SK + s))
    if s > L:
        return V((a, LYB + d, SK - (s - L)))
    phi = s / R
    return V((a, LYC - (R + d) * cos(phi), SK + (R + d) * sin(phi)))


def surf_lid_end(sx):
    def f(a, s, d=0.0):
        return V((sx * (W / 2 + d), LYC + a, s))
    return f


def surf_normal(surf, a, s, d=0.0):
    return (surf(a, s, d + 1e-3) - surf(a, s, d)).normalized()


# ----------------------------------------------------------------------------------------------
#  Procedural textures (numpy -> packed images).  Arrays are [row from bottom, column, rgb],
#  values sRGB-encoded 0..1.
# ----------------------------------------------------------------------------------------------
def spectral_noise(rng, h, w, amp_fn):
    """Periodic (tileable) noise from a random-phase spectrum; returns ~N(0,1)."""
    fy = np.fft.fftfreq(h)[:, None] * h
    fx = np.fft.fftfreq(w)[None, :] * w
    amp = np.array(amp_fn(fx, fy), dtype=np.float64)
    amp[0, 0] = 0.0
    phase = rng.uniform(0.0, 2.0 * np.pi, (h, w))
    f = np.fft.ifft2(amp * np.exp(1j * phase)).real
    return (f - f.mean()) / (f.std() + 1e-12)


def fbm(rng, h, w, beta=2.0, ax=1.0, ay=1.0):
    def amp(fx, fy):
        f = np.sqrt((fx * ax) ** 2 + (fy * ay) ** 2)
        f[0, 0] = 1.0
        return f ** (-beta)
    return spectral_noise(rng, h, w, amp)


def np_smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ramp(val, stops):
    xs = [s[0] for s in stops]
    out = np.empty(val.shape + (3,), dtype=np.float64)
    flat = val.ravel()
    for c in range(3):
        out[..., c] = np.interp(flat, xs, [s[1][c] / 255.0 for s in stops]).reshape(val.shape)
    return out


def blend(col, other, k):
    k = k[..., None]
    return col * (1.0 - k) + other * k


def tex_wood(rng):
    """8 plank strips: rows 0-4 weathered grey-green exterior planks (3, 4 mossy), rows 5-7
    dark interior planks.  Each strip has dark edges, so plank seams come for free."""
    S = 512
    rh = S // WOOD_ROWS
    iy = np.arange(S)
    t = ((iy % rh) + 0.5) / rh
    row = iy // rh
    d = np.minimum(t, 1.0 - t)[:, None]
    grain = spectral_noise(rng, S, S, lambda fx, fy: np.exp(-0.5 * ((np.abs(fy) - 9.0) / 6.0) ** 2)
                           * np.exp(-0.5 * (fx / 2.2) ** 2))
    fibre = spectral_noise(rng, S, S, lambda fx, fy: np.exp(-0.5 * ((np.abs(fy) - 70.0) / 35.0) ** 2)
                           * np.exp(-0.5 * (fx / 6.0) ** 2))
    blot = fbm(rng, S, S, beta=2.2, ax=2.5, ay=1.0)
    blot2 = fbm(rng, S, S, beta=2.2, ax=1.6, ay=1.0)
    speck = fbm(rng, S, S, beta=0.6)
    lines = (0.5 + 0.5 * np.cos(2.0 * np.pi * (1.5 * grain + 0.3 * blot))) ** 5
    val = 0.47 + 0.10 * grain + 0.07 * fibre + 0.11 * blot - 0.17 * lines + 0.02 * speck
    val = np.clip(val + np.array([0.0, 0.05, -0.04, 0.02, -0.02, 0.0, 0.0, 0.0])[row][:, None], 0.0, 1.0)
    ext = ramp(val, [(0.0, (22, 27, 30)), (0.35, (47, 57, 59)), (0.62, (72, 84, 83)), (1.0, (114, 124, 117))])
    tint = np.array([[1.0, 1.0, 1.0], [1.03, 1.0, 0.96], [0.95, 1.0, 1.05], [0.99, 1.02, 0.98],
                     [0.98, 1.02, 0.95], [1.0, 1.0, 1.0], [1.0, 1.0, 1.0], [1.0, 1.0, 1.0]])[row][:, None, :]
    ext = ext * tint
    worn = np_smooth(1.0, 2.2, blot + 0.4 * fibre)
    ext = blend(ext, np.array([136, 146, 138]) / 255.0, 0.32 * worn)
    algae_amt = np.array([0.10, 0.05, 0.14, 0.40, 0.66, 0.0, 0.0, 0.0])[row][:, None]
    am = np_smooth(0.45, 1.5, blot2 + 0.35 * speck) * algae_amt
    green = ramp(np.clip(0.5 + 0.2 * grain + 0.15 * speck, 0, 1), [(0.0, (38, 52, 24)), (0.5, (62, 82, 36)), (1.0, (92, 110, 50))])
    ext = blend(ext, green, 0.8 * am)
    inter = ramp(np.clip(val * 0.9, 0, 1), [(0.0, (16, 15, 14)), (0.4, (40, 36, 31)), (0.7, (62, 55, 46)),
                                           (1.0, (84, 74, 60))])
    col = np.where((row >= 5)[:, None, None], inter, ext)
    edge = 1.0 - 0.62 * np.exp(-(d / 0.05) ** 2) + 0.10 * np.exp(-((d - 0.13) / 0.05) ** 2)
    return col * edge[..., None]


def tex_iron(rng):
    S = 256
    base = fbm(rng, S, S, beta=1.7)
    fine = fbm(rng, S, S, beta=0.7)
    rn = fbm(rng, S, S, beta=2.3)
    dents = fbm(rng, S, S, beta=2.8)
    val = np.clip(0.50 + 0.14 * base + 0.05 * fine + 0.06 * dents, 0.0, 1.0)
    col = ramp(val, [(0.0, (44, 42, 43)), (0.5, (84, 81, 81)), (1.0, (130, 127, 127))])
    rust = np_smooth(0.70, 1.65, rn + 0.32 * fine)
    rustcol = ramp(np.clip(0.5 + 0.22 * fine + 0.10 * base, 0, 1),
                   [(0.0, (70, 46, 34)), (0.5, (104, 70, 50)), (1.0, (134, 98, 72))])
    return blend(col, rustcol, 0.78 * rust)


def tex_brass(rng):
    S = 256
    base = fbm(rng, S, S, beta=1.9)
    fine = fbm(rng, S, S, beta=0.8)
    pn = fbm(rng, S, S, beta=2.4)
    vn = fbm(rng, S, S, beta=2.0)
    val = np.clip(0.5 + 0.15 * base + 0.05 * fine, 0.0, 1.0)
    col = ramp(val, [(0.0, (90, 70, 40)), (0.5, (142, 112, 64)), (1.0, (190, 158, 100))])
    col = blend(col, np.array([74, 62, 38]) / 255.0, 0.75 * np_smooth(0.5, 1.6, pn + 0.25 * fine))
    col = blend(col, np.array([84, 116, 92]) / 255.0, 0.55 * np_smooth(1.2, 2.0, vn + 0.3 * fine))
    return col


def tex_sand(rng):
    S = 256
    lo = fbm(rng, S, S, beta=2.2)
    mid = fbm(rng, S, S, beta=1.2)
    hi = fbm(rng, S, S, beta=0.2)
    val = np.clip(0.52 + 0.08 * lo + 0.07 * mid + 0.09 * hi, 0.0, 1.0)
    col = ramp(val, [(0.0, (136, 108, 72)), (0.5, (188, 160, 118)), (1.0, (224, 204, 166))])
    return np.where((hi > 2.2)[..., None], col * 0.72, col)


def tex_coinpile(rng):
    """Painted pile of coins: fills the gaps between the modelled coins of the heap."""
    S = 256
    col = np.empty((S, S, 3))
    col[:] = np.array([92, 58, 12]) / 255.0
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float64)
    for _ in range(170):
        cx, cy = rng.uniform(0, S, 2)
        r = rng.uniform(19.0, 23.0)
        asp = rng.uniform(0.45, 1.0)
        ang = rng.uniform(0.0, np.pi)
        tone = rng.uniform(0.80, 1.06)
        dx = (xx - cx + S / 2) % S - S / 2
        dy = (yy - cy + S / 2) % S - S / 2
        ca, sa = cos(ang), sin(ang)
        ex = (dx * ca + dy * sa) / r
        ey = (-dx * sa + dy * ca) / (r * asp)
        dd = np.sqrt(ex * ex + ey * ey)
        face = np.array([226, 164, 38]) / 255.0 * tone
        rim = np.array([255, 212, 92]) / 255.0 * tone
        edge = np.array([118, 74, 14]) / 255.0
        c = np.where((dd > 0.74)[..., None], rim, face)
        c = np.where((dd > 0.92)[..., None], edge, c)
        c = c * (1.0 + 0.10 * (0.6 * ex - 0.8 * ey))[..., None]
        m = dd <= 1.0
        col[m] = c[m]
    return col


PALETTE = [
    ((66, 0, 14), (204, 18, 46), (250, 100, 116)),      # P_RED
    ((0, 48, 16), (20, 158, 50), (124, 234, 132)),      # P_GREEN
    ((8, 14, 84), (30, 70, 206), (124, 168, 250)),      # P_BLUE
    ((66, 0, 50), (202, 30, 142), (250, 134, 208)),     # P_MAGENTA
    ((118, 68, 8), (238, 174, 40), (255, 228, 124)),    # P_GOLD
    ((30, 44, 14), (84, 106, 40), (138, 154, 62)),      # P_ALGAE
    ((58, 48, 42), (182, 170, 152), (232, 224, 208)),   # P_BARN
    ((60, 48, 30), (160, 134, 92), (228, 208, 160)),    # P_ANTIQUE (goblets)
]


def tex_palette():
    S = 64
    rh = S // PAL_ROWS
    arr = np.zeros((S, S, 3))
    u = (np.arange(S) + 0.5) / S
    for r, (c0, c1, c2) in enumerate(PALETTE):
        for ch in range(3):
            arr[r * rh:(r + 1) * rh, :, ch] = np.interp(u, [0.0, 0.5, 1.0], [c0[ch], c1[ch], c2[ch]]) / 255.0
    return arr


def png_encode(arr):
    """Tiny deterministic PNG writer (8-bit RGB).  arr = [row from bottom, column, rgb] 0..1."""
    a = (np.clip(arr[::-1], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w = a.shape[:2]
    flat = a.reshape(h, w * 3)
    cands = []
    for ftype in (0, 1, 2):                      # PNG row filters: none / sub / up
        raw = np.zeros((h, w * 3 + 1), dtype=np.uint8)
        raw[:, 0] = ftype
        raw[:, 1:] = flat
        if ftype == 1:
            raw[:, 4:] = flat[:, 3:] - flat[:, :-3]
        elif ftype == 2:
            raw[1:, 1:] = flat[1:] - flat[:-1]
        cands.append(zlib.compress(raw.tobytes(), 9))
    best = min(cands, key=len)

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', best) + chunk(b'IEND', b''))


def make_image(name, arr):
    """Image datablock backed by an in-memory (packed) PNG -> gets embedded in the .glb as is."""
    data = png_encode(arr)
    h, w = arr.shape[:2]
    img = bpy.data.images.new(name, width=w, height=h, alpha=False)
    img.pack(data=data, data_len=len(data))
    img.source = 'FILE'
    if DEBUG_DIR:
        with open(os.path.join(DEBUG_DIR, name + ".png"), 'wb') as f:
            f.write(data)
    return img


def make_textures():
    rng = np.random.default_rng(SEED)
    return {
        'wood': make_image("tex_wood", tex_wood(rng)),
        'iron': make_image("tex_iron", tex_iron(rng)),
        'brass': make_image("tex_brass", tex_brass(rng)),
        'sand': make_image("tex_sand", tex_sand(rng)),
        'pile': make_image("tex_coinpile", tex_coinpile(rng)),
        'palette': make_image("tex_palette", tex_palette()),
    }


def make_material(name, color=(0.8, 0.8, 0.8, 1.0), metallic=0.0, roughness=0.5, image=None, emission=0.0):
    """Plain Principled BSDF (base colour factor or texture, metallic, roughness, optional
    emission from the same texture) -- everything maps 1:1 onto glTF PBR."""
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled')
    bsdf.inputs['Base Color'].default_value = color
    bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = roughness
    if image is not None:
        tex = nt.nodes.new('ShaderNodeTexImage')
        tex.image = image
        tex.interpolation = 'Linear'
        tex.extension = 'REPEAT'
        tex.location = (-360, 300)
        nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
        if emission > 0.0:
            nt.links.new(tex.outputs['Color'], bsdf.inputs['Emission Color'])
            bsdf.inputs['Emission Strength'].default_value = emission
    mat.use_backface_culling = True       # -> glTF doubleSided = false
    mat.diffuse_color = color
    return mat


def make_materials(img):
    return {
        'wood': make_material("Wood", roughness=0.86, image=img['wood']),
        'iron': make_material("Iron", metallic=0.55, roughness=0.58, image=img['iron']),
        'brass': make_material("Brass", metallic=0.65, roughness=0.42, image=img['brass']),
        'gold': make_material("Gold", metallic=0.75, roughness=0.30, image=img['palette']),
        'pile': make_material("CoinPile", metallic=0.55, roughness=0.45, image=img['pile']),
        'gems': make_material("Gems", metallic=0.0, roughness=0.08, image=img['palette'], emission=0.22),
        'pearl': make_material("Pearl", color=rgb(244, 232, 216), metallic=0.0, roughness=0.26),
        'algae': make_material("Algae", roughness=0.72, image=img['palette']),
        'barnacle': make_material("Barnacle", roughness=0.92, image=img['palette']),
        'sand': make_material("Sand", roughness=0.95, image=img['sand']),
        'dark': make_material("Dark", color=rgb(16, 14, 13), roughness=0.9),
    }


# ----------------------------------------------------------------------------------------------
#  Reusable chest pieces
# ----------------------------------------------------------------------------------------------
def planks(surf, a0, a1, s_edges, rng, row_fn, nseg=5, sub=0, c=0.009, jit_seam=0.004, jit_face=0.0022):
    """Boards running along `a` on a surface, separated by V-grooves at s_edges.  Slight random
    waviness keeps them from looking machine made.  UVs pick one strip of the wood texture per
    board (u along the grain with a random offset)."""
    nP = len(s_edges) - 1
    A = [lerp(a0, a1, i / nseg) for i in range(nseg + 1)]
    seam = []
    for k in range(nP + 1):
        if k == 0 or k == nP:
            seam.append([s_edges[k]] * (nseg + 1))
        else:
            seam.append([s_edges[k] + rng.uniform(-jit_seam, jit_seam) for _ in A])
    ts = [0.0, 0.085] + [0.085 + 0.83 * (m + 1) / (sub + 1) for m in range(sub)] + [0.915, 1.0]
    out = Part()
    for k in range(nP):
        base = rng.uniform(-jit_face, jit_face)
        off = [base + rng.uniform(-jit_face, jit_face) * 0.6 for _ in A]
        tilt = rng.uniform(-0.0015, 0.0015)
        secs = []
        for i, a in enumerate(A):
            s0, s1 = seam[k][i], seam[k + 1][i]
            sec = [surf(a, s0, -c), surf(a, s0 + c, off[i] - tilt)]
            for m in range(sub):
                f = (m + 1) / (sub + 1)
                sec.append(surf(a, lerp(s0 + c, s1 - c, f), off[i] + tilt * (2 * f - 1)))
            sec += [surf(a, s1 - c, off[i] + tilt), surf(a, s1, -c)]
            secs.append(sec)
        row = row_fn(k)
        uo = rng.random()
        su = [uo + (a - a0) for a in A]
        pv = [(row + 0.03 + 0.94 * t) / WOOD_ROWS for t in ts]
        out.merge(loft(secs, uv=lambda i, j, su=su, pv=pv: (su[i], pv[j])))
    return out


def rect_ring(profile, hw, hd, cy=0.0):
    """Sweep an (offset, z) profile around a rectangle with mitred corners (iron frames)."""
    secs = [[V((sx * (hw + o), cy + sy * (hd + o), z)) for (o, z) in profile]
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return loft(secs, closed_path=True)


def corner_L(sx, sy, leg, o, ti, z0, z1, ch=0.004, k=0.005, cy=0.0):
    """L-shaped plate wrapped round a vertical corner (corner bands and brass brackets)."""
    pq = [(-o + k, -o), (leg, -o), (leg, ti), (ti, ti), (ti, leg), (-o, leg), (-o, -o + k)]
    outline = [(sx * (W / 2 - p), cy + sy * (D / 2 - q)) for p, q in pq]
    return prism(outline, z0, z1, chamfer=ch).orient()


def rivet_part(r, segs=8, rings=2):
    if rings >= 2:
        prof = [(1.0, -0.12), (0.86, 0.36), (0.50, 0.64), (0.0, 0.74)]
    else:
        prof = [(1.0, -0.12), (0.72, 0.46), (0.0, 0.70)]
    return lathe([(a * r, b * r) for a, b in prof], segs).orient(inside=V((0.0, 0.0, -r)))


def add_rivets(B, mat, surf, pts, r, d, rng, segs=8, rings=2):
    for (a, s) in pts:
        part = rivet_part(r, segs, rings).planar_uv(IRON_UV, (rng.random(), rng.random()))
        part.xf(frame(surf(a, s, d), surf_normal(surf, a, s, d)) @ Matrix.Rotation(rng.uniform(0, pi), 4, 'Z'))
        B.add(part, mat)


def plate_on(surf, a, s, outline, d0, d1, chamfer):
    """Prism (outline in surface coordinates around (a, s)) standing from d0 to d1 off a surface."""
    return prism(outline, d0, d1, chamfer=chamfer).xf(frame(surf(a, s, 0.0), surf_normal(surf, a, s))).orient()


def cylinder_x(center, radius, length, segs=10, ch=0.003):
    prof = [(0.0, -length / 2), (radius - ch, -length / 2), (radius, -length / 2 + ch),
            (radius, length / 2 - ch), (radius - ch, length / 2), (0.0, length / 2)]
    return lathe(prof, segs).xf(Matrix.Translation(V(center)) @ Matrix.Rotation(pi / 2, 4, 'Y')).orient()


# ---- algae & barnacles -----------------------------------------------------------------------
def ribbon(surf, pts, widths, base, lift=0.010, shade=(0.28, 0.72), sink=0.004):
    """Puffy strip lying on a surface: edges sunk slightly into it, centre line raised."""
    n = len(pts)
    wmax = max(widths)
    secs = []
    for i in range(n):
        a, s = pts[i]
        a0, s0 = pts[max(i - 1, 0)]
        a1, s1 = pts[min(i + 1, n - 1)]
        ta, ts = a1 - a0, s1 - s0
        ln = hypot(ta, ts) or 1.0
        pa, ps = -ts / ln, ta / ln
        hw = widths[i] / 2
        b = base[i] if isinstance(base, (list, tuple)) else base
        secs.append([surf(a - pa * hw, s - ps * hw, b - sink),
                     surf(a, s, b + lift * (0.14 + 0.86 * widths[i] / wmax)),
                     surf(a + pa * hw, s + ps * hw, b - sink)])

    def uv(i, j):
        return pal_uv(P_ALGAE, lerp(shade[0], shade[1], i / (n - 1)) + (0.14 if j == 1 else -0.08))

    part = loft(secs, uv=uv, cap_start=True, cap_end=True)   # ends closed: no see-through from behind
    am, sm = pts[n // 2]
    return part.orient(inside=surf(am, sm, -1.0))


def seaweed(surf, a0, s0, blades, base, sdir=1.0):
    """A few wavy, pointed blades fanning out of one root."""
    parts = []
    for (length, lean, amp, phase, width) in blades:
        n = 8
        pts, ws = [], []
        for i in range(n):
            t = i / (n - 1)
            pts.append((a0 + lean * t + amp * sin(phase + 2.6 * pi * t) * (0.25 + 0.75 * t), s0 + sdir * length * t))
            ws.append(width * (0.55 + 0.45 * sin(pi * min(1.0, t * 1.7))) * (1.0 - t ** 2.5) + 0.004)
        parts.append(ribbon(surf, pts, ws, base, lift=0.011))
    return parts


def step_base(s_edge, hi, lo=0.0, run=0.018):
    """Offset profile for slime running off an iron frame (proud by `hi`) down onto the wood."""
    def f(s):
        return hi if s >= s_edge else lerp(hi, lo, min(1.0, (s_edge - s) / run))
    return f


def drip(surf, a0, s_top, length, width, base_fn, drift=0.0):
    prof = [(0.0, 0.50), (0.10, 0.92), (0.24, 0.78), (0.44, 0.52), (0.68, 0.42), (0.86, 0.60), (0.95, 0.52), (1.0, 0.22)]
    pts = [(a0 + drift * t, s_top - length * t) for t, w in prof]
    return ribbon(surf, pts, [width * w for t, w in prof], [base_fn(s) for (a, s) in pts],
                  lift=0.011, shade=(0.55, 0.30))


def barnacle_part(r, h, rng):
    prof = [(1.07, -0.50), (0.86, 0.34), (0.56, 0.84), (0.44, 1.0), (0.33, 0.90), (0.27, 0.50), (0.0, 0.44)]
    shade = [0.30, 0.58, 0.80, 0.92, 0.55, 0.16, 0.05]
    ph = rng.uniform(0.0, pi)
    part = lathe([(a * r, b * h) for a, b in prof], 12, phase=ph,          # 12 segments -> six fluted plates
                 ridge=lambda j, k: (1.0 + (0.10 if j % 2 else -0.08)) if k <= 1 else (1.0 + (0.04 if j % 2 else -0.04)),
                 shade=shade, row=P_BARN)
    return part.orient(inside=V((0.0, 0.0, -r)))


def add_barnacles(B, mat, surf, items, rng, d=0.0):
    for (a, s, r, h) in items:
        n = surf_normal(surf, a, s)
        tilt = V((rng.uniform(-0.14, 0.14), rng.uniform(-0.14, 0.14), rng.uniform(-0.14, 0.14)))
        B.add(barnacle_part(r, h, rng).xf(frame(surf(a, s, d), (n + tilt).normalized())), mat)


# ----------------------------------------------------------------------------------------------
#  Chest body
# ----------------------------------------------------------------------------------------------
def build_body(M):
    rng = random.Random(SEED + 1)
    B = Builder("ChestBody")
    wood, iron, brass, algae = M['wood'], M['iron'], M['brass'], M['algae']
    centre = V((0.0, 0.0, Z0 + H / 2))

    def rnd2():
        return (rng.random(), rng.random())

    # --- plank walls (outer skins) ------------------------------------------------------------
    z_edges = [Z0 + H * k / 4 for k in range(5)]
    z_edges[-1] = ZT - 0.008                                 # stay below the top face of the rim frame

    def row_fn(k):
        return 4 if k == 0 else rng.choice((0, 1, 2, 3))

    for surf, length in ((surf_front, W), (surf_back, W), (surf_right, D), (surf_left, D)):
        B.add(planks(surf, -length / 2, length / 2, z_edges, rng, row_fn).orient(inside=centre), wood)

    # --- interior (dark planks), floor and underside ---------------------------------------------
    xi, yi = W / 2 - T, D / 2 - T
    zf, zt = Z0 + 0.035, ZT - 0.006

    def quad(p0, p1, p2, p3, row, ulen):
        u0 = rng.random()
        v0, v1 = (row + 0.05) / WOOD_ROWS, (row + 0.95) / WOOD_ROWS
        return Part([V(p0), V(p1), V(p2), V(p3)], [(0, 1, 2, 3)], [[(u0, v0), (u0 + ulen, v0), (u0 + ulen, v1), (u0, v1)]])

    inner = Part()
    inner.merge(quad((-xi, -yi, zf), (xi, -yi, zf), (xi, -yi, zt), (-xi, -yi, zt), 5, 2 * xi))
    inner.merge(quad((xi, yi, zf), (-xi, yi, zf), (-xi, yi, zt), (xi, yi, zt), 6, 2 * xi))
    inner.merge(quad((xi, -yi, zf), (xi, yi, zf), (xi, yi, zt), (xi, -yi, zt), 7, 2 * yi))
    inner.merge(quad((-xi, yi, zf), (-xi, -yi, zf), (-xi, -yi, zt), (-xi, yi, zt), 5, 2 * yi))
    inner.merge(quad((-xi, -yi, zf), (xi, -yi, zf), (xi, yi, zf), (-xi, yi, zf), 6, 2 * xi))
    B.add(inner.orient_each(centre, flip=True), wood)
    B.add(quad((-W / 2, -D / 2, Z0), (W / 2, -D / 2, Z0), (W / 2, D / 2, Z0), (-W / 2, D / 2, Z0), 7, W)
          .orient_each(centre), wood)

    # --- iron frames round the rim and the base ---------------------------------------------------
    ch = 0.004
    top_prof = [(-T - 0.005, ZT - 0.024), (-T - 0.005, ZT - 0.007), (-T - 0.001, ZT - 0.003),
                (FR - ch, ZT - 0.003), (FR, ZT - 0.003 - ch), (FR, ZT - 0.072 + ch), (FR - ch, ZT - 0.072),
                (-0.004, ZT - 0.072)]
    B.add(rect_ring(top_prof, W / 2, D / 2).box_uv(IRON_UV, rnd2()).orient(inside=V((0, 0, ZT - 0.25))), iron)
    bot_prof = [(-0.004, Z0 + 0.070), (FR - ch, Z0 + 0.070), (FR, Z0 + 0.070 - ch), (FR, Z0 + ch),
                (FR - ch, Z0), (-0.004, Z0)]
    B.add(rect_ring(bot_prof, W / 2, D / 2).box_uv(IRON_UV, rnd2()).orient(inside=V((0, 0, Z0 + 0.035))), iron)

    # --- iron corner bands + brass corner brackets --------------------------------------------------
    for sx in (-1, 1):
        for sy in (-1, 1):
            B.add(corner_L(sx, sy, 0.078, 0.010, 0.006, Z0 + 0.066, ZT - 0.068, ch=0.003).box_uv(IRON_UV, rnd2()), iron)
            B.add(corner_L(sx, sy, 0.118, 0.018, T + 0.007, ZT - 0.105, ZT, ch=0.004).box_uv(BRASS_UV, rnd2()), brass)
            B.add(corner_L(sx, sy, 0.118, 0.018, 0.008, Z0 - 0.004, Z0 + 0.105, ch=0.004).box_uv(BRASS_UV, rnd2()), brass)

    # --- brass straps, lock plate, staple ---------------------------------------------------------------
    strap_h = (ZT - 0.001) - (Z0 + 0.002)
    for surf in (surf_front, surf_back):
        for x in (-XS, XS):
            B.add(plate_on(surf, x, Z0 + 0.002 + strap_h / 2, rect_outline(0.09, strap_h), -0.004, 0.019, 0.004)
                  .box_uv(BRASS_UV, rnd2()), brass)
    plate_w, plate_h = 0.165, 0.185
    plate_c = ZT - 0.005 - plate_h / 2
    outline = (arc2d(plate_w / 2 - 0.02, -plate_h / 2 + 0.02, 0.02, -pi / 2, 0, 3)
               + arc2d(plate_w / 2 - 0.02, plate_h / 2 - 0.02, 0.02, 0, pi / 2, 3)
               + arc2d(-plate_w / 2 + 0.02, plate_h / 2 - 0.02, 0.02, pi / 2, pi, 3)
               + arc2d(-plate_w / 2 + 0.02, -plate_h / 2 + 0.02, 0.02, pi, 1.5 * pi, 3))
    B.add(plate_on(surf_front, 0.0, plate_c, outline, -0.004, 0.018, 0.004).box_uv(BRASS_UV, rnd2()), brass)

    yp, zs, rs = STAPLE_Y, STAPLE_Z, STAPLE_R
    leg = STAPLE_LEG
    path = [V((0, yp + 0.008, zs + rs)), V((0, yp - leg, zs + rs))]
    for k in range(1, 9):
        b = pi / 2 - pi * k / 9
        path.append(V((0, yp - leg - rs * cos(b), zs + rs * sin(b))))
    path += [V((0, yp - leg, zs - rs)), V((0, yp + 0.008, zs - rs))]
    B.add(tube(path, STAPLE_T, segs=8, cap=True, normal0=V((1, 0, 0))).orient().box_uv(IRON_UV, rnd2()), iron)

    # --- side handle brackets (the rings are separate objects) --------------------------------------------
    for sx, surf in ((1, surf_right), (-1, surf_left)):
        B.add(plate_on(surf, 0.0, HANDLE_Z, rect_outline(0.125, 0.078, corner=0.008), -0.004, 0.012, 0.004)
              .box_uv(IRON_UV, rnd2()), iron)
        sleeve = cylinder_x((0, 0, 0), 0.027, 0.066, segs=10)
        sleeve.xf(Matrix.Translation(V((sx * (W / 2 + 0.019), 0.0, HANDLE_Z))) @ Matrix.Rotation(pi / 2, 4, 'Z'))
        B.add(sleeve.orient().box_uv(IRON_UV, rnd2()), iron)
        add_rivets(B, iron, surf, [(a, HANDLE_Z + b) for a in (-0.047, 0.047) for b in (-0.024, 0.024)],
                   0.0085, 0.012, rng, segs=6, rings=1)

    # --- hinge barrels on the back (centred on the lid's pivot axis) ----------------------------------------
    for x in (-XS, XS):
        B.add(cylinder_x((x, HINGE.y, HINGE.z), 0.018, 0.105, segs=10).box_uv(IRON_UV, rnd2()), iron)
    # full-width hinge pin: sits exactly on the pivot, so it closes the slot between lid and body
    # at the back for every lid angle
    B.add(cylinder_x((0.0, HINGE.y, HINGE.z), 0.014, W + 0.020, segs=8).box_uv(IRON_UV, rnd2()), iron)

    # --- rivets --------------------------------------------------------------------------------------------
    zc = [Z0 + H * f for f in (0.30, 0.50, 0.70)]
    for sx in (-1, 1):
        add_rivets(B, iron, surf_front, [(sx * (W / 2 - 0.039), z) for z in zc], 0.017, 0.010, rng)
        add_rivets(B, iron, surf_back, [(sx * (W / 2 - 0.039), z) for z in zc], 0.017, 0.010, rng)
    for sy in (-1, 1):
        add_rivets(B, iron, surf_right, [(sy * (D / 2 - 0.039), z) for z in zc], 0.017, 0.010, rng)
        add_rivets(B, iron, surf_left, [(sy * (D / 2 - 0.039), z) for z in zc], 0.017, 0.010, rng)
    zb = (ZT - 0.052, Z0 + 0.054)
    for sx in (-1, 1):
        add_rivets(B, iron, surf_front, [(sx * (W / 2 - 0.056), z) for z in zb], 0.020, 0.018, rng)
        add_rivets(B, iron, surf_back, [(sx * (W / 2 - 0.056), z) for z in zb], 0.020, 0.018, rng)
    for sy in (-1, 1):
        add_rivets(B, iron, surf_right, [(sy * (D / 2 - 0.056), z) for z in zb], 0.020, 0.018, rng)
        add_rivets(B, iron, surf_left, [(sy * (D / 2 - 0.056), z) for z in zb], 0.020, 0.018, rng)
    zstrap = [Z0 + 0.036, Z0 + 0.173, Z0 + 0.310, Z0 + 0.447, ZT - 0.036]
    for surf in (surf_front, surf_back):
        add_rivets(B, iron, surf, [(x, z) for x in (-XS, XS) for z in zstrap], 0.0155, 0.019, rng)
        add_rivets(B, iron, surf, [(x, Z0 + 0.036) for x in (-0.335, -0.11, 0.11, 0.335)], 0.013, FR, rng, rings=1)
    add_rivets(B, iron, surf_back, [(x, ZT - 0.037) for x in (-0.335, -0.11, 0.11, 0.335)], 0.013, FR, rng, rings=1)
    add_rivets(B, iron, surf_front, [(-0.335, ZT - 0.037), (0.125, ZT - 0.037), (-0.125, ZT - 0.037)], 0.013, FR, rng, rings=1)
    for surf in (surf_right, surf_left):
        add_rivets(B, iron, surf, [(y, z) for y in (-0.115, 0.115) for z in (Z0 + 0.036, ZT - 0.037)], 0.013, FR, rng, rings=1)
    add_rivets(B, iron, surf_front, [(sx * 0.060, plate_c + sz * 0.072) for sx in (-1, 1) for sz in (-1, 1)],
               0.0085, 0.018, rng, segs=6, rings=1)

    # --- algae -----------------------------------------------------------------------------------------------
    wd = 0.004                                               # nominal offset of the wavy wood surface
    for p in seaweed(surf_front, -0.345, Z0 + 0.062, [(0.215, -0.020, 0.016, 0.0, 0.034), (0.150, 0.045, 0.013, 1.4, 0.030),
                                                      (0.105, -0.050, 0.010, 2.3, 0.026), (0.070, 0.016, 0.008, 0.7, 0.022)], wd):
        B.add(p, algae)
    fb = step_base(ZT - 0.072, FR + 0.003, wd)
    for (da, ln, wdt, dr) in ((-0.030, 0.17, 0.036, -0.006), (0.004, 0.255, 0.040, 0.004), (0.034, 0.105, 0.032, 0.006)):
        B.add(drip(surf_front, 0.338 + da, ZT - 0.034, ln, wdt, fb, dr), algae)
    B.add(ribbon(surf_front, [(0.268, ZT - 0.034), (0.288, ZT - 0.037), (0.315, ZT - 0.032), (0.345, ZT - 0.036), (0.374, ZT - 0.032),
                              (0.392, ZT - 0.035)],
                 [0.008, 0.028, 0.040, 0.042, 0.030, 0.008], FR + 0.003, lift=0.013, shade=(0.5, 0.5)), algae)
    for (da, ln, wdt, dr) in ((-0.026, 0.12, 0.032, -0.004), (0.006, 0.28, 0.040, 0.006), (0.036, 0.18, 0.034, 0.0)):
        B.add(drip(surf_right, -0.175 + da, ZT - 0.034, ln, wdt, fb, dr), algae)
    B.add(ribbon(surf_right, [(-0.252, ZT - 0.035), (-0.232, ZT - 0.033), (-0.200, ZT - 0.037), (-0.165, ZT - 0.032), (-0.130, ZT - 0.036),
                              (-0.110, ZT - 0.034)],
                 [0.008, 0.028, 0.042, 0.040, 0.028, 0.008], FR + 0.003, lift=0.013, shade=(0.5, 0.5)), algae)
    for p in seaweed(surf_left, 0.16, Z0 + 0.062, [(0.19, 0.02, 0.014, 0.4, 0.032), (0.12, -0.045, 0.011, 1.9, 0.028)], wd):
        B.add(p, algae)
    for p in seaweed(surf_back, 0.33, Z0 + 0.062, [(0.20, -0.02, 0.015, 1.0, 0.034), (0.13, 0.04, 0.011, 2.6, 0.028),
                                                   (0.09, -0.05, 0.010, 0.2, 0.024)], wd):
        B.add(p, algae)

    # --- barnacles ---------------------------------------------------------------------------------------------
    add_barnacles(B, M['barnacle'], surf_front, [(-0.392, ZT - 0.198, 0.027, 0.026), (-0.356, ZT - 0.224, 0.023, 0.022),
                                                 (-0.388, ZT - 0.250, 0.025, 0.024)], rng, d=0.002)
    add_barnacles(B, M['barnacle'], surf_right, [(0.17, Z0 + 0.20, 0.026, 0.024), (0.205, Z0 + 0.175, 0.021, 0.02)], rng, d=0.002)
    add_barnacles(B, M['barnacle'], surf_back, [(-0.05, ZT - 0.20, 0.026, 0.024), (-0.085, ZT - 0.225, 0.022, 0.02)], rng, d=0.002)
    return B


# staple (on the front lock plate) and things that depend on it
STAPLE_Y = -D / 2 - 0.018        # outer face of the brass lock plate
STAPLE_Z = ZT - 0.092
STAPLE_R = 0.040                 # centre-line radius of the loop
STAPLE_T = 0.0125                # its tube radius
STAPLE_LEG = 0.013               # straight run before the loop (room for the hasp behind the shackle)
SHACKLE_T = 0.0135
PADLOCK_POS = V((0.0, STAPLE_Y - 0.026, STAPLE_Z - 0.005))
HANDLE_Z = ZT - 0.150
HANDLE_X = W / 2 + 0.022


# ----------------------------------------------------------------------------------------------
#  Lid (modelled closed, in lid-local space: origin on the hinge axis)
# ----------------------------------------------------------------------------------------------
def d_halfwidth(z, rad):
    if z <= SK:
        return rad
    return sqrt(max(rad * rad - (z - SK) ** 2, 0.0))


def d_boundary(za, zb, rad, step=radians(11.0)):
    """Right-hand boundary of the D-shaped lid end between heights za..zb as (y, z) points."""
    pts = [(d_halfwidth(za, rad), za)]
    if za < SK < zb:
        pts.append((rad, SK))
    pa = asin(min(1.0, max(0.0, (za - SK) / rad)))
    pb = asin(min(1.0, max(0.0, (zb - SK) / rad)))
    if pb > pa:
        n = max(1, int(ceil((pb - pa) / step)))
        for k in range(1, n):
            p = lerp(pa, pb, k / n)
            pts.append((rad * cos(p), SK + rad * sin(p)))
    pts.append((d_halfwidth(zb, rad), zb))
    return pts


def d_outline(za, zb, rad):
    right = d_boundary(za, zb, rad)
    left = [(-y, z) for (y, z) in reversed(right)]
    left = left[1:-1] if right[-1][0] < 1e-6 else left[:-1]
    return [(-right[0][0], right[0][1])] + right + left


def lid_endcap(sx, rng):
    """Outer planked face of one D-shaped lid end."""
    c = 0.008
    rad = R - 0.004
    zl = [0.0, 0.128, 0.256, SK + rad]
    out = Part()
    for k in range(3):
        za, zb = zl[k], zl[k + 1]
        za2 = za + (c if k > 0 else 0.0)
        zb2 = zb - (c if k < 2 else 0.0)
        dk = rng.uniform(-0.002, 0.002)
        row = rng.choice((0, 1, 2, 3))
        uo = rng.random()

        def uv(y, z, za=za, zb=zb, row=row, uo=uo):
            return (uo + y + R, (row + 0.03 + 0.94 * (z - za) / (zb - za)) / WOOD_ROWS)

        ol = d_outline(za2, zb2, rad)
        out.merge(Part([V((sx * (W / 2 + dk), LYC + y, z)) for y, z in ol], [tuple(range(len(ol)))],
                       [[uv(y, z) for y, z in ol]]))
        if k > 0:      # lower chamfer down into the groove
            q = [(-d_halfwidth(za, rad), za, -c), (d_halfwidth(za, rad), za, -c),
                 (d_halfwidth(za2, rad), za2, dk), (-d_halfwidth(za2, rad), za2, dk)]
            out.merge(Part([V((sx * (W / 2 + d), LYC + y, z)) for y, z, d in q], [(0, 1, 2, 3)],
                           [[uv(y, z) for y, z, d in q]]))
        if k < 2:      # upper chamfer
            q = [(-d_halfwidth(zb2, rad), zb2, dk), (d_halfwidth(zb2, rad), zb2, dk),
                 (d_halfwidth(zb, rad), zb, -c), (-d_halfwidth(zb, rad), zb, -c)]
            out.merge(Part([V((sx * (W / 2 + d), LYC + y, z)) for y, z, d in q], [(0, 1, 2, 3)],
                           [[uv(y, z) for y, z, d in q]]))
    return out.orient_each(V((0.0, LYC, 0.15)))


def plate_with_hole(outer, hole, y_front, y_back):
    """Flat plate in the XZ plane (lid-local) with a through hole -- the hasp tongue."""
    pts = outer + hole
    n, no, nh = len(pts), len(outer), len(hole)
    tris = mu_geo.tessellate_polygon([[V((x, z, 0.0)) for x, z in outer], [V((x, z, 0.0)) for x, z in hole]])
    vf = [V((x, y_front, z)) for x, z in pts]
    vb = [V((x, y_back, z)) for x, z in pts]
    part = Part(vf, [tuple(t) for t in tris]).orient_each_dir((0, -1, 0))
    part.merge(Part(vb, [tuple(t) for t in tris]).orient_each_dir((0, 1, 0)))
    wall_o = Part(vf[:no] + vb[:no], [(i, (i + 1) % no, no + (i + 1) % no, no + i) for i in range(no)])
    part.merge(wall_o.orient())
    wall_h = Part(vf[no:] + vb[no:], [(i, (i + 1) % nh, nh + (i + 1) % nh, nh + i) for i in range(nh)])
    part.merge(wall_h.orient(flip=True))
    return part


def build_lid(M):
    rng = random.Random(SEED + 2)
    B = Builder("Lid")
    wood, iron, brass, algae = M['wood'], M['iron'], M['brass'], M['algae']
    axis = V((0.0, LYC, SK))
    L = pi * R

    def rnd2():
        return (rng.random(), rng.random())

    # --- dome staves -----------------------------------------------------------------------------
    B.add(planks(surf_lid, -W / 2, W / 2, [L * k / 7 for k in range(8)], rng,
                 lambda k: rng.choice((0, 1, 2, 3, 3)), nseg=5, sub=1).orient(inside=axis), wood)

    # --- inside of the shell (dark planks) -----------------------------------------------------------
    ri = R - TL
    prof = [(LYF + TL, 0.0), (LYF + TL, SK)] + [(LYC - ri * cos(pi * k / 14), SK + ri * sin(pi * k / 14)) for k in range(1, 14)] \
        + [(LYB - TL, SK), (LYB - TL, 0.0)]
    tri = (0.0, 0.5, 1.0, 0.5)
    pv = [(5 + 0.04 + 0.92 * tri[(j + 3) % 4]) / WOOD_ROWS for j in range(len(prof))]
    xs = (-(W / 2 - TL), W / 2 - TL)
    uo = rng.random()
    B.add(loft([[V((x, y, z)) for y, z in prof] for x in xs], uv=lambda i, j: (uo + xs[i], pv[j]))
          .orient(inside=axis, flip=True), wood)

    # --- end caps -------------------------------------------------------------------------------------
    for sx in (-1, 1):
        B.add(lid_endcap(sx, rng), wood)
        uo = rng.random()
        inner = Part([V((sx * (W / 2 - TL), y, z)) for y, z in prof], [tuple(range(len(prof)))],
                     [[(uo + y - LYC, (6 + 0.06 + 0.88 * z / (SK + ri)) / WOOD_ROWS) for y, z in prof]])
        B.add(inner.orient_each_dir((-sx, 0, 0)), wood)

    # --- iron frame round the rim + arched bands on both ends ---------------------------------------------
    ch = 0.004
    fprof = [(-TL, 0.0), (FR - ch, 0.0), (FR, ch), (FR, 0.065 - ch), (FR - ch, 0.065), (-0.004, 0.065)]
    B.add(rect_ring(fprof, W / 2, D / 2, cy=LYC).box_uv(IRON_UV, rnd2()).orient(inside=V((0, LYC, 0.2))), iron)
    AO, wd_, we = 0.011, 0.075, 0.062
    aprof = [(-wd_, -0.004), (-wd_, AO - ch), (-wd_ + ch, AO), (AO - ch, AO), (AO, AO - ch), (AO, -we + ch),
             (AO - ch, -we), (-0.004, -we)]
    pvl = [0.0]
    for j in range(1, len(aprof)):
        pvl.append(pvl[-1] + hypot(aprof[j][0] - aprof[j - 1][0], aprof[j][1] - aprof[j - 1][1]))
    for sx in (-1, 1):
        n = 18
        secs = [[V((sx * (W / 2 + xo), LYC - (R + ro) * cos(pi * i / n), SK + (R + ro) * sin(pi * i / n)))
                 for (xo, ro) in aprof] for i in range(n + 1)]
        uo, vo = rnd2()
        B.add(loft(secs, uv=lambda i, j, uo=uo, vo=vo: (uo + L * i / n * IRON_UV, vo + pvl[j] * IRON_UV))
              .orient(inside=V((sx * (W / 2 - 0.045), LYC, SK + 0.10))), iron)

    # --- brass straps over the dome, with end plates --------------------------------------------------------
    so, sw, sc = 0.017, 0.090, 0.005
    S = [-SK + 0.001, -SK * 0.5, 0.0] + [L * k / 16 for k in range(1, 16)] + [L, L + SK * 0.5, L + SK - 0.001]
    for x0 in (-XS, XS):
        sp = [(x0 - sw / 2, -0.004), (x0 - sw / 2 + sc, so), (x0 + sw / 2 - sc, so), (x0 + sw / 2, -0.004)]
        uo, vo = rnd2()
        part = loft([[surf_lid(x, s, d) for (x, d) in sp] for s in S], cap_start=True, cap_end=True,
                    uv=lambda i, j, uo=uo, vo=vo, sp=sp: (uo + S[i] * BRASS_UV, vo + sp[j][0] * BRASS_UV))
        B.add(part.orient(inside=V((x0, LYC, SK))), brass)
        for s_mid in (-SK + 0.034, L + SK - 0.034):
            B.add(plate_on(surf_lid, x0, s_mid, rect_outline(0.116, 0.060, corner=0.007), 0.008, 0.023, 0.004)
                  .box_uv(BRASS_UV, rnd2()), brass)

    # --- brass corner brackets ---------------------------------------------------------------------------------
    for sx in (-1, 1):
        for sy in (-1, 1):
            B.add(corner_L(sx, sy, 0.118, 0.018, 0.008, 0.0005, 0.102, ch=0.004, cy=LYC).box_uv(BRASS_UV, rnd2()), brass)

    # --- hasp: brass leaf on the rim, barrel, iron tongue with keyhole slot --------------------------------------
    B.add(plate_on(surf_lid, 0.0, -SK + 0.034, rect_outline(0.172, 0.066, corner=0.009), 0.008, 0.024, 0.004)
          .box_uv(BRASS_UV, rnd2()), brass)
    B.add(cylinder_x((0.0, LYF - 0.026, 0.006), 0.012, 0.118, segs=10).box_uv(IRON_UV, rnd2()), iron)
    outer = [(-0.045, 0.008), (-0.040, -0.150)] + arc2d(0.0, -0.150, 0.040, pi, 2 * pi, 8)[1:-1] + [(0.040, -0.150), (0.045, 0.008)]
    # keyhole slot: sized so the staple on the body passes through it when the lid is shut
    kc, kr, khw = -0.052, 0.020, 0.014
    al = asin(khw / kr)
    hole = arc2d(0.0, kc, kr, -pi / 2 + al, 1.5 * pi - al, 11) + [(-khw, -0.149), (-khw + 0.005, -0.155), (khw - 0.005, -0.155), (khw, -0.149)]
    B.add(plate_with_hole(outer, hole, LYF - 0.0295, LYF - 0.0225).box_uv(IRON_UV, rnd2()), iron)

    # --- rivets ----------------------------------------------------------------------------------------------------
    for sx in (-1, 1):
        rr = R - 0.027
        add_rivets(B, iron, surf_lid_end(sx), [(-rr * cos(radians(a)), SK + rr * sin(radians(a))) for a in (15, 45, 75, 105, 135, 165)],
                   0.015, AO, rng)
        add_rivets(B, iron, surf_lid, [(sx * (W / 2 - 0.036), R * radians(a)) for a in (30, 60, 90, 120, 150)], 0.015, AO, rng)
        add_rivets(B, iron, surf_lid, [(sx * (W / 2 - 0.056), s) for s in (-SK + 0.050, L + SK - 0.050)], 0.020, 0.018, rng)
        add_rivets(B, iron, surf_lid_end(sx), [(sy * (D / 2 - 0.056), 0.050) for sy in (-1, 1)], 0.020, 0.018, rng)
        add_rivets(B, iron, surf_lid_end(sx), [(sy * 0.115, 0.034) for sy in (-1, 1)], 0.013, FR, rng, rings=1)
    for x0 in (-XS, XS):
        add_rivets(B, iron, surf_lid, [(x0, R * radians(a)) for a in (22, 56, 90, 124, 158)], 0.0155, so, rng)
        add_rivets(B, iron, surf_lid, [(x0, s) for s in (-SK + 0.034, L + SK - 0.034)], 0.0155, 0.023, rng)
    add_rivets(B, iron, surf_lid, [(x, -SK + 0.034) for x in (-0.062, 0.062)], 0.012, 0.024, rng, rings=1)

    # --- algae + barnacles -----------------------------------------------------------------------------------------------
    wd = 0.004
    for p in seaweed(surf_lid, -0.345, 0.014, [(0.175, 0.020, 0.015, 0.3, 0.034), (0.125, -0.040, 0.012, 1.7, 0.030),
                                              (0.085, 0.055, 0.010, 2.9, 0.026)], wd):
        B.add(p, algae)
    for (da, ln, wdt, dr) in ((-0.026, 0.105, 0.032, -0.004), (0.004, 0.165, 0.038, 0.004), (0.032, 0.075, 0.030, 0.0)):
        B.add(drip(surf_lid, 0.348 + da, 0.208, ln, wdt, lambda s: wd, dr), algae)
    B.add(ribbon(surf_lid, [(0.284, 0.207), (0.302, 0.205), (0.330, 0.211), (0.362, 0.206), (0.390, 0.210), (0.408, 0.208)],
                 [0.008, 0.026, 0.040, 0.040, 0.028, 0.008], wd, lift=0.013, shade=(0.5, 0.5)), algae)
    for p in seaweed(surf_lid_end(1), 0.105, 0.066, [(0.150, -0.030, 0.014, 0.6, 0.034), (0.105, 0.035, 0.011, 2.0, 0.028),
                                                     (0.070, -0.075, 0.009, 1.2, 0.024)], 0.003):
        B.add(p, algae)
    for p in seaweed(surf_lid_end(-1), -0.09, 0.066, [(0.135, 0.030, 0.013, 1.1, 0.032), (0.090, -0.035, 0.010, 2.4, 0.026)], 0.003):
        B.add(p, algae)
    add_barnacles(B, M['barnacle'], surf_lid, [(0.336, R * radians(49), 0.034, 0.032), (0.388, R * radians(56), 0.027, 0.026),
                                               (0.350, R * radians(65), 0.025, 0.024)], rng, d=0.002)
    add_barnacles(B, M['barnacle'], surf_lid, [(-0.10, R * radians(128), 0.025, 0.023), (-0.065, R * radians(137), 0.02, 0.019)],
                  rng, d=0.002)
    return B


# ----------------------------------------------------------------------------------------------
#  Padlock and ring handles (own pivots)
# ----------------------------------------------------------------------------------------------
def build_padlock(M):
    rng = random.Random(SEED + 3)
    B = Builder("Padlock")
    rs, rt = 0.048, SHACKLE_T
    path = [V((-rs, 0, -0.135))] + [V((-rs * cos(pi * k / 10), 0, -rs + rs * sin(pi * k / 10))) for k in range(11)] + [V((rs, 0, -0.135))]
    B.add(tube(path, rt, segs=8, cap=True, normal0=V((0, 1, 0))).orient().box_uv(IRON_UV, (rng.random(), rng.random())), M['iron'])
    hw, zt, zm, rb = 0.085, -0.103, -0.180, 0.080
    outline = [(-hw + 0.013, zt), (hw - 0.013, zt), (hw, zt - 0.013), (hw, zm)] \
        + [(hw * cos(a), zm + rb * sin(a)) for a in (-pi * k / 10 for k in range(1, 10))] + [(-hw, zm), (-hw, zt - 0.013)]
    to_front = frame((0, 0, 0), (0, -1, 0))
    B.add(prism(outline, -0.028, 0.028, chamfer=0.009).xf(to_front).orient().box_uv(IRON_UV, (rng.random(), rng.random())), M['iron'])
    kc, kr = -0.172, 0.015
    al = asin(0.0065 / kr)
    key = arc2d(0.0, kc, kr, -pi / 2 + al, 1.5 * pi - al, 10) + [(-0.012, -0.224), (0.012, -0.224)]
    B.add(prism(key, 0.0275, 0.0302).xf(to_front).orient(), M['dark'])
    return B


def build_handle(name, M, seed):
    rng = random.Random(seed)
    B = Builder(name)
    Rm, rt = 0.085, 0.016
    path = [V((0.0, Rm * sin(2 * pi * k / 20), -Rm + Rm * cos(2 * pi * k / 20))) for k in range(20)]
    B.add(tube(path, rt, segs=8, closed=True, normal0=V((1, 0, 0))).orient().box_uv(IRON_UV, (rng.random(), rng.random())), M['iron'])
    return B


# ----------------------------------------------------------------------------------------------
#  Treasure
# ----------------------------------------------------------------------------------------------
XI, YI = W / 2 - T, D / 2 - T      # inner half extents of the body


def heap_h(x, y):
    """Height of the coin heap surface."""
    u = max(-1.0, min(1.0, x / XI))
    v = max(-1.0, min(1.0, y / YI))
    m = (1.0 - u * u) ** 0.8 * (1.0 - v * v) ** 0.8 * (1.0 + 0.25 * v)
    bump = 0.006 * (sin(9.1 * x + 1.0) * cos(11.3 * y + 0.5) + 0.6 * sin(17.0 * x - 13.0 * y))
    return ZT - 0.020 + 0.125 * m + bump * (0.4 + 0.6 * m)


def heap_n(x, y, e=0.01):
    return V((heap_h(x - e, y) - heap_h(x + e, y), heap_h(x, y - e) - heap_h(x, y + e), 2 * e)).normalized()


def coin_template(r, th, segs, both=False):
    verts, faces, kinds = [], [], []

    def ring(rad, z):
        b = len(verts)
        for j in range(segs):
            a = 2 * pi * j / segs
            verts.append(V((rad * cos(a), rad * sin(a), z)))
        return b

    b0, b1 = ring(r, -th / 2), ring(r, th / 2)
    for j in range(segs):
        j2 = (j + 1) % segs
        faces.append((b0 + j, b0 + j2, b1 + j2, b1 + j))
        kinds.append('side')
    b2, b3 = ring(r * 0.80, th / 2), ring(r * 0.70, th / 2 - th * 0.27)
    for j in range(segs):
        j2 = (j + 1) % segs
        faces.append((b1 + j, b1 + j2, b2 + j2, b2 + j))
        kinds.append('rim')
        faces.append((b2 + j, b2 + j2, b3 + j2, b3 + j))
        kinds.append('slope')
    faces.append(tuple(b3 + j for j in range(segs)))
    kinds.append('face')
    if both:
        b4, b5 = ring(r * 0.80, -th / 2), ring(r * 0.70, -th / 2 + th * 0.27)
        for j in range(segs):
            j2 = (j + 1) % segs
            faces.append((b0 + j2, b0 + j, b4 + j, b4 + j2))
            kinds.append('rim')
            faces.append((b4 + j2, b4 + j, b5 + j, b5 + j2))
            kinds.append('slope')
        faces.append(tuple(b5 + j for j in range(segs - 1, -1, -1)))
        kinds.append('face')
    else:
        faces.append(tuple(b0 + j for j in range(segs - 1, -1, -1)))
        kinds.append('bottom')
    return verts, faces, kinds


COIN_SHADE = {'side': -0.15, 'bottom': -0.10, 'rim': 0.16, 'slope': -0.03, 'face': 0.04}


def coin_instance(tpl, M4, shade):
    verts, faces, kinds = tpl
    return Part([M4 @ v for v in verts], faces, [[pal_uv(P_GOLD, shade + COIN_SHADE[k])] * len(f) for f, k in zip(faces, kinds)])


def gem_brilliant(rx, ry, n=8, hc=0.34, hp=0.62, table=0.56):
    rz = min(rx, ry)
    verts = [V((table * rx * cos(2 * pi * i / n), table * ry * sin(2 * pi * i / n), hc * rz)) for i in range(n)]
    verts += [V((rx * cos(pi * j / n), ry * sin(pi * j / n), 0.0)) for j in range(2 * n)]
    verts.append(V((0.0, 0.0, -hp * rz)))
    G, C = n, 3 * n
    faces = [tuple(range(n))]
    for i in range(n):
        i2 = (i + 1) % n
        g0, g1, g2 = G + 2 * i, G + 2 * i + 1, G + (2 * i + 2) % (2 * n)
        faces += [(i, g0, g1), (i, g1, i2), (i2, g1, g2)]
    for j in range(2 * n):
        faces.append((G + j, C, G + (j + 1) % (2 * n)))
    return Part(verts, faces)


def gem_emerald(lx, ly, cut=0.30, hc=0.34, hp=0.60):
    rz = min(lx, ly)

    def octa(k, z):
        sx, sy, c = lx * k, ly * k, cut * rz * k
        return [V((x, y, z)) for x, y in ((sx - c, -sy), (sx, -sy + c), (sx, sy - c), (sx - c, sy),
                                         (-sx + c, sy), (-sx, sy - c), (-sx, -sy + c), (-sx + c, -sy))]

    rings = [octa(0.58, hc * rz), octa(0.80, hc * rz * 0.60), octa(1.0, 0.0), octa(0.62, -hp * rz * 0.55), octa(0.16, -hp * rz)]
    verts = [p for r in rings for p in r]
    faces = [tuple(range(8))]
    for r in range(4):
        for j in range(8):
            j2 = (j + 1) % 8
            faces.append((r * 8 + j, (r + 1) * 8 + j, (r + 1) * 8 + j2, r * 8 + j2))
    faces.append(tuple(32 + j for j in range(7, -1, -1)))
    return Part(verts, faces)


def gem_shade(part, row, rng):
    """Per-facet palette gradients (computed in gem-local space, +Z = table) so the stones
    sparkle even under flat real-time lighting."""
    uvs = []
    for f in part.faces:
        pts = [part.verts[i] for i in f]
        n = newell(pts).normalized()
        zs = [p.z for p in pts]
        zr = max(zs) - min(zs)
        if zr < 1e-6:                      # table / culet facet: light, with a sideways gradient
            xr = max(abs(p.x) for p in pts) or 1.0
            base = 0.66 if n.z > 0 else 0.25
            uvs.append([pal_uv(row, base + 0.16 * p.x / xr) for p in pts])
        else:
            base = min(0.86, max(0.14, 0.46 + 0.20 * n.z + rng.uniform(-0.19, 0.19)))
            uvs.append([pal_uv(row, base + 0.16 * ((p.z - min(zs)) / zr - 0.5)) for p in pts])
    part.uvs = uvs
    return part


GOBLET_PROFILE = [  # (radius, height, gold shade)
    (0.000, 0.000, 0.30), (0.060, 0.000, 0.36), (0.066, 0.007, 0.56), (0.058, 0.016, 0.64), (0.030, 0.026, 0.50),
    (0.017, 0.046, 0.42), (0.015, 0.075, 0.48), (0.027, 0.087, 0.66), (0.027, 0.098, 0.60), (0.016, 0.110, 0.44),
    (0.020, 0.128, 0.48), (0.052, 0.146, 0.54), (0.074, 0.172, 0.58), (0.083, 0.205, 0.62), (0.086, 0.240, 0.66),
    (0.090, 0.266, 0.74), (0.087, 0.272, 0.82), (0.081, 0.264, 0.50), (0.076, 0.236, 0.34), (0.068, 0.196, 0.26),
    (0.050, 0.165, 0.20), (0.000, 0.152, 0.16),
]
GOBLET_H = 0.272


def goblet_radius(z):
    pr = GOBLET_PROFILE[:16]
    for k in range(len(pr) - 1):
        if pr[k][1] <= z <= pr[k + 1][1] and pr[k + 1][1] > pr[k][1]:
            t = (z - pr[k][1]) / (pr[k + 1][1] - pr[k][1])
            r = lerp(pr[k][0], pr[k + 1][0], t)
            slope = (pr[k + 1][0] - pr[k][0]) / (pr[k + 1][1] - pr[k][1])
            return r, slope
    return pr[-1][0], 0.0


def goblet_parts(rows=(P_GREEN, P_MAGENTA)):
    """A jewelled chalice in local space (foot at the origin, axis +Z): [(Part, material key)]."""
    out = []
    cup = lathe([(r, z) for r, z, s in GOBLET_PROFILE], 14, shade=[s for r, z, s in GOBLET_PROFILE], row=P_ANTIQUE).orient()
    out.append((cup, 'gold'))
    zb = 0.184
    rb, _ = goblet_radius(zb)
    bead = tube([V(((rb + 0.003) * cos(2 * pi * k / 14), (rb + 0.003) * sin(2 * pi * k / 14), zb)) for k in range(14)],
                0.0042, segs=5, closed=True, normal0=V((0, 0, 1))).orient().const_uv(pal_uv(P_BLUE, 0.90))
    out.append((bead, 'gems'))
    zj, rj = 0.216, 0.0165
    rc, slope = goblet_radius(zj)
    for k in range(6):
        th = 2 * pi * (k + 0.5) / 6
        nrm = V((cos(th), sin(th), -slope)).normalized()
        Mj = frame(V((rc * cos(th), rc * sin(th), zj)), nrm)
        bezel = lathe([(1.38 * rj, -0.5 * rj), (1.38 * rj, 0.24 * rj), (1.02 * rj, 0.36 * rj)], 8,
                      shade=[0.45, 0.70, 0.84], row=P_GOLD).orient(inside=V((0, 0, -rj))).xf(Mj)
        out.append((bezel, 'gold'))
        row = rows[k % 2]
        stone = lathe([(1.10 * rj, 0.26 * rj), (0.80 * rj, 0.66 * rj), (0.0, 0.92 * rj)], 8,    # base tucked under the bezel
                      shade=[0.34, 0.60, 0.90], row=row).orient(inside=V((0, 0, -rj))).xf(Mj)
        out.append((stone, 'gems'))
    return out


GOBLETS = [   # foot position, axis direction, spin
    (V((-0.215, 0.035, ZT + 0.015)), V((-0.60, -0.12, 0.79)), 0.3),
    (V((0.232, 0.050, ZT + 0.015)), V((0.52, 0.20, 0.83)), 1.1),
]

GEMS = [      # kind, palette row, x, y, lift above heap, (rx, ry), tilt deg, lean azimuth deg, spin deg
    ('oval', P_RED, 0.045, -0.035, 0.050, (0.078, 0.058), 32, -100, 10),
    ('emerald', P_GREEN, -0.030, -0.185, 0.032, (0.062, 0.050), 38, -85, -12),
    ('oval', P_RED, -0.275, -0.150, 0.032, (0.058, 0.044), 35, -110, 35),
    ('round', P_BLUE, 0.385, -0.130, 0.032, (0.050, 0.050), 40, -60, 0),
    ('round', P_BLUE, -0.115, 0.075, 0.036, (0.046, 0.046), 30, -120, 0),
    ('emerald', P_GREEN, 0.125, 0.125, 0.040, (0.052, 0.043), 35, -70, 25),
    ('oval', P_RED, 0.405, 0.030, 0.032, (0.046, 0.036), 30, -30, 60),
]


def seg_dist(p, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


def build_treasure(M):
    rng = random.Random(SEED + 4)
    B = Builder("Treasure")
    gold = M['gold']

    # --- heap surface (painted coins) ------------------------------------------------------------
    nx, ny = 14, 9
    xs = [lerp(-XI - 0.002, XI + 0.002, i / nx) for i in range(nx + 1)]
    ys = [lerp(-YI - 0.002, YI + 0.002, j / ny) for j in range(ny + 1)]
    B.add(loft([[V((x, y, heap_h(x, y))) for x in xs] for y in ys], uv=lambda i, j: (xs[j] * 2.0, ys[i] * 2.0))
          .orient(inside=V((0.0, 0.0, ZT - 1.0))), M['pile'])
    B.groups.append(('heap', len(B.verts)))

    # --- goblets -----------------------------------------------------------------------------------
    blockers = []            # (a, b, radius) capsules where no loose coin may sit
    for gi, (foot, axis, spin) in enumerate(GOBLETS):
        axis = axis.normalized()
        Mg = orient_matrix(foot, axis, spin)
        for part, key in goblet_parts((P_GREEN, P_MAGENTA) if gi == 0 else (P_MAGENTA, P_GREEN)):
            B.add(part.xf(Mg), M[key])
        blockers.append((foot + axis * 0.02, foot + axis * 0.12, 0.050))
        blockers.append((foot + axis * 0.15, foot + axis * GOBLET_H, 0.098))
    B.groups.append(('goblets', len(B.verts)))

    # --- big gems ------------------------------------------------------------------------------------
    for kind, row, x, y, lift, (rx, ry), tilt, lean, spin in GEMS:
        part = gem_emerald(rx, ry) if kind == 'emerald' else gem_brilliant(rx, ry)
        gem_shade(part.orient(), row, rng)
        nrm = V((sin(radians(tilt)) * cos(radians(lean)), sin(radians(tilt)) * sin(radians(lean)), cos(radians(tilt))))
        c = V((x, y, heap_h(x, y) + lift))
        B.add(part.xf(orient_matrix(c, nrm, radians(spin))), M['gems'], smooth=False)
        blockers.append((c - V((0, 0, 0.05)), c + V((0, 0, 0.01)), 0.80 * max(rx, ry)))
    B.groups.append(('gems', len(B.verts)))

    def blocked(p, margin=0.0):
        return any(seg_dist(p, a, b) < r + margin for a, b, r in blockers)

    # --- coins: a scale-like base layer plus loose ones on top ------------------------------------------
    tpl = coin_template(COIN_R, COIN_T, 12)
    ncoin = 0
    sp = 0.080
    j = 0
    y = -YI + 0.040
    while y <= YI - 0.038:
        x = -XI + 0.040 + (0.5 * sp if j % 2 else 0.0)
        while x <= XI - 0.038:
            px, py = x + rng.uniform(-0.013, 0.013), y + rng.uniform(-0.013, 0.013)
            pos = V((px, py, heap_h(px, py) + 0.007 + rng.uniform(0.0, 0.013)))
            nrm = (heap_n(px, py) + V((rng.uniform(-0.28, 0.28), rng.uniform(-0.28, 0.28), 0.0))).normalized()
            shade = rng.uniform(0.44, 0.66)
            yaw = rng.uniform(0, 2 * pi)
            if not blocked(pos):
                B.add(coin_instance(tpl, orient_matrix(pos, nrm, yaw), shade), gold)
                ncoin += 1
            x += sp
        y += sp * 0.866
        j += 1
    tries = 0
    extra = 0
    while extra < 20 and tries < 400:
        tries += 1
        px, py = rng.uniform(-XI + 0.07, XI - 0.07), rng.uniform(-YI + 0.07, YI - 0.06)
        pos = V((px, py, heap_h(px, py) + 0.024 + rng.uniform(0.0, 0.010)))
        nrm = (heap_n(px, py) + V((rng.uniform(-0.6, 0.6), rng.uniform(-0.6, 0.6), 0.0))).normalized()
        if blocked(pos, 0.02):
            continue
        B.add(coin_instance(tpl, orient_matrix(pos, nrm, rng.uniform(0, 2 * pi)), rng.uniform(0.50, 0.72)), gold)
        extra += 1
    print("  coins in heap: %d base + %d loose" % (ncoin, extra))
    B.groups.append(('coins', len(B.verts)))

    # --- pearl strands ------------------------------------------------------------------------------------
    sv, sf = icosphere_template(2)

    def hz(x, y, up=0.034):
        return V((x, y, heap_h(x, y) + up))

    yo = -D / 2 - 0.036                         # hanging in front of the rim frame / strap
    s1 = [hz(-0.135, -0.125), hz(-0.215, -0.150, 0.040), hz(-0.300, -0.205, 0.036), V((-0.345, -0.262, ZT + 0.014)),
          V((-0.358, -0.310, ZT + 0.016)), V((-0.360, yo + 0.006, ZT - 0.006)), V((-0.356, yo, ZT - 0.060)),
          V((-0.338, yo, ZT - 0.125)), V((-0.302, yo, ZT - 0.166)), V((-0.266, yo - 0.003, ZT - 0.130)),
          V((-0.244, yo - 0.003, ZT - 0.062)), V((-0.234, yo + 0.004, ZT - 0.006)), V((-0.226, -0.310, ZT + 0.016)),
          V((-0.212, -0.262, ZT + 0.014)), hz(-0.185, -0.215, 0.036), hz(-0.110, -0.195, 0.040), hz(-0.045, -0.105, 0.046)]
    cx, cy, ra, rb = 0.215, -0.150, 0.105, 0.078
    loop = [hz(cx + ra * cos(t), cy + rb * sin(t)) for t in (2 * pi * k / 12 + 0.5 for k in range(12))]
    s2 = loop + [loop[0]]
    s3 = [loop[1], hz(0.335, -0.045), hz(0.300, 0.045, 0.040), hz(0.215, 0.085, 0.044)]
    npearl = 0
    for ctrl in (s1, s2, s3):
        pts = resample(catmull(ctrl), PEARL_R * 2.03)
        if ctrl is s2:
            pts = pts[:-1]
        if ctrl is s3:
            pts = pts[1:]
        for p in pts:
            B.add(Part([p + v * PEARL_R for v in sv], sf), M['pearl'])
            npearl += 1
    print("  pearls: %d" % npearl)
    B.groups.append(('pearls', len(B.verts)))
    return B


# ----------------------------------------------------------------------------------------------
#  Sand mound + spilled coins
# ----------------------------------------------------------------------------------------------
SAND_H = 0.080


def footprint_dist(x, y):
    return hypot(max(abs(x) - (W / 2 + FR), 0.0), max(abs(y) - (D / 2 + FR), 0.0))


def sand_margin(th):
    """How far the mound reaches beyond the chest in direction th (an organic, lobed outline)."""
    return (0.225 + 0.040 * sin(2 * th + 0.6) + 0.030 * sin(3 * th + 2.2) + 0.012 * sin(5 * th + 4.1)
            + 0.050 * max(0.0, -sin(th)))


def sand_h(x, y):
    d = footprint_dist(x, y)
    t = d / sand_margin(atan2(y, x))
    if t >= 1.0:
        return 0.0
    f = (1.0 - t ** 3) ** 0.55                      # gentle slope ending in a rounded lip
    h = SAND_H * f * (1.0 - 0.35 * t)
    h += 0.008 * math.exp(-(d / 0.04) ** 2)         # sand piled against the chest
    h += (0.0065 * sin(6.3 * x + 1.1) * sin(5.1 * y + 0.3) + 0.0035 * sin(13.0 * x - 9.0 * y)
          + 0.0025 * sin(21.0 * x + 17.0 * y + 2.0)) * f
    return max(h, 0.0)


def sand_n(x, y, e=0.012):
    return V((sand_h(x - e, y) - sand_h(x + e, y), sand_h(x, y - e) - sand_h(x, y + e), 2 * e)).normalized()


def build_sand(M):
    rng = random.Random(SEED + 5)
    B = Builder("Sand")
    nsp = 64
    qs = [0.0, 0.20, 0.45, 0.68, 0.84, 0.93, 0.975, 1.0]
    rings = [[] for _ in range(len(qs) + 1)]
    for k in range(nsp):
        th = 2 * pi * k / nsp
        cx, cy = cos(th), sin(th)
        t_rect = min((W / 2 + FR) / max(abs(cx), 1e-9), (D / 2 + FR) / max(abs(cy), 1e-9))
        lo, hi = t_rect, t_rect + 1.0
        m = sand_margin(th)
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if footprint_dist(mid * cx, mid * cy) < m:
                lo = mid
            else:
                hi = mid
        r_out = lo
        r_in = t_rect - 0.03
        rings[0].append(V((r_in * cx, r_in * cy, sand_h(r_in * cx, r_in * cy))))
        for qi, q in enumerate(qs):
            r = lerp(t_rect, r_out, q)
            rings[qi + 1].append(V((r * cx, r * cy, 0.0 if q >= 1.0 else sand_h(r * cx, r * cy))))
    verts = [V((0.0, 0.0, sand_h(0.0, 0.0)))]
    for ring in rings:
        verts += ring
    faces = [(0, 1 + k, 1 + (k + 1) % nsp) for k in range(nsp)]
    for r in range(len(rings) - 1):
        a, b = 1 + r * nsp, 1 + (r + 1) * nsp
        for k in range(nsp):
            k2 = (k + 1) % nsp
            faces.append((a + k, b + k, b + k2, a + k2))
    B.add(Part(verts, faces).planar_uv(1.6).orient(inside=V((0.0, 0.0, -1.0))), M['sand'])
    B.footprint = [(v.x, v.y) for v in rings[-1]]            # outline on the ground (for the asset origin)

    # a few pebbles
    pv, pf = icosphere_template(1)
    for (x, y, r) in ((-0.56, -0.44, 0.019), (0.30, -0.63, 0.015), (0.62, 0.22, 0.018), (-0.33, 0.52, 0.016), (0.52, -0.47, 0.013), (0.10, -0.50, 0.011)):
        c = V((x, y, sand_h(x, y) + r * 0.25))
        sc = V((rng.uniform(0.9, 1.3), rng.uniform(0.8, 1.1), rng.uniform(0.5, 0.7)))
        pts = [c + V((v.x * sc.x, v.y * sc.y, v.z * sc.z)) * r for v in pv]
        low = min(q.z for q in pts)
        if low < 0.0:                                        # pebbles beside the mound rest on the ground
            pts = [q - V((0.0, 0.0, low)) for q in pts]
        B.add(Part(pts, pf).const_uv(pal_uv(P_BARN, rng.uniform(0.55, 0.85))), M['barnacle'])
    return B


SPILLED = [   # x, y, extra tilt (deg), tilt azimuth (deg), sink
    (-0.300, -0.505, 4, 20, 0.002), (-0.500, -0.720, 0, 0, 0.0), (0.020, -0.545, 6, 200, 0.002), (0.215, -0.575, 9, 300, 0.003),
    (0.655, -0.215, 5, 90, 0.002), (-0.640, 0.130, 26, 180, 0.012), (0.440, 0.480, 7, 40, 0.002), (-0.180, 0.490, 5, 250, 0.002),
    (0.640, 0.060, 32, 10, 0.014),
]


def build_spilled(M):
    rng = random.Random(SEED + 6)
    B = Builder("SpilledCoins")
    tpl = coin_template(COIN_R, COIN_T, 12, both=True)
    for x, y, tilt, az, sink in SPILLED:
        yaw, shade = rng.uniform(0, 2 * pi), rng.uniform(0.50, 0.68)
        if sand_h(x, y) < 0.004:                             # beside the mound: lying flat on the ground
            n, pos = V((0.0, 0.0, 1.0)), V((x, y, COIN_T / 2))
        else:
            n = sand_n(x, y)
            n = (n + V((cos(radians(az)), sin(radians(az)), 0.0)) * math.tan(radians(tilt))).normalized()
            lift = COIN_T / 2 + COIN_R * sin(radians(tilt)) * 0.5
            pos = V((x, y, sand_h(x, y) + lift - sink))
        part = coin_instance(tpl, orient_matrix(pos, n, yaw), shade)
        low = min(v.z for v in part.verts)
        if low < 0.0:
            part.xf(Matrix.Translation(V((0.0, 0.0, -low))))
        B.add(part, M['gold'])
    return B


# ----------------------------------------------------------------------------------------------
#  Checks
# ----------------------------------------------------------------------------------------------
def lid_clearance(points, angles=(0, 15, 30, 45)):
    """How many points would poke through the lid shell at various opening angles."""
    res = {}
    for ang in angles:
        c, s = cos(radians(ang)), sin(radians(ang))
        bad, worst = 0, 0.0
        for p in points:
            dy, dz = p.y - HINGE.y, p.z - HINGE.z
            yl, zl = dy * c - dz * s, dy * s + dz * c
            if zl <= 0.0:
                continue
            pen = max(0.0, abs(p.x) - (W / 2 - TL))
            if zl <= SK:
                pen = max(pen, (LYF + TL) - yl, yl - (LYB - TL))
            else:
                pen = max(pen, hypot(yl - LYC, zl - SK) - (R - TL))
            if pen > 0.002:
                bad += 1
                worst = max(worst, pen)
        res[ang] = (bad, round(worst, 4))
    return res


def glb_report(path):
    with open(path, 'rb') as f:
        data = f.read()
    clen = struct.unpack_from('<I', data, 12)[0]
    js = json.loads(data[20:20 + clen].decode('utf-8'))
    acc = js['accessors']
    total = 0
    meshes = {}
    for m in js.get('meshes', []):
        t = 0
        for prim in m['primitives']:
            t += (acc[prim['indices']]['count'] if 'indices' in prim else acc[prim['attributes']['POSITION']]['count']) // 3
        meshes[m.get('name', '?')] = (t, len(m['primitives']))
        total += t
    print("GLB  %s  %.2f MB" % (os.path.basename(path), len(data) / 1e6))
    print("GLB  triangles total: %d" % total)
    for n in js.get('nodes', []):
        mi = n.get('mesh')
        mn = js['meshes'][mi].get('name') if mi is not None else None
        print("GLB  node %-14s tris=%-6s prims=%-2s T=%s R=%s" % (
            n.get('name'), meshes[mn][0] if mn else '-', meshes[mn][1] if mn else '-',
            [round(v, 4) for v in n.get('translation', [0, 0, 0])], [round(v, 4) for v in n.get('rotation', [0, 0, 0, 1])]))
    for m in js.get('materials', []):
        pbr = m.get('pbrMetallicRoughness', {})
        print("GLB  material %-9s tex=%-5s metal=%.2f rough=%.2f doubleSided=%s emissive=%s" % (
            m.get('name'), 'baseColorTexture' in pbr, pbr.get('metallicFactor', 1.0), pbr.get('roughnessFactor', 1.0),
            m.get('doubleSided', False), m.get('emissiveFactor')))
    print("GLB  images: %s" % [(i.get('name'), i.get('mimeType')) for i in js.get('images', [])])
    print("GLB  extensions used: %s" % js.get('extensionsUsed', []))
    return total


# ----------------------------------------------------------------------------------------------
#  Preview rendering (camera, lights and backdrop are created AFTER the export)
# ----------------------------------------------------------------------------------------------
def look_at(obj, target):
    obj.rotation_euler = (V(target) - obj.location).to_track_quat('-Z', 'Y').to_euler()


def setup_preview(scene):
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 128
    scene.cycles.use_denoising = True
    scene.cycles.seed = 1
    scene.render.resolution_x = scene.render.resolution_y = 1024
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.film_transparent = False
    try:
        scene.view_settings.view_transform = 'Standard'
        scene.view_settings.look = 'None'
    except Exception as e:      # noqa
        print("view transform:", e)
    world = bpy.data.worlds.new("PreviewWorld")
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeBackground')
    out = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputWorld')
    g = srgb_to_linear(212)
    bg.inputs[0].default_value = (g, g, g * 1.01, 1.0)       # what the camera sees: light grey
    bg.inputs[1].default_value = 1.0
    amb = nt.nodes.new('ShaderNodeBackground')               # what lights the model: soft white ambient
    amb.inputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
    amb.inputs[1].default_value = 0.42
    lp = nt.nodes.new('ShaderNodeLightPath')
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Camera Ray'], mix.inputs[0])
    nt.links.new(amb.outputs[0], mix.inputs[1])
    nt.links.new(bg.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])
    scene.world = world
    col = bpy.data.collections.new("PreviewRig")
    scene.collection.children.link(col)

    pm = bpy.data.meshes.new("Backdrop")
    pm.from_pydata([(-40, -40, -0.0005), (40, -40, -0.0005), (40, 40, -0.0005), (-40, 40, -0.0005)], [], [(0, 1, 2, 3)])
    plane = bpy.data.objects.new("Backdrop", pm)
    plane.is_shadow_catcher = True
    col.objects.link(plane)

    def light(name, kind, loc, energy, **kw):
        ld = bpy.data.lights.new(name, kind)
        ld.energy = energy
        for k, v in kw.items():
            setattr(ld, k, v)
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        look_at(ob, (0.0, 0.0, 0.5))
        col.objects.link(ob)
        return ob

    light("Key", 'SUN', (-3.2, -4.2, 5.6), 2.3, angle=radians(16.0))
    light("Fill", 'AREA', (4.5, -2.6, 2.2), 120.0, size=4.0, color=(1.0, 0.97, 0.93))
    light("Rim", 'AREA', (1.0, 4.5, 3.6), 160.0, size=3.0, color=(0.92, 0.96, 1.0))
    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 62.0
    cam_data.sensor_width = 36.0
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    col.objects.link(cam)
    scene.camera = cam
    return cam


def place_camera(cam, target, az_deg, el_deg, dist):
    az, el = radians(az_deg), radians(el_deg)
    cam.location = V(target) + V((sin(az) * cos(el), -cos(az) * cos(el), sin(el))) * dist
    look_at(cam, target)


def render(scene, path, res=1024, samples=128):
    scene.render.filepath = path
    scene.render.resolution_x = scene.render.resolution_y = res
    scene.cycles.samples = samples
    bpy.ops.render.render(write_still=True)


def backface_material():
    mat = bpy.data.materials.new("DebugBackface")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    mix = nt.nodes.new('ShaderNodeMixShader')
    dif = nt.nodes.new('ShaderNodeBsdfDiffuse')
    dif.inputs[0].default_value = (0.5, 0.5, 0.5, 1.0)
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs[0].default_value = (1.0, 0.0, 0.0, 1.0)
    em.inputs[1].default_value = 3.0
    lp = nt.nodes.new('ShaderNodeLightPath')                 # red only towards the camera, so hidden back
    mul = nt.nodes.new('ShaderNodeMath')                     # faces do not light up their surroundings
    mul.operation = 'MULTIPLY'
    nt.links.new(geo.outputs['Backfacing'], mul.inputs[0])
    nt.links.new(lp.outputs['Is Camera Ray'], mul.inputs[1])
    nt.links.new(mul.outputs[0], mix.inputs[0])
    nt.links.new(dif.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])
    return mat


# ----------------------------------------------------------------------------------------------
#  Main
# ----------------------------------------------------------------------------------------------
def build_scene():
    """Create all asset objects in the current (empty) scene; returns {name: object}."""
    global ASSET_SHIFT
    scene = bpy.context.scene
    coll = bpy.data.collections.new("SunkenTreasureChest")
    scene.collection.children.link(coll)
    M = make_materials(make_textures())
    open_rot = (-radians(LID_OPEN_DEG), 0.0, 0.0)

    builders = [
        (build_body(M), (0, 0, 0), (0, 0, 0)),
        (build_lid(M), tuple(HINGE), open_rot),
        (build_padlock(M), tuple(PADLOCK_POS), (0.0, radians(5.0), radians(-4.0))),
        (build_handle("Handle_L", M, SEED + 7), (-HANDLE_X, 0.0, HANDLE_Z), (0.0, radians(4.0), 0.0)),
        (build_handle("Handle_R", M, SEED + 8), (HANDLE_X, 0.0, HANDLE_Z), (0.0, radians(-4.0), 0.0)),
        (build_treasure(M), (0, 0, 0), (0, 0, 0)),
        (build_sand(M), (0, 0, 0), (0, 0, 0)),
        (build_spilled(M), (0, 0, 0), (0, 0, 0)),
    ]
    # asset origin = bottom centre of the sand mound: shift the whole model so that the centre of
    # the mound's footprint (bounding box of its outline on the ground) is the world origin
    fp = next(b for b, _, _ in builders if b.name == "Sand").footprint
    ASSET_SHIFT = V((-(min(q[0] for q in fp) + max(q[0] for q in fp)) / 2.0,
                     -(min(q[1] for q in fp) + max(q[1] for q in fp)) / 2.0, 0.0))
    print("  sand mound footprint x %.3f..%.3f  y %.3f..%.3f  ->  ASSET_SHIFT (%.4f, %.4f)"
          % (min(q[0] for q in fp), max(q[0] for q in fp), min(q[1] for q in fp), max(q[1] for q in fp),
             ASSET_SHIFT.x, ASSET_SHIFT.y))
    objs = {}
    total = 0
    for b, loc, rot in builders:
        if b.name == "Treasure":
            start = 0
            for label, end in b.groups:
                pts = b.verts[start:end]
                start = end
                out = [p for p in pts if p.z < ZT - 0.004 and (abs(p.x) > W / 2 - 0.004 or abs(p.y) > D / 2 - 0.004)]
                print("  %-8s lid clearance {angle: (points in lid shell, worst depth)} %s   outside walls: %d"
                      % (label, lid_clearance(pts), len(out)))
        if tuple(loc) == (0, 0, 0):
            b.verts = [v + ASSET_SHIFT for v in b.verts]     # static parts: origin stays on the asset origin
        else:
            loc = tuple(V(loc) + ASSET_SHIFT)                # pivoted parts: origin stays on the pivot
        objs[b.name] = b.to_object(coll, loc, rot)
        print("  %-13s %6d tris  %6d verts  %d materials" % (b.name, b.tri_count(), len(b.verts), len(b.mats)))
        total += b.tri_count()
    print("  TOTAL %d triangles" % total)
    lid = objs["Lid"]
    lid["hinge_axis"] = "X"
    lid["closed_rotation_x_deg"] = 0.0
    lid["open_rotation_x_deg"] = -LID_OPEN_DEG
    return objs


def export_glb():
    wanted = dict(
        filepath=GLB_PATH, export_format='GLB', check_existing=False, use_selection=False,
        export_apply=True, export_yup=True, export_texcoords=True, export_normals=True,
        export_tangents=False, export_materials='EXPORT', export_image_format='AUTO',
        export_vertex_color='NONE', export_cameras=False, export_lights=False,
        export_animations=False, export_skins=False, export_morph=False, export_extras=True)
    props = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    bpy.ops.export_scene.gltf(**{k: v for k, v in wanted.items() if k in props})


def main():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if DEBUG_DIR:
        os.makedirs(DEBUG_DIR, exist_ok=True)
    objs = build_scene()
    bpy.context.view_layer.update()
    print("built in %.1f s" % (time.time() - t0))

    export_glb()
    glb_report(GLB_PATH)

    if NO_RENDER:
        return
    cam = setup_preview(scene)

    def at(x, y, z):                                         # model space -> asset space
        return (x + ASSET_SHIFT.x, y + ASSET_SHIFT.y, z)

    target = at(0.02, 0.03, 0.585)
    main_view = (25.0, 21.0, 4.0)
    place_camera(cam, target, *main_view)
    t1 = time.time()
    render(scene, PREVIEW_PATH, 1024, 128)
    print("preview rendered in %.1f s" % (time.time() - t1))

    if DEBUG_DIR:
        views = {'front': (target, 0.0, 14.0, 4.2), 'side': (target, 90.0, 12.0, 4.2), 'back': (target, 205.0, 24.0, 4.3),
                 'top': (target, 10.0, 62.0, 3.6), 'zoom_treasure': (at(0.0, -0.05, ZT + 0.08), 18.0, 34.0, 2.0),
                 'zoom_lock': (at(0.0, -0.33, ZT - 0.12), 14.0, 10.0, 1.9), 'zoom_corner': (at(0.45, -0.25, 0.25), 40.0, 14.0, 1.9)}
        for name, (tg, az, el, dist) in views.items():
            place_camera(cam, tg, az, el, dist)
            render(scene, os.path.join(DEBUG_DIR, "view_%s.png" % name), 800, 40)
        lid = objs["Lid"]
        lid.rotation_euler = (0.0, 0.0, 0.0)
        place_camera(cam, target, *main_view)
        render(scene, os.path.join(DEBUG_DIR, "view_closed.png"), 800, 40)
        lid.rotation_euler = (-radians(LID_OPEN_DEG), 0.0, 0.0)
        # single-sided check: any face seen from behind shows up pure red (direct light only)
        bpy.context.view_layer.material_override = backface_material()
        scene.cycles.max_bounces = 0
        for name, (az, el, dist) in {'bf_main': main_view, 'bf_back': (205.0, 24.0, 4.3), 'bf_top': (10.0, 62.0, 3.6),
                                     'bf_low': (-35.0, 4.0, 4.2), 'bf_side': (100.0, 30.0, 4.2)}.items():
            place_camera(cam, target, az, el, dist)
            render(scene, os.path.join(DEBUG_DIR, "%s.png" % name), 640, 16)
        scene.cycles.max_bounces = 12
        bpy.context.view_layer.material_override = None


if __name__ == "__main__":
    main()
