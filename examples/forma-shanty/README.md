# Forma shanty, painted by Hunyuan Paint (horton#1121)

Crafted shape, AI surface: a corrugated-tin shanty modelled in Forma, built through the 3D stage's Build step,
then painted by Hunyuan Paint (`bin/hy3d paint`). Paint changed no vertex.

![painted](painted.jpg)

Top row and bottom left/middle: the painted take from the front, front-right, front-left, back-left and back.
Bottom right: the Build output before paint (Forma's flat colours).

## Steps (run by hand; the wired path is horton#1123)

```bash
mkdir -p out/tin-shanty/forma && cp examples/forma-shanty/model.forma out/tin-shanty/forma/
# 1. Build: POST the script to the Build step (factory_http.py running), or the Build panel in the 3D stage
python3 -c "import json;print(json.dumps({'script':open('out/tin-shanty/forma/model.forma').read()}))" \
  | curl -s -X POST 127.0.0.1:8766/forma/tin-shanty --data-binary @-
# 2. One mesh for paint: the Build's 100 parts joined, same coordinates
.venv/bin/python -c "import trimesh;s=trimesh.load('out/tin-shanty/forma/model.glb',force='scene');trimesh.util.concatenate([trimesh.Trimesh(g.vertices,g.faces,process=False) for g in s.dump()]).export('out/tin-shanty/paint/build_mesh.glb')"
# 3. Reference: the front render (render_views.py, az 0) redrawn as weathered tin; seed 21 was used, cut out on white
blender -b -P examples/forma-shanty/render_views.py -- out/tin-shanty/forma/model.glb out/tin-shanty/paint/build 768 0:0
.venv/bin/python examples/forma-shanty/draw_reference.py scripts out/tin-shanty/paint/build_az0_el0.png out/tin-shanty/paint/ref.png
# 4. Paint (about 3.5 minutes on the Mac)
bin/hy3d paint out/tin-shanty/paint/build_mesh.glb out/tin-shanty/paint/ref.png -o out/tin-shanty/paint/textured.glb --weights weights/paint --model rgb
# 5. Shape check and renders
.venv/bin/python examples/forma-shanty/shape_check.py out/tin-shanty/forma/model.glb out/tin-shanty/paint/textured.glb
blender -b -P examples/forma-shanty/render_views.py -- out/tin-shanty/paint/textured.glb out/tin-shanty/paint/renders/painted 900 0:0,35:20,-40:15,135:20,200:15
```

The reference picture's white background is keyed to alpha before paint (flood fill of near-white from the border).

## Judged as an asset

| | Score | Why |
|---|---|---|
| Shape | 4/5 | Reads as a lean-to tin shack from every side: ribs, door, window, footing, barrel, stovepipe, tyre. Boxy ribs, no real corrugation wave. |
| Surface | 3/5 | Rust streaks, wood-grain door and plank step are convincing. The tin comes out bluer than the reference, the roof top (unseen from the front) is pale tin rather than rust, and the patch and window glass are smeared. |
| Use | 4/5 | 5,320 triangles, one 2048² texture, shape exact: a background prop as is. |

The surface is where it is weakest, and the cause is one front picture: whatever the front camera does not see is
the paint model's guess. A photo bake of the reference (`scripts/retexture.py`) or more reference views would pull
the colours back.
