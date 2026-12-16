import { SAMPLE_SHOW } from "../../api/samples";
import { MessageLine, ShowLine } from "../../kit/message-line/MessageLine";
import { oneAtATime } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;
const MISSING = "4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511";
const open = { label: "Open Settings", onClick: noop };

export function MessageLineLab() {
  return (
    <Page title="Message line" intro="The line under the top bar, its own full width: the answer to the last press, or an agent's show that waits while a note is typed. It wraps rather than cuts. Every name here is a sample.">
      <State name="One make runs at a time" note="It goes by itself when that make ends." wide>
        <MessageLine message={{ kind: "refused", text: oneAtATime("an-old-wooden-barrel-cart", "words") }} onClose={noop} />
      </State>
      <State name="Refused: models to download first" wide>
        <MessageLine message={{ kind: "refused", text: MISSING, action: open }} onClose={noop} />
      </State>
      <State name="Longer than the window" wide>
        <MessageLine message={{ kind: "refused", text: `${MISSING}. ${MISSING}. ${MISSING}`, action: open }} onClose={noop} />
      </State>
      <State name="An agent wants to show a model" note="It asked while the note was being typed; nothing moved." wide>
        <ShowLine show={SAMPLE_SHOW} onShowMe={noop} onDismiss={noop} />
      </State>
    </Page>
  );
}
