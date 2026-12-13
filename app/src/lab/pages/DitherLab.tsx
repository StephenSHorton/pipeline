import type { CSSProperties } from "react";
import { dither, selected, tokens } from "../../kit/dither";
import { Page, State } from "../State";

const SWATCHES: [string, string, string][] = [
  ["body", tokens.body, "page ground"],
  ["panel", tokens.panel, "rail, inspector"],
  ["raised", tokens.raised, "cards, controls"],
  ["deep", tokens.deep, "viewport floor"],
  ["hairline", tokens.hairline, "1px borders"],
  ["hairline em", tokens.hairlineEm, "emphasised border"],
  ["hairline strong", tokens.hairlineStrong, "strong border"],
  ["ink", tokens.ink, "text"],
  ["ink-2", tokens.ink2, "secondary text"],
  ["accent", tokens.accent, "current stage, primary action"],
  ["on-accent", tokens.onAccent, "text on accent"],
  ["warn", tokens.warn, "a little over"],
  ["bad", tokens.bad, "well over, failed"],
];

const box: CSSProperties = { width: 96, height: 56, border: "1px solid #ffffff1c" };

export function DitherLab() {
  return (
    <Page
      title="Dither tokens"
      intro="The Dither colours, the 2x2 Bayer fills at 25 / 50 / 75 %, the selected and current-row styles, and the open large-plane texture point (two candidates shown at their real sizes)."
    >
      <State name="Tokens" wide>
        {SWATCHES.map(([n, c, use]) => (
          <div key={n} style={{ display: "grid", gap: 4, width: 110 }}>
            <div style={{ ...box, background: c }} />
            <span className="mono" style={{ fontSize: 11 }}>{n}</span>
            <span className="lab-readout">{c}</span>
            <span style={{ fontSize: 11, color: tokens.ink2 }}>{use}</span>
          </div>
        ))}
      </State>
      <State name="Dither steps" note="Accent over body, and ink over body, at 25 / 50 / 75 % and solid." wide>
        {([25, 50, 75] as const).map((d) => (
          <div key={d} style={{ display: "grid", gap: 4 }}>
            <div style={{ ...box, background: dither(tokens.accent, tokens.body, d) }} />
            <span className="lab-readout">accent {d} %</span>
          </div>
        ))}
        <div style={{ display: "grid", gap: 4 }}>
          <div style={{ ...box, background: tokens.accent }} />
          <span className="lab-readout">accent solid</span>
        </div>
        {([25, 50, 75] as const).map((d) => (
          <div key={`i${d}`} style={{ display: "grid", gap: 4 }}>
            <div style={{ ...box, background: dither(tokens.ink, tokens.body, d) }} />
            <span className="lab-readout">ink {d} %</span>
          </div>
        ))}
        <div style={{ display: "grid", gap: 4 }}>
          <div style={{ ...box, background: dither("#8a8983", "transparent", 25) }} />
          <span className="lab-readout">#8a8983 25 % (bars off)</span>
        </div>
      </State>
      <State name="Selected and current row">
        <div style={{ display: "grid", gap: 10 }}>
          <span style={{ display: "inline-flex", alignItems: "center", height: 28, padding: "0 12px", border: "2px solid transparent", borderRadius: 2, background: selected(tokens.accent), color: tokens.onAccent, fontFamily: "var(--font-mono)", fontSize: 12, fontWeight: 500, width: "max-content" }}>
            Selected · accent
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", height: 28, padding: "0 12px", border: "2px solid transparent", borderRadius: 2, background: selected(tokens.ink), color: tokens.onAccent, fontFamily: "var(--font-mono)", fontSize: 12, fontWeight: 500, width: "max-content" }}>
            Selected · ink
          </span>
          <div style={{ position: "relative", height: 38, width: 220, background: tokens.raised, borderRadius: 2, display: "flex", alignItems: "center", paddingLeft: 14, fontSize: 13 }}>
            <span style={{ position: "absolute", left: 0, top: 6, bottom: 6, width: 4, background: dither(tokens.accent, "transparent", 50) }} />
            Current row
          </div>
        </div>
      </State>
      <State name="Large-plane texture: A, 2px tile" note="#ffffff0c 50 % on 2px (what the reference uses for the 72px viewport band)." wide>
        <Plane px={2} />
      </State>
      <State name="Large-plane texture: B, 4px tile" note="#ffffff0c 50 % on 4px (DESIGN.md's wording; the reference's no-render placeholder tile uses #ffffff0d at 4px)." wide>
        <Plane px={4} />
      </State>
    </Page>
  );
}

function Plane({ px }: { px: number }) {
  const tex = dither("#ffffff0c", "transparent", 50, px);
  return (
    <div style={{ display: "flex", gap: 16, alignItems: "flex-end", flexWrap: "wrap" }}>
      <div style={{ display: "grid", gap: 4 }}>
        <div
          style={{
            width: 560,
            height: 200,
            backgroundColor: tokens.deep,
            position: "relative",
            backgroundImage: "linear-gradient(#ffffff07 1px, transparent 1px), linear-gradient(90deg, #ffffff07 1px, transparent 1px)",
            backgroundSize: "16px 16px",
          }}
        >
          <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 72, background: tex }} />
        </div>
        <span className="lab-readout">viewport floor with the 72px band</span>
      </div>
      <div style={{ display: "grid", gap: 4 }}>
        <div style={{ width: 26, height: 26, background: `${tex}, ${tokens.raised}`, display: "grid", placeItems: "center", fontSize: 11, fontFamily: "var(--font-mono)", color: tokens.ink2 }}>H</div>
        <span className="lab-readout">rail thumb 26px</span>
      </div>
      <div style={{ display: "grid", gap: 4 }}>
        <div style={{ width: 160, height: 160, background: `${tex}, ${tokens.deep}`, border: "1px solid #ffffff12" }} />
        <span className="lab-readout">no-render tile</span>
      </div>
    </div>
  );
}
