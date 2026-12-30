// What is drawn over the models (docs/decisions.md D79), in the row under them: the heat map with its kinds, the painted marks,
// the layers, the before in the now's tile, and the brush. A control with nothing to show is not there.
// Look: the kit's own small buttons and menus. Bencho: searched "filter chips or toggle chips multi select" (`filter-chips`,
// Bencho Pro, the map chips' source: chips for a menu's worth of layers are too much here) and "split toggle button with
// dropdown menu for the kind" (`fold-dropdown`, `theme-switch`: nothing close). Behaviour: UI SDK Toggle and Menu.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Menu, MenuCheckboxItem, MenuContent, MenuItemIndicator, MenuRadioGroup, MenuRadioItem, MenuSeparator, MenuTrigger } from "@ui-sdk/react/menu";
import { Toggle } from "@ui-sdk/react/toggle";
import { Check, ChevronDown } from "lucide-react";
import type { HeatKind } from "../../api/contract";
import { COLOURS, KIND } from "./explain/rules";
import type { Has, Layers } from "./explain/types";
import { HEAT_WORD } from "./talk";
import "../menu.css";
import "./look-controls.css";

type Props = {
  layers: Layers;
  onLayers: (change: Partial<Layers>) => void;
  /** The kinds there are; `coming`: more is being measured. */
  heat: { kinds: HeatKind[]; coming: boolean };
  /** The kind on can be shown as better or worse. */
  compares?: boolean;
  /** The kind the switch turns on. */
  last: HeatKind | null;
  hasMarks: boolean;
  has: Has;
  /** Null: nothing has a before. */
  flip: { on: boolean; onChange: (on: boolean) => void } | null;
  /** Null: nobody to paint for. */
  brush: { on: boolean; onChange: (on: boolean) => void } | null;
  /** What stands before the heat map: its key is last, so that it moves nothing when it comes. */
  children?: React.ReactNode;
  /** Lab only. */
  open?: "heat" | "layers";
};

const LAYERS = [["ghost", "Ghost"], ["bones", "Bones"], ["trails", "Trails"], ["wire", "Wireframe"]] as const;

function Tick() {
  return (
    <MenuItemIndicator className="kmenu-check" keepMounted>
      <Check size={11} strokeWidth={3} aria-hidden="true" />
    </MenuItemIndicator>
  );
}

export function LookControls({ layers, onLayers, heat, compares = false, last, children, hasMarks, has, flip, brush, open }: Props) {
  const there = LAYERS.filter(([k]) => k === "wire" || has[k]);
  const on = there.filter(([k]) => layers[k]).length;
  return (
    <div className="prk" role="group" aria-label="What is drawn">
      {hasMarks && (
        <Toggle className="prs-tog" pressed={layers.marks} title="M" onPressedChange={(marks) => onLayers({ marks })}>
          Marks
        </Toggle>
      )}
      <Menu open={open === "layers" || undefined} modal={false}>
        <MenuTrigger render={<SdkButton />} className="szp prk-layers" data-on={on > 0 || undefined}>
          <span>Layers</span>
          {on > 0 && <span className="mono">{on}</span>}
          <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
        </MenuTrigger>
        <MenuContent className="kmenu prk-menu" side="top" align="start" sideOffset={6}>
          {there.map(([k, word]) => (
            <MenuCheckboxItem key={k} className="kmenu-item" value={k} checked={layers[k]} onCheckedChange={(c) => onLayers({ [k]: c })}>
              <Tick />
              {word}
            </MenuCheckboxItem>
          ))}
        </MenuContent>
      </Menu>
      {flip && (
        <Toggle className="prs-tog" pressed={flip.on} title="Hold F" onPressedChange={flip.onChange}>
          Flip
        </Toggle>
      )}
      {brush && (
        <Toggle className="prs-tog" pressed={brush.on} title="B" onPressedChange={brush.onChange}>
          Brush
        </Toggle>
      )}
      {children}
      {(heat.kinds.length > 0 || heat.coming) && (
        <div className="prk-heat" data-on={layers.heat != null || undefined}>
          <Toggle className="prs-tog" pressed={layers.heat != null} disabled={!last} title="H" onPressedChange={(p) => onLayers({ heat: p ? last : null })}>
            Heat
          </Toggle>
          <Menu open={open === "heat" || undefined} modal={false}>
            <MenuTrigger render={<SdkButton />} className="szp prk-kind" aria-label={`Heat map: ${layers.heat ? HEAT_WORD[layers.heat] : "off"}`} disabled={!heat.kinds.length}>
              <span>{last && heat.kinds.length ? HEAT_WORD[last] : "Measuring"}</span>
              <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
            </MenuTrigger>
            <MenuContent className="kmenu prk-menu" side="top" align="start" sideOffset={6}>
              <MenuRadioGroup className="prk-list" value={layers.heat ?? "off"} onValueChange={(v) => onLayers({ heat: v === "off" ? null : (v as HeatKind) })} aria-label="Heat map">
                {(["off", ...heat.kinds] as const).map((k) => (
                  <MenuRadioItem key={k} value={k} className="kmenu-item" closeOnSelect>
                    <span className="prk-tick" aria-hidden="true">
                      <MenuItemIndicator>
                        <Check size={14} strokeWidth={2} />
                      </MenuItemIndicator>
                    </span>
                    {k === "off" ? "Off" : HEAT_WORD[k]}
                  </MenuRadioItem>
                ))}
              </MenuRadioGroup>
              {layers.heat && (
                <>
                  <MenuSeparator className="prk-line" />
                  {compares && (
                    <MenuCheckboxItem className="kmenu-item" value="compare" checked={layers.compare} onCheckedChange={(c) => onLayers({ compare: c })}>
                      <Tick />
                      Better or worse
                    </MenuCheckboxItem>
                  )}
                  <MenuCheckboxItem className="kmenu-item" value="worst" checked={layers.worst} onCheckedChange={(c) => onLayers({ worst: c })}>
                    <Tick />
                    Worst in the clip
                  </MenuCheckboxItem>
                </>
              )}
            </MenuContent>
          </Menu>
          {/* its room is kept while the map is off: nothing moves when it is turned on */}
          <span className="prk-room">{layers.heat && <HeatKey kind={layers.heat} compare={layers.compare} />}</span>
        </div>
      )}
    </div>
  );
}

/** What the colours stand for: the two ends in the kind's own unit, and the steps between as they are dithered on the skin. */
export function HeatKey({ kind, compare = false }: { kind: HeatKind; compare?: boolean }) {
  const { start, full, unit } = KIND[kind];
  const signed = compare || KIND[kind].signed;
  const say = (v: number) => (unit === "x" ? `${v}×` : `${v}%`);
  const { warm, cold, grey } = COLOURS;
  const steps = [...(signed ? [[cold[1], 100], [cold[1], 75], [cold[0], 50], [cold[0], 25]] : []), ...(signed ? [[grey, 0]] : []), [warm[0], 25], [warm[0], 50], [warm[1], 75], [warm[1], 100]] as [string, number][];
  return (
    <span className="prk-key mono" role="img" aria-label={compare ? "From better to worse" : signed ? `Squashed to ${say(1 / full)} or less, to stretched ${say(full)} or more` : `From ${say(start)} to ${say(full)} or more`}>
      {compare ? "Better" : signed ? say(1 / full) : say(start)}
      <span className="prk-ramp" style={{ "--grey": grey } as React.CSSProperties}>
        {steps.map(([c, d], i) => (
          <i key={i} data-d={d} style={{ "--c": c } as React.CSSProperties} />
        ))}
      </span>
      {compare ? "Worse" : say(full)}
    </span>
  );
}
