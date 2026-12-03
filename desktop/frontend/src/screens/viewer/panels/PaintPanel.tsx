// The Paint panel (legacy paint cubby, index.html 2106-2128, 5379-5562): the 3D brush on the mesh's texture and
// Save through POST /paint/stack and /paint/mesh. Layout only: the copy and maths are in ./paint/paint.ts, the
// brush in ./paint/brush.ts and ./paint/actions.ts. The brush stays armed while the panel is closed, as legacy
// kept it with the cubby collapsed.
import { useEffect, useMemo, useState } from "react";
import { startJob, useJobs } from "@/lib/jobs";
import { Mesh, MeshBasicMaterial, SphereGeometry, type Vector3 } from "three";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useViewerOverlay } from "@/viewer/ToolBridge";
import { useViewerTools } from "@/viewer/tools";
import { ACTION, COMMIT, LABEL, MUTE, TOGGLE } from "../classes";
import type { ViewerPanelProps } from "../types";
import { paintTool, saveDeps, savePaint, setBrushRadius, setPaintMode, toggleDrop, toggleErase, undoPaint, type BrushBall, type PaintEnv } from "./paint/actions";
import { MeshBrush } from "./paint/brush";
import { BALL, BRUSH, PAINT_COPY, PAINT_HINT, PAINTED_LOD } from "./paint/paint";
import { usePaint } from "./paint/store";
import { USES_LABEL } from "./build";
import {
  parseQuads,
  QUADS_LABEL,
  QUADS_PLACEHOLDER,
  QUADS_TITLE,
  REPAINT_LABEL,
  REPAINT_SECTION,
  REPAINT_TITLE,
  repaintBlock,
  repaintSpec,
  repaintTitle,
  repaintUses,
} from "./repaint";
import { ViewerPanel } from "./ViewerPanel";

export function PaintPanel(p: ViewerPanelProps) {
  const { tools } = p;
  const paint = usePaint();
  const [brush] = useState(() => new MeshBrush());
  const ball = useMemo(() => {
    const m = new Mesh(
      new SphereGeometry(1, BALL.widthSegments, BALL.heightSegments),
      new MeshBasicMaterial({ color: BALL.color, transparent: true, opacity: BALL.opacity, depthWrite: false }),
    );
    m.visible = false;
    return m;
  }, []);
  useEffect(
    () => () => {
      ball.geometry.dispose();
      ball.material.dispose();
    },
    [ball],
  );
  const overlay = useMemo(() => <primitive object={ball} />, [ball]);
  useViewerOverlay("paint-ball", overlay);

  const env = useMemo<PaintEnv>(() => {
    const handle: BrushBall = {
      show(point: Vector3, radius: number) {
        ball.position.copy(point);
        ball.scale.setScalar(radius);
        ball.visible = true;
      },
      hide() {
        ball.visible = false;
      },
    };
    return { tools, mesh: brush, ball: handle };
  }, [tools, brush, ball]);
  const tool = useMemo(() => paintTool(env), [env]);

  // A new model (a LOD, a reload, a version pick) takes a fresh texture on the next stroke; the plumbing disarms.
  const model = useViewerTools((s) => s.model);
  useEffect(() => () => brush.forget(), [model, brush]);

  const save = async () => {
    const done = await savePaint(p.stem, saveDeps(brush));
    // The flow refresh after a /paint/ POST reloads the viewer, which would put the unpainted file back on screen:
    // show what Save wrote instead (paint_save.py lists it first in lods.json as "Painted"). The Rig stage keeps
    // its rigged model, which Save does not change.
    if (done.mesh && p.stage === "mesh") p.onPickLod(PAINTED_LOD);
  };

  return (
    <ViewerPanel panel="paint" id={p.id} open={p.open} onClose={p.onClose}>
      <span className="text-[0.8rem] text-ink-3">{PAINT_HINT}</span>
      {/* Modes on one row, the one-shots (Undo, Save) on their own: Save writes files, so it never looks like a mode. */}
      <div className="flex flex-wrap gap-1">
        <Toggle on={paint.on} title={PAINT_COPY.paint.title} onClick={() => setPaintMode(env, tool, !paint.on)}>
          {PAINT_COPY.paint.label}
        </Toggle>
        <Toggle on={paint.drop} title={PAINT_COPY.drop.title} onClick={toggleDrop}>
          {PAINT_COPY.drop.label}
        </Toggle>
        <Toggle on={paint.erase} title={PAINT_COPY.erase.title} onClick={toggleErase}>
          {PAINT_COPY.erase.label}
        </Toggle>
      </div>
      <div className="flex flex-wrap gap-1">
        <Button type="button" variant="outline" title={PAINT_COPY.undo.title} onClick={() => undoPaint(env)} className={ACTION}>
          {PAINT_COPY.undo.label}
        </Button>
        {/* aria-disabled, not disabled: the button just pressed keeps keyboard focus while Save runs. */}
        <Button
          type="button"
          variant="default"
          aria-disabled={paint.saving}
          title={PAINT_COPY.save.title}
          onClick={() => void save()}
          className={cn(COMMIT, "aria-disabled:opacity-50")}
        >
          {PAINT_COPY.save.label}
        </Button>
      </div>
      <div className="flex items-center gap-2.5">
        {/* A square swatch beside the size slider: a full-width colour bar read as a progress bar. */}
        <input
          type="color"
          aria-label={PAINT_COPY.color.label}
          value={paint.color}
          title={PAINT_COPY.color.title}
          onChange={(e) => usePaint.setState({ color: e.target.value })}
          className="hit-44 size-[29px] shrink-0 cursor-pointer rounded-[8px] border border-input bg-white p-0.5"
        />
      <label title={PAINT_COPY.brush.title} className="flex min-w-0 flex-1 items-center gap-2 text-[0.8rem] font-semibold text-ink-3">
        <span>{PAINT_COPY.brush.label}</span>
        <input
          type="range"
          min={BRUSH.min}
          max={BRUSH.max}
          step={BRUSH.step}
          value={paint.radius}
          onChange={(e) => setBrushRadius(e.target.value)}
          className="hit-44 min-w-0 flex-1 accent-primary"
        />
        <strong className="w-[3.2em] text-right font-semibold text-ink tabular-nums">{paint.radiusText}</strong>
      </label>
      </div>
      {p.stage === "mesh" ? <Repaint stem={p.stem} flow={p.flow} id={p.id} /> : null}
    </ViewerPanel>
  );
}

