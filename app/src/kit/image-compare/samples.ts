// Neutral test images for the image-compare lab, drawn in code (never hen renders or photos).
// "Reference" is a smooth-shaded still life; "render" is the same scene at 64 px, cut to few colours with
// ordered dither (16 levels per channel by default; a look setting, not a fixed rule), shown with nearest filtering so it reads as PSX pixels.

type Paint = (ctx: CanvasRenderingContext2D, s: number) => void;

const scene: Paint = (ctx, s) => {
  // neutral grey ground and wall
  const wall = ctx.createLinearGradient(0, 0, 0, s);
  wall.addColorStop(0, "#5d5e60");
  wall.addColorStop(0.62, "#4a4b4d");
  wall.addColorStop(0.62, "#3a3b3d");
  wall.addColorStop(1, "#2a2b2d");
  ctx.fillStyle = wall;
  ctx.fillRect(0, 0, s, s);

  // a sphere, lit from the top left
  const cx = s * 0.36, cy = s * 0.55, r = s * 0.2;
  const ball = ctx.createRadialGradient(cx - r * 0.4, cy - r * 0.45, r * 0.1, cx, cy, r);
  ball.addColorStop(0, "#d8d4cb");
  ball.addColorStop(0.5, "#9b968c");
  ball.addColorStop(1, "#3f3d39");
  ctx.fillStyle = ball;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();

  // a box: three faces in three greys
  const bx = s * 0.6, by = s * 0.46, w = s * 0.24, d = s * 0.1;
  ctx.fillStyle = "#8e8a82";
  ctx.fillRect(bx, by, w, w);
  ctx.fillStyle = "#b4b0a7";
  ctx.beginPath();
  ctx.moveTo(bx, by);
  ctx.lineTo(bx + d, by - d);
  ctx.lineTo(bx + w + d, by - d);
  ctx.lineTo(bx + w, by);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = "#5f5c56";
  ctx.beginPath();
  ctx.moveTo(bx + w, by);
  ctx.lineTo(bx + w + d, by - d);
  ctx.lineTo(bx + w + d, by + w - d);
  ctx.lineTo(bx + w, by + w);
  ctx.closePath();
  ctx.fill();

  // a grey step chart along the floor, to judge tone
  for (let i = 0; i < 8; i++) {
    const g = Math.round(24 + i * 30).toString(16).padStart(2, "0");
    ctx.fillStyle = `#${g}${g}${g}`;
    ctx.fillRect(s * (0.1 + i * 0.1), s * 0.86, s * 0.1, s * 0.06);
  }
};

const BAYER = [0, 2, 3, 1]; // 2x2 Bayer, row-major: (0,0)=0 (1,0)=2 (0,1)=3 (1,1)=1

function draw(size: number, paint: Paint): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  paint(c.getContext("2d")!, size);
  return c;
}

/** The smooth reference picture, as a data URL. */
export function referenceImage(size = 512): string {
  return draw(size, scene).toDataURL("image/png");
}

/** The same scene as a low-res, few-colour, dithered "PSX render", as a data URL (64 px; show pixelated). */
export function psxImage(px = 64, levels = 16): string {
  const c = draw(px, scene);
  const ctx = c.getContext("2d")!;
  const img = ctx.getImageData(0, 0, px, px);
  const q = 255 / (levels - 1);
  for (let y = 0; y < px; y++) {
    for (let x = 0; x < px; x++) {
      const k = (y * px + x) * 4;
      const t = (BAYER[(y % 2) * 2 + (x % 2)]! + 0.5) / 4 - 0.5;
      for (let ch = 0; ch < 3; ch++) {
        const v = img.data[k + ch]! + t * q;
        img.data[k + ch] = Math.max(0, Math.min(255, Math.round(v / q) * q));
      }
    }
  }
  ctx.putImageData(img, 0, 0);
  return c.toDataURL("image/png");
}
