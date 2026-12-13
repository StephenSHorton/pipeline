import { useState } from "react";
import { BudgetSlider } from "../../kit/budget-slider/BudgetSlider";
import { Page, State } from "../State";

export function BudgetSliderLab() {
  const [v, setV] = useState(1450);
  return (
    <Page
      title="Triangle budget"
      intro="bencho budget-slider on UI SDK Slider. 400 to 3,000, target 1,500. Arrows ±50, Shift+arrow and PageUp/PageDown ±500, Home/End to the ends. Press anywhere to jump; the bars swell while held."
    >
      <State name="Live" note={`Value ${v}.`}>
        <BudgetSlider value={v} onValueChange={setV} />
      </State>
      <State name="Within budget" note="Value at or under the target: accent.">
        <BudgetSlider defaultValue={1200} />
      </State>
      <State name="A little over" note="Up to 300 over: warn.">
        <BudgetSlider defaultValue={1650} />
      </State>
      <State name="Well over" note="More than 300 over: bad.">
        <BudgetSlider defaultValue={2400} />
      </State>
      <State name="Hover">
        <BudgetSlider defaultValue={1200} force="hover" />
      </State>
      <State name="Focus">
        <BudgetSlider defaultValue={1200} force="focus" />
      </State>
      <State name="Held" note="While dragging: the swell grows, the pill scales up.">
        <BudgetSlider defaultValue={1500} force="held" />
      </State>
      <State name="Disabled">
        <BudgetSlider defaultValue={1200} disabled />
      </State>
      <State name="At the ends" note="The pill stays between 14 % and 86 % of the width.">
        <div style={{ display: "grid", gap: 12 }}>
          <BudgetSlider defaultValue={400} />
          <BudgetSlider defaultValue={3000} />
        </div>
      </State>
    </Page>
  );
}
