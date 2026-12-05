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

## The reference baked over the paint (horton#1130)

![baked](baked.jpg)

Top: paint only. Bottom: `scripts/retexture.py` bakes the reference over the texels the front camera sees.
Close-up of the front, reference | paint only | baked:

![baked front](baked_front.jpg)

```bash
# ref.png: reference.jpg with its white background keyed to alpha (flood fill of near-white from the border)
cd out/tin-shanty/paint
../../../.venv/bin/python ../../../scripts/retexture.py textured.glb -o retextured.glb --view ref.png --front-az 0 --delight
cd ../../..
.venv/bin/python examples/forma-shanty/shape_check.py out/tin-shanty/paint/textured.glb out/tin-shanty/paint/retextured.glb
blender -b -P examples/forma-shanty/render_views.py -- out/tin-shanty/paint/retextured.glb out/tin-shanty/paint/renders/retextured 512 0:0,35:20,-40:15,135:20
.venv/bin/python examples/forma-shanty/colour_check.py out/tin-shanty/paint/ref.png \
  out/tin-shanty/paint/renders/textured_az0_el0.png out/tin-shanty/paint/renders/retextured_az0_el0.png
```

The camera fit lands on the front exactly (silhouette IoU 0.95 at az 0, el 0); it covers 6% of the atlas. The shape check
reports 0.000000 m between the painted and the baked mesh.

| Front render vs the reference | Paint only | Baked |
|---|---|---|
| Mean colour difference (dE76, all pixels) | 17.7 | 14.6 |
| Mean b* (lower is bluer; reference 6.0) | 3.1 | 4.8 |
| Tin's a*, b* (reference −2.1, −2.4) | −3.9, −5.9 | −2.3, −2.6 |
| Tin's colour error (a*b*, lighting left out) | 6.8 | 4.4 |

`--delight` was picked over a plain bake: with the same tin colour, it brings the whole front closer (dE 14.6 against
16.4), because the reference's own shading is lifted before the renderer shades it again.

What it does not fix:
- **Sharpness.** The only copy of the reference kept is `reference.jpg`, 512² JPEG, so the baked front is softer and
  grainier than paint's: the door's plank lines and the window glass lose detail. A 1024² reference
  (`draw_reference.py`) baked the same way would keep them.
- **What the front cannot see.** The sides, back and roof top keep paint's colours, blue cast included: the bake
  writes only the texels the front camera sees.

## The front's colour carried to the sides, back and roof (horton#1159)

![carried](carried.jpg)

