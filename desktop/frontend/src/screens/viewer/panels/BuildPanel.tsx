// The Build panel: the 3D stage's Build step (scripts/forma_build.py). The steps line shows where it runs (after the
// shape, before remesh, paint and rigging); the versions are the build stage's own, each with the words that made it;
// the revise box is the Forma script itself, and Build runs it into a new version; Change by words has a text model
// edit that script first (POST /forma/<stem>/revise). A built model is shown in the viewer through loadFile. New,
// not legacy. Copy and rules in build.ts, the factory calls in buildApi.ts.
import { LoaderCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { pickTake, useFlow, type FlowState } from "@/lib/flow";
import { useJobs } from "@/lib/jobs";
import { useViewerTools } from "@/viewer/tools";
import { toast } from "@/lib/ui";
import { cn } from "@/lib/utils";
import { ACTION, COMMIT, LABEL, MUTE, TRAY_ITEM } from "../classes";
import type { ViewerPanelProps } from "../types";
import {
  BUILD_GLB,
  BUILD_HINT,
  BUILD_LABEL,
  BUILD_STEP,
  BUILD_STEPS,
  BUILD_TITLE,
  BUILDING,
  CHANGE_LABEL,
  CHANGING,
  changedToast,
  MAX_WORDS,
  reviseBlock,
  WORDS_LABEL,
  WORDS_PLACEHOLDER,
  WORDS_TITLE,
  buildBlock,
  buildEntry,
  buildStale,
  builtToast,
  buildVersions,
  RESET_LABEL,
  USES_LABEL,
  usesLine,
  RESET_TITLE,
  SCRIPT_LABEL,
  SCRIPT_TITLE,
  SHOW_LABEL,
  SHOW_TITLE,
  STEPS_LABEL,
} from "./build";
import { buildError, postBuild, postRevise, readBuild, useBuilding, type BuildRead } from "./buildApi";
import { ViewerPanel } from "./ViewerPanel";

/** Put a flow answer in the store, then show the built model: the viewer drops a loadFile on every flow change, so
 * the load waits until that reload has started. */
async function setFlowThenShow(stem: string, flow: FlowState | null, show: (file: string) => Promise<void>): Promise<void> {
  if (flow && useFlow.getState().stem === stem) useFlow.getState().set(flow);
  await new Promise((r) => setTimeout(r, 30));
  await show(BUILD_GLB).catch(() => undefined);
}

export function BuildPanel(p: ViewerPanelProps) {
  const { stem, flow, flowVersion, tools } = p;
  const entry = buildEntry(flow);
  const versions = buildVersions(entry);
  const stale = buildStale(entry);
  const uses = usesLine(flow);
  const busy = useBuilding((s) => s.busy);
  const jobOnAsset = useJobs((s) => !!s.job && s.job.state === "running" && s.job.stem === stem);
  const [read, setRead] = useState<BuildRead | null>(null);
  const [script, setScript] = useState("");
  const [error, setError] = useState("");
  const [words, setWords] = useState("");
  // Which button is running: the spinner and its words go on that one.
  const [running, setRunning] = useState<"build" | "change" | null>(null);
  // Where the error shows: under Change when a change by words failed, else under the script.
  const [errorAt, setErrorAt] = useState<"change" | "script">("script");
  // The text as the server last gave it: edits since are the revise box's, and a flow change never drops them.
  const base = useRef("");
  const typed = useRef(script);
  typed.current = script;
  const dirty = script !== base.current;

  const load = useCallback(
    (force: boolean) =>
      readBuild(stem)
        .then((r) => {
          if (useFlow.getState().stem !== stem) return;
          setRead(r);
          if (force || typed.current === base.current) setScript(r.script);
          base.current = r.script;
        })
        .catch((e: unknown) => {
          setErrorAt("script");
          setError(buildError(e));
        }),
    [stem],
  );

  // Read the script when the panel opens, and again after a pick or a build (the flow moved).
  useEffect(() => {
    if (p.open) void load(false);
  }, [p.open, flowVersion, load]);

  const block = buildBlock(script, { forma: read?.forma ?? true, jobOnAsset, busy });
  const changeBlock = reviseBlock(words, { forma: read?.forma ?? true, reviser: read?.reviser ?? true, jobOnAsset, busy });

  const onBuild = useCallback(async () => {
    if (block || useBuilding.getState().busy) return;
    useBuilding.setState({ busy: true });
    setRunning("build");
    setErrorAt("script");
    setError("");
    try {
      const answer = await postBuild(stem, script);
      base.current = script;
      const n = answer.stages.find((s) => s.stage === "build")?.takes.length ?? 0;
      toast(builtToast(answer.created, n));
      await setFlowThenShow(stem, answer, tools.loadFile);
    } catch (e) {
      setError(buildError(e));
    } finally {
      useBuilding.setState({ busy: false });
      setRunning(null);
    }
  }, [block, stem, script, tools]);

  // Change by words: the model edits the script in the box and the factory builds it. A failure writes nothing, so
  // the picked version and the box stay as they were and the error says why.
  const onChange = useCallback(async () => {
    if (changeBlock || useBuilding.getState().busy) return;
    useBuilding.setState({ busy: true });
    setRunning("change");
    setError("");
    try {
      const answer = await postRevise(stem, words.trim(), script);
      base.current = answer.script;
      setScript(answer.script);
      setWords("");
      const n = answer.stages.find((s) => s.stage === "build")?.takes.length ?? 0;
      toast(changedToast(answer.created, n));
      await setFlowThenShow(stem, answer, tools.loadFile);
    } catch (e) {
      setErrorAt("change");
      setError(buildError(e));
    } finally {
      useBuilding.setState({ busy: false });
      setRunning(null);
    }
  }, [changeBlock, stem, words, script, tools]);

  const onPick = useCallback(
    async (id: string) => {
      setError("");
      try {
        const next = await pickTake(stem, "build", id);
        const r = await readBuild(stem);
        setRead(r);
        base.current = r.script;
        setScript(r.script);
        await setFlowThenShow(stem, next, tools.loadFile);
      } catch (e) {
        setErrorAt("script");
        setError(buildError(e));
      }
    },
    [stem, tools],
  );

  const showing = useViewerTools((s) => s.file) === BUILD_GLB;
  const errorBox = (
    <pre id={`${p.id}-error`} role="alert" className="m-0 max-h-40 overflow-auto rounded-[8px] bg-destructive/10 px-2 py-1.5 text-[length:calc(11.5px*var(--fs))] whitespace-pre-wrap text-destructive">
      {error}
    </pre>
  );
  return (
    <ViewerPanel panel="build" id={p.id} open={p.open} onClose={p.onClose} className="sm:w-[26rem]">
      <ol aria-label={STEPS_LABEL} className="m-0 flex list-none flex-wrap items-center gap-1 p-0 text-[length:calc(12px*var(--fs))] font-semibold text-ink-3">
        {BUILD_STEPS.map((s, i) => (
          <li key={s} className="flex items-center gap-1">
            {i ? <span aria-hidden="true">→</span> : null}
            <span
              aria-current={s === BUILD_STEP ? "step" : undefined}
              className={cn("rounded-[6px] px-1.5 py-0.5", s === BUILD_STEP ? "bg-accent text-accent-foreground" : "bg-[rgba(226,232,242,0.6)]")}
            >
              {s}
            </span>
          </li>
        ))}
      </ol>
      <p className={MUTE}>{BUILD_HINT}</p>
      {uses ? (
        <p className={cn(MUTE, "rounded-[8px] bg-[rgba(226,232,242,0.6)] px-2 py-1.5 text-ink")} role="status" aria-label={USES_LABEL}>
          <span className="font-semibold">{USES_LABEL}: </span>
          {uses}
        </p>
      ) : null}
      {versions.length ? (
        <div className="flex flex-col gap-1">
          <span className={LABEL}>Versions</span>
          <ol role="group" aria-label="Build versions" className="m-0 flex max-h-44 list-none flex-col gap-1 overflow-y-auto p-0">
            {versions.map((v) => (
              <li key={v.id} className="flex items-baseline gap-2">
                <Button type="button" variant="hud-ghost" aria-pressed={v.pressed} title={v.title} onClick={() => void onPick(v.id)} className={cn(TRAY_ITEM, "shrink-0 bg-[rgba(226,232,242,0.85)]")}>
                  {v.label}
                </Button>
                <span className={cn(MUTE, "min-w-0", v.words ? "text-ink" : "italic")}>{v.words ? `“${v.words}”` : "edited by hand"}</span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      {stale ? <p className={cn(MUTE, "rounded-[8px] bg-warning/15 px-2 py-1.5 text-ink")} role="status">{stale}</p> : null}
      <form
        className="flex flex-col gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          void onChange();
        }}
      >
        <label className="flex flex-col gap-1" title={WORDS_TITLE}>
          <span className={LABEL}>{WORDS_LABEL}</span>
          <input
            value={words}
            onChange={(e) => setWords(e.target.value)}
            placeholder={WORDS_PLACEHOLDER}
            maxLength={MAX_WORDS + 50}
            aria-describedby={error ? `${p.id}-error` : undefined}
            className="h-[29px] w-full rounded-[8px] border border-input bg-white px-2 text-[length:calc(13px*var(--fs))] text-ink outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </label>
        <div className="flex flex-wrap items-center gap-1">
          <Button type="submit" title={WORDS_TITLE} aria-disabled={!!changeBlock} aria-busy={running === "change"} className={cn(COMMIT, "gap-1.5", changeBlock && "opacity-60")}>
            {running === "change" ? <LoaderCircle className="animate-spin" aria-hidden /> : null}
            {running === "change" ? CHANGING : CHANGE_LABEL}
          </Button>
          {changeBlock && words.trim() && changeBlock !== BUILDING ? <span className={MUTE}>{changeBlock}</span> : null}
        </div>
        {error && errorAt === "change" ? errorBox : null}
      </form>
      <label className="flex flex-col gap-1" title={SCRIPT_TITLE}>
        <span className={LABEL}>{SCRIPT_LABEL}</span>
        <textarea
          value={script}
          onChange={(e) => setScript(e.target.value)}
          spellCheck={false}
          wrap="off"
          rows={10}
          aria-describedby={error ? `${p.id}-error` : undefined}
          className="min-h-40 w-full resize-y rounded-[8px] border border-input bg-white px-2 py-1.5 font-mono text-[length:calc(12px*var(--fs))] leading-snug text-ink outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
      </label>
      {error && errorAt === "script" ? errorBox : null}
      {block && block !== BUILDING ? <p className={MUTE}>{block}</p> : null}
      <div className="flex flex-wrap gap-1">
        <Button type="button" title={BUILD_TITLE} aria-disabled={!!block} aria-busy={running === "build"} onClick={() => void onBuild()} className={cn(COMMIT, "gap-1.5", block && "opacity-60")}>
          {running === "build" ? <LoaderCircle className="animate-spin" aria-hidden /> : null}
          {running === "build" ? BUILDING : BUILD_LABEL}
        </Button>
        {read?.glb ? (
          <Button type="button" variant="outline" title={SHOW_TITLE} aria-pressed={showing} onClick={() =>
              void tools.loadFile(BUILD_GLB).catch((e: unknown) => {
                setErrorAt("script");
                setError(buildError(e));
              })
            } className={ACTION}>
            {SHOW_LABEL}
          </Button>
        ) : null}
        {dirty && read?.saved ? (
          <Button type="button" variant="outline" title={RESET_TITLE} onClick={() => setScript(base.current)} className={ACTION}>
            {RESET_LABEL}
          </Button>
        ) : null}
      </div>
    </ViewerPanel>
  );
}
