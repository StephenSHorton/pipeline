// Licence panel (docs/generator.md 9.2, the Settings screen's right panel): the selected model's name, its licence's
// name and link, its size and where its files are, the licence summed up in plain words, then the FULL
// licence text in a scroll area whose edges soften only where there is more to read. The bottom bar is docked, like
// the decision bar: the screen's only yellow button ("Agree and download (607 MB)", or "Agree and check the files on
// this Mac"), never the word "Accept" alone. While installing: an 8px dither bar, "1.2 GB of 2.6 GB" in mono and a
// plain Cancel. Failed: the message and a plain Try again. No modal, no overlay, no checkbox wall.
// Look: bencho has no agreement or licence reader (searched "terms of service agreement scroll to read then accept":
// slide-confirm and hold-delete are gestures, the rest are not readers) and no download bar ("download progress bar
// with cancel button": progress-tracker is a task list, progress a scrubber); the bar is the pixel-loader's 8px bar.
// The text scrolls in the kit's SoftScroll. Behaviour: UI SDK ScrollArea, Progress, Button.
import { Progress, ProgressIndicator, ProgressTrack } from "@ui-sdk/react/progress";
import { ExternalLink } from "lucide-react";
import type { LicenceText, ModelView } from "../../api/contract";
import { Button } from "../button/Button";
import { agreeSays, bytes, filesText, licenceLead, modelName, modelWhat, panelAction, percent, progressBytes, shortPath } from "../models/models";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { dayTime } from "../words";
import { LicenceBody } from "./LicenceBody";
import "./licence-panel.css";

type Props = {
  model: ModelView;
  /** The text read_licence returned, null while it loads. */
  licence: LicenceText | null;
  /** read_licence failed (a wrong hash on the bundled text): no Agree is offered. */
  licenceError?: string | null;
  /** The user's own click: send back the hash of the text shown. */
  onAgree: (sha256: string) => Promise<unknown> | void;
  /** Install (or resume, or try again) a model already agreed to. */
  onInstall: () => Promise<unknown> | void;
  onCancel: () => Promise<unknown> | void;
  /** The app's models folder, to tell files found on this Mac from downloaded ones. */
  modelsDir?: string | null;
  /** The next model that still waits for an OK: a plain button goes on to it once this one is agreed. */
  next?: { name: string; onGo: () => void } | null;
  /** Agreed, but another model installs first: its name. */
  waitsFor?: string | null;
  /** A refusal from the core, in one line, under the bar. */
  error?: string | null;
  /** Lab only. */
  force?: Partial<Record<"agree" | "cancel", string>>;
};

export function LicencePanel({ model: m, licence, licenceError, onAgree, onInstall, onCancel, modelsDir, next, waitsFor, error, force }: Props) {
  const act = panelAction(m);
  const lead = licenceLead(m);
  const pct = percent(m.done_bytes, m.size_bytes);
  const busyLine = waitsFor ? `In line after ${waitsFor}` : m.state === "checking" ? `Checking ${progressBytes(m.done_bytes, m.size_bytes)}` : progressBytes(m.done_bytes, m.size_bytes);
  const name = modelName(m);
  const onward = next && (
    <Button className="lcp-next" onClick={next.onGo}>
      Next: {next.name}
    </Button>
  );
  // the hash shown is the hash agreed to: nothing to agree to until the text is on screen
  const canAgree = !!licence && !licenceError;
  return (
    <section className="lcp" aria-labelledby={`lcp-${m.id}`}>
      <header className="lcp-head">
        <h2 id={`lcp-${m.id}`}>{name}</h2>
        <p className="lcp-for">{modelWhat(m)}</p>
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
            <dd>
              {waitsFor ? "waits its turn: one model at a time" : filesText(m, modelsDir)}
              {m.found_at && (
                <span className="mono lcp-path" title={m.found_at}>
                  {shortPath(m.found_at)}
                </span>
              )}
            </dd>
          </div>
        </dl>
        {m.accepted && !m.accept_valid && <p className="lcp-again">You agreed to an earlier text on {new Date(m.accepted.accepted_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })}. The licence text changed: read it again below.</p>}
        {lead && (
          <p className="lcp-lead">
            <span className="section-label">In short</span> {lead} The full text below is what you agree to.
          </p>
        )}
      </header>
      <SoftScroll className="lcp-scroll" region={`${m.licence.name}, full text`}>
        <div className="lcp-text">
          {licenceError ? <p className="lcp-bad">{licenceError}</p> : licence ? <LicenceBody text={licence.text} /> : <p className="mono lcp-loading">Reading the licence text</p>}
        </div>
      </SoftScroll>
      <footer className="lcp-foot" data-kind={act.kind}>
        {act.kind === "busy" && (
          <>
            <Progress className="lcp-progress" value={pct} aria-label={`${name}: ${m.state === "checking" ? "checking" : "downloading"}`} format={(n: number) => `${Math.round(n)}%`}>
              <ProgressTrack className="lcp-track">
                <ProgressIndicator className="lcp-fill" />
              </ProgressTrack>
            </Progress>
            <span className="mono lcp-bytes">{busyLine}</span>
            <Button variant="quiet" force={force?.cancel} onClick={() => onCancel()}>
              Cancel
            </Button>
            {onward}
            <p className="lcp-say lcp-goes-on">{next ? "This goes on while you read the next licence or leave this screen." : "This goes on if you leave this screen."}</p>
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
            <p className="lcp-say">{agreeSays(m)}</p>
            <Button variant="primary" disabled={!canAgree} force={force?.agree} pendingAnnouncement="Saving your agreement" onClick={() => (licence ? onAgree(licence.sha256) : undefined)}>
              {act.label}
            </Button>
          </>
        )}
        {act.kind === "install" && (
          <>
            <p className="lcp-say">
              {m.state === "cancelled" && m.done_bytes > 0
                ? `Stopped at ${progressBytes(m.done_bytes, m.size_bytes)}. Resume goes on from there.`
                : `You agreed to this licence. ${m.found_at ? "The files on this Mac still need checking." : "The files are not on this Mac yet."}`}
            </p>
            <Button variant="primary" onClick={() => onInstall()}>
              {act.label}
            </Button>
          </>
        )}
        {act.kind === "none" && (
          <>
            <p className="lcp-say">Ready to use.{m.accepted ? ` You agreed to this licence on ${dayTime(m.accepted.accepted_at)}.` : ""}</p>
            {onward}
          </>
        )}
        {error && (
          <p className="lcp-fail lcp-error" role="alert">
            {error}
          </p>
        )}
      </footer>
    </section>
  );
}
