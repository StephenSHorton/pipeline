// Licence panel (docs/generator.md 9.2, the Settings screen's right panel): the selected model's name, its licence's
// name and link, its size and where its files are, the licence summed up in plain words, then the FULL licence text in a
// scroll area whose edges soften only where there is more to read. The bottom bar is docked, like the decision bar, and
// is about the files only: "Download (607 MB)" or "Check the files on this Mac" (the screen's only yellow button).
// Accepting is not here: the agreements screen does it for every model at once (D29). While installing: an 8px dither
// bar, "1.2 GB of 2.6 GB" in mono and a plain Cancel. Failed: the message and a plain Try again.
// Look: bencho has no licence reader (searched "terms of service agreement scroll to read then accept": slide-confirm
// and hold-delete are gestures, the rest are not readers) and no download bar ("download progress bar with cancel
// button": progress-tracker is a task list, progress a scrubber); the bar is the pixel-loader's 8px bar.
// The text scrolls in the kit's SoftScroll. Behaviour: UI SDK ScrollArea, Progress, Button.
import { Progress, ProgressIndicator, ProgressTrack } from "@ui-sdk/react/progress";
import type { FitLine, LicenceText, ModelView } from "../../api/contract";
import { Button } from "../button/Button";
import { bytes, filesText, licenceLead, modelName, modelWhat, panelAction, percent, progressBytes, shortPath } from "../models/models";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { ModelFitLines } from "../this-mac/MacFacts";
import { dayTime } from "../words";
import { LicenceBody } from "./LicenceBody";
import { OutsideLink } from "./OutsideLink";
import "./licence-panel.css";

type Props = {
  model: ModelView;
  /** The text read_licence returned, null while it loads. */
  licence: LicenceText | null;
  /** read_licence failed (a wrong hash on the bundled text). */
  licenceError?: string | null;
  /** In the app window: opens the licence's source page in the browser. Null where a plain link works. */
  onOpenPage?: (() => Promise<unknown>) | null;
  /** Install, resume, or try again. */
  onInstall: () => Promise<unknown> | void;
  onCancel: () => Promise<unknown> | void;
  /** The app's models folder, to tell files found on this Mac from downloaded ones. */
  modelsDir?: string | null;
  /** Another model installs first: its name. */
  waitsFor?: string | null;
  /** What this Mac means for this model, said before Download (D32): it never stops the download. */
  fit?: FitLine[];
  /** A refusal from the core, in one line, under the bar. */
  error?: string | null;
  /** Lab only. */
  force?: Partial<Record<"install" | "cancel", string>>;
};

export function LicencePanel({ model: m, licence, licenceError, onOpenPage, onInstall, onCancel, modelsDir, waitsFor, fit = [], error, force }: Props) {
  const act = panelAction(m);
  const lead = licenceLead(m);
  const pct = percent(m.done_bytes, m.size_bytes);
  const busyLine = waitsFor ? `In line after ${waitsFor}` : m.state === "checking" ? `Checking ${progressBytes(m.done_bytes, m.size_bytes)}` : progressBytes(m.done_bytes, m.size_bytes);
  const name = modelName(m);
  return (
    <section className="lcp" aria-labelledby={`lcp-${m.id}`}>
      <header className="lcp-head">
        <h2 id={`lcp-${m.id}`}>{name}</h2>
        <p className="lcp-for">{modelWhat(m)}</p>
        <dl className="lcp-facts">
          <div>
            <dt className="section-label">Licence</dt>
            <dd>
              <OutsideLink url={m.licence.url} onOpen={onOpenPage}>
                {m.licence.name}
              </OutsideLink>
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
        {lead && (
          <p className="lcp-lead">
            <span className="section-label">In short</span> {lead}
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
            <p className="lcp-say lcp-goes-on">This goes on if you leave this screen.</p>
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
        {act.kind === "install" && (
          <>
            <ModelFitLines lines={fit} />
            <p className="lcp-say">
              {m.state === "cancelled" && m.done_bytes > 0
                ? `Stopped at ${progressBytes(m.done_bytes, m.size_bytes)}. Resume goes on from there.`
                : m.found_at
                  ? "Pipeline checks the files it found and uses them where they are. It downloads only a file that does not match."
                  : "From Hugging Face, to this Mac."}
            </p>
            <Button variant="primary" force={force?.install} onClick={() => onInstall()}>
              {act.label}
            </Button>
          </>
        )}
        {act.kind === "none" && (
          <p className="lcp-say">{m.accept_valid ? `Ready to use.${m.accepted ? ` You accepted this licence on ${dayTime(m.accepted.accepted_at)}.` : ""}` : `${act.label}.`}</p>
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
