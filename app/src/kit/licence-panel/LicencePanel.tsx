// Licence panel (docs/generator.md 9.2, the Settings screen's right panel): the selected model's name, its licence's
// name and link, its size and where its files are, one plain line for a licence with a catch (DINOv3), then the FULL
// licence text in a scroll area whose edges soften only where there is more to read. The bottom bar is docked, like
// the decision bar: the screen's only yellow button ("Agree and download (607 MB)", or "Agree and check the files on
// this Mac"), never the word "Accept" alone. While installing: an 8px dither bar, "1.2 GB of 2.6 GB" in mono and a
// plain Cancel. Failed: the message and a plain Try again. No modal, no overlay, no checkbox wall.
// Look: bencho has no agreement or licence reader (searched "terms of service agreement scroll to read then accept":
// slide-confirm and hold-delete are gestures, the rest are not readers) and no download bar ("download progress bar
// with cancel button": progress-tracker is a task list, progress a scrubber); the bar is the pixel-loader's 8px bar.
// Soft edges (searched "long text scroll area fade at edges": text-fade, text-blur animate text in) are stepped
// dither bands, not a smooth fade, so they stay in the Dither look. Behaviour: UI SDK ScrollArea (its edge overflow
// variables size the bands), Progress, Button.
import { Progress, ProgressIndicator, ProgressTrack } from "@ui-sdk/react/progress";
import { ScrollArea, ScrollAreaContent, ScrollAreaScrollbar, ScrollAreaThumb, ScrollAreaViewport } from "@ui-sdk/react/scroll-area";
import { ExternalLink } from "lucide-react";
import type { LicenceText, ModelView } from "../../api/contract";
import { Button } from "../button/Button";
import { bytes, licenceLead, panelAction, percent, progressBytes } from "../models/models";
import { time12 } from "../words";
import "./licence-panel.css";

type Props = {
  model: ModelView;
  /** The text read_licence returned, null while it loads. */
  licence: LicenceText | null;
  /** read_licence failed (a wrong hash on the bundled text): no Agree is offered. */
  licenceError?: string | null;
  modelsDir?: string | null;
  /** The user's own click: send back the hash of the text shown. */
  onAgree: (sha256: string) => Promise<unknown> | void;
  /** Install (or resume, or try again) a model already agreed to. */
  onInstall: () => Promise<unknown> | void;
  onCancel: () => Promise<unknown> | void;
  /** A refusal from the core, in one line, under the bar. */
  error?: string | null;
  /** Lab only. */
  force?: Partial<Record<"agree" | "cancel", string>>;
};

/** One dithered band per step (solid, 75 %, 50 %, 25 %) so the softening is ordered dither, never a gradient. */
function Edge({ side }: { side: "top" | "bottom" }) {
  return (
    <div className="lcp-edge" data-side={side} aria-hidden="true">
      <i data-d="100" />
      <i data-d="75" />
      <i data-d="50" />
      <i data-d="25" />
    </div>
  );
}

export function LicencePanel({ model: m, licence, licenceError, modelsDir, onAgree, onInstall, onCancel, error, force }: Props) {
  const act = panelAction(m, modelsDir);
  const lead = licenceLead(m);
  const pct = percent(m.done_bytes, m.size_bytes);
  const busyLine = m.state === "checking" ? `Checking the files on this Mac · ${pct ?? 0}%` : progressBytes(m.done_bytes, m.size_bytes);
  // the hash shown is the hash agreed to: nothing to agree to until the text is on screen
  const canAgree = !!licence && !licenceError;
  return (
    <section className="lcp" aria-labelledby={`lcp-${m.id}`}>
      <header className="lcp-head">
        <h2 id={`lcp-${m.id}`}>{m.name}</h2>
        <p className="lcp-for">{m.for}</p>
        <dl className="lcp-facts">
          <div>
            <dt className="section-label">Licence</dt>
            <dd>
              <a href={m.licence.url} target="_blank" rel="noreferrer" className="lcp-link">
                {m.licence.name}
                <ExternalLink size={12} strokeWidth={2} aria-hidden="true" />
              </a>
            </dd>
          </div>
          <div>
            <dt className="section-label">Size</dt>
            <dd className="mono">{bytes(m.size_bytes)}</dd>
          </div>
          <div>
            <dt className="section-label">Files</dt>
            <dd className="mono lcp-path">{m.found_at ?? (m.state === "checking" ? "found on this Mac, checking" : m.state === "downloading" ? "downloading" : "not on this Mac yet")}</dd>
          </div>
        </dl>
        {m.accepted && !m.accept_valid && <p className="lcp-again">You agreed to an earlier text on {new Date(m.accepted.accepted_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })}. The licence text changed: read it again below.</p>}
        {lead && <p className="lcp-lead">{lead}</p>}
      </header>
      <ScrollArea className="lcp-scroll">
        <ScrollAreaViewport className="lcp-viewport" role="region" aria-label={`${m.licence.name}, full text`} tabIndex={0}>
          <ScrollAreaContent className="lcp-text">
            {licenceError ? (
              <p className="lcp-bad">{licenceError}</p>
            ) : licence ? (
              <pre>{licence.text}</pre>
            ) : (
              <p className="mono lcp-loading">Reading the licence text</p>
            )}
          </ScrollAreaContent>
        </ScrollAreaViewport>
        <Edge side="top" />
        <Edge side="bottom" />
        <ScrollAreaScrollbar className="lcp-bar-y">
          <ScrollAreaThumb className="lcp-thumb" />
        </ScrollAreaScrollbar>
      </ScrollArea>
      <footer className="lcp-foot" data-kind={act.kind}>
        {act.kind === "busy" && (
          <>
            <Progress className="lcp-progress" value={pct} aria-label={`${m.name}: ${m.state === "checking" ? "checking" : "downloading"}`} format={(n: number) => `${Math.round(n)}%`}>
              <ProgressTrack className="lcp-track">
                <ProgressIndicator className="lcp-fill" />
              </ProgressTrack>
            </Progress>
            <span className="mono lcp-bytes">{busyLine}</span>
            <Button variant="quiet" force={force?.cancel} onClick={() => onCancel()}>
              Cancel
            </Button>
          </>
        )}
        {act.kind === "retry" && (
          <>
            <p className="lcp-fail" role="status">
              {act.message}
            </p>
            <Button onClick={() => onInstall()}>Try again</Button>
          </>
        )}
        {act.kind === "agree" && (
          <>
            <p className="lcp-say">{m.state === "ready" ? "Agreeing keeps the files you have." : m.found_at ? "Pipeline checks the files it found, then uses them where they are." : "Nothing downloads until you agree."}</p>
            <Button variant="primary" disabled={!canAgree} force={force?.agree} pendingAnnouncement="Saving your agreement" onClick={() => (licence ? onAgree(licence.sha256) : undefined)}>
              {act.label}
            </Button>
          </>
        )}
        {act.kind === "install" && (
          <>
            <p className="lcp-say">
              {m.state === "cancelled" ? `Stopped at ${progressBytes(m.done_bytes, m.size_bytes)}; Resume goes on from there.` : "You agreed to this licence; the files are not here yet."}
            </p>
            <Button variant="primary" onClick={() => onInstall()}>
              {act.label}
            </Button>
          </>
        )}
        {act.kind === "none" && <p className="mono lcp-say">Ready{m.accepted ? ` · agreed ${time12(m.accepted.accepted_at)}` : ""}</p>}
        {error && (
          <p className="lcp-fail lcp-error" role="alert">
            {error}
          </p>
        )}
      </footer>
    </section>
  );
}
