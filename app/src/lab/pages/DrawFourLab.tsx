import { useState } from "react";
import { DrawFour } from "../../kit/draw-four/DrawFour";
import { Page, State } from "../State";

const noop = () => undefined;

function Live() {
  const [on, setOn] = useState(false);
  return <DrawFour checked={on} onCheckedChange={setOn} />;
}

export function DrawFourLab() {
  return (
    <Page title="Draw 4, I'll pick" intro="The choice beside Make on the start screen and in the top bar: draw four and wait for a pick. Off for every new asset. Not there while a model file is in the field.">
      <State name="Live" note="A click on the words or the box, or Space.">
        <Live />
      </State>
      <State name="Off">
        <DrawFour checked={false} onCheckedChange={noop} />
      </State>
      <State name="On">
        <DrawFour checked onCheckedChange={noop} />
      </State>
      <State name="Hover">
        <DrawFour checked={false} onCheckedChange={noop} force="hover" />
      </State>
      <State name="Keyboard focus">
        <DrawFour checked onCheckedChange={noop} force="focus" />
      </State>
    </Page>
  );
}
