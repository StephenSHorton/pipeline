import { useState } from "react";
import { MapChips } from "../../kit/map-chips/MapChips";
import type { BakeMap } from "../../kit/map-chips/chips";
import { Page, State } from "../State";

export function MapChipsLab() {
  const [on, setOn] = useState<BakeMap[]>(["albedo", "roughness", "normal", "ao"]);
  return (
    <Page
      title="Bake map chips"
      intro="bencho filter-chips on UI SDK ToggleGroup (multiple). Turning a map on shows it in the viewport; turning off the shown map falls back to the first map still on. Metallic starts off."
    >
      <State name="Live" note={`On: ${on.join(", ") || "none"}. Tab in, arrows between chips, Space to toggle.`}>
        <MapChips value={on} onValueChange={(n) => setOn(n)} />
      </State>
      <State name="Rest" note="The default set: metallic off.">
        <MapChips />
      </State>
      <State name="Hover" note="Pointer over Metallic (off).">
        <MapChips force={{ metallic: "hover" }} />
      </State>
      <State name="Focus" note="Keyboard focus on Normal (on).">
        <MapChips force={{ normal: "focus" }} />
      </State>
      <State name="Pressed" note="Roughness held down.">
        <MapChips force={{ roughness: "pressed" }} />
      </State>
      <State name="All off">
        <MapChips defaultValue={[]} />
      </State>
      <State name="All on">
        <MapChips defaultValue={["albedo", "roughness", "normal", "ao", "metallic"]} />
      </State>
      <State name="Disabled">
        <MapChips disabled />
      </State>
    </Page>
  );
}
