// A scroll area whose edges soften only where there is more to see: stepped dither bands (solid, 75 %, 50 %, 25 %),
// never a smooth fade, so it stays in the Dither look. Used by the licence text, the models list and the versions list.
// Look: bencho has no such edge (searched "long text scroll area fade at edges" and "scroll area with soft faded edges
// only where there is more content": text-fade and text-blur animate text in). Behaviour: UI SDK ScrollArea, whose edge
// overflow variables size the bands.
import { ScrollArea, ScrollAreaContent, ScrollAreaScrollbar, ScrollAreaThumb, ScrollAreaViewport } from "@ui-sdk/react/scroll-area";
import type { ReactNode } from "react";
import "./soft-scroll.css";

type Props = {
  className?: string;
  /** Set for a region that is read by scrolling (the licence text): it takes focus and has a name. */
  region?: string;
  children: ReactNode;
};

function Edge({ side }: { side: "top" | "bottom" }) {
  return (
    <div className="sfs-edge" data-side={side} aria-hidden="true">
      <i data-d="100" />
      <i data-d="75" />
      <i data-d="50" />
      <i data-d="25" />
    </div>
  );
}

export function SoftScroll({ className, region, children }: Props) {
  return (
    <ScrollArea className={`sfs${className ? ` ${className}` : ""}`}>
      <ScrollAreaViewport className="sfs-viewport" {...(region ? { role: "region", "aria-label": region, tabIndex: 0 } : { tabIndex: -1 })}>
        <ScrollAreaContent className="sfs-content">{children}</ScrollAreaContent>
      </ScrollAreaViewport>
      <Edge side="top" />
      <Edge side="bottom" />
      <ScrollAreaScrollbar className="sfs-bar">
        <ScrollAreaThumb className="sfs-thumb" />
      </ScrollAreaScrollbar>
    </ScrollArea>
  );
}
