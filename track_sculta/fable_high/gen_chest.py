#!/usr/bin/env python3
"""Generator: sunken pirate treasure chest -> Sculta-Pipe (chest.sculta).

Z-up, metres. Front of the chest faces -Y, width along X, lid hinged on the
back (+Y) top edge.  Run:  python3 gen_chest.py > chest.sculta
"""
from math import sin, cos, pi, sqrt, atan2, radians, degrees, exp
import random

random.seed(11)

# ----------------------------------------------------------------- dimensions
WX, DY, H = 0.94, 0.60, 0.44      # wooden box (iron/brass sit proud of this)
Z0 = 0.060                         # chest bottom (slightly sunk in the sand)
ZT = Z0 + H                        # rim top
WALL = 0.030
HX, HY = WX / 2, DY / 2
P_STRAP, P_BAND, P_BRASS, P_CAP = 0.010, 0.014, 0.018, 0.026   # proud offsets
SX = 0.22                          # brass strap centre |x|
SW = 0.085                         # brass strap width

LID_DEG = 37.0                     # lid opening angle
ZL = ZT + 0.004                    # lid underside (closed)
SK = 0.055                         # lid skirt height
ZC = ZL + SK                       # barrel-vault centre height (closed)
RO = HY                            # vault outer radius
RI = RO - WALL
YH, ZH = HY + 0.016, ZT + 0.002    # hinge axis (along X)
A = radians(-LID_DEG)

L = []          # output lines
_tn = [0]


def n(v):
    s = "%.4f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def p2(pts):
    return "[" + ",".join("(%s,%s)" % (n(a), n(b)) for a, b in pts) + "]"


def p3(pts):
    return "[" + ",".join("(%s,%s,%s)" % (n(a), n(b), n(c)) for a, b, c in pts) + "]"


MAT = {
    # name: (rgb, metallic, roughness)
    "wood":       ((0.25, 0.32, 0.33), 0.0, 0.85),
    "wood_light": ((0.30, 0.37, 0.38), 0.0, 0.85),
    "wood_dark":  ((0.15, 0.19, 0.20), 0.0, 0.90),
    "iron":       ((0.44, 0.45, 0.48), 0.65, 0.55),
    "iron_dark":  ((0.30, 0.29, 0.30), 0.65, 0.60),
    "rivet":      ((0.47, 0.46, 0.47), 0.70, 0.45),
    "brass":      ((0.62, 0.49, 0.20), 0.75, 0.42),
    "gold":       ((1.00, 0.76, 0.14), 0.90, 0.25),
    "gold_deep":  ((0.72, 0.50, 0.08), 0.85, 0.40),
    "goblet":     ((0.74, 0.56, 0.26), 0.85, 0.32),
    "silver":     ((0.70, 0.78, 0.80), 0.80, 0.30),
    "ruby":       ((0.88, 0.07, 0.20), 0.0, 0.08),
    "emerald":    ((0.10, 0.74, 0.20), 0.0, 0.08),
    "sapphire":   ((0.12, 0.25, 0.90), 0.0, 0.08),
    "amethyst":   ((0.85, 0.15, 0.70), 0.0, 0.10),
    "pearl":      ((0.96, 0.91, 0.85), 0.0, 0.22),
    "barnacle":   ((0.80, 0.75, 0.69), 0.0, 0.90),
    "seaweed":    ((0.43, 0.56, 0.15), 0.0, 0.70),
    "moss":       ((0.33, 0.43, 0.14), 0.0, 0.90),
    "sand":       ((0.82, 0.69, 0.47), 0.0, 0.95),
    "pebble":     ((0.66, 0.64, 0.60), 0.0, 0.80),
    "rust":       ((0.56, 0.36, 0.21), 0.30, 0.80),
    "black":      ((0.04, 0.04, 0.05), 0.0, 0.90),
}


def mat(k):
    c, m, r = MAT[k]
    return ' | mat("%s", color=(%g,%g,%g), metallic=%g, roughness=%g)' % (k, c[0], c[1], c[2], m, r)


def part(name, expr, m, post=""):
    L.append("%s = %s%s%s" % (name, expr, post, mat(m)))


def union(name, exprs, m, post=""):
    """Merge several (disjoint or overlapping) solids into one named part."""
    if len(exprs) == 1:
        return part(name, exprs[0], m, post)
    ts = []
    for e in exprs:
        _tn[0] += 1
        t = "_t%d" % _tn[0]
        L.append("%s = %s" % (t, e))
        ts.append(t)
    L.append("%s = %s%s%s%s" % (name, ts[0], "".join(" | add(%s)" % t for t in ts[1:]), post, mat(m)))


def comment(s):
    L.append("")
    L.append("# " + s)


# ------------------------------------------------------------ polygon helpers
def ccw(pts):
    a = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
            for i in range(len(pts)))
    return pts if a > 0 else pts[::-1]


def rect(hx, hy, cx=0.0, cy=0.0):
    return [(cx - hx, cy - hy), (cx + hx, cy - hy), (cx + hx, cy + hy), (cx - hx, cy + hy)]


def lpoly(sx, sy, ox, oy, arm, th):
    """L-shaped corner bracket; outer corner at (sx*ox, sy*oy)."""
    pts = [(ox, oy), (ox - arm, oy), (ox - arm, oy - th), (ox - th, oy - th), (ox - th, oy - arm), (ox, oy - arm)]
    return ccw([(sx * x, sy * y) for x, y in pts])


def arc(r, a0, a1, k, cx=0.0, cy=0.0):
    return [(cx + r * cos(radians(a0 + (a1 - a0) * i / k)), cy + r * sin(radians(a0 + (a1 - a0) * i / k)))
            for i in range(k + 1)]


def archpoly(ro, ri, a0=0.0, a1=180.0, k=30):
    return arc(ro, a0, a1, k) + arc(ri, a1, a0, k)


