// Lineup (docs/design-ui.md, "Set screen: the lineup"): the set's accepted versions standing together on one floor
// under the set's one key light, with one light slider for all of them. Each piece once; under it, its state in
// words ("Version 3 · accepted", "making · bake maps", "waiting for you"), which opens its light table. The style
// brief (text, D18) sits on top, editable in place. A second tab, Sheets, holds the drawings; until drawing is in
// the flow it says so in one line.
// Look: bencho has no lineup (searched "gallery lineup of items on a floor with labels": cited-answer,
// vinyl-player, nearby, card-fan, photo-flow; none stands models on a floor). The 3D is the twin view's stage (one
// renderer, one camera, one light); drag orbits, the wheel zooms. Behaviour: UI SDK Tabs, Textarea, Button per piece,
// and the view controls' degree slider for the light.
import { Button } from "@ui-sdk/react/button";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@ui-sdk/react/tabs";
import { Textarea } from "@ui-sdk/react/textarea";
import { useEffect, useId, useRef, useState } from "react";
import { parseGlb, type Prepared, prepareModel } from "../psx-viewport/prepare";
import { PsxStage } from "../twin-view/stage";
import { DegreeSlider } from "../view-controls/ViewControls";
import { labelsChanged } from "./layout";
import "../twin-view/twin-view.css";
import "./lineup.css";

export type LineupPiece = { key: string; name: string; glb: ArrayBuffer | null; words: string };

/** A piece's newest drawing for the Sheets tab: the sheet (a URL the page can show) and its checks in words. */
export type LineupSheet = { key: string; name: string; version: number; src: string; lines: string[] };

type Props = {
  setName: string;
  pieces: LineupPiece[];
  light: number;
  onLightChange: (d: number) => void;
  onOpen: (key: string) => void;
  brief: string;
  /** Called when the brief field loses focus with changed text. */
  onBriefCommit: (text: string) => void;
  /** Each piece's newest drawn sheet; empty: no piece was drawn yet. */
  sheets?: LineupSheet[];
  tab?: "lineup" | "sheets";
  onTabChange?: (t: "lineup" | "sheets") => void;
};

