import bpy, math, random
from mathutils import Vector
random.seed(7)
OUT = "/Users/fsaint/git/3d/track_a/opus_low/"
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

def mat(name, col, met=0.0, rough=0.6, emit=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*col, 1)
    b.inputs["Metallic"].default_value = met
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = 0.3
    return m
M = dict(
    wood=mat("Wood", (0.13, 0.17, 0.15), 0, 0.85),
    wood2=mat("WoodDark", (0.08, 0.10, 0.09), 0, 0.9),
    iron=mat("Iron", (0.22, 0.22, 0.23), 0.8, 0.55),
    brass=mat("Brass", (0.55, 0.38, 0.14), 1.0, 0.4),
    gold=mat("Gold", (1.0, 0.68, 0.18), 1.0, 0.25),
    pearl=mat("Pearl", (0.92, 0.88, 0.80), 0.1, 0.25),
    ruby=mat("Ruby", (0.85, 0.02, 0.12), 0, 0.05, (0.4, 0, 0.05)),
    emer=mat("Emerald", (0.02, 0.7, 0.1), 0, 0.05, (0, 0.3, 0.05)),
    saph=mat("Sapphire", (0.03, 0.15, 0.9), 0, 0.05, (0, 0.05, 0.4)),
    algae=mat("Algae", (0.25, 0.45, 0.08), 0, 0.8),
    barn=mat("Barnacle", (0.75, 0.72, 0.65), 0, 0.8),
    sand=mat("Sand", (0.72, 0.58, 0.38), 0, 0.95),
)

def setm(o, m):
    o.data.materials.clear(); o.data.materials.append(m); return o
def box(loc, size, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object; o.scale = (size[0]/2, size[1]/2, size[2]/2); return setm(o, m)
def cyl(loc, r, d, m, rot=(0, 0, 0), v=16):
    bpy.ops.mesh.primitive_cylinder_add(vertices=v, radius=r, depth=d, location=loc, rotation=rot)
    return setm(bpy.context.object, m)
def sph(loc, r, m, seg=8, ring=6, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=ring, radius=r, location=loc)
    o = bpy.context.object; o.scale = scale; return setm(o, m)
def torus(loc, R, r, m, rot=(0, 0, 0), maj=16, mn=6):
    bpy.ops.mesh.primitive_torus_add(location=loc, rotation=rot, major_radius=R, minor_radius=r, major_segments=maj, minor_segments=mn)
    return setm(bpy.context.object, m)
def gem(loc, r, m, rot):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=3, radius=r, location=loc, rotation=rot)
    o = bpy.context.object; o.scale = (1, 1, 0.65); return setm(o, m)
def join(objs, name, origin=None):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.object; o.name = name
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if origin is not None:
        sc.cursor.location = origin
        bpy.ops.object.origin_set(type='ORIGIN_CURSOR')
    return o

W, D, H = 1.0, 0.64, 0.52
Z0 = 0.07  # sand top under chest
ZT = Z0 + H
R = D/2

# ---------- Sand ----------
bpy.ops.mesh.primitive_circle_add(vertices=40, radius=1, fill_type='NOTHING')
sand = bpy.context.object
bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.object.mode_set(mode='OBJECT')
import bmesh
bm = bmesh.new(); rings = 6; segs = 40; verts = []
for i in range(rings + 1):
    t = i / rings; row = []
    for j in range(segs):
        a = j / segs * 2 * math.pi
        rad = 0.88 + 0.12 * math.sin(3 * a + 1) + 0.06 * math.sin(7 * a)
        x = math.cos(a) * rad * 0.95 * t; y = math.sin(a) * rad * 0.8 * t
        z = Z0 * (1 - t ** 2.5) + random.uniform(-0.004, 0.004) * (0 < t < 1)
        row.append(bm.verts.new((x, y, max(z, 0))))
    verts.append(row)
for i in range(rings):
    for j in range(segs):
        bm.faces.new((verts[i][j], verts[i+1][j], verts[i+1][(j+1) % segs], verts[i][(j+1) % segs]))
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
bm.to_mesh(sand.data); bm.free()
setm(sand, M['sand']); sand.name = "Sand"
for p in sand.data.polygons: p.use_smooth = True
coins = []
for (x, y, rz) in [(-0.55, -0.55, 0.1), (-0.2, -0.62, 0.5), (0.1, -0.6, -0.3), (0.75, -0.3, 0.2), (-0.8, -0.2, 0.0)]:
    coins.append(cyl((x, y, 0.025), 0.045, 0.012, M['gold'], rot=(0.15, rz, 0), v=14))