def ex_z(poly, z0, z1, holes=None):
    h = ""
    if holes:
        h = ", holes=[" + ",".join(p2(q) for q in holes) + "]"
    return "extrude2d(%s, %s, %s%s)" % (p2(poly), n(z0), n(z1), h)


def ex_x(poly_yz, x0, x1, holes=None):
    """profile in (y,z), extruded along x in [x0,x1]"""
    return ex_z(poly_yz, x0, x1, holes) + " | rot(90,0,0) | rot(0,0,90)"


def ex_y(poly_xz, y0, y1, holes=None):
    """profile in (x,z), extruded along y in [y0,y1]"""
    return ex_z(poly_xz, -y1, -y0, holes) + " | rot(90,0,0)"


def mv(x, y, z):
    return " | move(%s,%s,%s)" % (n(x), n(y), n(z))


LIDX = " | move(0,%s,%s) | rot(%s,0,0) | move(0,%s,%s)" % (n(-YH), n(-ZH), n(-LID_DEG), n(YH), n(ZH))


def lidp(x, y, z):
    dy, dz = y - YH, z - ZH
    return (x, YH + dy * cos(A) - dz * sin(A), ZH + dy * sin(A) + dz * cos(A))


def lidn(nx, ny, nz):
    return (nx, ny * cos(A) - nz * sin(A), ny * sin(A) + nz * cos(A))


def dome(r):
    return [(0, 0), (r, 0), (0.86 * r, 0.40 * r), (0.52 * r, 0.72 * r), (0, 0.84 * r)]


class Rivets:
    def __init__(self):
        self.g = {}

    def add(self, pos, nrm, r=0.016):
        if abs(nrm[0]) > 0.5:
            rot = (0.0, 90.0 if nrm[0] > 0 else -90.0, 0.0)
        else:
            rot = (round(degrees(atan2(-nrm[1], nrm[2])), 2), 0.0, 0.0)
        pos = tuple(pos[i] - nrm[i] * 0.003 for i in range(3))
        self.g.setdefault((r, rot), []).append(pos)

    def exprs(self, segs=10):
        return ["revolve(%s, segs=%d, at=%s, rot=(%s,%s,%s))" % (p2(dome(r)), segs, p3(ps), n(rot[0]), n(rot[1]), n(rot[2]))
                for (r, rot), ps in self.g.items()]

    def count(self):
        return sum(len(v) for v in self.g.values())


# ======================================================================= SAND
comment("sand mound")
SAND_A, SAND_B, SAND_CY = 0.71, 0.54, -0.035
SAND_SECS = [(0.0, 1.0), (0.02, 0.985), (0.045, 0.955), (0.062, 0.91), (0.072, 0.84), (0.078, 0.68)]


def sand_r(th):
    c, s = abs(cos(th)), abs(sin(th))
    base = 1.0 / ((c / SAND_A) ** 3 + (s / SAND_B) ** 3) ** (1 / 3.0)
    return base * (1 + 0.055 * sin(3 * th + 0.7) + 0.035 * sin(5 * th + 2.1) + 0.02 * sin(8 * th + 0.3))


def sand_h(x, y):
    th = atan2(y - SAND_CY, x)
    rho = sqrt(x * x + (y - SAND_CY) ** 2) / sand_r(th)
    if rho >= 1.0:
        return 0.0
    for (z1, s1), (z0, s0) in zip(SAND_SECS[1:], SAND_SECS[:-1]):
        if rho >= s1:
            return z0 + (z1 - z0) * (s0 - rho) / (s0 - s1)
    return SAND_SECS[-1][0]


NS = 48
secs = []
for z, s in SAND_SECS:
    pts = [(s * sand_r(2 * pi * i / NS) * cos(2 * pi * i / NS), SAND_CY + s * sand_r(2 * pi * i / NS) * sin(2 * pi * i / NS))
           for i in range(NS)]
    secs.append("(%s,%s)" % (n(z), p2(pts)))
part("sand", "loft([%s])" % ",".join(secs), "sand", " | smooth(angle=50)")

lumps = [(-0.50, -0.36, 0.17, 0.12, 0.034), (0.45, -0.40, 0.15, 0.11, 0.030), (0.60, 0.10, 0.10, 0.15, 0.028),
         (-0.58, 0.12, 0.09, 0.14, 0.028), (0.05, -0.45, 0.20, 0.08, 0.024), (-0.2, 0.36, 0.22, 0.09, 0.024)]
LUMP = [(0, 0), (1.0, 0), (0.93, 0.30), (0.74, 0.62), (0.42, 0.88), (0, 1.0)]
union("sand_lumps", ["revolve(%s, segs=14) | scale(%s,%s,%s)%s" % (p2(LUMP), n(a), n(b), n(c), mv(x, y, max(0.0, sand_h(x, y) - 0.55 * c)))
                     for x, y, a, b, c in lumps], "sand", " | smooth(angle=60)")
pebs = [(-0.33, -0.50), (0.52, -0.33), (-0.62, 0.02), (0.30, -0.56), (-0.05, -0.53), (0.64, -0.05)]
part("pebbles", "sphere(0.013, segs=6, at=%s)" % p3([(x, y, sand_h(x, y) + 0.007) for x, y in pebs]), "pebble")

# ======================================================================= BODY
comment("chest body: dark core, planks, iron bands, brass fittings")
part("body_core", "box(%s,%s,%s, z0=%s) | shell(%s, open_top=true)" % (n(WX - 0.016), n(DY - 0.016), n(H - 0.004), n(Z0 + 0.002), n(WALL - 0.008)), "wood_dark")

