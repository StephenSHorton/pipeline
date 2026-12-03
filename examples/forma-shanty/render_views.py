# blender -b -P render_views.py -- in.glb outprefix size az:el[,az:el...] [bg=white|grey]
import bpy, sys, math
from mathutils import Vector
a = sys.argv[sys.argv.index("--")+1:]
glb, prefix, size, views = a[0], a[1], int(a[2]), a[3]
bg = a[4] if len(a) > 4 else "white"
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
try: sc.render.engine = "BLENDER_EEVEE_NEXT"
except TypeError:
    try: sc.render.engine = "BLENDER_EEVEE"
    except TypeError: sc.render.engine = "CYCLES"
sc.render.resolution_x = sc.render.resolution_y = size
sc.render.film_transparent = False
sc.view_settings.view_transform = "Standard"
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
bgn = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
bgn.inputs[0].default_value = (1,1,1,1) if bg == "white" else (0.62,0.64,0.66,1)
bgn.inputs[1].default_value = 0.9
bpy.ops.import_scene.gltf(filepath=glb)
objs = [o for o in sc.objects if o.type == "MESH"]
lo = Vector((1e9,)*3); hi = Vector((-1e9,)*3)
for o in objs:
    for c in o.bound_box:
        p = o.matrix_world @ Vector(c); lo = Vector(map(min, lo, p)); hi = Vector(map(max, hi, p))
ctr = (lo+hi)/2; rad = (hi-lo).length/2
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sc.collection.objects.link(sun)
sun.data.energy = 3.0; sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(30))
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.lens = 85
dist = rad / math.tan(cam.data.angle/2) * 1.08
for v in views.split(","):
    az, el = map(float, v.split(":"))
    A, E = math.radians(az), math.radians(el)
    # glTF Y-up, front camera on +Z; blender imports Y-up as Z-up with glTF +Z -> blender -Y
    d = Vector((math.cos(E)*math.sin(A), -math.cos(E)*math.cos(A), math.sin(E)))
    cam.location = ctr + d*dist
    cam.rotation_euler = (ctr - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = f"{prefix}_az{int(az)}_el{int(el)}.png"
    bpy.ops.render.render(write_still=True)
