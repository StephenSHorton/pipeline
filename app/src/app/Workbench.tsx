// The Workbench (docs/design-ui.md, "Workbench"): one asset, one stage at a time. Header bar, set rail, stage bar
// with the six-stage picker, viewport, stage inspector. Every number comes from the asset folder through the app's
// commands (backend.ts); runs go through bin/make-asset.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "../kit/button/Button";
import { type BakeMap, DEFAULT_ON } from "../kit/map-chips/chips";
import type { ViewportHandle, ViewportInfo } from "../kit/psx-viewport/PsxViewport";
import { LIGHT_START, type LightDir, type ViewMode } from "../kit/psx-viewport/view";
import { SetRail } from "../kit/set-rail/SetRail";
import { StagePicker } from "../kit/stage-picker/StagePicker";
import { type Checks, reduceRun, type RunView, runPercent, totalChecks } from "../kit/run-log/steps";
import { afterStageChange, type Light, pickLight, type ViewState } from "../kit/viewport-toolbar/tools";
import { backend } from "./backend";
import { photoFit } from "./facts";
import { Inspector } from "./Inspector";
import { inFlow, parseRoute, routeHash, runLabel, STAGE_IDS, type StageId, stageBlurb, stageLabel, viewportFile } from "./stages";
import type { AssetState } from "./types";
import { ViewportPane } from "./ViewportPane";
import "./workbench.css";

const DEFAULT_VIEW = { az: 30, el: 15 };

