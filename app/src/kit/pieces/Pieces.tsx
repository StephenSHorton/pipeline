// The set's pieces as pictures (docs/design-ui.md, "Set screen"; D30, change 7): a card each, what waits on the person first
// and edged in ink; a click opens its light table. The pictures are made like the versions list's, by the one small
// renderer off the page (kit/version-thumbs), so thirty pieces are thirty small pictures and no 3D views.
// Look: bencho has nothing close (searched "grid of thumbnail cards with a name and status, click to open": load-cards
// and image-gen are loading effects of their own). Behaviour: one UI SDK Button per card, in a list.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { useEffect, useRef } from "react";
import { PixelGrid } from "../pixel-loader/PixelLoader";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { PIECE_THUMB, type Thumb } from "../version-thumbs/thumbs";
import type { PieceStand } from "../words";
import "./pieces.css";

export type PieceCard = { key: string; name: string; /** The folder's name, in the tooltip. */ title?: string; stand: PieceStand; making: boolean; thumb: Thumb };

type Props = {
  /** In the order they are shown (words.ts `pieceOrder`). Null: not read yet. */
  cards: PieceCard[] | null;
  onOpen: (key: string) => void;
  /** Kept to the keys on screen, so their pictures are made first. */
  seen?: { current: Set<string> };
};

export function Pieces({ cards, onOpen, seen }: Props) {
  const list = useRef<HTMLUListElement>(null);
  const keys = (cards ?? []).map((c) => c.key).join("\n");
  useEffect(() => {
    if (!seen || !list.current) return;
    const io = new IntersectionObserver((es) => {
      for (const e of es) {
        const k = (e.target as HTMLElement).dataset.key!;
        if (e.isIntersecting) seen.current.add(k);
        else seen.current.delete(k);
      }
    });
    for (const c of list.current.children) io.observe(c);
    return () => io.disconnect();
  }, [seen, keys]);
  if (!cards) return <div className="pcs-none" aria-busy="true" />;
  if (!cards.length) return <p className="pcs-none">Nothing in this set yet. Type words or drop a picture in New asset above, then press Make new.</p>;
  return (
    <SoftScroll className="pcs">
      <ul className="pcs-list" ref={list} data-ready={cards.every((c) => c.thumb !== undefined) || undefined}>
        {cards.map((c) => (
          <li key={c.key} data-key={c.key}>
            <SdkButton className="pcs-card" data-needs={c.stand.needs || undefined} title={c.title} onClick={() => onOpen(c.key)}>
              {/* the words under it say all of this */}
              <span className="pcs-pic" aria-hidden="true">
                {c.thumb ? (
                  <img src={c.thumb} width={PIECE_THUMB} height={PIECE_THUMB} alt="" draggable={false} />
                ) : c.making ? (
                  <PixelGrid label={`Making ${c.name}`} />
                ) : (
                  <span className="pcs-empty">{c.thumb === undefined ? "loading" : "No model yet"}</span>
                )}
              </span>
              <span className="pcs-name">{c.name}</span>
              <span className="pcs-words mono" data-bad={c.stand.bad || undefined}>
                {c.stand.words}
              </span>
            </SdkButton>
          </li>
        ))}
      </ul>
    </SoftScroll>
  );
}
