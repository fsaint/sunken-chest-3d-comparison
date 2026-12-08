"""Render a .glb with a fixed camera rig and lighting, so all runs are comparable.

Usage:
  Blender -b --factory-startup -P tools/render_glb.py -- <in.glb> <out_dir> [label]

Writes <out_dir>/three_quarter.png, front.png, side.png (1024x1024, EEVEE)
and <out_dir>/stats.json (triangles, objects, materials, bbox, has "Lid").
"""
import bpy, sys, os, json, math
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, out_dir = argv[0], argv[1]
os.makedirs(out_dir, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
meshes = [o for o in scene.objects if o.type == "MESH"]

# ---- stats ----
dg = bpy.context.evaluated_depsgraph_get()
tris = verts = 0
for o in meshes:
    m = o.evaluated_get(dg).to_mesh()
    m.calc_loop_triangles()
    tris += len(m.loop_triangles)
    verts += len(m.vertices)
    o.evaluated_get(dg).to_mesh_clear()
corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector((min(c[i] for c in corners) for i in range(3)))
hi = Vector((max(c[i] for c in corners) for i in range(3)))
center, size = (lo + hi) / 2, hi - lo
radius = max(size) * 0.5
stats = {
    "file": src,
    "triangles": tris,
    "vertices": verts,
    "objects": sorted(o.name for o in scene.objects),
    "mesh_objects": len(meshes),
    "materials": sorted({s.material.name for o in meshes for s in o.material_slots if s.material}),
    "bbox_size_m": [round(v, 3) for v in size],
    "bbox_min_z": round(lo.z, 3),
    "has_lid": any(o.name.lower().startswith("lid") for o in scene.objects),
    "file_kb": round(os.path.getsize(src) / 1024, 1),
}
with open(os.path.join(out_dir, "stats.json"), "w") as f:
    json.dump(stats, f, indent=2)

# ---- render setup ----
eng = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
scene.render.engine = eng
scene.render.resolution_x = scene.render.resolution_y = 1024
scene.render.film_transparent = False
scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"

world = bpy.data.worlds.new("W")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.8, 0.8, 0.8, 1)
bg.inputs[1].default_value = 0.6

# ground (shadow catcher look: light grey)
bpy.ops.mesh.primitive_plane_add(size=500, location=(center.x, center.y, lo.z))
ground = bpy.context.object
gm = bpy.data.materials.new("Ground")
gm.use_nodes = True
gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.75, 0.75, 0.75, 1)
gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
ground.data.materials.append(gm)

def light(name, kind, energy, rot, size=None):
    d = bpy.data.lights.new(name, kind)
    d.energy = energy
    if size is not None and hasattr(d, "angle"):
        d.angle = size
    o = bpy.data.objects.new(name, d)
    o.rotation_euler = [math.radians(a) for a in rot]
    scene.collection.objects.link(o)

light("Key", "SUN", 3.5, (50, 0, 35), math.radians(8))
light("Fill", "SUN", 1.0, (60, 0, -120), math.radians(30))
light("Rim", "SUN", 1.5, (70, 0, 180), math.radians(10))

cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 85
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

# glTF import is +Y up -> Blender Z up; the asset front faces -Y.
views = {
    "three_quarter": (35, 22),   # azimuth deg from front toward +X, elevation deg
    "front": (0, 8),
    "side": (90, 8),
}
fov = 2 * math.atan(36 / 2 / cam_data.lens)
sphere = size.length * 0.5  # bounding-sphere radius, so any view angle fits
dist = sphere * 0.8 / math.sin(fov / 2)
for name, (az, el) in views.items():
    a, e = math.radians(az), math.radians(el)
    off = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * dist
    cam.location = center + off
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(out_dir, f"{name}.png")
    bpy.ops.render.render(write_still=True)

print("STATS", json.dumps(stats))
