"""The paint reference: the Build front render redrawn as weathered tin by the local photo-edit model (Qwen-Image-Edit).
python draw_reference.py scripts out/tin-shanty/paint/build_front.png out/tin-shanty/paint/ref.png  (writes ref_7, ref_21)"""
import sys
sys.path.insert(0, sys.argv[1])
from flat2d import optional
ref, out = sys.argv[2], sys.argv[3]
prompt = ("Repaint this shack as a weathered sheet-metal shanty, keeping exactly the same shape, parts, outline, camera "
          "and framing: rusty corrugated galvanised tin walls with streaks of orange rust and dents, a rusted corrugated "
          "tin roof, a scuffed wooden plank door, a dusty glass window in a wooden frame, a faded blue tin patch nailed "
          "on, grey concrete cinder blocks under it, a dull green oil-drum rain barrel, a black rubber tyre and grey rocks "
          "on the roof, a dark steel stovepipe. Even soft daylight, no strong shadows. Plain flat white background, "
          "no ground, no text.")
for seed in (7, 21):
    img = optional.edit_image(prompt, ref, seed=seed, width=1024, height=1024)
    img = getattr(img, "image", img)
    img.save(out.replace(".png", f"_{seed}.png"))
    print("saved", seed, flush=True)
