import { SoftScroll } from "../../kit/soft-scroll/SoftScroll";
import { Page, State } from "../State";

const rows = (n: number) => Array.from({ length: n }, (_, i) => <p key={i}>{`Row ${i + 1} of ${n}`}</p>);

export function SoftScrollLab() {
  return (
    <Page
      title="Soft scroll"
      intro="The scroll area of the licence text, the models list and the versions list. An edge breaks up in dither bands only where there is more to see, and is hard where the content ends."
    >
      <State name="More below; scroll for more above" note="A named region: Tab lands on it and the arrow keys scroll it.">
        <div className="lab-scroll">
          <SoftScroll region="Sample rows">{rows(24)}</SoftScroll>
        </div>
      </State>
      <State name="Everything fits: no bands, no scrollbar">
        <div className="lab-scroll">
          <SoftScroll>{rows(3)}</SoftScroll>
        </div>
      </State>
    </Page>
  );
}
