// The shown version's checks, under its picture (D30, change 2): "Checks passed", quiet, and red only for a failure. It
// opens on the count and every line that warned or failed, so a warning can always be read.
// Look and behaviour: the what-changed line's quiet word and list (change-line/More.tsx).
import type { CheckCounts, VersionState } from "../../api/contract";
import { More } from "../change-line/More";
import { checksCount, checksWord } from "../words";
import "./checks.css";

export type CheckItem = { level: "warn" | "fail"; text: string };

export function Checks({ checks, state, items, open }: { checks: CheckCounts | null; state: VersionState | null; items: CheckItem[]; /** Lab only. */ open?: boolean }) {
  const word = checksWord(checks, state);
  if (!checks || !word) return null;
  return (
    <More className="chk" word={word} title="Checks" bad={checks.fail > 0} open={open}>
      <p className="mono chk-count">{checksCount(checks)}</p>
      {items.length > 0 && (
        <ul>
          {items.map((c, i) => (
            <li key={`${i}-${c.text}`}>
              <span className="chk-level mono" data-level={c.level}>
                {c.level === "fail" ? "failed" : "warning"}
              </span>{" "}
              {c.text}
            </li>
          ))}
        </ul>
      )}
    </More>
  );
}
