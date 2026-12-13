// The set rail (docs/design-ui.md, "Workbench"): the set's name and count, one row per asset (thumbnail, name,
// its stage in mono; the open one is the current row), the set's style brief, and the worker status pinned at
// the foot. Look: rebuilt from design-ui.md with the row rhythm of bencho `collapsing-sidebar` (a fixed icon
// column, the current row's ground); that block is Bencho Pro, so no code is copied, and its fold-to-icons is
// not built (design-ui.md does not ask for it). Behaviour: each row is a UI SDK Button with aria-current.
import { Button } from "@ui-sdk/react/button";
import type { ReactNode } from "react";
import "./set-rail.css";

export type RailAsset = { key: string; name: string; stage: string | null; open: boolean; thumb?: string | null };

type Props = {
  setName: string;
  assets: RailAsset[];
  onOpen?: (key: string) => void;
  brief?: ReactNode;
  /** "make-asset · this Mac · idle", or with a percentage while it runs. */
  worker: { label: string; percent: number | null; busy: boolean };
  force?: Record<string, string>;
};

export function SetRail({ setName, assets, onOpen, brief, worker, force }: Props) {
  return (
    <nav className="srl" aria-label="Set assets">
      <p className="section-label srl-head">
        {setName} · {assets.length}
      </p>
      <ul className="srl-list">
        {assets.map((a) => (
          <li key={a.key}>
            <Button
              className="srl-row"
              aria-current={a.open ? "page" : undefined}
              data-force={force?.[a.key]}
              onClick={() => !a.open && onOpen?.(a.key)}
            >
              <span className="srl-thumb" aria-hidden="true">
                {a.thumb ? <img src={a.thumb} alt="" /> : a.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="srl-name">{a.name}</span>
              <span className="srl-stage mono">{a.stage ?? "new"}</span>
            </Button>
          </li>
        ))}
      </ul>
      {brief && <div className="srl-brief">{brief}</div>}
      <p className="srl-worker mono" role="status" data-busy={worker.busy || undefined}>
        <i className="srl-dot" aria-hidden="true" />
        {worker.label}
        {worker.busy && worker.percent != null ? ` · ${Math.round(worker.percent)}%` : worker.busy ? " · working" : " · idle"}
      </p>
    </nav>
  );
}
