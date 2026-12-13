// Sheet tile (docs/generator.md 9.3, D17): what the "now" tile holds while a make draws its four views or builds the
// source mesh. The pixel loader (label "Drawing four views" or "Building the source mesh", the percentage, the 8px
// bar); once the drawn sheet exists, the sheet itself with the loader under it, and "Redraw with this note" beside it:
// it stops this make and starts the next version from the note typed in the decision bar. Stop stays at the end of
// the step line, one place only (design-ui.md: no action in two places).
// Look: bencho `image-gen` was read (searched "image generating preview with progress"); it is Bencho Pro and its
// three-picture grid, grain and upscale are another product's gestures. Its idea that the picture is the whole reply
// is kept: the sheet fills the tile, the loader sits under it. Written here; the loader is the kit's pixel-loader.
// Behaviour: the loader is display-only plus a UI SDK Progress (its own part); the button is the kit Button.
import { Button } from "../button/Button";
import { PixelLoader } from "../pixel-loader/PixelLoader";
import "./sheet-tile.css";

type Props = {
  /** 0..100, or null while the step has not said. */
  value: number | null;
  /** What is happening, from the step's own progress line. */
  doing: string;
  /** The drawn sheet (a URL the page can show), once it exists. */
  sheet?: string | null;
  /** Stop this make and make the next version from the note. Absent: no button (the step is past drawing). */
  onRedraw?: () => Promise<unknown> | void;
  /** The decision bar's note has words: Redraw can use them. */
  noteReady?: boolean;
  /** A make is being stopped for the redraw. */
  redrawing?: boolean;
  paused?: boolean;
};

export function SheetTile({ value, doing, sheet, onRedraw, noteReady, redrawing, paused }: Props) {
  const label = doing;
  return (
    <div className="sht" data-sheet={sheet ? true : undefined}>
      {sheet && (
        <figure className="sht-figure">
          <img className="sht-img" src={sheet} alt="The drawn four-view sheet: front, right, back and left" />
          <figcaption className="mono sht-cap">Front · right · back · left</figcaption>
        </figure>
      )}
      <div className="sht-foot">
        <PixelLoader value={value} doing={doing} label={label} paused={paused} />
        {onRedraw && (
          <div className="sht-redo">
            <Button disabled={!noteReady || redrawing} onClick={() => onRedraw()} aria-describedby={noteReady ? undefined : "sht-redo-hint"}>
              {redrawing ? "Stopping to redraw" : "Redraw with this note"}
            </Button>
            {!noteReady && !redrawing && (
              <span className="sht-hint" id="sht-redo-hint">
                Type what to change in the note below
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