PT, GAP = 0.020, 0.008
ROW = H / 3
rows_z = [Z0 + (i + 0.5) * ROW for i in range(3)]
fb = lambda i: [(0, sy * (HY - PT / 2 - random.uniform(0, 0.004)), rows_z[i] + random.uniform(-0.002, 0.002)) for sy in (-1, 1)]
lr = lambda i: [(sx * (HX - PT / 2 - random.uniform(0, 0.004)), 0, rows_z[i] + random.uniform(-0.002, 0.002)) for sx in (-1, 1)]
part("body_planks_a", "box(%s,%s,%s, at=%s) | bevel(all, 0.005)" % (n(WX), n(PT), n(ROW - GAP), p3(fb(0) + fb(2))), "wood")
part("body_planks_b", "box(%s,%s,%s, at=%s) | bevel(all, 0.005)" % (n(WX), n(PT), n(ROW - GAP), p3(fb(1))), "wood_light")
part("body_planks_side_a", "box(%s,%s,%s, at=%s) | bevel(all, 0.005)" % (n(PT), n(DY - 2 * PT), n(ROW - GAP), p3(lr(0) + lr(2))), "wood")
part("body_planks_side_b", "box(%s,%s,%s, at=%s) | bevel(all, 0.005)" % (n(PT), n(DY - 2 * PT), n(ROW - GAP), p3(lr(1))), "wood_light")

part("body_rim", ex_z(rect(HX + P_BAND, HY + P_BAND), ZT - 0.068, ZT, [rect(HX - WALL, HY - WALL)]) + " | bevel(sharp, 0.004)", "iron")
part("body_band_bottom", "box(%s,%s,%s, z0=%s) | bevel(all, 0.005)" % (n(WX + 2 * P_BAND), n(DY + 2 * P_BAND), n(0.056), n(Z0 - 0.002)), "iron")
union("body_corner_straps",
      [ex_z(lpoly(sx, sy, HX + P_STRAP, HY + P_STRAP, 0.085, P_STRAP + 0.014), Z0 + 0.04, ZT - 0.05) + " | bevel(sharp, 0.004)"
       for sx in (-1, 1) for sy in (-1, 1)], "iron")
union("body_caps_top",
      [ex_z(lpoly(sx, sy, HX + P_CAP, HY + P_CAP, 0.135, P_CAP + WALL + 0.002), ZT - 0.092, ZT + 0.006) + " | bevel(sharp, 0.006)"
       for sx in (-1, 1) for sy in (-1, 1)], "brass")
union("body_caps_bottom",
      [ex_z(lpoly(sx, sy, HX + P_CAP, HY + P_CAP, 0.13, P_CAP + 0.02), Z0 - 0.006, Z0 + 0.074) + " | bevel(sharp, 0.006)"
       for sx in (-1, 1) for sy in (-1, 1)], "brass")
part("body_straps", "box(%s,%s,%s, at=%s) | bevel(all, 0.005)" % (
    n(SW), n(P_BRASS + 0.012), n(H + 0.004),
    p3([(sx * SX, sy * (HY + P_BRASS - (P_BRASS + 0.012) / 2), Z0 + (H + 0.004) / 2 - 0.001) for sx in (-1, 1) for sy in (-1, 1)])), "brass")

# rivets on the body
rv = Rivets()
zs4 = [Z0 + 0.115 + i * (H - 0.245) / 3 for i in range(4)]
for sy in (-1, 1):
    for sx in (-1, 1):
        for z in zs4:
            rv.add((sx * (HX - 0.032), sy * (HY + P_STRAP), z), (0, sy, 0))
        for z in (Z0 + 0.028, Z0 + 0.125, Z0 + 0.225, Z0 + 0.325, ZT - 0.034):
            rv.add((sx * SX, sy * (HY + P_BRASS), z), (0, sy, 0))
        rv.add((sx * (HX - 0.046), sy * (HY + P_CAP), ZT - 0.043), (0, sy, 0), 0.020)
        rv.add((sx * (HX - 0.046), sy * (HY + P_CAP), Z0 + 0.034), (0, sy, 0), 0.020)
for sx in (-1, 1):
    for sy in (-1, 1):
        for z in zs4:
            rv.add((sx * (HX + P_STRAP), sy * (HY - 0.032), z), (sx, 0, 0))
        rv.add((sx * (HX + P_CAP), sy * (HY - 0.046), ZT - 0.043), (sx, 0, 0), 0.020)
        rv.add((sx * (HX + P_CAP), sy * (HY - 0.046), Z0 + 0.034), (sx, 0, 0), 0.020)
union("body_rivets", rv.exprs(), "rivet")

# ------------------------------------------------------------- lock + padlock
comment("lock plate, staple ring, padlock")
YF = -HY
plate = [(-0.076, -0.142), (0.076, -0.142)] + arc(0.026, 0, 90, 5, 0.050, -0.022) + arc(0.026, 90, 180, 5, -0.050, -0.022)
part("lock_plate", ex_y([(x, ZT + z) for x, z in plate], YF - 0.022, YF + 0.006) + " | bevel(sharp, 0.005)", "brass")
RING_Z = ZT - 0.068
RING_Y = YF - 0.050
part("lock_ring", "torus(0.040, 0.011, segs=16, at=(0,%s,%s), rot=(0,90,0))" % (n(RING_Y), n(RING_Z)), "iron_dark")
part("lock_staple", "box(0.034,0.024,0.040, at=(0,%s,%s)) | bevel(all, 0.005)" % (n(YF - 0.028), n(RING_Z + 0.012)), "iron")
SH_R, SH_RZ = 0.013, 0.062
PAD_Y = RING_Y - 0.004
PAD_ZS = RING_Z - 0.040 + 0.011 + SH_R + 0.002 - SH_RZ      # shackle arc centre z
part("padlock_shackle", "arc_tube(center=(0,%s,%s), rx=0.046, rz=%s, start=0, end=180, r=%s)" % (n(PAD_Y), n(PAD_ZS - 0.012), n(SH_RZ + 0.012), n(SH_R)), "iron_dark")
half = [(0.060, 0.0), (0.074, -0.008), (0.081, -0.040), (0.086, -0.085), (0.083, -0.116), (0.071, -0.138), (0.048, -0.151)]
body = half + [(0.0, -0.156)] + [(-x, z) for x, z in half[::-1]]
KZ = -0.066
key = arc(0.017, -55, 235, 10, 0.0, KZ) + [(-0.010, KZ - 0.052), (0.010, KZ - 0.052)]
PAD_TOP = PAD_ZS + 0.004
part("padlock_body", ex_y(ccw([(x, PAD_TOP + z) for x, z in body]), PAD_Y - 0.027, PAD_Y + 0.027, [ccw([(x, PAD_TOP + z) for x, z in key])]) + " | bevel(sharp, 0.005)", "iron")
part("padlock_keyhole", "box(0.06,0.024,0.085, at=(0,%s,%s))" % (n(PAD_Y + 0.006), n(PAD_TOP + KZ - 0.018)), "black")

