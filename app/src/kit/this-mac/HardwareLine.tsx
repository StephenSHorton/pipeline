// The hardware banner (docs/decisions.md D32): one line under the top bar when this Mac may be slow or cannot do a
// step, with a link to Settings and a close button. It only warns and never blocks. Closed, it stays closed until the
// facts it stood on change (the core keeps the key beside the settings file).
// Look: the message line's (D30), with a warn mark. Bencho has nothing close (searched "dismissible warning banner
// with close button": pay-button, sweep-button, permission-ask are presses, not a notice line). Behaviour: UI SDK
// Button for the link, the kit Button for close.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { X } from "lucide-react";
import type { HardwareReport } from "../../api/contract";
import { Button } from "../button/Button";
import { moreLabel } from "./mac";
import "./this-mac.css";

type Props = {
  report: HardwareReport;
  /** Opens Settings on This Mac. Null on Settings itself, where the facts already stand. */
  onMore: (() => void) | null;
  onClose: () => void;
};

export function HardwareLine({ report: r, onMore, onClose }: Props) {
  const w = r.warnings[0];
  if (!w) return null;
  return (
    <div className="hwl" data-fails={w.fails || undefined}>
      <span className="hwl-mark" aria-hidden="true" />
      <p className="hwl-say" role="status">
        <span className="hwl-text">{w.say}</span>
        {onMore && (
          <>
            {" "}
            <SdkButton className="hwl-go" onClick={onMore}>
              {moreLabel(r)}
            </SdkButton>
          </>
        )}
      </p>
      <Button variant="quiet" className="hwl-x" aria-label="Close the note about this Mac" onClick={onClose}>
        <X size={14} strokeWidth={2} aria-hidden="true" />
      </Button>
    </div>
  );
}
