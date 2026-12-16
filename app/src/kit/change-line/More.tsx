// A quiet mono word with a chevron that opens a short list beside it: "7 settings" on the what-changed line and "Checks
// passed" under the right picture. Behaviour: UI SDK Popover; the list scrolls with the kit's soft edges.
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "@ui-sdk/react/popover";
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import "../menu.css";
import "./more.css";

type Props = {
  word: string;
  title: string;
  /** Red: something failed. */
  bad?: boolean;
  className?: string;
  /** Which way it opens, when there is room. */
  side?: "top" | "bottom";
  children: ReactNode;
  /** Lab only. */
  open?: boolean;
};

export function More({ word, title, bad, className, side = "top", children, open }: Props) {
  return (
    <Popover defaultOpen={open} modal={false}>
      <PopoverTrigger className={["mor", "mono", className].filter(Boolean).join(" ")} data-bad={bad || undefined}>
        {word}
        <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
      </PopoverTrigger>
      <PopoverContent className="kmenu mor-pop" side={side} align="end" sideOffset={8}>
        <PopoverTitle className="section-label mor-title">{title}</PopoverTitle>
        <SoftScroll region={title}>{children}</SoftScroll>
      </PopoverContent>
    </Popover>
  );
}