export function Lineup(p: Props) {
  const [tab, setTab] = useState<"lineup" | "sheets">(p.tab ?? "lineup");
  const cur = p.tab ?? tab;
  const [brief, setBrief] = useState(p.brief);
  const briefId = useId();
  useEffect(() => setBrief(p.brief), [p.brief]);

  return (
    <section className="lnp" aria-label={`Set ${p.setName}`}>
      <div className="lnp-brief">
        <label className="section-label" htmlFor={briefId}>
          Style brief
        </label>
        <Textarea
          id={briefId}
          className="lnp-brief-text"
          value={brief}
          rows={2}
          placeholder="Say how every piece in this set should look, in words"
          onValueChange={setBrief}
          onBlur={() => brief !== p.brief && p.onBriefCommit(brief)}
        />
      </div>
      <Tabs
        className="lnp-tabs"
        value={cur}
        onValueChange={(v) => {
          setTab(v as "lineup" | "sheets");
          p.onTabChange?.(v as "lineup" | "sheets");
        }}
      >
        <TabsList className="lnp-tablist" aria-label="Set views">
          <TabsTab className="lnp-tab mono" value="lineup">
            Lineup
          </TabsTab>
          <TabsTab className="lnp-tab mono" value="sheets">
            Sheets
          </TabsTab>
        </TabsList>
        <TabsPanel className="lnp-panel" value="lineup">
          <Floor pieces={p.pieces} light={p.light} onOpen={p.onOpen} />
          <div className="lnp-controls">
            <DegreeSlider label="Light" value={p.light} onChange={p.onLightChange} />
          </div>
        </TabsPanel>
        <TabsPanel className="lnp-panel lnp-sheets" value="sheets">
          {p.sheets?.length ? (
            <ul className="lnp-sheet-list">
              {p.sheets.map((sh) => (
                <li key={sh.key} className="lnp-sheet">
                  <img src={sh.src} alt={`${sh.name}, Version ${sh.version}: front, right, back and left`} />
                  <Button className="lnp-piece lnp-sheet-name" onClick={() => p.onOpen(sh.key)}>
                    <span className="lnp-name">{sh.name}</span>
                    <span className="lnp-words mono">Version {sh.version}</span>
                  </Button>
                  <ul className="lnp-sheet-lines">
                    {sh.lines.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          ) : (
            <p className="lnp-none">No drawings yet: a piece made from a picture or words shows its four-view sheet here.</p>
          )}
        </TabsPanel>
      </Tabs>
    </section>
  );
}

function Floor({ pieces, light, onOpen }: { pieces: LineupPiece[]; light: number; onOpen: (k: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<HTMLDivElement>(null);
  const stage = useRef<PsxStage | null>(null);
  const [xs, setXs] = useState<number[]>([]);
  const [ready, setReady] = useState(false);
  const onFloor = pieces.filter((x) => x.glb);
  const off = pieces.filter((x) => !x.glb);
  const placed = useRef<string[]>([]);

  useEffect(() => {
    // a grid aliases into stripes when seen this low and wide: the pieces stand on one solid floor instead
    const st = new PsxStage(host.current!, 1, "plane");
    // the camera stays square to the row (turning it makes the row recede and crowd one end); each piece turns on
    // its spot instead, so it shows three-quarter as in the twin view, not end-on
    st.startView = { az: 0, el: 16 };
    st.rowTurn = -30;
    st.setSlotElement(0, view.current);
    stage.current = st;
    st.onFrame = () => {
      const ys = st.pieceXs(0).map((x) => st.project(0, [x, 0, 0])?.x ?? 0);
      setXs((prev) => (labelsChanged(prev, ys) ? ys : prev));
    };
    const ro = new ResizeObserver(() => st.resize());
    ro.observe(host.current!);
    return () => {
      ro.disconnect();
      st.dispose();
      stage.current = null;
    };
  }, []);

  const key = onFloor.map((x) => x.key).join("|");
  useEffect(() => {
    let gone = false;
    setReady(false);
    Promise.all(onFloor.map((x) => parseGlb(x.glb!).then(prepareModel))).then((ms: Prepared[]) => {
      if (gone || !stage.current) return;
      placed.current = onFloor.map((x) => x.key);
      stage.current.setModels(0, ms, "row");
      stage.current.frameAll();
      setReady(true);
    });
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => stage.current?.setLight(light), [light]);

  const drag = useRef<{ x: number; y: number } | null>(null);
  return (
    <div className="lnp-floor" ref={host} data-ready={ready || undefined}>
      <div
        ref={view}
        className="lnp-view"
        role="img"
        aria-label={`The set on one floor: ${onFloor.map((x) => x.name).join(", ") || "nothing yet"}`}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          stage.current?.gesture({ kind: e.shiftKey ? "pan" : "orbit", dx: e.clientX - d.x, dy: e.clientY - d.y }, e.currentTarget.clientHeight);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerUp={() => {
          drag.current = null;
        }}
        onWheel={(e) => stage.current?.gesture({ kind: "zoom", deltaY: e.deltaY }, e.currentTarget.clientHeight)}
      >
        {!onFloor.length && <span className="lnp-empty">{pieces.length ? "A piece stands here once you accept one of its versions" : "Nothing in this set yet: drop a picture or a model on Make, or type words"}</span>}
      </div>
      <ul className="lnp-labels" hidden={!onFloor.length}>
        {onFloor.map((x, i) => (
          <li key={x.key} style={{ left: xs[i] != null && placed.current[i] === x.key ? `${xs[i]}px` : `${((i + 0.5) / onFloor.length) * 100}%` }}>
            <Button className="lnp-piece" onClick={() => onOpen(x.key)}>
              <span className="lnp-name">{x.name}</span>
              <span className="lnp-words mono">{x.words}</span>
            </Button>
          </li>
        ))}
      </ul>
      {off.length > 0 && (
        <p className="lnp-off">
          <span className="mono">{onFloor.length ? "Not on the floor yet:" : "In this set:"}</span>
          {off.map((x) => (
            <Button key={x.key} className="lnp-piece lnp-piece-inline" onClick={() => onOpen(x.key)}>
              <span className="lnp-name">{x.name}</span>
              <span className="lnp-words mono">{x.words}</span>
            </Button>
          ))}
        </p>
      )}
    </div>
  );
}
