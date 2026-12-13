// The stage inspector (docs/design-ui.md, "Workbench"): "STAGE 0N / 06", the stage's name, its controls and
// numbers from the asset's own files, the run log of the last run started here, and Back / Next at the foot.
import type { ReactNode } from "react";
import { BudgetSlider } from "../kit/budget-slider/BudgetSlider";
import { Button } from "../kit/button/Button";
import { ChoicePills } from "../kit/choice/ChoicePills";
import { LightRows } from "../kit/light-rows/LightRows";
import { type BakeMap, MAPS } from "../kit/map-chips/chips";
import { MapChips } from "../kit/map-chips/MapChips";
import { Bar, Facts, Section } from "../kit/readouts/Readouts";
import { RunLog } from "../kit/run-log/RunLog";
import type { Checks, RunView } from "../kit/run-log/steps";
import type { Light } from "../kit/viewport-toolbar/tools";
import {
  bakeFacts,
  budgetRange,
  checksFact,
  exportFacts,
  mapFiles,
  modelFacts,
  n,
  pct,
  photoFit,
  reduceNumbers,
  stepFacts,
} from "./facts";
import { footButtons, inFlow, STAGE_STEPS, type StageId, stageLabel, stageNumber } from "./stages";
import type { AssetState } from "./types";

type Props = {
  stage: StageId;
  asset: AssetState;
  run: RunView | null;
  /** The run log belongs to this stage. */
  runStage: StageId | null;
  running: boolean;
  checks: Partial<Record<StageId, Checks>>;
  budget: number;
  onBudget: (v: number) => void;
  maps: BakeMap[];
  shownMap: BakeMap | null;
  onMaps: (on: BakeMap[], shown: BakeMap | null) => void;
  light: Light;
  onLight: (l: Light) => void;
  onStage: (s: StageId) => void;
  onRun: () => void;
  onCancel: () => void;
  judgeThumbs: { rel: string; url: string }[];
};

const JUDGE_LIGHTS: { value: Light; name: string; note: string }[] = [
  { value: "noon", name: "Noon sun", note: "Warm key from high up" },
  { value: "lantern", name: "Lantern", note: "Warm lamp low at the side" },
  { value: "overcast", name: "Overcast", note: "Soft sky light, weak key" },
];

function NotInFlow({ what }: { what: string }) {
  return (
    <div className="wb-notice">
      <p>
        <b>{what} is not in the flow yet.</b> bin/make-asset starts from a dense source mesh that is already made, so
        there is nothing for the app to run here.
      </p>
    </div>
  );
}

