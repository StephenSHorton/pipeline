// The set screen's parts (docs/design-ui.md, "Set screen"): the style line on top (text, D18), editable in place, and three
// tabs. Pieces (kit/pieces) shows every piece as a picture. Lineup stands the accepted versions together on one floor under
// the set's one key light, each at its real height (D31), with one light slider for all of them; under each, its name,
// height and version, which opens its light table. Sheets holds the drawings.
// Look: bencho has no lineup (searched "gallery lineup of items on a floor with labels": cited-answer,
// vinyl-player, nearby, card-fan, photo-flow; none stands models on a floor). The 3D is the twin view's stage (one
// renderer, one camera, one light); drag orbits, the wheel zooms. Behaviour: UI SDK Tabs, Textarea, Button per piece,
// and the view controls' degree slider for the light.
import { Button } from "@ui-sdk/react/button";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@ui-sdk/react/tabs";
import { Textarea } from "@ui-sdk/react/textarea";
import { useEffect, useId, useRef, useState } from "react";
import type { Height } from "../../api/contract";
import { parseGlb, type Prepared, prepareModel } from "../psx-viewport/prepare";
import { PsxStage } from "../twin-view/stage";
import { DegreeSlider } from "../view-controls/ViewControls";
import { type PieceCard, Pieces } from "../pieces/Pieces";
import { labelPlaces, labelsChanged, notSized, pieceHeight } from "./layout";
import "../twin-view/twin-view.css";
import "./lineup.css";

/** `glb` null: nothing of it is accepted, so it does not stand on the floor. Undefined: its model is being read. `words`:
 *  which version stands there. */
export type LineupPiece = { key: string; name: string; glb: ArrayBuffer | null | undefined; words: string; height?: Height };

/** A piece's newest drawing for the Sheets tab: the sheet (a URL the page can show) and its checks in words. */
export type LineupSheet = { key: string; name: string; version: number; src: string; lines: string[] };

export type SetTab = "pieces" | "lineup" | "sheets";

type Props = {
  setName: string;
  /** Every piece as a card, in order; null until the set is read. */
  cards: PieceCard[] | null;
  /** Kept to the cards on screen (kit/pieces). */
  seen?: { current: Set<string> };
  /** The same pieces with their accepted models, for the floor. */
  pieces: LineupPiece[];
  light: number;
  onLightChange: (d: number) => void;
  onOpen: (key: string) => void;
  brief: string;
  /** Called when the style line is left, or Enter pressed in it, with changed text. */
  onBriefCommit: (text: string) => void;
  /** Each piece's newest drawn sheet; empty: no piece was drawn yet. */
  sheets?: LineupSheet[];
  tab: SetTab;
  onTabChange: (t: SetTab) => void;
};

const TABS: { id: SetTab; name: string }[] = [
  { id: "pieces", name: "Pieces" },
  { id: "lineup", name: "Lineup" },
  { id: "sheets", name: "Sheets" },
];

export function Lineup(p: Props) {
  const [brief, setBrief] = useState(p.brief);
  const briefId = useId();
  const commit = () => brief.trim() !== p.brief && p.onBriefCommit(brief);
  useEffect(() => setBrief(p.brief), [p.brief]);

  return (
    <section className="lnp" aria-label={`Set ${p.setName}`}>
      <div className="lnp-brief">
        <label htmlFor={briefId}>Style for everything new in this set</label>
        <Textarea
          id={briefId}
          className="lnp-brief-text"
          value={brief}
          rows={1}
          placeholder="Say how it should look, in words"
          onValueChange={setBrief}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
            e.preventDefault();
            commit();
          }}
          onBlur={commit}
        />
      </div>
      <Tabs className="lnp-tabs" value={p.tab} onValueChange={(v) => v && p.onTabChange(v as SetTab)}>
        <TabsList className="lnp-tablist" aria-label="Set views">
          {TABS.map((t) => (
            <TabsTab key={t.id} className="lnp-tab" value={t.id}>
              {t.name}
            </TabsTab>
          ))}
        </TabsList>
        <TabsPanel className="lnp-panel lnp-pieces" value="pieces">
          <Pieces cards={p.cards} onOpen={p.onOpen} seen={p.seen} />
        </TabsPanel>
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

/** Each piece turns this far on its own spot: three-quarter, as in the twin view, with the camera square to the row. */
const TURN = -50;
/** Less room than this under a piece, in px, and a name would be no more than its first letters. */
const LABEL_MIN = 96;