# -------------------------------------------------------------- side handles
comment("side ring handles")
HZ = ZT - 0.205
part("handle_rings", "torus(0.083, 0.015, segs=24, at=%s, rot=(0,90,0))" % p3([(sx * (HX + 0.032), 0, HZ) for sx in (-1, 1)]), "iron_dark")
part("handle_brackets", "box(0.056,0.105,0.058, at=%s) | bevel(all, 0.007)" % p3([(sx * (HX + 0.024), 0, HZ + 0.083) for sx in (-1, 1)]), "iron")

# -------------------------------------------------------------------- hinges
comment("back hinges")
part("hinge_knuckles", "cyl(0.015, 0.09, segs=12, axis=x, at=%s)" % p3([(sx * 0.31, YH, ZH) for sx in (-1, 1)]), "iron_dark")
part("hinge_leaves", "box(0.075,0.012,0.06, at=%s) | bevel(all, 0.003)" % p3([(sx * 0.31, HY + P_BAND + 0.004, ZT - 0.034) for sx in (-1, 1)]), "iron_dark")

# ======================================================================== LID
comment("lid (modelled closed, then rotated %g deg about the back hinge)" % LID_DEG)
part("lid_frame", ex_z(rect(HX - 0.002, HY - 0.002), ZL + 0.0015, ZC + 0.002, [rect(HX - WALL, HY - WALL)]), "wood_dark", LIDX)
part("lid_band", ex_z(rect(HX + P_BAND, HY + P_BAND), ZL, ZC, [rect(HX - 0.006, HY - 0.006)]) + " | bevel(sharp, 0.004)", "iron", LIDX)
part("lid_shell", ex_x(archpoly(RO - 0.008, RI), -(HX - 0.02), HX - 0.02) + mv(0, 0, ZC), "wood_dark", LIDX)
NPL = 6
pl = []
for i in range(NPL):
    a0, a1 = 180.0 * i / NPL + 1.1, 180.0 * (i + 1) / NPL - 1.1
    pl.append(ex_x(archpoly(RO, RO - 0.016, a0, a1, 5), -(HX - 0.003), HX - 0.003) + mv(0, 0, ZC))
union("lid_planks_a", pl[0::2], "wood", LIDX)
union("lid_planks_b", pl[1::2], "wood_light", LIDX)
# end caps: dark half-disc + 3 horizontal planks
RE = RO - 0.006
union("lid_ends", [ex_x([(RE, 0.0)] + arc(RE, 0, 180, 24)[1:], sx * (HX - 0.018) - 0.010, sx * (HX - 0.018) + 0.010) + mv(0, 0, ZC)
                   for sx in (-1, 1)], "wood_dark", LIDX)
ep = []
bounds = [0.004, 0.100, 0.196, RE]
for i in range(3):
    za, zb = bounds[i] + 0.004, bounds[i + 1] - 0.004
    if i == 2:
        a_lo = degrees(atan2(za, sqrt(RE * RE - za * za)))
        poly = arc(RE, a_lo, 180 - a_lo, 12)
    else:
        a_lo = degrees(atan2(za, sqrt(RE * RE - za * za)))
        a_hi = degrees(atan2(zb, sqrt(RE * RE - zb * zb)))
        poly = arc(RE, a_lo, a_hi, 4) + arc(RE, 180 - a_hi, 180 - a_lo, 4)
    for sx in (-1, 1):
        x0, x1 = (HX - 0.012, HX) if sx > 0 else (-HX, -HX + 0.012)
        ep.append((i, ex_x(ccw(poly), x0, x1) + mv(0, 0, ZC)))
union("lid_end_planks_a", [e for i, e in ep if i != 1], "wood", LIDX)
union("lid_end_planks_b", [e for i, e in ep if i == 1], "wood_light", LIDX)
# iron arch bands at both ends: wrap over the vault + ring on the end face
union("lid_band_wrap", [ex_x(archpoly(RO + P_BAND, RO - 0.012), min(sx * (HX - 0.078), sx * HX), max(sx * (HX - 0.078), sx * HX)) + mv(0, 0, ZC)
                        for sx in (-1, 1)], "iron", LIDX + " | smooth(angle=30)")
union("lid_band_arch", [ex_x(archpoly(RO + P_BAND, RO - 0.062), min(sx * HX, sx * (HX + P_BAND)), max(sx * HX, sx * (HX + P_BAND))) + mv(0, 0, ZC)
                        for sx in (-1, 1)], "iron", LIDX + " | smooth(angle=30)")
# brass straps over the vault, down the skirt front and back
strap = [(RO + P_BRASS, -SK + 0.002)] + arc(RO + P_BRASS, 0, 180, 30) + [(-(RO + P_BRASS), -SK + 0.002), (-(RO - 0.004), -SK + 0.002)] \
        + arc(RO - 0.004, 180, 0, 30) + [(RO - 0.004, -SK + 0.002)]