Top: paint only. Bottom: the front baked with horton#1158's sharp 1024 reference (below), then `scripts/carry_colour.py`
moves every texel the bake did not write by the bake's own average correction. The two atlases share one UV layout, so
each of the 475,000 texels the bake wrote fully is a pair, paint's colour and the reference's; the mean move between
them in a*, b* (+1.9, +3.9: warmer, less blue) is applied to the other 87% of the atlas, faded in across the bake's
coverage ramp. Lightness is
left alone (the bake was delit, so its brightness is not the paint's lighting). Only the texture changes.

Picture and numbers: rerun on horton#1158's bake (horton#1161). `retextured.glb` is that section's bake.

```bash
cd out/tin-shanty/paint
../../../.venv/bin/python ../../../scripts/carry_colour.py textured.glb retextured.glb -o carried.glb
cd ../../..
.venv/bin/python examples/forma-shanty/shape_check.py out/tin-shanty/paint/textured.glb out/tin-shanty/paint/carried.glb
for t in textured retextured carried; do blender -b -P examples/forma-shanty/render_views.py -- out/tin-shanty/paint/$t.glb \
  out/tin-shanty/paint/renders/$t 512 0:0,35:20,90:15,-90:15,180:15,0:70; done
.venv/bin/python examples/forma-shanty/side_check.py out/tin-shanty/paint/renders textured retextured carried
```

Mean CIELAB b* of the renders (lower is bluer). "Tin": the light, near-neutral sheet metal only.

| View | Paint only: all, tin | Baked: all, tin | Baked and carried: all, tin |
|---|---|---|---|
| Right side | 0.14, −0.60 | 0.19, −0.56 | 1.02, −0.10 |
| Left side | 0.05, −0.92 | 0.08, −0.90 | 0.88, −0.28 |
| Back | −0.37, −1.31 | −0.37, −1.30 | 0.59, −0.52 |
| Roof, from above | 0.47, −1.01 | 0.89, −0.67 | 1.90, −0.05 |
| **Front (the target)** | 0.73, −0.47 | 1.26, −0.02 | 1.39, 0.06 |

The sides, back and roof now read close to the baked front (tin b* −0.05 to −0.52 against the front's −0.02); the
bake alone left them where paint had them. In a 128-pixel square at the middle of the back render the median b* goes
from −4.0 to −0.2. The front gets a little closer to the reference too (dE 14.8 against 15.0, against the 512
reference as in horton#1130), from the texels at the edge of what the camera saw.
The shape check reports 0.000000 m between the painted and the carried mesh.

What it does not do:
- **Make the tin grey.** The reference's own tin is blue-grey (b* −2.4 in `reference.jpg`), so the bake's correction
  is small, and so is the carried one: the sides still read light blue-grey beside the rust. `--mode affine` fits a
  colour-dependent map instead, which pulled the tin past neutral (tin b* +0.24, measured on horton#1130's bake) but
  halves every colour's saturation, rust included: greyer than the reference, so not the default.
- **Rust on the roof top.** The roof top stays pale tin with rust spots: the carry moves colours, it does not repaint.

## A sharp 1024 reference baked over the paint (horton#1158)

![sharp front](sharp_front.jpg)

Door close-up, reference | horton#1130's bake | this bake:

![sharp door](sharp_door.jpg)

Top: paint only. Bottom: this bake (front, front-right, front-left, back-left).

![sharp baked](sharp_baked.jpg)

`reference.png` is the seed-21 draw at its full 1024²: `reference.jpg` was the same picture saved at 512 (mean pixel
difference 1.1 of 255, JPEG noise). `key_white.py` cuts it out of its white background.

```bash
# Build, join and front render as in horton#1121's steps 1-3, then
.venv/bin/python examples/forma-shanty/key_white.py examples/forma-shanty/reference.png out/tin-shanty/paint/ref.png
bin/hy3d paint out/tin-shanty/paint/build_mesh.glb out/tin-shanty/paint/ref.png -o out/tin-shanty/paint/textured.glb --weights weights/paint --model rgb
cd out/tin-shanty/paint
../../../.venv/bin/python ../../../scripts/retexture.py textured.glb -o retextured.glb --view ref.png --front-az 0 \
  --first-angle 0:0 --delight 0.7 --samples 1000000
cd ../../..
.venv/bin/python examples/forma-shanty/shape_check.py out/tin-shanty/paint/textured.glb out/tin-shanty/paint/retextured.glb
blender -b -P examples/forma-shanty/render_views.py -- out/tin-shanty/paint/retextured.glb out/tin-shanty/paint/renders/retextured 512 0:0,35:20,-40:15,135:20
.venv/bin/python examples/forma-shanty/key_white.py examples/forma-shanty/reference.jpg out/tin-shanty/paint/ref512.png
.venv/bin/python examples/forma-shanty/colour_check.py out/tin-shanty/paint/ref512.png \
  out/tin-shanty/paint/renders/textured_az0_el0.png out/tin-shanty/paint/renders/retextured_az0_el0.png
```

Three changes from horton#1130's bake, each needed for the detail:
- **The reference at 1024².** Twice the pixels across the door.
- **`--samples 1000000`.** The default 280,000 surface samples leave the front as dots with paint between them: the
  mottled look in horton#1130's close-up came from this, not from the JPEG. Past 1M the score does not move.
- **`--first-angle 0:0`.** The reference is drawn over the az 0, el 0 render, so its camera is known. Searched, the
  1024 cut-out's fit settled one grid step off (az −5.3, el −5) and the bake slid across the front.

Shape check: 0.000000 m between the painted and the baked mesh. Paint is a new run (the old one was not kept), so
horton#1130's bake was rerun on it for the comparison.

| Front render vs the 512 reference (horton#1130's measure) | Paint only | horton#1130's bake | This bake |
|---|---|---|---|
| Mean colour difference (dE76, all pixels) | 18.1 | 14.7 | 15.0 |
| Tin's colour error (a*b*, lighting left out) | 7.4 | 4.5 | 4.2 |
| Against the 1024 reference, dE76 | 18.5 | 15.4 | 15.7 |

The whole-front number is 0.3 worse while the door, window and rust read clearly. It is mostly lightness: Blender's sun
against the reference's flat light is a mean lightness gap of 12 on every bake, and the dotted bake scored lower
partly because the paint left between its dots is brighter. Colour alone (the tin's a*b*) is closer than before. Kept
on purpose (horton#1158): the sharp bake, not the lower number.

horton#1159's colour carry, run on this bake, is the picture and table in its section above (horton#1161).