export function Workbench() {
  const route = useMemo(() => parseRoute(window.location.hash), []);
  const api = backend();
  const [asset, setAsset] = useState<AssetState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState<StageId>(route.stage);
  const [view, setView] = useState<ViewState>(() => {
    const v: ViewState = { tool: route.tool ?? "orbit", light: route.light ?? "noon", flyoutOpen: false };
    return route.stage === "judge" && !route.tool ? { ...v, tool: "compare" } : v;
  });
  const [lightDir, setLightDir] = useState<LightDir>(LIGHT_START[route.light ?? "noon"]);
  const [maps, setMaps] = useState<BakeMap[]>(route.map && !DEFAULT_ON.includes(route.map) ? [...DEFAULT_ON, route.map] : DEFAULT_ON);
  const [shownMap, setShownMap] = useState<BakeMap | null>(route.map ?? "albedo");
  const [budget, setBudget] = useState<number | null>(null);
  const [frameKey, setFrameKey] = useState(0);
  const [glb, setGlb] = useState<ArrayBuffer | null>(null);
  const [loading, setLoading] = useState<string | null>(null);
  const [missing, setMissing] = useState<string | null>(null);
  const [info, setInfo] = useState<ViewportInfo | null>(null);
  const [reference, setReference] = useState<string | null>(null);
  const [run, setRun] = useState<RunView | null>(null);
  const [runStage, setRunStage] = useState<StageId | null>(null);
  const [checks, setChecks] = useState<Partial<Record<StageId, Checks>>>({});
  const [reload, setReload] = useState(0);
  const [judgeThumbs, setJudgeThumbs] = useState<{ rel: string; url: string }[]>([]);
  const vpRef = useRef<ViewportHandle | null>(null);
  const runStageRef = useRef<StageId | null>(null);

  // open the asset: the one in the URL, else the last one opened
  const open = useCallback(
    async (path?: string | null) => {
      try {
        setError(null);
        const s = await api.getSettings();
        const target = path ?? s.last_asset;
        const st = target ? await api.openAsset(target) : await api.assetState();
        setAsset(st);
        setBudget(typeof st.settings.faces === "number" ? st.settings.faces : null);
      } catch (e) {
        setError(String((e as Error)?.message ?? e));
      }
    },
    [api],
  );
  useEffect(() => {
    void open(route.asset);
  }, [open, route.asset]);

  // keep the URL in step, so every state can be shot and shared
  useEffect(() => {
    const h = routeHash({ stage, tool: view.tool, light: view.light, map: stage === "bake" ? shownMap : null, asset: route.asset });
    window.history.replaceState(null, "", h);
  }, [stage, view.tool, view.light, shownMap, route.asset]);

  // run events: the log, then a fresh read of the folder when the run ends
  useEffect(
    () =>
      api.onRunEvent((e) => {
        setRun((v) => {
          const next = reduceRun(v, e, `Run · ${stageLabel(runStageRef.current ?? "reduce")}`);
          if (e.kind === "finished" && next && runStageRef.current) {
            const st = runStageRef.current;
            setChecks((c) => ({ ...c, [st]: totalChecks(next) }));
          }
          return next;
        });
        if (e.kind === "finished") {
          void api.assetState().then((s) => {
            setAsset(s);
            setReload((r) => r + 1);
          });
        }
      }),
    [api],
  );

  // what the viewport draws for this stage
  const file = asset ? viewportFile(stage, asset.stem, asset.settings) : null;
  useEffect(() => {
    let gone = false;
    setGlb(null);
    setInfo(null);
    setMissing(null);
    if (!asset || !file) return;
    setLoading(`Loading ${file}`);
    api
      .readFile(file)
      .then((b) => !gone && setGlb(b))
      .catch(() => !gone && setMissing(`${file} is not made yet`))
      .finally(() => !gone && setLoading(null));
    return () => {
      gone = true;
    };
  }, [api, asset?.path, file, reload]); // eslint-disable-line react-hooks/exhaustive-deps

  // the reference picture (Concept's tile, Judge's compare)
  const photoRel = asset?.inputs.find((i) => i.key === "photo" && i.exists)?.rel ?? null;
  useEffect(() => {
    let url: string | null = null;
    setReference(null);
    if (!photoRel) return;
    void api.readFile(photoRel).then((b) => {
      url = URL.createObjectURL(new Blob([b], { type: "image/png" }));
      setReference(url);
    });
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [api, photoRel, asset?.path]);

  // judge pictures as small thumbnails, only on Judge
  useEffect(() => {
    if (stage !== "judge" || !asset) return;
    const urls: string[] = [];
    let gone = false;
    void Promise.all(
      asset.judge_pictures.slice(0, 4).map(async (p) => {
        const u = URL.createObjectURL(new Blob([await api.readFile(p.rel)], { type: "image/png" }));
        urls.push(u);
        return { rel: p.rel, url: u };
      }),
    ).then((t) => !gone && setJudgeThumbs(t));
    return () => {
      gone = true;
      urls.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [api, stage, asset]);

  const pickStage = (to: StageId) => {
    setView((v) => afterStageChange(v, stage, to));
    setStage(to);
  };

  const startRun = async () => {
    if (!asset || !inFlow(stage)) return;
    const limit = typeof asset.settings.faces === "number" ? asset.settings.faces : null;
    const sets = stage === "reduce" && budget != null && budget !== limit ? [`faces=${budget}`] : [];
    runStageRef.current = stage;
    setRunStage(stage);
    try {
      await api.run({ stage, sets });
    } catch (e) {
      setRun(null);
      setError(String((e as Error)?.message ?? e));
    }
  };

  const running = run?.status === "running";
  const mode: ViewMode = stage === "bake" && shownMap ? shownMap : "lit";
  const fit = asset ? photoFit(asset) : null;
  const camera = stage === "judge" && fit ? { az: fit.az, el: fit.el } : DEFAULT_VIEW;
  const picture = stage === "concept" && reference ? { url: reference, size: asset?.inputs.find((i) => i.key === "photo")?.size ?? null } : null;
  const crumbs = asset ? [asset.set.name, asset.name, stageLabel(stage)] : ["—"];

  return (
    <div className="wb" data-stage={stage}>
      <header className="wb-header">
        <span className="wb-logo" aria-hidden="true" />
        <span className="wb-brand">Pipeline</span>
        <nav className="wb-crumbs mono" aria-label="Breadcrumb">
          {crumbs.map((c, i) => (
            <span key={i}>
              {i > 0 && <span className="wb-sep">/</span>}
              <span aria-current={i === crumbs.length - 1 ? "location" : undefined}>{c}</span>
            </span>
          ))}
        </nav>
        <span className="wb-grow" />
        {api.kind === "tauri" && (
          <Button
            onClick={async () => {
              const p = await api.pickFolder();
              if (p) await open(p);
            }}
          >
            Open asset folder
          </Button>
        )}
        <Button variant="primary" disabled={!asset || !inFlow(stage) || running} onClick={startRun}>
          {running && runStage === stage ? "Running…" : runLabel(stage)}
        </Button>
      </header>

      <div className="wb-rail">
        <SetRail
          setName={asset?.set.name ?? "no set"}
          assets={(asset?.set.assets ?? []).map((a) => ({ key: a.path, name: a.name, stage: a.stage, open: a.open }))}
          onOpen={(path) => void open(path)}
          brief="No style brief: Concept, which makes it, is not in the flow yet."
          worker={{ label: "make-asset · this Mac", percent: run && running ? runPercent(run) : null, busy: !!running }}
        />
      </div>

      <main className="wb-main">
        <div className="wb-stagebar">
          <StagePicker
            value={stage}
            showBlurb={false}
            onValueChange={(v) => STAGE_IDS.includes(v as StageId) && pickStage(v as StageId)}
          />
          <p className="wb-blurb">
            {stageBlurb(stage)}
            {!inFlow(stage) && <span className="wb-tag mono">not in the flow yet</span>}
          </p>
        </div>
        {error ? (
          <section className="wb-viewport wb-error" data-shot-ready>
            <p className="mono">{error}</p>
            <p>Start the dev bridge with an asset folder, or open one from the app.</p>
          </section>
        ) : (
          <ViewportPane
            glb={glb}
            picture={picture}
            reference={reference}
            loading={asset ? loading : "Opening the asset folder"}
            missing={stage === "concept" && !reference && asset ? "no reference picture (photo)" : !file && stage !== "concept" ? "no file to show" : missing}
            mode={mode}
            view={view}
            lightDir={lightDir}
            onLightDirChange={setLightDir}
            onToolChange={(tool) => {
              setView((v) => ({ ...v, tool }));
              if (tool === "frame") setFrameKey((k) => k + 1);
            }}
            onLightPick={(l: Light) => {
              setView((v) => pickLight(v, l, stage === "judge"));
              setLightDir(LIGHT_START[l]);
            }}
            onFlyoutOpenChange={(o) => setView((v) => ({ ...v, flyoutOpen: o }))}
            frameKey={frameKey}
            camera={camera}
            info={info}
            onInfo={setInfo}
            vpRef={vpRef}
          />
        )}
      </main>

      {asset ? (
        <Inspector
          stage={stage}
          asset={asset}
          run={run}
          runStage={runStage}
          running={!!running}
          checks={checks}
          budget={budget ?? 0}
          onBudget={setBudget}
          maps={maps}
          shownMap={shownMap}
          onMaps={(on, s) => {
            setMaps(on);
            setShownMap(s);
          }}
          light={view.light}
          onLight={(l) => {
            setView((v) => pickLight(v, l, stage === "judge"));
            setLightDir(LIGHT_START[l]);
          }}
          onStage={pickStage}
          onRun={startRun}
          onCancel={() => run && void api.cancelRun(run.run)}
          judgeThumbs={judgeThumbs}
        />
      ) : (
        <aside className="wb-inspector" aria-label="Stage inspector" />
      )}
    </div>
  );
}
