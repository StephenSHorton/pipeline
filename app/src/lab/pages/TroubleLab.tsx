import { SAMPLE_TROUBLE as T } from "../../api/samples";
import { Trouble } from "../../kit/trouble/Trouble";
import { Page, State } from "../State";

const noop = () => undefined;

export function TroubleLab() {
  return (
    <Page title="What went wrong" intro="A version that did not finish says one plain sentence, what can be done, and has Try again where that can help. The tools' own words are behind Details. Every failure here is a sample.">
      <State name="Failed: a new drawing can help" note="Details opens the tools' words.">
        <div className="lab-sheet-tile lab-center">
          <Trouble trouble={T.flat} onAgain={noop} />
        </div>
      </State>
      <State name="Failed: a new 3D shape from the same drawing can help" note="An end missing or a big hole: Try again keeps the drawing.">
        <div className="lab-sheet-tile lab-center">
          <Trouble trouble={T.hole} onAgain={noop} />
        </div>
      </State>
      <State name="Nobody here can read the note">
        <div className="lab-sheet-tile lab-center">
          <Trouble trouble={T.claude} onAgain={noop} />
        </div>
      </State>
      <State name="Making it again would not help" note="So there is no button, and it says why.">
        <div className="lab-sheet-tile lab-center">
          <Trouble trouble={T.none} onAgain={noop} />
        </div>
      </State>
      <State name="Its Try again waits in line">
        <div className="lab-sheet-tile lab-center">
          <Trouble trouble={T.flat} onAgain={noop} inLine />
        </div>
      </State>
      <State name="Under a model that is there" wide>
        <div className="lab-wide">
          <Trouble trouble={T.none} onAgain={noop} under />
        </div>
      </State>
      <State name="Stopped, under its drawing" wide>
        <div className="lab-wide">
          <Trouble trouble={T.stopped} stopped onAgain={noop} under />
        </div>
      </State>
    </Page>
  );
}
