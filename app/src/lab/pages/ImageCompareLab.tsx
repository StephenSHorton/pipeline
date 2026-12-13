import { useMemo, useState } from "react";
import { ImageCompare } from "../../kit/image-compare/ImageCompare";
import { psxImage, referenceImage } from "../../kit/image-compare/samples";
import { Page, State } from "../State";

export function ImageCompareLab() {
  // neutral test pictures drawn in code: a smooth reference and a 64 px dithered "render" of it
  const ref = useMemo(() => referenceImage(), []);
  const psx = useMemo(() => psxImage(), []);
  const [v, setV] = useState(50);
  const s = 340;
  return (
    <Page
      title="Reference vs render"
      intro="bencho image-compare (MIT) on UI SDK Slider. Drag the line; flick it and it glides to the edge. Arrows ±5 %, Home 0, End 100, each with the glide. Test pictures are drawn in code."
    >
      <State name="Live" note={`Line at ${Math.round(v)} %.`}>
        <ImageCompare reference={ref} render={psx} value={v} onValueChange={setV} size={s} />
      </State>
      <State name="Rest" note="Line at 50 %: both tags show.">
        <ImageCompare reference={ref} render={psx} size={s} />
      </State>
      <State name="Line under 30 %" note="The reference tag fades out.">
        <ImageCompare reference={ref} render={psx} size={s} defaultValue={20} />
      </State>
      <State name="Line over 70 %" note="The render tag fades out.">
        <ImageCompare reference={ref} render={psx} size={s} defaultValue={85} />
      </State>
      <State name="Hover">
        <ImageCompare reference={ref} render={psx} size={s} force="hover" />
      </State>
      <State name="Focus">
        <ImageCompare reference={ref} render={psx} size={s} force="focus" />
      </State>
      <State name="Held" note="While dragging: no transition, grip pressed in.">
        <ImageCompare reference={ref} render={psx} size={s} force="held" defaultValue={40} />
      </State>
      <State name="Compare off" note="A plain image; cursor grab.">
        <ImageCompare reference={ref} render={psx} size={s} comparing={false} />
      </State>
      <State name="Disabled">
        <ImageCompare reference={ref} render={psx} size={s} disabled />
      </State>
    </Page>
  );
}