union("lid_straps", [ex_x(strap, sx * SX - SW / 2, sx * SX + SW / 2) + mv(0, 0, ZC) for sx in (-1, 1)], "brass", LIDX + " | smooth(angle=30)")
part("lid_strap_plates", "box(0.122,0.030,%s, at=%s) | bevel(all, 0.006)" % (
    n(SK + 0.030), p3([(sx * SX, -(HY + P_CAP - 0.004 - 0.015), ZL + (SK + 0.030) / 2 - 0.004) for sx in (-1, 1)])), "brass", LIDX)
union("lid_caps",
      [ex_z(lpoly(sx, sy, HX + P_CAP, HY + P_CAP, 0.135, P_CAP + 0.008), ZL - 0.003, ZC + 0.022) + " | bevel(sharp, 0.006)"
       for sx in (-1, 1) for sy in (-1, 1)], "brass", LIDX)
part("lid_hinge_leaves", "box(0.075,0.012,%s, at=%s) | bevel(all, 0.003)" % (n(SK - 0.006), p3([(sx * 0.31, HY + P_BAND + 0.004, ZL + SK / 2 + 0.004) for sx in (-1, 1)])), "iron_dark", LIDX)

# hasp: brass plate + iron knuckle on the lid, iron tongue hanging down
part("lid_hasp_plate", "box(0.175,0.030,0.058, at=(0,%s,%s)) | bevel(all, 0.006)" % (n(-(HY + 0.024 - 0.015)), n(ZL + 0.034)), "brass", LIDX)
KN = (0.0, -(HY + 0.030), ZL + 0.002)
part("lid_hasp_knuckle", "cyl(0.016, 0.125, segs=12, axis=x, at=(0,%s,%s))" % (n(KN[1]), n(KN[2])), "iron_dark", LIDX)
knw = lidp(*KN)
th = [(0.054, 0.010), (0.054, -0.030), (0.041, -0.046), (0.041, -0.112), (0.031, -0.142), (0.013, -0.160)]
tongue = th + [(0.0, -0.165)] + [(-x, z) for x, z in th[::-1]]
tkey = arc(0.013, -50, 230, 10, 0.0, -0.072) + [(-0.008, -0.118), (0.008, -0.118)]
part("lid_hasp_tongue", ex_y(ccw(tongue), -0.007, 0.007, [ccw(tkey)]) + " | bevel(sharp, 0.003)" + " | rot(-16,0,0)" + mv(*knw), "iron")

# lid rivets (positions computed closed, transformed in python)
lr_ = Rivets()


def lid_rivet(p, nrm, r=0.016):
    lr_.add(lidp(*p), lidn(*nrm), r)


def radial(x, phi, rad):
    c, s = cos(radians(phi)), sin(radians(phi))
    return (x, rad * c, ZC + rad * s), (0, c, s)


for sx in (-1, 1):
    for phi in (18, 47, 76, 104, 133, 162):
        lid_rivet(*radial(sx * (HX - 0.036), phi, RO + P_BAND))
    for phi in (9, 33, 57, 81, 99, 123, 147, 171):
        p, _ = radial(sx * (HX + P_BAND), phi, RO - 0.024)
        lid_rivet(p, (sx, 0, 0))
    for phi in (28, 59, 90, 121, 152):
        lid_rivet(*radial(sx * SX, phi, RO + P_BRASS))
    lid_rivet((sx * SX, -(HY + P_CAP - 0.004), ZL + 0.030), (0, -1, 0), 0.020)
    lid_rivet((sx * 0.058, -(HY + 0.024), ZL + 0.036), (0, -1, 0), 0.012)
    for sy in (-1, 1):
        lid_rivet((sx * (HX - 0.046), sy * (HY + P_CAP), ZL + 0.036), (0, sy, 0), 0.020)
        lid_rivet((sx * (HX + P_CAP), sy * (HY - 0.046), ZL + 0.036), (sx, 0, 0), 0.020)
union("lid_rivets", lr_.exprs(), "rivet")

# ================================================================== TREASURE
comment("treasure: coin bed + mound, loose coins, gems, goblets, pearls")
BED = ZT - 0.022
MA, MB, MH = HX - WALL + 0.002, HY - WALL + 0.002, 0.105


def heap_rho(x, y):
    return ((abs(x) / MA) ** 3 + (abs(y) / MB) ** 3) ** (1 / 3.0)


def heap(x, y):
    rho = min(1.0, heap_rho(x, y))
    return BED + MH * 0.5 * (1 + cos(pi * rho))


part("treasure_bed", "box(%s,%s,0.10, z0=%s)" % (n(WX - 2 * WALL + 0.004), n(DY - 2 * WALL + 0.004), n(BED - 0.10)), "gold_deep")
NM = 36
msecs = []
for rho in (1.0, 0.86, 0.72, 0.58, 0.44, 0.30, 0.14):
    pts = []
    for i in range(NM):
        t = 2 * pi * i / NM
        r = rho / ((abs(cos(t)) / MA) ** 3 + (abs(sin(t)) / MB) ** 3) ** (1 / 3.0)
        pts.append((r * cos(t), r * sin(t)))
    msecs.append("(%s,%s)" % (n(BED - 0.004 + MH * 0.5 * (1 + cos(pi * rho))), p2(pts)))
part("treasure_mound", "loft([%s])" % ",".join(msecs), "gold_deep", " | smooth(angle=60)")

CR, CT = 0.043, 0.012
COIN = [(0, 0), (CR, 0), (CR, CT), (CR - 0.008, CT), (CR - 0.011, CT - 0.003), (0, CT - 0.003)]
TQ = 21
coins = {}
placed = []


def slope_tilt(x, y, jit):
    e = 0.004
    dx = (heap(x + e, y) - heap(x - e, y)) / (2 * e)
    dy = (heap(x, y + e) - heap(x, y - e)) / (2 * e)
    rx = degrees(atan2(dy, 1.0)) + random.uniform(-jit, jit)
    ry = degrees(atan2(-dx, 1.0)) + random.uniform(-jit, jit)
    q = lambda v: max(-TQ, min(TQ, TQ * round(v / TQ)))
    return (q(rx), q(ry))


