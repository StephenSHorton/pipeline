// Buttons: the header's raised buttons, the inspector's Back, and the primary Run / Next in the accent.
// Behaviour: UI SDK Button (native button, pending state while an async press runs, focusable when disabled).
// Look: hand-rolled from docs/design-ui.md; bencho has no plain button (searched "button press primary action":
// glyph-button, sweep-button, pay-button, escape are effects, not a plain action button).
import { Button as SdkButton } from "@ui-sdk/react/button";
import type { ComponentProps } from "react";
import "./button.css";

type Props = ComponentProps<typeof SdkButton> & {
  variant?: "primary" | "raised" | "quiet";
  /** Lab only: "hover", "focus", "pressed". */
  force?: string;
};

export function Button({ variant = "raised", force, className, ...props }: Props) {
  return <SdkButton {...props} className={["btn", className].filter(Boolean).join(" ")} data-variant={variant} data-force={force} />;
}