sand = join([sand] + coins, "Sand")

# ---------- Body ----------
parts = []
th = 0.04
parts.append(box((0, 0, Z0 + 0.02), (W, D, 0.04), M['wood2']))
for sx, sy, w_, d_ in [(0, -1, W, th), (0, 1, W, th), (-1, 0, th, D), (1, 0, th, D)]:
    for k in range(3):  # planks
        h = H / 3
        z = Z0 + h * (k + 0.5)
        off = 0.006 * (k % 2)
        parts.append(box((sx * (W/2 - th/2) + sx * off, sy * (D/2 - th/2) + sy * off, z),
                         (w_ - 0.004, d_, h - 0.012), M['wood'] if k != 1 else M['wood2'] if False else M['wood']))
# iron edge bands (vertical corners + top/bottom rims)
bw = 0.06
for sx in (-1, 1):
    for sy in (-1, 1):
        parts.append(box((sx * W/2, sy * D/2, Z0 + H/2), (bw, bw, H), M['iron']))
        parts.append(box((sx * (W/2 - 0.02), sy * (D/2 - 0.02), ZT - 0.05), (0.1, 0.1, 0.1), M['brass']))
        parts.append(box((sx * (W/2 - 0.02), sy * (D/2 - 0.02), Z0 + 0.05), (0.1, 0.1, 0.1), M['brass']))
for z in (Z0 + 0.025, ZT - 0.02):
    parts.append(box((0, 0, z), (W + 0.02, D + 0.02, 0.045), M['iron']))
# brass straps front/back with rivets
for x in (-0.25, 0.25):
    for sy in (-1, 1):
        parts.append(box((x, sy * (D/2 + 0.008), Z0 + H/2), (0.075, 0.02, H), M['brass']))
        for z in (Z0 + 0.12, Z0 + 0.26, Z0 + 0.40):
            parts.append(sph((x, sy * (D/2 + 0.02), z), 0.013, M['iron'], 6, 4))
# corner rivets
for sx in (-1, 1):
    for z in (Z0 + 0.15, Z0 + 0.27, Z0 + 0.39):
        parts.append(sph((sx * W/2, -D/2 - 0.03, z), 0.012, M['iron'], 6, 4))
# hasp plate on body + padlock
parts.append(box((0, -D/2 - 0.012, ZT - 0.08), (0.12, 0.02, 0.12), M['brass']))
parts.append(torus((0, -D/2 - 0.04, ZT - 0.13), 0.035, 0.01, M['iron'], rot=(0, math.pi/2, 0), maj=12))
lock = box((0, -D/2 - 0.05, ZT - 0.24), (0.13, 0.05, 0.12), M['iron'])
parts.append(lock)
parts.append(cyl((0, -D/2 - 0.076, ZT - 0.245), 0.012, 0.01, M['wood2'], rot=(math.pi/2, 0, 0), v=8))
parts.append(torus((0, -D/2 - 0.05, ZT - 0.18), 0.04, 0.011, M['iron'], rot=(math.pi/2, 0, 0), maj=12))
# side ring handles
for sx in (-1, 1):
    parts.append(box((sx * (W/2 + 0.01), 0, ZT - 0.14), (0.02, 0.08, 0.07), M['iron']))
    parts.append(torus((sx * (W/2 + 0.025), 0, ZT - 0.21), 0.07, 0.013, M['iron'], rot=(0, math.pi/2, 0), maj=16))
# algae + barnacles on body
for (x, y, z, sx_, sz_) in [(-0.38, -D/2 - 0.012, Z0 + 0.12, 0.05, 0.14), (0.38, -D/2 - 0.012, ZT - 0.12, 0.06, 0.12), (0.1, -D/2 - 0.012, Z0 + 0.06, 0.12, 0.04)]:
    parts.append(box((x, y, z), (sx_, 0.006, sz_), M['algae']))
parts.append(box((W/2 + 0.012, -0.15, Z0 + 0.12), (0.006, 0.1, 0.1), M['algae']))
for (x, z) in [(-0.43, ZT - 0.13), (-0.39, ZT - 0.16), (-0.44, ZT - 0.18)]:
    parts.append(cyl((x, -D/2 - 0.02, z), 0.016, 0.025, M['barn'], rot=(math.pi/2, 0, 0), v=8))
