// The animation principles side by side (pipeline#8), over the Stack stage: the walk, the run and the punch without
// and with them. The top row is the skeleton a video model follows (drawn as the skeleton video is), the bottom row this
// walking character hung on the same frames, all six on one clock at the cycles' own 24 fps, on the spot. Under them
// the Stack stage's Rig walk (the rig's own walk, hearth#847) without and with, on the spot at its own rate.
import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { AmbientLight, DirectionalLight, Group, MeshLambertMaterial, OrthographicCamera, PlaneGeometry, Mesh, MeshBasicMaterial, Scene, WebGLRenderer } from "three";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { PANEL } from "@/screens/viewer/classes";
import { columnFrame, COMPARE_COLUMNS, COMPARE_COPY, compareCycles, drawSkeleton, RIG_COLUMNS, skeletonAt } from "./character/compare";
import type { CharacterDoc } from "./character/parts";
import { bodyFromRig } from "./character/skeleton";
import { createWalkView, type WalkViewOptions } from "./character/walkView";

const FPS = 24;
/** The camera's look down on the walkers (radians): low, so the side view matches the skeleton's. */
const ELEVATION = (12 * Math.PI) / 180;

type Frame = ReturnType<typeof columnFrame>;

/** Walkers in a row on one canvas n columns wide (each walker at its own x, rig cells), lit and seen side on as the
 * skeletons are drawn. */
function walkerRow(canvas: HTMLCanvasElement, doc: CharacterDoc, strips: Map<string, ArrayLike<number>>, F: Frame, n: number, walkers: Pick<WalkViewOptions, "cycle" | "principles" | "spot">[]) {
  const renderer = new WebGLRenderer({ canvas, antialias: false, alpha: false });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.setClearColor(0x0c0d0b);
  const scene = new Scene();
  scene.add(new AmbientLight(0xffffff, 1.6));
  const sun = new DirectionalLight(0xffffff, 1.4);
  sun.position.set(0.4, 1, 0.8);
  scene.add(sun);
  const root = new Group();
  scene.add(root);
  const material = new MeshLambertMaterial();
  const H = Math.max(1, doc.height - 1);
  const W = F.width;
  // rig x is three's x, rig y three's -z (walkView's frame)
  const walks = walkers.map((w) =>
    createWalkView({ parent: root, doc, strips, pitch: 1, material, look: "cubes", color: (byte, layer) => (byte / 255) * (0.55 + 0.45 * (layer / H)), ...w }),
  );
  // the ground under the walkers, so a drop or a lunge reads against it
  const groundGeo = new PlaneGeometry(n * W, 0.35 * doc.height);
  const groundMat = new MeshBasicMaterial({ color: 0x23251f });
  const ground = new Mesh(groundGeo, groundMat);
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -0.05;
  scene.add(ground);
  const cam = new OrthographicCamera((-n / 2) * W, (n / 2) * W, F.height / 2, -F.height / 2, -10 * doc.height, 10 * doc.height);
  const mid = F.height / 2 - F.ground;
  cam.position.set(0, mid + Math.sin(ELEVATION) * 4 * doc.height, Math.cos(ELEVATION) * 4 * doc.height);
  cam.lookAt(0, mid, 0);
  return {
    fit() {
      const r = canvas.getBoundingClientRect();
      renderer.setSize(Math.max(1, r.width), Math.max(1, r.height), false);
    },
    tick(dt: number) {
      for (const w of walks) w.tick(dt);
    },
    render: () => renderer.render(scene, cam),
    dispose() {
      for (const w of walks) w.dispose();
      material.dispose();
      groundGeo.dispose();
      groundMat.dispose();
      renderer.dispose();
    },
  };
}

