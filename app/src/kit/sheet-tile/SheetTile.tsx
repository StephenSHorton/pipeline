// What a tile holds while a version has no model yet (docs/generator.md 9.3, D17, D30): `MakingTile`, the pixel grid with
// what is happening in plain words; once the sheet is drawn, the sheet with that line under it, and "Redraw with this note"
// beside it. A step can say nothing new for many minutes, so under what is happening stand how long this part has run, what
// it took before, and why the bar stands still (the Redraw stops this make and makes the next version from the note typed in the decision bar). No percentage here:
// the one bar for the whole make is the step line's. `Drawing` is the sheet alone, for the left side of a first make.
// Look: bencho `image-gen` was read (searched "image generating preview with progress"); it is Bencho Pro and its
// three-picture grid, grain and upscale are another product's gestures. Its idea that the picture is the whole reply
// is kept: the sheet fills the tile. Written here; the grid is the kit's pixel-loader.
// Behaviour: display-only, but for the kit Button.
import { useEffect, useState } from "react";
import { Button } from "../button/Button";
import { soFar } from "../words";
import { PixelGrid } from "../pixel-loader/PixelLoader";
import "./sheet-tile.css";

/** The order the sheet is drawn in, under its tile. */
export const SHEET_VIEWS = "Front · right · back · left";

export function Drawing({ src }: { src: string }) {
  return <img className="sht-img" src={src} alt="The drawing: front, right, back and left views" />;
}

type RedrawProps = {
  onRedraw: () => unknown;
  /** The decision bar's note has words: Redraw can use them. */
  ready: boolean;
  /** This make is being stopped for it. */
  busy?: boolean;
};

/** Stop this make and make the next version from the note. Only while the drawing is the newest thing. */
export function Redraw({ onRedraw, ready, busy }: RedrawProps) {
  return (
    <Button disabled={!ready || busy} focusableWhenDisabled onClick={() => onRedraw()} title={ready || busy ? undefined : "Type what to change in the note below first"}>
      {busy ? "Stopping to redraw" : "Redraw with this note"}
    </Button>
  );
}

/** How long this part has run, counted each second: the sign of life while nothing else can move. */
function Clock({ started, usual }: { started: number; usual: [number, number] | null }) {
  const [, tick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => tick((k) => k + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return <span className="sht-time">{soFar(started, usual)}</span>;
}

type Props = {
  /** What is happening, in plain words. */
  doing: string;
  /** The step in fixed words, for a screen reader: `doing` can change every few seconds. Default: `doing`. */
  label?: string;
  /** When this part began, in seconds since 1970. */
  started?: number | null;
  /** The shortest and the longest seconds it took before. */
  usual?: [number, number] | null;
  /** Why nothing moves for a while. */
  why?: string | null;
  /** The note being read, in the person's own words. */
  note?: string | null;
  /** The drawn sheet (a URL the page can show), once it exists. */
  sheet?: string | null;
  redraw?: RedrawProps;
  paused?: boolean;
};

export function MakingTile({ doing, label = doing, started, usual, why, note, sheet, redraw, paused }: Props) {
  return (
    <div className="sht" data-sheet={sheet ? true : undefined}>
      {sheet && <Drawing src={sheet} />}
      <div className="sht-foot">
        <div className="sht-say">
          <PixelGrid label={label} paused={paused} />
          <span className="sht-words">
            <span className="sht-doing">{doing}</span>
            {started != null && <Clock started={started} usual={usual ?? null} />}
            {why && <span className="sht-why">{why}</span>}
            {note && <span className="sht-note">“{note}”</span>}
          </span>
        </div>
        {redraw && <Redraw {...redraw} />}
      </div>
    </div>
  );
}