body = join(parts, "ChestBody")

# ---------- Treasure ----------
tp = []
tp.append(box((0, 0, ZT - 0.08), (W - 0.08, D - 0.08, 0.12), M['gold']))
for i in range(160):
    x = random.uniform(-0.44, 0.44); y = random.uniform(-0.26, 0.26)
    hump = 0.07 * math.cos(x * 2.5) * math.cos(y * 3.5)
    z = ZT - 0.03 + hump + random.uniform(0, 0.04)
    tp.append(cyl((x, y, z), 0.04, 0.01, M['gold'], rot=(random.uniform(-0.6, 0.6), random.uniform(-0.6, 0.6), 0), v=12))
for (x, y, m, r) in [(-0.05, -0.05, 'ruby', 0.07), (-0.22, -0.18, 'ruby', 0.05), (0.32, 0.05, 'ruby', 0.05),
                     (-0.18, 0.08, 'emer', 0.05), (0.05, 0.12, 'emer', 0.045), (-0.3, 0.12, 'saph', 0.04), (0.2, -0.16, 'saph', 0.055)]:
    tp.append(gem((x, y, ZT + 0.07), r, M[m], (random.uniform(-0.5, 0.5), random.uniform(-0.5, 0.5), 0)))
# goblets
for (x, y, tilt) in [(-0.3, 0.02, 0.5), (0.27, -0.02, -0.45)]:
    gp = []
    gp.append(cyl((0, 0, 0), 0.05, 0.015, M['gold'], v=12))
    gp.append(cyl((0, 0, 0.05), 0.012, 0.09, M['gold'], v=8))
    bpy.ops.mesh.primitive_cone_add(vertices=14, radius1=0.035, radius2=0.075, depth=0.1, location=(0, 0, 0.14), end_fill_type='NOTHING')
    c = setm(bpy.context.object, M['gold']); s = c.modifiers.new("s", 'SOLIDIFY'); s.thickness = 0.006
    bpy.ops.object.modifier_apply(modifier="s"); gp.append(c)
    for k in range(4):
        a = k * math.pi / 2
        gp.append(sph((0.062 * math.cos(a), 0.062 * math.sin(a), 0.15), 0.012, M['ruby' if k % 2 else 'emer'], 6, 4))
    g = join(gp, "g")
    g.location = (x, y, ZT + 0.05); g.rotation_euler = (0.2, tilt, 0)
    tp.append(g)
# pearl strands
for (cx, cy, rr, n) in [(-0.3, -0.2, 0.12, 22), (0.05, -0.15, 0.14, 24)]:
    for k in range(n):
        a = k / n * 2 * math.pi
        px = cx + rr * math.cos(a); py = cy + 0.5 * rr * math.sin(a)
        pz = ZT + 0.04 + 0.03 * math.sin(a * 2)
        if py < -D/2 + 0.04: py = -D/2 + 0.02; pz = ZT - 0.04 - 0.08 * abs(math.cos(a))
        tp.append(sph((px, py, pz), 0.014, M['pearl'], 8, 5))
treasure = join(tp, "Treasure")

# ---------- Lid (built closed, hinge at origin) ----------
lp = []
hinge = Vector((0, R, ZT))
def lid_shell(radius, length, m, depth=0.0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=radius, depth=length, rotation=(0, math.pi/2, 0), location=(0, 0, ZT))
    o = setm(bpy.context.object, m)
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='DESELECT'); bpy.ops.object.mode_set(mode='OBJECT')
    for v in o.data.vertices:
        if v.co.x > 1e-4: v.select = True  # local x maps to -world z
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.delete(type='VERT'); bpy.ops.object.mode_set(mode='OBJECT')
    return o
outer = lid_shell(R, W, M['wood'])
s = outer.modifiers.new("s", 'SOLIDIFY'); s.thickness = 0.04; s.offset = -1
bpy.ops.object.modifier_apply(modifier="s")
for p in outer.data.polygons: p.use_smooth = False
lp.append(outer)
# end caps
for sx in (-1, 1):
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=R, depth=0.035, rotation=(0, math.pi/2, 0), location=(sx * (W/2 - 0.018), 0, ZT))
    c = setm(bpy.context.object, M['wood2'])
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='DESELECT'); bpy.ops.object.mode_set(mode='OBJECT')
    for v in c.data.vertices:
        if v.co.x > 1e-4: v.select = True
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.delete(type='VERT'); bpy.ops.object.mode_set(mode='OBJECT')
    lp.append(c)
