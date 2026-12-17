// Agreements (docs/decisions.md D29): the first thing the app shows while any model licence is not accepted, and the
// only thing. What each model does, its licence as a link, and one yellow button, "Accept all". A link opens that
// licence word for word here, with Back (or Escape) to the list. No checkboxes, no forced scrolling, no Decline. When
// this Mac has something to warn about (D32), one line over Accept all says the banner's first warning, so someone on an
// Intel or 16 GB Mac learns it before accepting; it only says it, and Accept all stays as it is.
// Look: bencho has nothing close (searched "accept terms agreements screen list of licences one button", "full screen
// first run welcome gate, list with links, continue button" and "document reader with back button, long text": effect
// buttons, pickers, animated text). Rows and the text well follow the licence panel. Behaviour: UI SDK Button, and
// ScrollArea through the kit's SoftScroll.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { ArrowLeft } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import type { FitLine, LicencesDue, LicenceText } from "../../api/contract";
import { Button } from "../button/Button";
import { Details } from "../details/Details";
import { LicenceBody } from "../licence-panel/LicenceBody";
import { OutsideLink } from "../licence-panel/OutsideLink";
import { type AcceptRefusal, agreementRows, dueSays, limitsLine, modelName, modelWhat } from "../models/models";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { ModelFitLines } from "../this-mac/MacFacts";
import "./agreements.css";

type Props = {
  due: LicencesDue;
  /** Accept exactly the licences listed. Answers why when it did not go through: said beside the button. */
  onAccept: () => Promise<AcceptRefusal | null>;
  readLicence: (id: string) => Promise<LicenceText>;
  /** In the app window: opens a licence's source page in the browser. Null where a plain link works. */
  onOpenPage?: ((id: string) => Promise<unknown>) | null;
  /** What this Mac means, one line (agreementsLine, D32): red when it will not work at all. None: nothing to warn about. */
  mac?: FitLine | null;
  /** Lab only: start with this model's licence open, or a refusal on show. */
  reading?: string;
  error?: AcceptRefusal;
};

const said = (e: unknown) => String((e as Error)?.message ?? e);

export function Agreements({ due, onAccept, readLicence, onOpenPage, mac, reading: first, error: shown }: Props) {
  const h = useId();
  const [reading, setReading] = useState<string | null>(first ?? null);
  const [error, setError] = useState<AcceptRefusal | null>(shown ?? null);
  const links = useRef(new Map<string, HTMLElement>());
  const title = useRef<HTMLHeadingElement>(null);
  const cameFrom = useRef<string | null>(null);
  const open = due.models.find((m) => m.id === reading) ?? null;

  // Back returns to the link that was pressed; the screen itself starts at its heading
  useEffect(() => {
    if (open) return;
    (links.current.get(cameFrom.current ?? "") ?? title.current)?.focus({ preventScroll: true });
  }, [open]);

  if (open) {
    return (
      <Reader
        key={open.id}
        id={open.id}
        name={open.licence.name}
        url={open.licence.url}
        readLicence={readLicence}
        onOpenPage={onOpenPage}
        onBack={() => {
          cameFrom.current = open.id;
          setReading(null);
        }}
      />
    );
  }
  const limits = limitsLine(due.models);
  return (
    <main className="agr" aria-labelledby={h}>
      <section className="agr-card">
        <span className="agr-logo" aria-hidden="true" />
        <h1 id={h} tabIndex={-1} ref={title}>
          Accept the licences to start
        </h1>
        <p className="agr-why">{dueSays(due.again)}</p>
        <ul className="agr-list">
          {agreementRows(due.models).map((row) => {
            const m = row[0]!;
            return (
              <li key={m.id}>
                <div className="agr-models">
                  {row.map((x) => (
                    <p key={x.id}>
                      {modelWhat(x)}
                      <span className="mono">{modelName(x)}</span>
                    </p>
                  ))}
                </div>
                <SdkButton
                  className="agr-link"
                  ref={(el: HTMLElement | null) => {
                    if (el) links.current.set(m.id, el);
                    else links.current.delete(m.id);
                  }}
                  onClick={() => setReading(m.id)}
                >
                  {m.licence.name}
                </SdkButton>
              </li>
            );
          })}
        </ul>
        {limits && <p className="agr-limits">{limits}</p>}
        {mac && <ModelFitLines lines={[mac]} />}
        <div className="agr-foot">
          {error && (
            <div className="agr-bad" role="alert">
              {error.text}
              {error.detail && <Details text={error.detail} />}
            </div>
          )}
          <Button
            variant="primary"
            pendingAnnouncement="Saving"
            onClick={async () => {
              setError(null);
              setError(await onAccept());
            }}
          >
            Accept all
          </Button>
        </div>
      </section>
    </main>
  );
}

type ReaderProps = Pick<Props, "readLicence" | "onOpenPage"> & { id: string; name: string; url: string; onBack: () => void };

/** One licence, the exact bundled text, in place of the list. */
function Reader({ id, name, url, readLicence, onOpenPage, onBack }: ReaderProps) {
  const h = useId();
  const [text, setText] = useState<string | null>(null);
  const [bad, setBad] = useState<string | null>(null);
  const back = useRef<HTMLElement>(null);
  const leave = useRef(onBack);
  leave.current = onBack;
  useEffect(() => {
    let gone = false;
    readLicence(id).then(
      (t) => !gone && setText(t.text),
      (e) => !gone && setBad(said(e)),
    );
    return () => {
      gone = true;
    };
  }, [id, readLicence]);
  useEffect(() => {
    back.current?.focus({ preventScroll: true });
    const key = (e: KeyboardEvent) => e.key === "Escape" && leave.current();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  return (
    <main className="agr" aria-labelledby={h}>
      <section className="agr-card agr-reader">
        <header>
          <Button ref={back as never} onClick={onBack}>
            <ArrowLeft size={14} strokeWidth={2} aria-hidden="true" />
            Back
          </Button>
          <h1 id={h}>{name}</h1>
          <OutsideLink url={url} onOpen={onOpenPage ? () => onOpenPage(id) : null}>
            {new URL(url).host}
          </OutsideLink>
        </header>
        <SoftScroll className="lcp-scroll" region={`${name}, full text`}>
          <div className="lcp-text">{bad ? <p className="lcp-bad">{bad}</p> : text != null ? <LicenceBody text={text} /> : null}</div>
        </SoftScroll>
      </section>
    </main>
  );
}

/** The licences cannot be listed (the registry, a text or the records do not read): why, and another try. The keyboard
 *  starts on the heading; a try that fails again leaves it on the button. */
export function AgreementsProblem({ why, onRetry }: { why: ReactNode; onRetry: () => Promise<unknown> | void }) {
  const h = useId();
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus({ preventScroll: true }), []);
  return (
    <main className="agr" aria-labelledby={h}>
      <section className="agr-card">
        <span className="agr-logo" aria-hidden="true" />
        <h1 id={h} tabIndex={-1} ref={title}>
          Pipeline could not read its model licences
        </h1>
        <p className="agr-bad" role="alert">
          {why}
        </p>
        <div className="agr-foot">
          <Button onClick={() => onRetry()}>Try again</Button>
        </div>
      </section>
    </main>
  );
}
