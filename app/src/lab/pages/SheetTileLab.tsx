import { useState } from "react";
import { sampleSheet } from "../../api/samples";
import { Drawing, MakingTile, Redraw, SHEET_VIEWS } from "../../kit/sheet-tile/SheetTile";
import { TwinView } from "../../kit/twin-view/TwinView";
import { Page, State } from "../State";

const SHEET = sampleSheet();
const noop = () => undefined;
/** So many seconds ago, as the core writes it. */
const agoS = (s: number) => Date.now() / 1000 - s;

function Tile(props: Parameters<typeof MakingTile>[0]) {
  return (
    <div className="lab-sheet-tile">
      <MakingTile {...props} />
    </div>
  );
}

function InTwin() {
  const [redrawing, setRedrawing] = useState(false);
  return (
    <div className="lab-twin-short">
      <TwinView
        before={{ role: "before", label: "The drawing it is made from", bare: true, glb: null, content: <Drawing src={SHEET} />, caption: SHEET_VIEWS, action: <Redraw ready onRedraw={() => setRedrawing(true)} busy={redrawing} /> }}
        now={{
          role: "now",
          label: "Version 1",
          glb: null,
          content: <MakingTile doing="Working out the fine shape: step 5 of 12" started={agoS(133)} usual={[280, 350]} paused />,
        }}
        light={72}
        turn={0}
        shade={{ look: "colour", wire: false, normals: false }}
      />
    </div>
  );
}

export function SheetTileLab() {
  return (
    <Page
      title="Generating, with the drawing"
      intro="A tile while its version has no model yet (D17: it does not wait for anyone): the pixel grid with what is happening in plain words; once the sheet exists, the sheet with that line under it and Redraw with this note. Under what is happening: how long this part has run, what it took before, and why the bar stands still. How far the make is, is the step line's one bar. The sheet is plain synthetic shapes."
    >
      <State name="A note being read" note="In the person's own words, so it can still be read.">
        <Tile doing="Reading your note" note="The wheels should be rounder, and the barrel a little darker" paused />
      </State>
      <State name="Drawing, no sheet yet">
        <Tile doing="Drawing four views" redraw={{ onRedraw: noop, ready: false }} paused />
      </State>
      <State name="Building, sheet drawn, note typed">
        <Tile doing="Building it in 3D" sheet={SHEET} redraw={{ onRedraw: noop, ready: true }} paused />
      </State>
      <State name="Cutting: the bar cannot move for a while" note="The step's own words, how long this part has run (it counts each second), what it took in earlier makes of this set, and why nothing moves.">
        <Tile doing="Cutting out drawing 2 of 4" label="Building it in 3D" started={agoS(252)} usual={[739, 1092]} why="The bar stands still until this drawing is done." sheet={SHEET} redraw={{ onRedraw: noop, ready: false }} paused />
      </State>
      <State name="The same with no drawing beside it, no earlier make to compare with">
        <Tile doing="Reducing the triangles" started={agoS(71)} why="The bar moves when a piece of this is done, not in between." paused />
      </State>
      <State name="Stopping to redraw">
        <Tile doing="Building it in 3D" sheet={SHEET} redraw={{ onRedraw: noop, ready: true, busy: true }} paused />
      </State>
      <State name="Tidying: the sheet stays, no redraw">
        <Tile doing="Tidying the 3D shape" sheet={SHEET} paused />
      </State>
      <State name="A first make: the drawing on the left" wide>
        <InTwin />
      </State>
    </Page>
  );
}
