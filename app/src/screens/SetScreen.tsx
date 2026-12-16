// The Set screen (docs/design-ui.md, "Set screen: the lineup"): the set's accepted versions on one floor under one
// light, each piece's state in words under it (click opens its light table), the style brief in place (D18), and the
// Sheets tab. Pieces and models come from the core (read_set, list_set, read_file).
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { SetPiece } from "../api/contract";
import { Lineup, type LineupPiece, type LineupSheet } from "../kit/lineup/Lineup";
import { assetWords, type ConceptJson, pieceWords, sheetLines } from "../kit/words";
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

  // a step's own progress (detail) comes many times a second and changes nothing here
  useEffect(
    () => shell.listen((e) => (e.channel === "version-event" || (e.channel === "run-event" && e.event.kind !== "log" && e.event.kind !== "detail")) && setRev((r) => r + 1)),
    [shell],
  );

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

  // Sheets: each piece's newest drawing (concept/sheet.png and its concept.json), from the newest version that has
  // one (a newer version may be waiting for an agent, or made from a model file). Only drawings found are kept; a
  // piece without one yet is tried again when the set changes.
  const [sheets, setSheets] = useState<Record<string, LineupSheet>>({});
  const sheetWant = (pieces ?? []).filter((p) => p.latest != null).map((p) => `${p.asset}\n${p.latest}`);
  useEffect(() => {
    let gone = false;
    const readSheet = async (asset: string, n: number) => {
      const dir = `takes/${n}/concept`;
      const png = await a.read_file(`${dir}/sheet.png`, asset);
      const json = await a.read_file(`${dir}/concept.json`, asset).catch(() => null);
      let c: ConceptJson | null = null;
      try {
        c = json ? (JSON.parse(new TextDecoder().decode(json)) as ConceptJson) : null;
      } catch {
        c = null;
      }
      return { png, c };
    };
    for (const k of sheetWant) {
      if (k in sheets) continue;
      const [asset, last] = k.split("\n") as [string, string];
      const piece = (pieces ?? []).find((p) => p.asset === asset);
      void (async () => {
        // newest first, a few versions back at most
        for (let n = Number(last); n >= Math.max(1, Number(last) - 9); n--) {
          if (gone) return;
          const got = await readSheet(asset, n).catch(() => null);
          if (!got) continue;
          if (gone) return;
          const src = URL.createObjectURL(new Blob([got.png], { type: "image/png" }));
          setSheets((m) => ({ ...m, [k]: { key: asset, name: assetWords(piece?.name ?? baseName(asset)), version: n, src, lines: sheetLines(got.c) } }));
          return;
        }
      })();
    }
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, sheetWant.join("|"), rev]);

  if (error) {
    return (
      <main className="app-empty">
        <p>{error}</p>
      </main>
    );
  }
  const list: LineupPiece[] = (pieces ?? []).map((p) => ({
    key: p.asset,
    name: assetWords(p.name),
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
        sheets={sheetWant.map((k) => sheets[k]).filter((x): x is LineupSheet => !!x)}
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
