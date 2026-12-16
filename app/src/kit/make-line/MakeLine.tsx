// The makes that wait their turn (D30, change 8): "2 waiting" beside "Making Hen" in the top bar. It opens the list in the
// order they will start, each with Remove, like a download list. One that waits for the person says why (it was in line
// when the app closed, or it could not start) and has Start.
// Look: bencho has no job list (searched "queue list popover with running item and waiting items to remove": toast-stack,
// todo-tower, day-agenda; none is a list to take things out of). Written here on the kit's menu surface. Behaviour: UI SDK
// Popover (not Menu: its rows hold buttons) and the kit Button.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "@ui-sdk/react/popover";
import { ChevronDown, X } from "lucide-react";
import { useRef } from "react";
import type { Waiting } from "../../api/contract";
import { Button } from "../button/Button";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { waitingName, waitingWords } from "../words";
import "../menu.css";
import "./make-line.css";

type Props = {
  waiting: Waiting[];
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  onRemove: (id: string) => unknown;
  /** Give one that is held its turn, or (null) all of them. */
  onStart: (id: string | null) => unknown;
  /** Open the asset it is a version of. */
  onGo: (w: Waiting) => void;
};

export function MakeLine({ waiting, open, onOpenChange, onRemove, onStart, onGo }: Props) {
  const list = useRef<HTMLUListElement>(null);
  if (!waiting.length) return null;
  const left = waiting.filter((w) => w.held && !w.problem);
  /** The row goes: the keyboard goes to the next one, not to the page. */
  const remove = (w: Waiting, i: number) => {
    void Promise.resolve(onRemove(w.id)).then(() =>
      requestAnimationFrame(() => {
        const xs = list.current?.querySelectorAll<HTMLElement>(".mkl-x");
        xs?.[Math.min(i, xs.length - 1)]?.focus();
      }),
    );
  };
  return (
    <Popover open={open} onOpenChange={(o: boolean) => onOpenChange?.(o)} modal={false}>
      <PopoverTrigger className="mkl" data-held={waiting.some((w) => w.held) || undefined}>
        {waiting.length} waiting
        <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
      </PopoverTrigger>
      <PopoverContent className="kmenu mkl-pop" side="bottom" align="end" sideOffset={6}>
        <PopoverTitle className="section-label mkl-title">Waiting in line</PopoverTitle>
        {left.length > 0 && (
          <div className="mkl-left">
            <p>{left.length === 1 ? "One was waiting when the app closed. It starts when you say so." : `${left.length} were waiting when the app closed. They start when you say so.`}</p>
            {left.length > 1 && <Button onClick={() => onStart(null)}>Start them</Button>}
          </div>
        )}
        <SoftScroll region="Waiting in line">
          <ul className="mkl-list" ref={list}>
            {waiting.map((w, i) => {
              const name = waitingName(w);
              return (
                <li key={w.id} data-held={w.held || undefined}>
                  <span className="mkl-words">
                    {w.asset ? (
                      <SdkButton className="mkl-name" onClick={() => onGo(w)}>
                        {name}
                      </SdkButton>
                    ) : (
                      <span className="mkl-name">{name}</span>
                    )}
                    <span className="mkl-what">{waitingWords(w)}</span>
                    {w.problem && <span className="mkl-why">Could not start. {w.problem}</span>}
                  </span>
                  {w.held && (
                    <Button className="mkl-go" aria-label={`Start ${name}`} onClick={() => onStart(w.id)}>
                      Start
                    </Button>
                  )}
                  <Button variant="quiet" className="mkl-x" aria-label={`Remove ${name} from the line`} title="Remove from the line" onClick={() => remove(w, i)}>
                    <X size={14} strokeWidth={2} aria-hidden="true" />
                  </Button>
                </li>
              );
            })}
          </ul>
        </SoftScroll>
      </PopoverContent>
    </Popover>
  );
}
