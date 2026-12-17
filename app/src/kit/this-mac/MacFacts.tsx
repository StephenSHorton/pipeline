// Settings, This Mac (docs/decisions.md D32): the facts the banner stands on, each with what it means for Pipeline, and
// one line on where everything was measured. The facts are display only (a definition list, named in docs/kit.md); in a
// low window they scroll in the kit's soft scroll (UI SDK ScrollArea), whose edges show only where there is more.
import type { FitLine, HardwareReport } from "../../api/contract";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import "./this-mac.css";

export function MacFacts({ report: r }: { report: HardwareReport }) {
  return (
    <section className="mac" aria-labelledby="mac-head">
      <h2 className="section-label mac-head" id="mac-head">
        This Mac
      </h2>
      <SoftScroll className="mac-scroll" region="This Mac, the facts">
        <dl className="mac-rows">
        {r.rows.map((x) => (
          <div key={x.label} className="mac-row" data-warn={x.warn || undefined} data-fails={(x.warn && x.fails) || undefined}>
            <dt className="mac-label">{x.label}</dt>
            <dd className="mac-value mono">{x.value}</dd>
            <dd className="mac-say">{x.say}</dd>
          </div>
        ))}
        </dl>
        <p className="mac-measured">{r.measured}</p>
      </SoftScroll>
    </section>
  );
}

/** The download panel's lines about this Mac, over Download: red for what will not run at all, the warn colour for
 * what may be slow or not fit. */
export function ModelFitLines({ lines }: { lines: FitLine[] }) {
  if (!lines.length) return null;
  return (
    <div className="mfit" role="note" aria-label="About this Mac">
      {lines.map((l) => (
        <p key={l.say} className="mfit-say" data-fails={l.fails || undefined}>
          <span className="hwl-mark" aria-hidden="true" />
          {l.say}
        </p>
      ))}
    </div>
  );
}
