// What a tile holds while a version has no model yet (docs/generator.md 9.3, D17, D30): `MakingTile`, the pixel grid with
// what is happening in plain words; once the sheet is drawn, the sheet with that line under it, and "Redraw with this note"
// beside it (it stops this make and makes the next version from the note typed in the decision bar). No percentage here:
// the one bar for the whole make is the step line's. `Drawing` is the sheet alone, for the left side of a first make.
// Look: bencho `image-gen` was read (searched "image generating preview with progress"); it is Bencho Pro and its
// three-picture grid, grain and upscale are another product's gestures. Its idea that the picture is the whole reply
// is kept: the sheet fills the tile. Written here; the grid is the kit's pixel-loader.
// Behaviour: display-only, but for the kit Button.
import { Button } from "../button/Button";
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

type Props = {
  /** What is happening, in plain words. */
  doing: string;
  /** The note being read, in the person's own words. */
  note?: string | null;
  /** The drawn sheet (a URL the page can show), once it exists. */
  sheet?: string | null;
  redraw?: RedrawProps;
  paused?: boolean;
};

export function MakingTile({ doing, note, sheet, redraw, paused }: Props) {
  return (
    <div className="sht" data-sheet={sheet ? true : undefined}>
      {sheet && <Drawing src={sheet} />}
      <div className="sht-foot">
        <PixelGrid label={doing} paused={paused} />
        <span className="sht-words">
          <span className="sht-doing">{doing}</span>
          {note && <span className="sht-note">“{note}”</span>}
        </span>
        {redraw && <Redraw {...redraw} />}
      </div>
    </div>
  );
}
