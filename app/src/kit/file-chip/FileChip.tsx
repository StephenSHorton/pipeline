// A file waiting in the Make field: its name and an x to take it out. Hand-rolled with the top bar (docs/kit.md).
// Behaviour: UI SDK Button.
import { Button } from "@ui-sdk/react/button";
import { X } from "lucide-react";
import "./file-chip.css";

export function FileChip({ name, onRemove }: { name: string; onRemove: () => void }) {
  return (
    <span className="fch mono">
      <span className="fch-name" title={name}>
        {name}
      </span>
      <Button className="fch-x" aria-label={`Remove ${name}`} onClick={onRemove}>
        <X size={12} strokeWidth={2} aria-hidden="true" />
      </Button>
    </span>
  );
}
