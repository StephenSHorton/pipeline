// The line under the top bar (D30, change 3): the answer to the last press (a refusal, what a make still needs, "Models
// ready"), or an agent's show that waits while a note is typed (D19). Its own full width, so it is never cut off.
// Look: bencho has no plain notice bar (searched "full width notice bar under a header with an action link and a close
// button"). Behaviour: UI SDK Button.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { X } from "lucide-react";
import type { PendingShow } from "../../api/contract";
import { Button } from "../button/Button";
import { showLine } from "../top-bar/top";
import "./message-line.css";

/** A plain line; `action` adds one link after it ("Open Settings", "Make again"). */
export type MakeMessage = { kind: "refused" | "info"; text: string; action?: { label: string; onClick: () => void } };

export function MessageLine({ message: m, onClose }: { message: MakeMessage; onClose: () => void }) {
  return (
    <div className="msg">
      <p className="msg-say" role="status" data-kind={m.kind}>
        <span className="msg-text">{m.text}</span>
        {m.action && (
          <>
            {" "}
            <SdkButton className="msg-go" onClick={m.action.onClick}>
              {m.action.label}
            </SdkButton>
          </>
        )}
      </p>
      <Button variant="quiet" className="msg-x" aria-label="Close message" onClick={onClose}>
        <X size={14} strokeWidth={2} aria-hidden="true" />
      </Button>
    </div>
  );
}

export function ShowLine({ show, onShowMe, onDismiss }: { show: PendingShow; onShowMe: (s: PendingShow) => void; onDismiss: (s: PendingShow) => void }) {
  return (
    <div className="msg" data-show>
      <p className="msg-say" role="status">
        <span className="msg-text">{showLine(show)}</span>
      </p>
      <Button className="msg-show-go" onClick={() => onShowMe(show)}>
        Show me
      </Button>
      <Button variant="quiet" className="msg-x" aria-label="Not now" onClick={() => onDismiss(show)}>
        <X size={14} strokeWidth={2} aria-hidden="true" />
      </Button>
    </div>
  );
}
