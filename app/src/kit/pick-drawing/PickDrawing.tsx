// The four drawings of "Draw 4, I'll pick" (docs/decisions.md D74), side by side where the asset's model will be: each
// shows as soon as it is drawn, with what the checks found in words, and one press on it builds that one. The newest four
// come first. What can be done about all of them stands in one row on top, where the step line stands while they are drawn, so
// no drawing moves when the last one is finished. No drawing is built by itself, and nothing here is yellow: there is no answer the app would press for you.
// Look: hand-rolled. bencho has nothing close (searched "choose one of four generated images side by side": card-fan and
// avatar-picker are gestures of their own, image-gen is a loading effect). It is the twin view's deep tile with the
// Pieces card's edge. Behaviour: one UI SDK Button per drawing, in a list; the kit Button over them.
import { Button as SdkButton } from "@ui-sdk/react/button";
import type { ReactNode } from "react";
import { Button } from "../button/Button";
import { PixelGrid } from "../pixel-loader/PixelLoader";
import { SHEET_VIEWS } from "../sheet-tile/SheetTile";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { newestFour, type Shot, shotState } from "./pick";
import "./pick-drawing.css";

type Props = {
  /** In the order they were asked for. */
  shots: Shot[];
  /** They are being drawn now: the step line stands over them in place of the row. */
  drawing?: boolean;
  /** The one that was picked and waits its turn in line. */
  picked?: number | null;
  onPick: (k: number) => unknown;
  /** Four more (while they wait for the person, or after a build that did not finish), and stop waiting. */
  onMore?: () => unknown;
  onStop?: () => unknown;
  /** Four more wait in line. */
  moreInLine?: boolean;
  /** Before the buttons: what went wrong, or that it was stopped (kit/trouble). None once a pick waits in line. */
  trouble?: ReactNode;
  /** Lab only. */
  force?: Record<number, string>;
  paused?: boolean;
};

export function PickDrawing({ shots, drawing, picked = null, onPick, onMore, onStop, moreInLine, trouble, force, paused }: Props) {
  return (
    <section className="pkd" aria-label="Drawings to pick from">
      {!drawing && (
        <div className="pkd-head">
          {trouble}
          <div className="pkd-do">
            {moreInLine ? !trouble && <span className="pkd-line">4 more wait in line</span> : onMore && <Button onClick={onMore}>Draw 4 more</Button>}
            {onStop && <Button onClick={onStop}>Stop</Button>}
          </div>
        </div>
      )}
      <div className="pkd-room">
        <SoftScroll className="pkd-scroll">
          <ul className="pkd-list">
            {newestFour(shots).map((s) => {
              const st = shotState(s, shots, { drawing, picked });
              return (
                <li key={s.k}>
                  <SdkButton
                    className="pkd-shot"
                    data-state={st.state}
                    data-force={force?.[s.k]}
                    aria-label={[`Drawing ${s.k}`, st.mark, ...s.flaws, st.say].filter(Boolean).join(". ")}
                    disabled={st.state !== "ready"}
                    // the one just pressed keeps the keyboard's place
                    focusableWhenDisabled={st.state === "picked"}
                    onClick={() => onPick(s.k)}
                  >
                    <span className="pkd-pic">
                      {s.src ? <img src={s.src} alt="" title={SHEET_VIEWS} draggable={false} /> : st.state === "drawing" ? <PixelGrid label={`Drawing ${s.k}`} paused={paused} /> : null}
                    </span>
                    <span className="pkd-words">
                      <span className="pkd-name">Drawing {s.k}</span>
                      {st.mark && <span className="pkd-mark">{st.mark}</span>}
                      {s.flaws.length > 0 && (
                        <span className="pkd-flaws" title={s.flaws.join("\n")}>
                          {s.flaws.map((f) => (
                            <span key={f} className="pkd-flaw">
                              {f}
                            </span>
                          ))}
                        </span>
                      )}
                      {st.say && <span className="pkd-say">{st.say}</span>}
                    </span>
                  </SdkButton>
                </li>
              );
            })}
          </ul>
        </SoftScroll>
      </div>
    </section>
  );
}
