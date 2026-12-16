// "Details": the tool's own full words, closed under the plain sentence that says what happened.
// Look: bencho has nothing close (searched "error message with a details toggle that opens the full technical text":
// text animations, form-error). Hand-rolled like the versions column's checks line. Behaviour: UI SDK Collapsible.
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "@ui-sdk/react/collapsible";
import { ChevronDown } from "lucide-react";
import "./details.css";

export function Details({ text, open }: { text: string; /** Lab only. */ open?: boolean }) {
  return (
    <Collapsible className="dtl" defaultOpen={open}>
      <CollapsibleTrigger className="dtl-go">
        Details
        <ChevronDown size={13} strokeWidth={2} aria-hidden="true" />
      </CollapsibleTrigger>
      <CollapsiblePanel className="dtl-text mono">{text}</CollapsiblePanel>
    </Collapsible>
  );
}
