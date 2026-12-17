// Settings, This Mac (docs/decisions.md D32): the facts the banner stands on, each with what it means for Pipeline, and
// one line on where everything was measured. The facts are display only (a definition list, named in docs/kit.md); in a
// low window they scroll in the kit's soft scroll (UI SDK ScrollArea), whose edges show only where there is more.
import type { HardwareReport } from "../../api/contract";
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
          <div key={x.label} className="mac-row" data-warn={x.warn || undefined}>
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

/** The download panel's lines about this Mac, over Download. */
export function ModelFitLines({ say }: { say: string[] }) {
  if (!say.length) return null;
  return (
    <div className="mfit" role="note" aria-label="About this Mac">
      {say.map((s) => (
        <p key={s} className="mfit-say">
          <span className="hwl-mark" aria-hidden="true" />
          {s}
        </p>
      ))}
    </div>
  );
}
