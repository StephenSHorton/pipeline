// The Set screen (docs/design-ui.md, "Set screen: the lineup"): the set's accepted versions on one floor under one
// light, each piece's state in words under it (click opens its light table), the style brief in place (D18), and the
// Sheets tab. Pieces and models come from the core (read_set, list_set, read_file).
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { SetPiece } from "../api/contract";
import { Lineup, type LineupPiece } from "../kit/lineup/Lineup";
import { pieceWords } from "../kit/words";
import { useShell } from "./App";
import { assetHash, baseName } from "./logic";

export function SetScreen({ set }: { set: string }) {
  const shell = useShell();
  const a = api();
  const [name, setName] = useState(baseName(set));
  const [brief, setBrief] = useState("");
  const [pieces, setPieces] = useState<SetPiece[] | null>(null);
  const [models, setModels] = useState<Record<string, ArrayBuffer | null>>({});
  const [error, setError] = useState<string | null>(null);
  const [light, setLight] = useState(40);
  const [rev, setRev] = useState(0);

  useEffect(() => {
    a.read_set(set)
      .then((s) => {
        setName(s.name);
        setBrief(s.brief);
      })
      .catch((e) => setError(String(e?.message ?? e)));
  }, [a, set]);

  useEffect(() => {
    let gone = false;
    a.list_set(set)
      .then((p) => !gone && setPieces(p))
      .catch((e) => !gone && setError(String(e?.message ?? e)));
    return () => {
      gone = true;
    };
  }, [a, set, rev]);

  useEffect(() => shell.listen((e) => (e.channel === "version-event" || (e.channel === "run-event" && e.event.kind !== "log")) && setRev((r) => r + 1)), [shell]);

  // each accepted model once; a new accepted version is a new key
  const want = (pieces ?? []).filter((p) => p.accepted_model).map((p) => `${p.asset}\n${p.accepted_model}`);
  useEffect(() => {
    let gone = false;
    for (const k of want) {
      if (k in models) continue;
      const [asset, rel] = k.split("\n") as [string, string];
      a.read_file(rel, asset)
        .then((b) => !gone && setModels((m) => ({ ...m, [k]: b })))
        .catch(() => !gone && setModels((m) => ({ ...m, [k]: null })));
    }
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, want.join("|")]);

  if (error) {
    return (
      <main className="app-empty">
        <p>{error}</p>
      </main>
    );
  }
  const list: LineupPiece[] = (pieces ?? []).map((p) => ({
    key: p.asset,
    name: p.name,
    glb: p.accepted_model ? (models[`${p.asset}\n${p.accepted_model}`] ?? null) : null,
    words: pieceWords(p),
  }));
  return (
    <main className="ssc" aria-label={`Set ${name}`}>
      <Lineup
        setName={name}
        pieces={list}
        light={light}
        onLightChange={setLight}
        onOpen={(k) => shell.go(assetHash(k))}
        brief={brief}
        onBriefCommit={(t) =>
          void a
            .set_brief(set, t)
            .then((s) => setBrief(s.brief))
            .catch((e) => shell.say({ kind: "refused", text: String(e?.message ?? e) }))
        }
      />
    </main>
  );
}
