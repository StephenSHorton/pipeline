// View controls (docs/design-ui.md, "Asset screen"): the row docked under the two views. A light slider (sweeps the
// key light round the model) and a turn slider, each a tick ruler with its degrees in mono; "Colour / Grey"; "Skin / Half / Inside"
// while a model on view has inside parts; and a small "Shaded" menu with Wire and Normals.
// Look: the tick ruler is after bencho `scrubber` (Chapter scrubber) and the readout after `drip-slider`; both are
// Bencho Pro, read as a reference only, written here from design-ui.md (no code copied).
// Behaviour: UI SDK Slider (arrows ±1°, Shift+arrow and PageUp/PageDown ±15°, Home/End), SegmentedControl
// (one tab stop, arrows), Menu with MenuCheckboxItem (open/close, focus return, Escape).
import { Button } from "@ui-sdk/react/button";
import { Menu, MenuCheckboxItem, MenuContent, MenuItemIndicator, MenuTrigger } from "@ui-sdk/react/menu";
import { SegmentedControl, SegmentedControlIndicator, SegmentedControlItem } from "@ui-sdk/react/segmented-control";
import { Slider, SliderControl, SliderThumb, SliderTrack } from "@ui-sdk/react/slider";
import { Check, ChevronDown } from "lucide-react";
import type { Look } from "../twin-view/stage";
import type { InsideView } from "../inside-view/inside";
import { InsideSwitch } from "../inside-view/InsideSwitch";
import { deg, wrapDeg } from "../words";
import { shadedLabel, TICKS, tickKind } from "./ticks";
import "../menu.css";
import "./view-controls.css";

type DegProps = {
  label: string;
  value: number;
  onChange: (d: number) => void;
  disabled?: boolean;
  force?: string;
};

/** A 0..359° slider drawn as a ruler of ticks, taller every 45°, lit up to the value. */
export function DegreeSlider({ label, value, onChange, disabled, force }: DegProps) {
  const v = wrapDeg(value);
  return (
    <div className="dgs" data-force={force} data-disabled={disabled || undefined}>
      <span className="dgs-name mono" aria-hidden="true">
        {label}
      </span>
      <Slider
        className="dgs-slider"
        min={0}
        max={359}
        step={1}
        largeStep={15}
        value={v}
        disabled={disabled}
        format={(n: number) => `${n} degrees`}
        onValueChange={(n) => onChange(Array.isArray(n) ? n[0]! : n)}
      >
        <SliderControl className="dgs-control">
          <SliderTrack className="dgs-track">
            <span className="dgs-ticks" aria-hidden="true">
              {Array.from({ length: TICKS }, (_, i) => (
                <span key={i} data-kind={tickKind(i, v)} />
              ))}
            </span>
            <SliderThumb className="dgs-thumb" aria-label={label} />
          </SliderTrack>
        </SliderControl>
      </Slider>
      <span className="dgs-value mono" aria-hidden="true">
        {deg(v)}
      </span>
    </div>
  );
}

type Props = {
  light: number;
  turn: number;
  onLightChange: (d: number) => void;
  onTurnChange: (d: number) => void;
  look: Look;
  onLookChange: (l: Look) => void;
  wire: boolean;
  normals: boolean;
  onWireChange: (on: boolean) => void;
  onNormalsChange: (on: boolean) => void;
  /** What of a model with inside parts is shown (D77). Left out while nothing on view has any: the control is then not there. */
  inside?: { value: InsideView; onChange: (v: InsideView) => void };
  disabled?: boolean;
  /** Lab only: keep the Shaded menu open for a still shot. */
  menuOpen?: boolean;
  /** Lab only: force a visual state per control ("hover", "focus"). */
  force?: Partial<Record<"light" | "turn" | "look" | "inside" | "shaded", string>>;
};

export function ViewControls(p: Props) {
  return (
    <div className="vcl" role="group" aria-label="View" data-inside={!!p.inside || undefined}>
      <DegreeSlider label="Light" value={p.light} onChange={p.onLightChange} disabled={p.disabled} force={p.force?.light} />
      <DegreeSlider label="Turn" value={p.turn} onChange={p.onTurnChange} disabled={p.disabled} force={p.force?.turn} />
      <SegmentedControl
        className="vcl-look"
        aria-label="Look"
        value={p.look}
        disabled={p.disabled}
        onValueChange={(v) => v && p.onLookChange(v as Look)}
        data-force={p.force?.look}
      >
        <SegmentedControlIndicator className="vcl-look-ind" />
        <SegmentedControlItem className="vcl-look-item mono" value="colour">
          Colour
        </SegmentedControlItem>
        <SegmentedControlItem className="vcl-look-item mono" value="grey">
          Grey
        </SegmentedControlItem>
      </SegmentedControl>
      {p.inside && <InsideSwitch {...p.inside} disabled={p.disabled} force={p.force?.inside} />}
      <Menu open={p.menuOpen} modal={false}>
        <MenuTrigger render={<Button />} className="vcl-shaded mono" disabled={p.disabled} data-force={p.force?.shaded} data-on={p.wire || p.normals || undefined}>
          {shadedLabel(p.wire, p.normals)}
          <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
        </MenuTrigger>
        <MenuContent className="kmenu" side="top" align="end" sideOffset={6}>
          <MenuCheckboxItem className="kmenu-item" value="wire" checked={p.wire} onCheckedChange={(c) => p.onWireChange(c)}>
            <MenuItemIndicator className="kmenu-check" keepMounted>
              <Check size={11} strokeWidth={3} aria-hidden="true" />
            </MenuItemIndicator>
            Wire
          </MenuCheckboxItem>
          <MenuCheckboxItem className="kmenu-item" value="normals" checked={p.normals} onCheckedChange={(c) => p.onNormalsChange(c)}>
            <MenuItemIndicator className="kmenu-check" keepMounted>
              <Check size={11} strokeWidth={3} aria-hidden="true" />
            </MenuItemIndicator>
            Normals
          </MenuCheckboxItem>
        </MenuContent>
      </Menu>
    </div>
  );
}
