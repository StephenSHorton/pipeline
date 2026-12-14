import { SAMPLE_LICENCE_TEXT, SAMPLE_MODELS, SAMPLE_SHORT_LICENCE_TEXT } from "../../api/samples";
import type { LicenceText, ModelView } from "../../api/contract";
import { LicencePanel } from "../../kit/licence-panel/LicencePanel";
import { Page, State } from "../State";

const noop = () => undefined;
const WRAPPED = `${" ".repeat(20)}Sample Licence (lab only)\n\n   1. A made-up clause, wrapped by hand like an old text file, with its\n      second line indented under the first.\n`;
const MARKED = `# Sample Licence (lab only)\n\n*A made-up date*\n\n**"Sample"** means ${"words that stand in for a long paragraph ".repeat(6)}`;
const byId = (id: string) => SAMPLE_MODELS.find((m) => m.id === id)!;
const text = (m: ModelView, long = true): LicenceText => ({ id: m.id, name: m.licence.name, url: m.licence.url, text: long ? SAMPLE_LICENCE_TEXT : SAMPLE_SHORT_LICENCE_TEXT, sha256: m.licence.sha256 });

function Box({ m, long = true, licence, ...rest }: { m: ModelView; long?: boolean; licence?: LicenceText | null } & Partial<Parameters<typeof LicencePanel>[0]>) {
  return (
    <div className="lab-licence">
      <LicencePanel model={m} licence={licence === undefined ? text(m, long) : licence} onAgree={noop} onInstall={noop} onCancel={noop} {...rest} />
    </div>
  );
}

export function LicencePanelLab() {
  const dino = byId("dinov3");
  const accepted = { model: "dinov3", licence_sha256: dino.licence.sha256, accepted_at: new Date(2026, 11, 13, 16, 2).toISOString() };
  return (
    <Page
      title="Licence panel"
      intro="Settings, Models, the right side: the model's licence in full, scrolling inside a deep well whose edges soften in dither bands only where there is more to read, and the docked bar with the screen's one yellow button. The licence text here is a placeholder, not any real licence."
    >
      <State name="DINOv3: needs your OK" note="The one plain line over Meta's text; the yellow button says what it does and how big. Scroll the text: the top band appears once there is text above." wide>
        <Box m={dino} />
      </State>
      <State name="Two kinds of text file" note="Wrapped by hand at 80 columns: shown as it is, in mono. Long lines with Markdown marks: headings and bold, the words unchanged. Both texts are made up." wide>
        <Box m={dino} licence={{ ...text(dino), text: WRAPPED }} />
        <Box m={dino} licence={{ ...text(dino), text: MARKED }} />
      </State>
      <State name="Agree forced to hover and focus" wide>
        <Box m={dino} force={{ agree: "hover focus" }} />
      </State>
      <State name="Text still loading: nothing to agree to" wide>
        <Box m={dino} licence={null} />
      </State>
      <State name="The bundled text's hash is wrong" wide>
        <Box m={dino} licence={null} licenceError="licences/dinov3.txt does not match its hash in stages/models.json: Pipeline will not show or accept it" />
      </State>
      <State name="Files found on this Mac" note="A short text: it fits, so no edge band shows." wide>
        <Box m={byId("birefnet")} long={false} />
      </State>
      <State name="Downloading" wide>
        <Box m={byId("trellis2")} long={false} />
      </State>
      <State name="Downloading, another licence still to agree to" note="Next opens the next licence the make needs; the download goes on." wide>
        <Box m={byId("trellis2")} long={false} next={{ name: "DINOv3", onGo: noop }} />
      </State>
      <State name="Agreed, in line behind another model" note="One model at a time: the bar stays empty and says what it waits for." wide>
        <Box m={{ ...dino, accepted, accept_valid: true, state: "checking", done_bytes: 0 }} waitsFor="TRELLIS.2" />
      </State>
      <State name="Checking the files on this Mac" wide>
        <Box m={{ ...byId("birefnet"), accepted, accept_valid: true, state: "checking", done_bytes: 362_000_000 }} long={false} />
      </State>
      <State name="Cancelled: resume" wide>
        <Box m={{ ...byId("trellis2"), state: "cancelled" }} long={false} />
      </State>
      <State name="Failed: try again" wide>
        <Box m={byId("qwen-image-2512")} long={false} />
      </State>
      <State name="Needs your OK again: the text changed" wide>
        <Box m={byId("marigold-iid")} />
      </State>
      <State name="Ready" wide>
        <Box m={byId("qwen-image-edit-2511")} long={false} />
      </State>
      <State name="A refusal from the core" wide>
        <Box m={dino} error="That is not the licence text Pipeline has: read it again" />
      </State>
    </Page>
  );
}
