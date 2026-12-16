// The one line under the two pictures (docs/design-ui.md, "What changed"; D30, change 2): "7 → 8", what changed in words,
// and the settings that changed behind a small button. The versions list stays pictures (D26). Two lines of words at most;
// what does not fit is whole in the same list.
// Look: bencho has nothing close (searched "one line summary of what changed between two versions with a button that opens
// the full list": reply-versions, pay-button, access-request). Behaviour: UI SDK Popover (More.tsx).
import { useLayoutEffect, useRef, useState } from "react";
import { type Change, settingName, settingValue } from "./change";
import { More } from "./More";
import "./change-line.css";

export function ChangeLine({ change: c, open }: { change: Change; /** Lab only. */ open?: boolean }) {
  const words = useRef<HTMLParagraphElement>(null);
  const [cut, setCut] = useState(false);
  useLayoutEffect(() => {
    const el = words.current!;
    const look = () => setCut(el.scrollHeight > el.clientHeight + 1);
    look();
    const ro = new ResizeObserver(look);
    ro.observe(el);
    return () => ro.disconnect();
  }, [c.text]);
  const n = c.changes.length;
  return (
    <section className="chl" aria-label="What changed">
      <span className="chl-key mono">{c.key}</span>
      <p className="chl-text" ref={words}>
        {c.text}
      </p>
      {(n > 0 || cut) && (
        <More
          open={open}
          word={n ? `${n} ${n === 1 ? "setting" : "settings"}` : "Read all"}
          title={!n ? `Version ${c.n}` : c.from != null ? `Settings changed from Version ${c.from}` : "Settings changed"}
        >
          {cut && <p>{c.text}</p>}
          {n > 0 && (
            <ul>
              {c.changes.map((s) => (
                <li key={s.path}>
                  <span className="chl-name">{settingName(s.path)}</span>{" "}
                  <span className="chl-vals mono">
                    {settingValue(s.path, s.from)} → {settingValue(s.path, s.to)}
                  </span>
                  {s.reason && <span className="chl-why">{s.reason}</span>}
                </li>
              ))}
            </ul>
          )}
        </More>
      )}
    </section>
  );
}