/** Paint again (./repaint.ts): a repaint job of the model the 3D stage is on, with an optional remesh. The job is the
 * generate job: its chip shows the progress, and the viewer and the versions reload on a new 3D version when it ends. */
function Repaint({ stem, flow, id }: { stem: string; flow: ViewerPanelProps["flow"]; id: string }) {
  const [quads, setQuads] = useState("");
  const jobOnAsset = useJobs((s) => !!s.job && s.job.state === "running" && s.job.stem === stem);
  const factoryBusy = useJobs((s) => s.busy);
  const uses = repaintUses(flow);
  const block = repaintBlock(flow, quads, { jobOnAsset, factoryBusy });
  const onRepaint = () => {
    if (block) return;
    const n = parseQuads(quads).quads;
    // Not awaited: startJob follows the job until it ends; the chip shows it meanwhile.
    void startJob(repaintSpec(stem, n), { title: repaintTitle(stem, n), watch: false });
  };
  return (
    <section aria-label={REPAINT_SECTION} className="flex flex-col gap-1 border-t border-input pt-1.5">
      <span className={LABEL}>{REPAINT_SECTION}</span>
      {uses ? (
        <p className={MUTE} role="status" aria-label={USES_LABEL}>
          <span className="font-semibold text-ink">{USES_LABEL}: </span>
          {uses}
        </p>
      ) : null}
      <form
        className="flex flex-wrap items-end gap-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          onRepaint();
        }}
      >
        <label title={QUADS_TITLE} className="flex flex-col gap-0.5 text-[0.8rem] font-semibold text-ink-3">
          <span>{QUADS_LABEL}</span>
          <input
            inputMode="numeric"
            value={quads}
            onChange={(e) => setQuads(e.target.value)}
            placeholder={QUADS_PLACEHOLDER}
            aria-describedby={`${id}-repaint-note`}
            className="h-[29px] w-28 rounded-[8px] border border-input bg-white px-2 text-[length:calc(13px*var(--fs))] text-ink tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </label>
        <Button type="submit" title={REPAINT_TITLE} aria-disabled={!!block} className={cn(COMMIT, block && "opacity-60")}>
          {REPAINT_LABEL}
        </Button>
      </form>
      <p id={`${id}-repaint-note`} className={MUTE}>
        {block}
      </p>
    </section>
  );
}

function Toggle({ on, title, onClick, children }: { on: boolean; title: string; onClick: () => void; children: string }) {
  return (
    <Button type="button" variant="hud-ghost" aria-pressed={on} title={title} onClick={onClick} className={TOGGLE}>
      {children}
    </Button>
  );
}