export function PrinciplesCompare({ doc, strips, onClose }: { doc: CharacterDoc; strips: Map<string, ArrayLike<number>>; onClose: () => void }) {
  const skel = useRef<(HTMLCanvasElement | null)[]>([]);
  const stage = useRef<HTMLCanvasElement>(null);
  const rigStage = useRef<HTMLCanvasElement>(null);
  const frames = COMPARE_COLUMNS.map((c) => columnFrame(doc.height, c.cycle));
  const aspect = frames[0].width / frames[0].height;
  const N = COMPARE_COLUMNS.length;

  useEffect(() => {
    const body = bodyFromRig(doc.rig, doc.height);
    const cycles = compareCycles(body);
    const F = frames[0];
    const W = F.width;
    // N columns of one width each, left to right
    const cycleRow = walkerRow(stage.current!, doc, strips, F, N, COMPARE_COLUMNS.map((c, i) => ({
      cycle: c.cycle, principles: c.principles, spot: { x: (i - (N - 1) / 2) * W + frames[i].x, y: 0, h: 0 },
    })));
    // the Rig walk: as wide as the row above, in two halves, each walker in the middle of its half, walking right
    const rigRow = walkerRow(rigStage.current!, doc, strips, F, N, RIG_COLUMNS.map((c, i) => ({
      principles: c.principles, spot: { x: (2 * i - 1) * (N / 4) * W, y: 0, h: 0 },
    })));
    const ctxs = skel.current.map((c) => c?.getContext("2d") ?? null);
    const fit = () => {
      cycleRow.fit();
      rigRow.fit();
      for (const c of skel.current) {
        if (!c) continue;
        const b = c.getBoundingClientRect();
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        c.width = Math.max(1, Math.round(b.width * dpr));
        c.height = Math.max(1, Math.round(b.height * dpr));
      }
    };
    // a resize clears the skeleton canvases: draw again at once, not on the next frame of the cycles (draw is set
    // below, before any resize is reported)
    const ro = new ResizeObserver(() => {
      fit();
      draw();
      rigRow.render();
    });
    ro.observe(stage.current!);
    ro.observe(rigStage.current!);
    fit();

    let k = 0;
    let acc = 0;
    let last = performance.now();
    let raf = 0;
    const draw = () => {
      ctxs.forEach((ctx, i) => ctx && drawSkeleton(ctx, skeletonAt(cycles[i], k), frames[i]));
      cycleRow.render();
    };
    const loop = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.1);
      acc = Math.min(acc + dt, 4 / FPS);
      last = now;
      let moved = false;
      while (acc >= 1 / FPS) {
        acc -= 1 / FPS;
        k += 1;
        cycleRow.tick(1 / FPS);
        moved = true;
      }
      if (moved) draw();
      // the rig walks at its own rate (its fixed steps), as in the stage
      rigRow.tick(dt);
      rigRow.render();
      raf = requestAnimationFrame(loop);
    };
    draw();
    rigRow.render();
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      cycleRow.dispose();
      rigRow.dispose();
    };
    // one build per character; the frames follow from it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc, strips]);

  return (
    <div className="absolute inset-0 z-10 flex items-center justify-center overflow-y-auto bg-black/55 p-4">
      <Card size="hud" role="dialog" aria-label={COMPARE_COPY.title} className={cn(PANEL, "my-auto w-[min(1240px,100%)] [--glass-bg:#fff] gap-2.5 px-4 pt-3 pb-4")}>
        <div className="flex items-center justify-between gap-2">
          <h2 className="m-0 text-[0.95rem] font-semibold text-ink">{COMPARE_COPY.title}</h2>
          <Button type="button" variant="ghost" size="icon-sm" aria-label={COMPARE_COPY.close} title={COMPARE_COPY.close} onClick={onClose} className="hit-44 text-ink-3">
            <X />
          </Button>
        </div>
        <p className="m-0 max-w-[80ch] text-[0.8rem] leading-snug text-ink-3">{COMPARE_COPY.blurb}</p>
        <div className="grid gap-x-0 gap-y-1" style={{ gridTemplateColumns: `repeat(${N}, minmax(0, 1fr))` }} data-compare="principles">
          {COMPARE_COLUMNS.map((c) => (
            <div key={c.label} className={cn("text-center text-[0.8rem] font-semibold", c.principles ? "text-ink" : "text-ink-3")}>
              {c.label}
            </div>
          ))}
          <div style={{ gridColumn: "1 / -1" }} className="text-[0.72rem] font-semibold tracking-[0.06em] text-ink-3 uppercase">{COMPARE_COPY.skeleton}</div>
          {COMPARE_COLUMNS.map((c, i) => (
            <canvas
              key={c.label}
              ref={(el) => {
                skel.current[i] = el;
              }}
              aria-label={`${c.label}: skeleton`}
              style={{ aspectRatio: String(aspect) }}
              className={cn("block w-full bg-black", i % 2 ? "border-l border-white/10" : "", i > 0 && i % 2 === 0 ? "border-l-2 border-white/40" : "")}
            />
          ))}
          <div style={{ gridColumn: "1 / -1" }} className="mt-1 text-[0.72rem] font-semibold tracking-[0.06em] text-ink-3 uppercase">{COMPARE_COPY.walker}</div>
          <canvas ref={stage} aria-label={COMPARE_COPY.walker} style={{ aspectRatio: String(N * aspect), gridColumn: "1 / -1" }} className="block w-full" />
        </div>
        <div className="grid grid-cols-2 gap-x-0 gap-y-1" data-compare="rig">
          <div className="col-span-2 mt-2 text-[0.72rem] font-semibold tracking-[0.06em] text-ink-3 uppercase">{COMPARE_COPY.rig}</div>
          <p className="col-span-2 m-0 max-w-[80ch] text-[0.8rem] leading-snug text-ink-3">{COMPARE_COPY.rigBlurb}</p>
          {RIG_COLUMNS.map((c) => (
            <div key={c.label} className={cn("text-center text-[0.8rem] font-semibold", c.principles ? "text-ink" : "text-ink-3")}>
              {c.label}
            </div>
          ))}
          <canvas ref={rigStage} aria-label={COMPARE_COPY.rig} style={{ aspectRatio: String(N * aspect) }} className="col-span-2 block w-full" />
        </div>
      </Card>
    </div>
  );
}