# iron end bands & brass straps (arches)
def arch(x, width, radius, m, thick):
    o = lid_shell(radius, width, m); o.location.x = x
    s = o.modifiers.new("s", 'SOLIDIFY'); s.thickness = thick; s.offset = 1
    bpy.ops.object.modifier_apply(modifier="s"); return o
for sx in (-1, 1):
    lp.append(arch(sx * (W/2 - 0.02), 0.06, R, M['iron'], 0.018))
for x in (-0.25, 0.25):
    lp.append(arch(x, 0.075, R, M['brass'], 0.014))
    for a in (20, 55, 90, 125, 160):
        t = math.radians(a)
        lp.append(sph((x, R * math.cos(t), ZT + (R + 0.016) * math.sin(t)), 0.012, M['iron'], 6, 4))
# lid rim bands
lp.append(box((0, -R, ZT + 0.025), (W + 0.02, 0.04, 0.05), M['iron']))
lp.append(box((0, R, ZT + 0.025), (W + 0.02, 0.04, 0.05), M['iron']))
for sx in (-1, 1):
    lp.append(box((sx * (W/2 - 0.03), -R - 0.01, ZT + 0.05), (0.11, 0.05, 0.1), M['brass']))
# hasp
lp.append(box((0, -R - 0.025, ZT + 0.03), (0.12, 0.02, 0.07), M['brass']))
lp.append(cyl((0, -R - 0.04, ZT + 0.01), 0.012, 0.13, M['iron'], rot=(0, math.pi/2, 0), v=8))
lp.append(box((0, -R - 0.04, ZT - 0.05), (0.06, 0.012, 0.11), M['iron']))
# barnacles + algae on lid
for (x, a) in [(0.32, 70), (0.37, 75), (0.30, 80)]:
    t = math.radians(a)
    lp.append(cyl((x, R * math.cos(t), ZT + (R + 0.01) * math.sin(t)), 0.02, 0.03, M['barn'], rot=(math.pi/2 - t, 0, 0), v=8))
for (x, a) in [(-0.4, 40), (0.1, 30), (0.42, 120)]:
    t = math.radians(a)
    lp.append(box((x, (R + 0.003) * math.cos(t), ZT + (R + 0.003) * math.sin(t)), (0.07, 0.006, 0.1), M['algae'], rot=(math.pi/2 - t, 0, 0)))
lid = join(lp, "Lid", origin=hinge)
lid.rotation_euler = (math.radians(-45), 0, 0)

# ---------- Export ----------
for o in sc.objects:
    if o.type == 'MESH':
        for p in o.data.polygons:
            if o.name == "Sand": p.use_smooth = True
bpy.ops.export_scene.gltf(filepath=OUT + "chest.glb", export_format='GLB', export_apply=True, export_yup=True)

dg = bpy.context.evaluated_depsgraph_get(); tris = 0
for o in sc.objects:
    if o.type == 'MESH':
        me = o.evaluated_get(dg).to_mesh(); me.calc_loop_triangles(); tris += len(me.loop_triangles)
        print("OBJ", o.name, len(me.loop_triangles)); o.evaluated_get(dg).to_mesh_clear()
print("TRIS", tris)

# ---------- Preview ----------
world = bpy.data.worlds.new("W"); sc.world = world; world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.8, 0.8, 0.8, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.35
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc.collection.objects.link(cam)
cam.location = (1.7, -2.4, 1.7); cam.data.lens = 50
tgt = Vector((0, 0, 0.45)); cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
sc.camera = cam
for loc, e in [((2, -2, 3), 250), ((-3, -1, 2), 80)]:
    L = bpy.data.objects.new("L", bpy.data.lights.new("L", 'AREA')); L.data.energy = e; L.data.size = 3
    L.location = loc; L.rotation_euler = (Vector((0, 0, 0.4)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.collection.objects.link(L)
sc.render.engine = 'BLENDER_EEVEE'
sc.render.resolution_x = sc.render.resolution_y = 1024
sc.render.filepath = OUT + "preview.png"
bpy.ops.render.render(write_still=True)
