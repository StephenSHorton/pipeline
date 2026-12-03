// The Blockout panel on the Concept stage (scripts/blockout.py): the Forma script, Build (a new Concept version with
// the blockout), its render, words for the subject and Draw from blockout (POST /2d/draw {"guide": "blockout"}), then
// the dressed picture and the views drawn from it. It reads out/<stem>/blockout/ again after every flow change, so a
// picked Concept version shows its own blockout and dressed picture. Copy and rules in blockout.ts, calls in
// blockoutApi.ts. New, not legacy.
import { LoaderCircle, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { outUrl } from "@/lib/api";
import { useFlow } from "@/lib/flow";
import { toast } from "@/lib/ui";
import { cn } from "@/lib/utils";
import { ACTION, COMMIT, LABEL, MUTE, PANEL } from "@/screens/viewer/classes";
import {
  BLOCKOUT_HINT,
  BLOCKOUT_TITLE,
  BUILD_LABEL,
  BUILD_TITLE,
  BUILDING,
  buildBlock,
  builtToast,
  DRAW_LABEL,
  DRAW_TITLE,
  drawBlock,
  DRAWING,
  DRESSED_ALT,
  DRESSED_LABEL,
  RENDER_ALT,
  RENDER_LABEL,
  RESET_LABEL,
  RESET_TITLE,
  SCRIPT_LABEL,
  SCRIPT_TITLE,
  startWords,
  VIEWS_LABEL,
  viewName,
  WORDS_HINT,
  WORDS_LABEL,
  type BlockoutRead,
} from "./blockout";
import type { NestedIntent } from "@/screens/home/make";
import { blockoutError, postBlockout, readBlockout, useBlockoutBuilding } from "./blockoutApi";

export interface BlockoutPanelProps {
  id: string;
  stem: string;
  /** Bumped on every flow re-read (a pick, a build, a finished draw): the panel reads the blockout again. */
  flowVersion: number;
  /** The revise field's words, the subject's words to start from. */
  words: string;
  /** A job is writing this asset. */
  jobOnAsset: boolean;
  /** Any job is running (the draw needs the slot). */
  anyJob: boolean;
  /** A draw from here is running. */
  drawing: boolean;
  onDraw: (words: string, intent: NestedIntent | null | undefined) => void;
  onClose: () => void;
}

export function BlockoutPanel(p: BlockoutPanelProps) {
  const { stem, flowVersion } = p;
  const busy = useBlockoutBuilding((s) => s.busy);
  const [read, setRead] = useState<BlockoutRead | null>(null);
  const [script, setScript] = useState("");
  const [words, setWords] = useState("");
  const [error, setError] = useState("");
  // The text as the server last gave it: edits since are the box's, and a flow change never drops them.
  const base = useRef("");
  const typed = useRef(script);
  typed.current = script;
  const dirty = !!read && script !== base.current;
  const wordsTouched = useRef(false);
  const wordsFrom = useRef(p.words);
  wordsFrom.current = p.words;

  const load = useCallback(
    () =>
      readBlockout(stem)
        .then((r) => {
          if (useFlow.getState().stem !== stem) return;
          setRead(r);
          if (typed.current === base.current) setScript(r.script);
          base.current = r.script;
          if (!wordsTouched.current) setWords(startWords(r, wordsFrom.current));
        })
        .catch((e: unknown) => setError(blockoutError(e))),
    [stem],
  );

  // Read when the panel opens, and again after every flow change (a pick, a build, a finished draw).
  useEffect(() => {
    void load();
  }, [flowVersion, load]);

  const block = buildBlock(script, { forma: read?.forma ?? true, jobOnAsset: p.jobOnAsset, busy });
  const drawWhy = drawBlock(read, words, { dirty, anyJob: p.anyJob || p.drawing, building: busy });

  const onBuild = useCallback(async () => {
    if (block || useBlockoutBuilding.getState().busy) return;
    useBlockoutBuilding.setState({ busy: true });
    setError("");
    try {
      const answer = await postBlockout(stem, script);
      base.current = answer.blockout.script;
      setScript(answer.blockout.script);
      setRead(answer.blockout);
      toast(builtToast(answer.created));
      // The asset screen bumps flowVersion on this, which reads the panel again.
      if (useFlow.getState().stem === stem) useFlow.getState().set(answer);
    } catch (e) {
      setError(blockoutError(e));
    } finally {
      useBlockoutBuilding.setState({ busy: false });
    }
  }, [block, stem, script]);

  const t = flowVersion;
  return (
    <Card
      id={p.id}
      size="hud"
      role="region"
      aria-label={BLOCKOUT_TITLE}
      className={cn(PANEL, "absolute top-14 right-3 z-10 max-h-[calc(100%-68px)] w-[min(26rem,calc(100%-24px))] gap-2 overflow-y-auto px-4 pt-3 pb-3.5 data-[size=hud]:overflow-y-auto *:shrink-0")}
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="m-0 text-[0.95rem] font-semibold text-ink">{BLOCKOUT_TITLE}</h2>
        <Button type="button" variant="ghost" size="icon-sm" aria-label="Close Blockout" title="Close Blockout" onClick={p.onClose} className="hit-44 text-ink-3">
          <X />
        </Button>
      </div>
      <p className={MUTE}>{BLOCKOUT_HINT}</p>
      <label className="flex flex-col gap-1" title={SCRIPT_TITLE}>
        <span className={LABEL}>{SCRIPT_LABEL}</span>
        <textarea
          value={script}
          onChange={(e) => setScript(e.target.value)}
          spellCheck={false}
          wrap="off"
          rows={9}
          aria-describedby={error ? `${p.id}-error` : undefined}
          className="min-h-36 w-full resize-y rounded-[8px] border border-input bg-white px-2 py-1.5 font-mono text-[length:calc(12px*var(--fs))] leading-snug text-ink outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
      </label>
      {error ? (
        <pre id={`${p.id}-error`} role="alert" className="m-0 max-h-40 overflow-auto rounded-[8px] bg-destructive/10 px-2 py-1.5 text-[length:calc(11.5px*var(--fs))] whitespace-pre-wrap text-destructive">
          {error}
        </pre>
      ) : null}
      {block && block !== BUILDING ? <p className={MUTE}>{block}</p> : null}
      <div className="flex flex-wrap gap-1">
        <Button type="button" title={BUILD_TITLE} aria-disabled={!!block} aria-busy={busy} onClick={() => void onBuild()} className={cn(COMMIT, "gap-1.5", block && "opacity-60")}>
          {busy ? <LoaderCircle className="animate-spin" aria-hidden /> : null}
          {busy ? BUILDING : BUILD_LABEL}
        </Button>
        {dirty && read?.saved ? (
          <Button type="button" variant="outline" title={RESET_TITLE} onClick={() => setScript(base.current)} className={ACTION}>
            {RESET_LABEL}
          </Button>
        ) : null}
      </div>
      {read?.render ? (
        <Section label={RENDER_LABEL}>
          <img src={outUrl(stem, read.render, t)} alt={RENDER_ALT} className="mx-auto max-h-60 rounded-[8px] object-contain" />
        </Section>
      ) : null}
      {read?.guide ? (
        <div className="flex flex-col gap-1.5">
          <label className="flex flex-col gap-1">
            <span className={LABEL}>{WORDS_LABEL}</span>
            <Input
              type="text"
              spellCheck={false}
              placeholder={WORDS_HINT}
              value={words}
              onChange={(e) => {
                wordsTouched.current = true;
                setWords(e.target.value);
              }}
              className="hit-44 h-9 rounded-[10px] border-input bg-white px-3 text-[0.85rem] md:text-[0.85rem]"
            />
          </label>
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              type="button"
              title={DRAW_TITLE}
              aria-disabled={!!drawWhy}
              aria-busy={p.drawing}
              onClick={() => {
                if (!drawWhy) p.onDraw(words.trim(), read?.intent);
              }}
              className={cn(COMMIT, "gap-1.5", drawWhy && "opacity-60")}
            >
              {p.drawing ? <LoaderCircle className="animate-spin" aria-hidden /> : null}
              {p.drawing ? DRAWING : DRAW_LABEL}
            </Button>
            {drawWhy && drawWhy !== BUILDING && !p.drawing ? <span className={MUTE}>{drawWhy}</span> : null}
          </div>
        </div>
      ) : null}
      {read?.dressed ? (
        <Section label={DRESSED_LABEL}>
          <img src={outUrl(stem, read.dressed, t)} alt={DRESSED_ALT} className="mx-auto max-h-60 w-full shrink-0 rounded-[8px] bg-white object-contain" />
        </Section>
      ) : null}
      {read?.views.length ? (
        <Section label={VIEWS_LABEL}>
          <div className="grid grid-cols-4 gap-1.5">
            {read.views.map((v) => (
              <figure key={v} className="m-0 flex flex-col items-center gap-0.5">
                <img src={outUrl(stem, v, t)} alt={`The ${viewName(v)} view`} className="aspect-square w-full rounded-[8px] bg-white object-contain" />
                <figcaption className="text-[0.72rem] text-ink-3">{viewName(v)}</figcaption>
              </figure>
            ))}
          </div>
        </Section>
      ) : null}
    </Card>
  );
}

function Section({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className={LABEL}>{label}</span>
      {children}
    </div>
  );
}