def scatter(count, mind, xr, yr, zlo, zhi, jit, inside=None, tries=20000):
    k = 0
    for _ in range(tries):
        if k >= count:
            break
        x, y = random.uniform(-xr, xr), random.uniform(-yr, yr)
        if inside and not inside(x, y):
            continue
        if any((x - a) ** 2 + (y - b) ** 2 < mind * mind for a, b, lay in placed if lay == zlo):
            continue
        placed.append((x, y, zlo))
        coins.setdefault(slope_tilt(x, y, jit), []).append((x, y, heap(x, y) + random.uniform(zlo, zhi)))
        k += 1


IX, IY = HX - WALL - CR - 0.004, HY - WALL - CR - 0.004
scatter(125, 0.057, IX, IY, 0.000, 0.008, 9)
scatter(40, 0.068, IX, IY, 0.012, 0.024, 16, inside=lambda x, y: heap_rho(x, y) < 0.8)
ce = []
for t, ps in sorted(coins.items()):
    ce.append("revolve(%s, segs=14, at=%s, rot=(%d,%d,0))" % (p2(COIN), p3(ps), t[0], t[1]))
# a few coins standing / leaning
ce.append("revolve(%s, segs=14, at=%s, rot=(72,0,0))" % (p2(COIN), p3([(-0.02, 0.085, heap(-0.02, 0.085) + 0.045), (0.30, 0.19, BED + 0.04)])))
ce.append("revolve(%s, segs=14, at=%s, rot=(-60,0,25))" % (p2(COIN), p3([(-0.18, -0.20, BED + 0.03), (0.13, -0.215, BED + 0.035)])))
NCOINS = sum(len(v) for v in coins.values()) + 4
for i, e in enumerate(ce):
    L.append("coins_%d = %s%s" % (i, e, mat("gold")))

# coins on / around the sand
sc_flat = [(-0.205, -0.455), (0.215, -0.475), (0.375, -0.445), (-0.625, -0.20), (0.665, -0.16), (-0.37, -0.70), (0.63, 0.20), (-0.60, 0.25)]
sc_tilt = [(-0.55, -0.13), (0.60, -0.26), (0.02, 0.44)]
part("sand_coins", "revolve(%s, segs=14, at=%s)" % (p2(COIN), p3([(x, y, sand_h(x, y) + 0.001) for x, y in sc_flat])), "gold")
part("sand_coins_tilted", "revolve(%s, segs=14, at=%s, rot=(14,-12,0))" % (p2(COIN), p3([(x, y, sand_h(x, y) + 0.008) for x, y in sc_tilt])), "gold")

# ---- gems
BRILL = [(0, -0.72), (1.0, 0.0), (0.84, 0.24), (0.52, 0.40), (0, 0.40)]
STEP = [(0, -0.50), (0.66, -0.26), (1.0, 0.0), (0.80, 0.22), (0.55, 0.34), (0, 0.34)]


def gem(name, prof, r, sxy, rx, ry, rz, pos, m, segs=8):
    pr = [(a * r, b * r) for a, b in prof]
    e = "revolve(%s, segs=%d) | rot(0,0,%s) | scale(%s,1,1) | flat() | rot(%s,0,0) | rot(0,%s,0) | rot(0,0,%s)%s" % (
        p2(pr), segs, n(180.0 / segs), n(sxy), n(rx), n(ry), n(rz), mv(*pos))
    part(name, e, m)


gem("gem_ruby_big", BRILL, 0.058, 1.25, 58, 0, 6, (0.030, -0.030, heap(0.03, -0.03) + 0.052), "ruby", 8)
gem("gem_ruby_left", BRILL, 0.047, 1.25, 42, 0, -22, (-0.290, -0.150, BED + 0.052), "ruby", 8)
gem("gem_ruby_right", BRILL, 0.044, 1.20, 30, 25, 30, (0.405, 0.000, BED + 0.055), "ruby", 8)
gem("gem_emerald_front", STEP, 0.054, 1.15, 40, 0, 14, (-0.050, -0.180, heap(-0.05, -0.18) + 0.040), "emerald")
gem("gem_emerald_back", STEP, 0.048, 1.20, 50, -15, -25, (0.130, 0.085, heap(0.13, 0.085) + 0.050), "emerald")
gem("gem_sapphire_left", BRILL, 0.044, 1.35, 35, -20, 35, (-0.150, 0.045, heap(-0.15, 0.045) + 0.045), "sapphire", 8)
gem("gem_sapphire_right", BRILL, 0.047, 1.35, 38, 15, -30, (0.375, -0.140, BED + 0.052), "sapphire", 8)

# ---- goblets
GOB = [(0, 0), (0.046, 0), (0.046, 0.007), (0.022, 0.017), (0.013, 0.030), (0.013, 0.046), (0.034, 0.058), (0.060, 0.074),
       (0.077, 0.100), (0.083, 0.132), (0.086, 0.166), (0.080, 0.166), (0.076, 0.132), (0.069, 0.103), (0.052, 0.083), (0, 0.076)]


def goblet(tag, ry, rz, pos):
    post = " | rot(0,%s,0) | rot(0,0,%s)%s" % (n(ry), n(rz), mv(*pos))
    part("goblet_%s" % tag, "revolve(%s, segs=20) | smooth(angle=50)" % p2(GOB), "goblet", post)
    part("goblet_%s_band" % tag, "torus(0.079, 0.0055, segs=16, at=(0,0,0.104))", "silver", post)
    for j, (m, off) in enumerate((("emerald", 0.0), ("amethyst", 45.0))):
        pts = [(0.083 * cos(radians(off + 90 * i)), 0.083 * sin(radians(off + 90 * i)), 0.136) for i in range(4)]
        part("goblet_%s_gems_%s" % (tag, "ab"[j]), "sphere(0.013, segs=8, at=%s)" % p3(pts), m, post)


