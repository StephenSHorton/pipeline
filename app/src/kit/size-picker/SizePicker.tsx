// Texture size picker (docs/decisions.md D28): a small button that says the size ("Texture 512 px") and a list of the
// sizes to pick. In the top bar it is the new asset's; in the decision bar the next version's, where the list marks the
// size of the version shown and the button is brighter once another is picked.
// Look: the "Shaded" dropdown of the view controls. Hand-rolled: bencho has drums, swelling pickers and an assignee pill
// (searched "small dropdown to pick one option from a short list, shows current value"), no plain dropdown. Not
// ChoicePills: its checked pill is yellow, and the only yellow button is Accept. Behaviour: UI SDK Select (opens on the
// size it holds, arrows, typing a number, Escape, focus back on the button).
import { Select, SelectContent, SelectItem, SelectItemIndicator, SelectTrigger } from "@ui-sdk/react/select";
import { Check, ChevronDown } from "lucide-react";
import { sizeChoices } from "./sizes";
import "../menu.css";
import "./size-picker.css";

type Props = {
  /** The size the button says; null while the version's settings are being read. */
  value: number | null;
  onValueChange: (px: number) => void;
  /** What it is for, in the button's accessible name: "the new asset", "Version 7". */
  target: string;
  /** The shown version's own size, marked with its name in the list. */
  own?: { size: number; name: string } | null;
  /** Which way the list opens: down from the top bar, up from the decision bar. */
  side?: "top" | "bottom";
  className?: string;
  /** Lab only. */
  open?: boolean;
  force?: string;
};

export function SizePicker({ value, onValueChange, target, own, side = "bottom", className, open, force }: Props) {
  return (
    <Select open={open} modal={false} value={value == null ? null : String(value)} onValueChange={(v) => v != null && onValueChange(Number(v))} disabled={value == null}>
      <SelectTrigger
        className={["szp", className].filter(Boolean).join(" ")}
        aria-label={`Texture size for ${target}`}
        data-changed={(own && value !== own.size) || undefined}
        data-force={force}
      >
        <span className="szp-word">Texture </span>
        <span className="szp-px mono">{value ?? "–"} px</span>
        <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
      </SelectTrigger>
      <SelectContent className="kmenu szp-menu" side={side} align="end" sideOffset={6} alignItemWithTrigger={false}>
        {sizeChoices(own?.size).map((px) => (
          <SelectItem key={px} className="kmenu-item szp-item" value={String(px)} label={`${px} px`}>
            <SelectItemIndicator className="szp-check" keepMounted>
              <Check size={13} strokeWidth={2.5} aria-hidden="true" />
            </SelectItemIndicator>
            <span className="mono">{px} px</span>
            {own?.size === px && <span className="kmenu-sub szp-own">{own.name}</span>}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
