// The Set screen (docs/design-ui.md, "Set screen"): every piece as a picture with what waits on the person first, the
// accepted versions together on one floor (Lineup), the drawings (Sheets), and the set's style in one line (D18). Each
// tab reads its files when it is opened, never before: a set can hold many pieces. Everything comes from the core
// (read_set, list_set, read_file).
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { SetPiece } from "../api/contract";
import { Lineup, type LineupPiece, type LineupSheet, type SetTab } from "../kit/lineup/Lineup";
import { cameraKey, modelKey, PIECE_THUMB } from "../kit/version-thumbs/thumbs";
import { usePictures } from "../kit/version-thumbs/useThumbs";
import { fitPoints, START_VIEW } from "../kit/twin-view/camera";
import { assetWords, type ConceptJson, pieceOrder, pieceStand, sheetLines } from "../kit/words";
import { useShell } from "./App";
import { assetHash, baseName, samePath } from "./logic";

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
  const [tab, setTab] = useState<SetTab>("pieces");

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
    () => shell.listen((e) => (e.channel === "version-event" || e.channel === "height-event" || (e.channel === "run-event" && e.event.kind !== "log" && e.event.kind !== "detail")) && setRev((r) => r + 1)),
    [shell],
  );

  // ---- Pieces: each one's picture, framed on its own (a lantern is as big as a cart here; Lineup shows their sizes) ----
  const cards =
    pieces &&
    pieceOrder(
      pieces.map((p) => ({
        piece: p,
        key: p.asset,
        name: assetWords(p.name),
        title: p.name,
        making: p.making,
        stand: pieceStand(p, shell.waiting.some((w) => samePath(w.asset, p.asset))),
      })),
    );
  const seen = useRef(new Set<string>());
  const thumbs = usePictures(
    tab !== "pieces"
      ? []
      : (cards ?? []).flatMap(({ key, piece: { picture: m } }) => {
          if (!m) return [];
          const camera = m.outline.length ? fitPoints(m.outline, START_VIEW, 1) : null;
          const model = `${key}\n${modelKey(m)}\n${PIECE_THUMB}`;
          return [{ id: key, model, key: `${model}\n${cameraKey(camera)}`, camera, size: PIECE_THUMB, read: () => a.read_file(m.rel, key) }];
        }),
    seen,
  );

  // ---- Lineup: each accepted model once; a new accepted version is a new key ----
  const want = tab === "lineup" ? (pieces ?? []).filter((p) => p.accepted_model).map((p) => `${p.asset}\n${p.accepted_model}`) : [];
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

  // ---- Sheets: each piece's newest drawing (concept/sheet.png and its concept.json), from the newest version that has
  // one (a newer version may be waiting for an agent, or made from a model file). Only drawings found are kept; a piece
  // without one yet is tried again when the set changes.
  const [sheets, setSheets] = useState<Record<string, LineupSheet>>({});
  const sheetWant = tab === "sheets" ? (pieces ?? []).filter((p) => p.latest != null).map((p) => `${p.asset}\n${p.latest}`) : [];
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
      void (async () => {
        // newest first, a few versions back at most
        for (let n = Number(last); n >= Math.max(1, Number(last) - 9); n--) {
          if (gone) return;
          const got = await readSheet(asset, n).catch(() => null);
          if (!got) continue;
          if (gone) return;
          const src = URL.createObjectURL(new Blob([got.png], { type: "image/png" }));
          setSheets((m) => ({ ...m, [k]: { key: asset, name: assetWords(baseName(asset)), version: n, src, lines: sheetLines(got.c) } }));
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
  // the words are about the model that stands there, not about a newer version (Pieces and Needs you say what waits)
  const floor: LineupPiece[] = (cards ?? []).map(({ piece: p, key, name }) => ({
    key,
    name,
    glb: p.accepted_model ? models[`${key}\n${p.accepted_model}`] : null,
    words: `Version ${p.accepted}`,
    height: p.height,
  }));
  return (
    <main className="ssc" aria-label={`Set ${name}`}>
      <Lineup
        setName={name}
        tab={tab}
        onTabChange={setTab}
        cards={cards?.map((c) => ({ ...c, thumb: thumbs.has(c.key) ? thumbs.get(c.key) : null })) ?? null}
        seen={seen}
        pieces={floor}
        light={light}
        onLightChange={setLight}
        onOpen={(k) => {
          const s = cards?.find((c) => c.key === k)?.stand;
          shell.go(assetHash(k, s?.before, s?.now));
        }}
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