goblet("left", -42, -20, (-0.200, 0.015, BED + 0.068))
goblet("right", 44, 18, (0.230, 0.045, BED + 0.064))

# ---- pearls
PR = 0.016


def resample(path, step, closed=False):
    pts = list(path) + ([path[0]] if closed else [])
    out = [pts[0]]
    need = step
    for a, b in zip(pts[:-1], pts[1:]):
        seg = sqrt(sum((b[i] - a[i]) ** 2 for i in range(3)))
        pos = 0.0
        while seg - pos >= need:
            pos += need
            t = pos / seg
            out.append(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))
            need = step
        need -= seg - pos
    if closed and sqrt(sum((out[-1][i] - out[0][i]) ** 2 for i in range(3))) < step * 0.7:
        out.pop()
    return out


def smooth_path(ctrl, closed, k=8):
    """Catmull-Rom through control points."""
    m = len(ctrl)
    out = []
    rng = range(m) if closed else range(m - 1)
    for i in rng:
        p0 = ctrl[(i - 1) % m] if closed or i > 0 else ctrl[0]
        p1, p2_ = ctrl[i], ctrl[(i + 1) % m]
        p3_ = ctrl[(i + 2) % m] if closed or i + 2 < m else ctrl[-1]
        for j in range(k):
            t = j / k
            out.append(tuple(0.5 * ((2 * p1[d]) + (-p0[d] + p2_[d]) * t + (2 * p0[d] - 5 * p1[d] + 4 * p2_[d] - p3_[d]) * t * t
                                    + (-p0[d] + 3 * p1[d] - 3 * p2_[d] + p3_[d]) * t ** 3) for d in range(3)))
    if not closed:
        out.append(ctrl[-1])
    return out


pz = lambda x, y: heap(x, y) + CT + PR * 0.8
loop_r = [(0.215 + 0.125 * cos(2 * pi * i / 12), -0.125 + 0.078 * sin(2 * pi * i / 12)) for i in range(12)]
pearls = resample(smooth_path([(x, y, pz(x, y)) for x, y in loop_r], True), PR * 2.02, True)
YP = YF - P_BAND - PR * 0.9
left = [(-0.215, -0.035), (-0.150, -0.105), (-0.215, -0.185), (-0.265, -0.245)]
lp = [(x, y, pz(x, y)) for x, y in left]
lp += [(-0.262, YF + 0.005, ZT + PR + 0.004), (-0.266, YP, ZT - 0.030), (-0.285, YP, ZT - 0.074), (-0.310, YP, ZT - 0.088),
       (-0.334, YP, ZT - 0.070), (-0.348, YP - 0.002, ZT - 0.024), (-0.350, YF + 0.010, ZT + PR + 0.005)]
lp += [(x, y, pz(x, y)) for x, y in [(-0.375, -0.215), (-0.385, -0.120), (-0.320, -0.050)]]
pearls += resample(smooth_path(lp, True), PR * 2.02, True)
part("pearls", "sphere(%s, segs=8, at=%s)" % (n(PR), p3(pearls)), "pearl", " | smooth(angle=80)")

# ================================================================= SEA LIFE
comment("barnacles, seaweed, slime, moss")
BARN = [(0, 0), (0.030, 0), (0.026, 0.012), (0.017, 0.027), (0.0105, 0.030), (0.008, 0.016), (0, 0.014)]


def barn_scaled(k):
    return [(a * k, b * k) for a, b in BARN]


be = []
for x, dz, k in [(-0.372, -0.108, 1.0), (-0.322, -0.118, 0.9), (-0.345, -0.160, 1.05)]:
    be.append("revolve(%s, segs=12, at=(%s,%s,%s), rot=(90,0,0))" % (p2(barn_scaled(k)), n(x), n(YF + 0.003), n(ZT + dz)))
union("barnacles", be, "barnacle")
bl = []
for x, phi, k in [(0.318, 93, 1.0), (0.362, 103, 0.92), (0.343, 80, 0.85)]:
    p, nr = radial(x, phi, RO - 0.003)
    pw, nw = lidp(*p), lidn(*nr)
    bl.append("revolve(%s, segs=12, at=%s, rot=(%s,0,0))" % (p2(barn_scaled(k)), p3([pw]), n(degrees(atan2(-nw[1], nw[2])))))
union("lid_barnacles", bl, "barnacle")


def frond(bx, bz, h, w, amp, phase, lean=0.0, k=10):
    left_, right_ = [], []
    for i in range(k + 1):
        t = i / k
        cx = bx + lean * h * t + amp * sin(phase + t * pi * 2.3) * (0.25 + t)
        cz = bz + h * t
        hw = w * (1 - t) ** 0.65 * (0.78 + 0.22 * cos(t * pi * 3.2 + phase))
        if i == k:
            left_.append((cx, cz))
        else:
            left_.append((cx - hw, cz))
            right_.append((cx + hw, cz))
    return ccw(left_ + right_[::-1])


def drip_poly(x0, x1, ztop, base, drips, k=30):
    pts = [(x0, ztop), (x1, ztop)]
    for i in range(1, k):
        x = x1 - (x1 - x0) * i / k
        e = sin(pi * i / k) ** 0.5
        d = (base + sum(a * exp(-((x - xc) / w) ** 2) for xc, a, w in drips)) * e
        pts.append((x, ztop - d))
    return ccw(pts)


def blob(cx, cy, rx, ry, seed, k=18, rough=0.22):
    rnd = random.Random(seed)
    return [(cx + rx * (1 + rough * (rnd.random() * 2 - 1)) * cos(2 * pi * i / k),
             cy + ry * (1 + rough * (rnd.random() * 2 - 1)) * sin(2 * pi * i / k)) for i in range(k)]