function Floor({ pieces, light, onOpen }: { pieces: LineupPiece[]; light: number; onOpen: (k: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<HTMLDivElement>(null);
  const stage = useRef<PsxStage | null>(null);
  const [xs, setXs] = useState<number[]>([]);
  const [width, setWidth] = useState(0);
  const [ready, setReady] = useState(false);
  const onFloor = pieces.filter((x) => x.glb);
  const loading = pieces.some((x) => x.glb === undefined);
  const off = pieces.filter((x) => x.glb === null).length;
  // the room under each piece: a long name is cut to it, and a full floor shows no names at all
  const places = labelPlaces(xs, width, LABEL_MIN);
  // where they stand is known once the first frame is drawn: no names in the wrong places before it
  const laid = xs.length === onFloor.length;
  const placed = useRef<string[]>([]);
  const sizes = useRef<(number | null)[]>([]);
  sizes.current = onFloor.map((x) => x.height?.metres ?? null);
  const unsized = notSized(onFloor);

  useEffect(() => {
    // a grid aliases into stripes when seen this low and wide: the pieces stand on one solid floor instead
    const st = new PsxStage(host.current!, 1, "plane");
    // low, so heights can be read off each other
    st.startView = { az: 0, el: 8 };
    st.setSlotElement(0, view.current);
    stage.current = st;
    st.onFrame = () => {
      const ys = st.pieceXs().map((x) => st.project(0, [x, 0, 0])?.x ?? 0);
      setXs((prev) => (labelsChanged(prev, ys) ? ys : prev));
      setWidth(view.current!.clientWidth);
    };
    const ro = new ResizeObserver(() => {
      st.resize();
      st.frameRow();
    });
    ro.observe(host.current!);
    // a line under the floor came or went: the view is another height
    ro.observe(view.current!);
    return () => {
      ro.disconnect();
      st.dispose();
      stage.current = null;
    };
  }, []);

  const key = onFloor.map((x) => x.key).join("|");
  useEffect(() => {
    // all of them at once: the floor is not laid out again for each model that arrives
    if (loading) return;
    let gone = false;
    setReady(false);
    Promise.all(onFloor.map((x) => parseGlb(x.glb!).then(prepareModel))).then((ms: Prepared[]) => {
      if (gone || !stage.current) return;
      placed.current = onFloor.map((x) => x.key);
      stage.current.setRow(ms, sizes.current, TURN);
      setReady(true);
    });
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, loading]);
  // another height: the same models, at their new size
  useEffect(() => {
    // while other pieces are being read the old ones stand there, and these are not their heights
    if (placed.current.join("|") === key) stage.current?.sizeRow(sizes.current);
  }, [sizes.current.join()]);
  useEffect(() => stage.current?.setLight(light), [light]);

  const drag = useRef<{ x: number; y: number } | null>(null);
  return (
    <div className="lnp-floor" ref={host} data-ready={ready || undefined}>
      <div
        ref={view}
        className="lnp-view"
        role="img"
        aria-label={`The set on one floor: ${onFloor.map((x) => `${x.name} (${pieceHeight(x.height).toLowerCase()})`).join(", ") || "nothing yet"}`}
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
        {!ready && (loading || onFloor.length > 0) && <span className="lnp-empty">loading</span>}
        {!loading && !onFloor.length && <span className="lnp-empty">A piece stands here once you accept one of its versions</span>}
      </div>
      {!onFloor.length || loading ? null : !laid || places ? (
        <ul className="lnp-labels" data-laid={laid || undefined}>
          {onFloor.map((x, i) => (
            <li key={x.key} hidden={laid && !places![i]} style={laid && places![i] && placed.current[i] === x.key ? { maxWidth: places![i]!.room, left: places![i]!.at } : { maxWidth: `${100 / onFloor.length}%`, left: `${((i + 0.5) / onFloor.length) * 100}%` }}>
              <Button className="lnp-piece" title={x.name} onClick={() => onOpen(x.key)}>
                <span className="lnp-name">{x.name}</span>
                <span className="lnp-tall mono">{pieceHeight(x.height)}</span>
                <span className="lnp-words mono">{x.words}</span>
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="lnp-off lnp-many">The pieces are too close together in this view for a name under each. The Pieces tab has their names.</p>
      )}
      {!loading && unsized && (
        <p className="lnp-off lnp-unsized" role="status">
          {unsized}
        </p>
      )}
      {!loading && onFloor.length > 0 && off > 0 && (
        <p className="lnp-off">
          {off} more {off === 1 ? "is" : "are"} not accepted yet, so not on the floor.
        </p>
      )}
    </div>
  );
}
