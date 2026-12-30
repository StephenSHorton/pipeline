// What the agent asks, answered in one press (docs/decisions.md D79): the question, two to four answers, and a way to add words.
// The last press counts; the picked one again takes it back.
// Bencho: searched "poll with one click answer options" (`market-chart`, `cited-answer`: nothing close). Behaviour: UI SDK
// Toggle for each answer, Popover for the words. The picked one is in ink: the yellow is kept for Accept.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Popover, PopoverContent, PopoverTrigger } from "@ui-sdk/react/popover";
import { Toggle } from "@ui-sdk/react/toggle";
import { MessageSquarePlus } from "lucide-react";
import { useState } from "react";
import type { Ask } from "../../api/contract";
import { asked, type Drafts, field } from "./drafts";
import { answered, type Talk } from "./talk";
import { Words } from "./Words";

type Props = { ask: Ask; item: number | null; about: string; talk: Talk | null; drafts: Drafts; onTrouble: (words: string | null) => void; /** Lab only. */ open?: boolean };

export function AskBox({ ask, item, about, talk, drafts, onTrouble, open: opened = false }: Props) {
  const [open, setOpen] = useState(opened);
  // what was pressed shows at once; the answer read again takes its place
  const [pressed, setPressed] = useState<{ pick: string | null } | null>(null);
  const pick = pressed ? pressed.pick : (ask.answer?.pick ?? null);
  const said = ask.answer?.text;
  const answer = (option: string) => {
    if (!talk || pressed) return;
    const next = answered(ask, option);
    setPressed(next);
    onTrouble(null);
    void talk
      .answer(item, next)
      .catch((e) => onTrouble(String((e as Error)?.message ?? e)))
      .finally(() => setPressed(null));
  };
  return (
    <div className="pra" role="group" aria-label={`${about}: ${ask.text}`}>
      <p className="pra-text">{ask.text}</p>
      <div className="pra-options">
        {ask.options.map((o) => (
          <Toggle key={o} className="prs-tog" pressed={pick === o} disabled={!talk} onPressedChange={() => answer(o)}>
            {o}
          </Toggle>
        ))}
        {talk && (
          <Popover open={open} onOpenChange={setOpen} modal={false}>
            <PopoverTrigger render={<SdkButton />} className="pra-more" aria-label={said ? "Change your words" : "Add words"} title={said ? "Change your words" : "Add words"}>
              <MessageSquarePlus size={14} strokeWidth={2} aria-hidden="true" />
            </PopoverTrigger>
            <PopoverContent className="kmenu pra-pop" side="bottom" align="start" sideOffset={6} aria-label={ask.text}>
              <Words
                label="Add words"
                at={field.ask(item, item == null ? ask.text : asked(about, ask.text))}
                drafts={drafts}
                from={said ?? ""}
                focus
                onSend={(text) => talk.answer(item, { pick: ask.answer?.pick ?? null, text: text || null }).then(() => setOpen(false))}
                onTrouble={onTrouble}
                onEscape={() => setOpen(false)}
              />
            </PopoverContent>
          </Popover>
        )}
      </div>
      {said && (
        <p className="pra-said" title={said}>
          {said}
        </p>
      )}
    </div>
  );
}