# seaweed fronds growing up the front-left of the body
fr = [frond(-0.385, Z0 + 0.020, 0.185, 0.020, 0.012, 0.3, 0.05), frond(-0.342, Z0 + 0.020, 0.250, 0.022, 0.014, 2.0, -0.02),
      frond(-0.300, Z0 + 0.020, 0.150, 0.018, 0.010, 4.0, 0.10)]
union("seaweed_front", [ex_y(f, YF - 0.019 - 0.001 * i, YF + 0.004) for i, f in enumerate(fr)], "seaweed")
# slime dripping over the rim: front right, and right side near the front
sf = drip_poly(0.264, 0.360, ZT + 0.005, 0.048, [(0.330, 0.175, 0.014), (0.288, 0.065, 0.011)])
part("slime_front", ex_y(sf, YF - 0.021, YF + 0.022), "seaweed")
ss = drip_poly(-0.188, -0.060, ZT + 0.005, 0.045, [(-0.145, 0.150, 0.015), (-0.095, 0.055, 0.012)])
part("slime_side", ex_x(ss, HX - 0.022, HX + 0.021), "seaweed")
# moss patches low on the body
mo = [ex_y(blob(0.365, Z0 + 0.115, 0.060, 0.050, 3), YF - 0.005, YF + 0.004),
      ex_y(blob(-0.130, Z0 + 0.095, 0.070, 0.030, 5), YF - 0.005, YF + 0.004),
      ex_y(blob(-0.385, Z0 + 0.100, 0.035, 0.040, 9), YF - 0.0045, YF + 0.004),
      ex_x(blob(-0.150, Z0 + 0.110, 0.070, 0.045, 7), HX - 0.004, HX + 0.005),
      ex_x(blob(0.170, Z0 + 0.105, 0.060, 0.040, 8), HX - 0.004, HX + 0.005),
      ex_x(blob(0.020, Z0 + 0.120, 0.090, 0.045, 12), -HX - 0.005, -HX + 0.004)]
union("moss", mo, "moss")

# rust blotches on the iron
ru = []
for i, (x, z, rx, ry) in enumerate([(-0.105, ZT - 0.036, 0.055, 0.020), (0.120, ZT - 0.030, 0.040, 0.018), (0.02, Z0 + 0.026, 0.07, 0.016),
                                    (-0.30, Z0 + 0.024, 0.04, 0.014), (0.34, ZT - 0.040, 0.03, 0.016)]):
    ru.append(ex_y(blob(x, z, rx, ry, 30 + i), YF - P_BAND - 0.002, YF - P_BAND + 0.002))
for i, (x, z, rx, ry) in enumerate([(-(HX - 0.036), Z0 + 0.20, 0.022, 0.05), (HX - 0.036, Z0 + 0.29, 0.022, 0.04)]):
    ru.append(ex_y(blob(x, z, rx, ry, 40 + i), YF - P_STRAP - 0.002, YF - P_STRAP + 0.002))
for i, (y, z, rx, ry) in enumerate([(0.06, ZT - 0.034, 0.06, 0.02), (-0.05, Z0 + 0.026, 0.05, 0.015)]):
    ru.append(ex_x(blob(y, z, rx, ry, 50 + i), HX + P_BAND - 0.002, HX + P_BAND + 0.002))
for i, (y, z, rx, ry) in enumerate([(-(HY - 0.036), Z0 + 0.27, 0.022, 0.05), (HY - 0.036, Z0 + 0.18, 0.02, 0.04)]):
    ru.append(ex_x(blob(y, z, rx, ry, 60 + i), HX + P_STRAP - 0.002, HX + P_STRAP + 0.002))
union("rust", ru, "rust")
lru = [ex_y(blob(x, ZL + SK / 2, rx, 0.017, 70 + i), YF - P_BAND - 0.002, YF - P_BAND + 0.002) for i, (x, rx) in enumerate([(-0.10, 0.03), (0.115, 0.022), (0.33, 0.03), (-0.34, 0.022)])]
lru += [ex_x(blob(y, ZC + z, 0.03, 0.016, 80 + i), HX + P_BAND - 0.002, HX + P_BAND + 0.002) for i, (y, z) in enumerate([(-0.20, 0.175), (0.10, 0.255)])]
union("lid_rust", lru, "rust", LIDX)

# decals on the curved lid: prism (aimed radially) intersected with a thin shell hugging the vault
L.append("_lidskin = " + ex_x(archpoly(RO + 0.011, RO - 0.006, 2, 178, 30), -(HX - 0.08), HX - 0.08))


def lid_decal(poly, phi0):
    return "extrude2d(%s, 0.05, 0.6) | rot(%s,0,0) | intersect(_lidskin)%s" % (p2(ccw(poly)), n(phi0 - 90), mv(0, 0, ZC))


lw = [lid_decal(frond(-0.352, -0.115, 0.215, 0.020, 0.013, 1.0, 0.04), 128),
      lid_decal(frond(-0.310, -0.115, 0.150, 0.017, 0.010, 3.2, 0.10), 128)]
union("lid_seaweed", lw, "seaweed", LIDX)
part("lid_moss", lid_decal(blob(0.330, 0.0, 0.052, 0.085, 21, 14, 0.35), 132), "moss", LIDX)
# frond on the right end cap of the lid
part("lid_seaweed_end", ex_x(frond(0.135, 0.012, 0.175, 0.020, 0.012, 0.8, -0.12), HX - 0.004, HX + P_BAND + 0.006) + mv(0, 0, ZC), "seaweed", LIDX)

print("# Sunken pirate treasure chest -- generated by gen_chest.py (do not edit by hand)")
print("# coins in chest: %d, pearls: %d, body rivets: %d, lid rivets: %d" % (NCOINS, len(pearls), rv.count(), lr_.count()))
print("\n".join(L))
