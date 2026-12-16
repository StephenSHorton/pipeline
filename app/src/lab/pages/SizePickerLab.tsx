import { useState } from "react";
import { SizePicker } from "../../kit/size-picker/SizePicker";
import { Page, State } from "../State";

const noop = () => undefined;

export function SizePickerLab() {
  const [size, setSize] = useState(512);
  return (
    <Page title="Texture size picker" intro="The texture size of the new asset (top bar) or of the next version (decision bar). A menu, so the row stays short; it fits every size, so a pick moves nothing beside it.">
      <State name="Live" note={`Picked: ${size} px. Enter or an arrow opens it, arrows move, Enter picks.`}>
        <SizePicker value={size} onValueChange={setSize} target="the new asset" />
      </State>
      <State name="Hover / focus">
        <SizePicker value={512} onValueChange={noop} target="the new asset" force="hover" />
        <SizePicker value={512} onValueChange={noop} target="the new asset" force="focus" />
      </State>
      <State name="Another size than the shown version's">
        <SizePicker value={1024} onValueChange={noop} target="Version 7" own={{ size: 512, name: "Version 6" }} />
      </State>
      <State name="The version's settings are still being read">
        <SizePicker value={null} onValueChange={noop} target="Version 7" />
      </State>
    </Page>
  );
}