export function Inspector(p: Props) {
  const { stage, asset } = p;
  const foot = footButtons(stage);
  const showRun = p.run && p.runStage === stage;
  let body: ReactNode;

  if (stage === "concept") {
    const photo = asset.inputs.find((i) => i.key === "photo");
    body = (
      <>
        <NotInFlow what="Concept" />
        <Section title="Reference picture">
          <Facts
            facts={[
              { label: "photo", value: photo?.exists ? `${photo.rel} · ${photo.size ? `${photo.size[0]}×${photo.size[1]}` : ""}` : "missing", tone: photo?.exists ? "ok" : "bad" },
              { label: "Four-view sheet", value: "not made", tone: "off", hint: "The planned sheet is front | right | back | left, from the set's style brief." },
              { label: "Style brief", value: "none", tone: "off" },
            ]}
          />
        </Section>
      </>
    );
  } else if (stage === "generate") {
    const shape = asset.inputs.find((i) => i.key === "shape");
    const paint = asset.inputs.find((i) => i.key === "paint");
    const src = asset.reports.reduce?.result?.input_triangles;
    body = (
      <>
        <NotInFlow what="Generate" />
        <Section title="Dense source (made outside the app)">
          <Facts
            facts={[
              { label: "shape (unpainted)", value: shape?.exists ? `${shape.rel} · ${(shape.bytes / 1048576).toFixed(1)} MB` : "missing", tone: shape?.exists ? "ok" : "bad" },
              { label: "paint (painted)", value: paint?.exists ? `${paint.rel} · ${(paint.bytes / 1048576).toFixed(1)} MB` : "missing", tone: paint?.exists ? "ok" : "bad" },
              ...(typeof src === "number" ? [{ label: "Source triangles (reduce report)", value: n(src) }] : []),
              { label: "Generator", value: "none wired", tone: "off" as const, hint: "TRELLIS.2 is planned; its DINOv3 licence item is open in docs/decisions.md." },
            ]}
          />
        </Section>
        <p className="wb-hint">The viewport shows the painted dense mesh, the bake source. It never ships.</p>
      </>
    );
  } else if (stage === "reduce") {
    const r = reduceNumbers(asset);
    const limit = r.limit ?? 1000;
    const range = budgetRange(limit);
    body = (
      <>
        <Section title="Triangle budget for the next run">
          <BudgetSlider min={range.min} max={range.max} target={limit} value={p.budget} onValueChange={p.onBudget} slack={Math.round(limit * 0.25)} />
          <p className="wb-hint mono">
            limit {n(limit)} (setting faces){p.budget !== limit ? ` · Run Reduce passes --set faces=${p.budget}` : ""}
          </p>
        </Section>
        <Section title="Last cut (out/maps/reduce.json)">
          <Facts facts={r.facts} />
        </Section>
        {r.unwrap.length > 0 && (
          <Section title="Unwrap (out/maps/unwrap.json)">
            <Facts facts={r.unwrap} />
          </Section>
        )}
      </>
    );
  } else if (stage === "bake") {
    const b = bakeFacts(asset);
    const size = asset.settings.size;
    body = (
      <>
        <Section title="Maps">
          <MapChips value={p.maps} shown={p.shownMap} onValueChange={p.onMaps} maps={MAPS} />
        </Section>
        <Section title="Texture size">
          <ChoicePills
            label="Texture size"
            readOnly
            value={String(size)}
            options={[128, 256].map((v) => ({ value: String(v), label: `${v} px` }))}
          />
          <p className="wb-hint">Set by the asset's settings.json (size); unwrap packs for it too, so it changes from Reduce on.</p>
        </Section>
        <Section title="Files (out/maps/half)">
          <Facts facts={mapFiles(asset)} />
          <p className="wb-hint">
            {b.delit ? "Albedo has the light removed." : "Delight is off: albedo keeps the painted-in light."} Nearest filtering, no
            mips, so pixels stay pixels.
          </p>
        </Section>
        <Section title="Bake (maps/half/report.json)">
          <Facts facts={b.bake} />
        </Section>
        <Section title="Paint preparation">
          <Facts facts={b.paint} />
        </Section>
        {b.parts.length > 0 && (
          <Section title="Parts (maps/parts.json)">
            <Facts facts={b.parts} />
          </Section>
        )}
        {b.delit && (
          <p className="wb-hint wb-warn">Run Bake re-runs delight: it loads the Marigold model, a large one. Start it only when nothing else heavy runs.</p>
        )}
      </>
    );
  } else if (stage === "judge") {
    const fit = photoFit(asset);
    const c = p.checks.judge ?? null;
    body = (
      <>
        <Section title="Lights">
          <LightRows rows={JUDGE_LIGHTS} value={p.light} onValueChange={p.onLight} />
          <p className="wb-hint">No light score is measured by the flow yet; judge by eye in the compare.</p>
        </Section>
        {fit && (
          <Section title="Photo silhouette (maps/parts.json)">
            <Bar label="Dense mesh against the photo" value={fit.overlap * 100} text={pct(fit.overlap)} />
            <p className="wb-hint mono">camera az {fit.az}° el {fit.el}°: the compare uses this view</p>
          </Section>
        )}
        <Section title="Finished model">
          <Facts facts={modelFacts(asset)} />
        </Section>
        <div className="wb-verdict" data-tone={c ? (c.fail ? "bad" : c.warn ? "warn" : "ok") : "off"}>
          <p className="section-label">Verdict</p>
          <Facts facts={[checksFact("inspect (3 GLBs)", c)]} />
          <p className="wb-hint">{c ? "From the last Judge run in this window." : "inspect writes no report file: run Judge to see its checks here."}</p>
        </div>
        {asset.judge_pictures.length > 0 && (
          <Section title={`Judge pictures (render/, ${asset.judge_pictures.length})`}>
            <div className="wb-thumbs">
              {p.judgeThumbs.map((t) => (
                <figure key={t.rel}>
                  <img src={t.url} alt="" />
                  <figcaption className="mono">{t.rel.replace("render/", "")}</figcaption>
                </figure>
              ))}
            </div>
            <p className="wb-hint">Drawn by stages/judge/hens.py, which the app does not run yet.</p>
          </Section>
        )}
      </>
    );
  } else {
    const e = exportFacts(asset);
    const c = p.checks.export ?? null;
    body = (
      <>
        <Section title={`Master (out/export/${asset.stem})`}>
          <Facts facts={e.master} />
        </Section>
        <Section title="Engines">
          <Facts facts={e.engines} />
        </Section>
        <Section title="Checks">
          <Facts facts={[checksFact("master + verify", c)]} />
        </Section>
      </>
    );
  }

  return (
    <aside className="wb-inspector" aria-label="Stage inspector">
      <div className="wb-insp-body">
        <p className="wb-insp-num mono">STAGE 0{stageNumber(stage)} / 06</p>
        <h2 className="wb-insp-title">{stageLabel(stage)}</h2>
        {inFlow(stage) && (
          <Section title="Flow steps">
            <Facts facts={stepFacts(asset, STAGE_STEPS[stage])} />
          </Section>
        )}
        {body}
        {showRun && (
          <Section title="Last run">
            <RunLog
              view={p.run!}
              actions={
                p.running ? (
                  <Button variant="quiet" onClick={p.onCancel}>
                    Cancel
                  </Button>
                ) : undefined
              }
            />
          </Section>
        )}
      </div>
      <div className="wb-insp-foot">
        <Button disabled={!foot.backTo} onClick={() => foot.backTo && p.onStage(foot.backTo)}>
          {foot.back}
        </Button>
        <Button
          variant="primary"
          disabled={foot.nextRuns ? p.running || !inFlow(stage) : !foot.nextTo}
          onClick={() => (foot.nextRuns ? p.onRun() : foot.nextTo && p.onStage(foot.nextTo))}
        >
          {foot.next}
        </Button>
      </div>
    </aside>
  );
}
