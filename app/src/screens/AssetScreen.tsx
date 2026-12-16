// The Asset screen, the light table (docs/design-ui.md, "Asset screen"): versions down the left, two versions side by
// side under one camera, light and turn, the step line while a make runs, and the decision bar. Every number and
// model comes from the core (list_versions, read_version, read_file); nothing here is a sample.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { RunDetail, VersionEntry, VersionModel, VersionView } from "../api/contract";
import { Button } from "../kit/button/Button";
import { ChangeLine } from "../kit/change-line/ChangeLine";
import { changeBetween } from "../kit/change-line/change";
import { type CheckItem, Checks } from "../kit/checks/Checks";
import { DecisionBar } from "../kit/decision-bar/DecisionBar";
import { ignoreHeld } from "../kit/held";
import { SheetTile } from "../kit/sheet-tile/SheetTile";
import { madeSize, pickedSize } from "../kit/size-picker/sizes";
import { StepLine } from "../kit/step-line/StepLine";
import { TwinView, type TwinSide } from "../kit/twin-view/TwinView";
import { START_LIGHT } from "../kit/twin-view/camera";
import type { Look } from "../kit/twin-view/stage";
import { modelKey } from "../kit/version-thumbs/thumbs";
import { useThumbs } from "../kit/version-thumbs/useThumbs";
import { VersionsColumn } from "../kit/versions-column/VersionsColumn";
import { ViewControls } from "../kit/view-controls/ViewControls";
import { assetWords, checksToRead, makePin, messageLine } from "../kit/words";
import { useShell } from "./App";
import { notes, useNote } from "./notes";
import { assetHash, attempt, checkItems, drawingStep, engineNotes, generatingWords, goBackTo, nextNumber, pickPair, putOn, samePath, stepLine, stepsDone, waitUntilIdle } from "./logic";

/** The bytes of the model a version shows, read once per file. */
function useModel(asset: string, m: VersionModel | null | undefined): ArrayBuffer | null {
  const [buf, setBuf] = useState<{ key: string; buf: ArrayBuffer | null } | null>(null);
  const key = m ? modelKey(m) : null;
  useEffect(() => {
    if (!m || !key) return setBuf(null);
    if (buf?.key === key) return;
    let gone = false;
    api()
      .read_file(m.rel, asset)
      .then((b) => !gone && setBuf({ key, buf: b }))
      .catch(() => !gone && setBuf({ key, buf: null }));
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, key]);
  return key ? (buf?.buf ?? null) : null;
}

const NONE: VersionEntry[] = [];

function emptyText(v: VersionEntry | undefined): string {
  if (!v) return "No version";
  if (v.state === "waiting_for_agent") return messageLine(v) ?? "Waiting for an agent to read your note";
  if (v.state === "running") return "The cut shows here once it is reduced";
  if (v.state === "failed") return `Version ${v.n} failed before it had a model`;
  if (v.state === "stopped") return `Version ${v.n} was stopped before it had a model`;
  return "No model in this version";
}

export function AssetScreen({ asset, before: rBefore, now: rNow }: { asset: string; before: number | null; now: number | null }) {
  const shell = useShell();
  const a = api();
  const [versions, setVersions] = useState<VersionEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rev, setRev] = useState(0);
  const [loaded, setLoaded] = useState<Record<number, VersionView>>({});
  const [light, setLight] = useState(START_LIGHT);
  const [turn, setTurn] = useState(0);
  const [look, setLook] = useState<Look>("colour");
  const [wire, setWire] = useState(false);
  const [normals, setNormals] = useState(false);
  // an unsent note is kept per asset while the app is open (D30)
  const [draft, setDraft] = useNote(asset);
  const { note, pins } = draft;
  // a texture size picked for the next version: dropped once that make starts, or another version is shown
  const [pick, setPick] = useState<{ n: number; size: number } | null>(null);
  const [stopping, setStopping] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  const [items, setItems] = useState<CheckItem[]>([]);
  const [engine, setEngine] = useState<string[]>([]);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [sheet, setSheet] = useState<{ n: number; url: string } | null>(null);
  const [redrawing, setRedrawing] = useState(false);

  // the core's open asset follows the screen (the Make field's default set, the lab's sample files)
  useEffect(() => {
    void import("../api/backend").then(({ backend }) => backend().openAsset(asset).catch(() => undefined));
  }, [asset]);

  useEffect(() => {
    let gone = false;
    a.list_versions(asset)
      .then((v) => {
        if (gone) return;
        setVersions(v);
        setError(null);
      })
      .catch((e) => !gone && setError(String(e?.message ?? e)));
    return () => {
      gone = true;
    };
  }, [a, asset, rev]);

  // a version changed, or a step of this asset's make finished: read again
  useEffect(
    () =>
      shell.listen((e) => {
        if (e.channel === "version-event" && samePath(e.event.asset, asset)) setRev((r) => r + 1);
        // a show can name a version made outside this app, after the list was read
        if (e.channel === "show" && samePath(e.event.asset, asset)) setRev((r) => r + 1);
        if (e.channel !== "run-event" || !shell.making || !samePath(shell.making.asset, asset)) return;
        const ev = e.event;
        // a step's own progress: the generating tile's percentage and words, and the sheet once it exists
        if (ev.kind === "detail") {
          if (ev.n == null || ev.n === shell.making.n) setDetail({ ...ev, n: ev.n ?? shell.making.n });
          return;
        }
        if (ev.kind !== "log" && ev.n != null) setRev((r) => r + 1);
      }),
    [shell, asset],
  );

  const { before, now } = pickPair(versions ?? [], rBefore, rNow);
  if (pick && pick.n !== now) setPick(null);
  const byN = useMemo(() => new Map((versions ?? []).map((v) => [v.n, v])), [versions]);
  const nowV = now != null ? byN.get(now) : undefined;
  const beforeV = before != null ? byN.get(before) : undefined;

  // read the two shown versions (again on every change)
  useEffect(() => {
    let gone = false;
    for (const n of [before, now]) {
      if (n == null || !byN.has(n)) continue;
      a.read_version(asset, n)
        .then((l) => !gone && setLoaded((m) => ({ ...m, [n]: l })))
        .catch(() => undefined);
    }
    return () => {
      gone = true;
    };
  }, [asset, before, now, byN]);

  const beforeGlb = useModel(asset, beforeV?.model);
  const nowGlb = useModel(asset, nowV?.model);
  const nowOut = now != null ? loaded[now]?.outputs : undefined;

  const size = madeSize(nowOut?.settings);
  const picked = pickedSize(pick, now, size);

  // each version's picture in the list: its own model, always from the twin view's opening angle and light
  const seen = useRef(new Set<number>());
  const thumbs = useThumbs(asset, versions ?? NONE, (rel) => a.read_file(rel, asset), seen);

  // the reference picture, small, at the top of the versions column: the old photo input, or a picture made from
  // (settings "reference", relative to the asset folder)
  const refSetting = nowOut?.settings?.reference;
  const photoRel = nowOut?.inputs.find((i) => i.key === "photo" && i.exists)?.rel ?? (typeof refSetting === "string" && refSetting ? refSetting : null);
  useEffect(() => {
    if (!photoRel) return setPhoto(null);
    let url: string | null = null;
    let gone = false;
    a.read_file(photoRel, asset)
      .then((b) => {
        if (gone) return;
        url = URL.createObjectURL(new Blob([b]));
        setPhoto(url);
      })
      .catch(() => setPhoto(null));
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [a, asset, photoRel]);

  // the warn and FAIL lines, for the checks under the right picture; and the engine notes, once engine files exist
  const nowDir = nowV?.dir;
  const nowChecks = nowV?.checks ?? null;
  useEffect(() => {
    setItems([]);
    if (!nowDir || !checksToRead(nowChecks) || nowV?.legacy) return;
    a.read_file(`${nowDir}/run.log`, asset)
      .then((b) => setItems(checkItems(new TextDecoder().decode(b))))
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, asset, nowDir, nowChecks?.ok, nowChecks?.warn, nowChecks?.fail]);
  const stem = nowOut?.stem;
  const engineAt = nowV?.engine_files_at ?? null;
  useEffect(() => {
    setEngine([]);
    if (!nowDir || !stem || !engineAt) return;
    a.read_file(`${nowDir}/export/${stem}/roblox/manifest.json`, asset)
      .then((b) => setEngine(engineNotes(JSON.parse(new TextDecoder().decode(b)))))
      .catch(() => undefined);
  }, [a, asset, nowDir, stem, engineAt]);

  // the step line: only while this asset's make runs
  const mk = shell.making && samePath(shell.making.asset, asset) ? shell.making : null;
  const [runSteps, setRunSteps] = useState<{ n: number; steps: string[]; agent: boolean } | null>(null);
  useEffect(() => {
    if (!mk) {
      setStopping(false);
      return setRunSteps(null);
    }
    if (runSteps?.n === mk.n) return;
    a.read_version(asset, mk.n)
      .then((v) => setRunSteps({ n: mk.n, steps: v.outputs.steps.filter((s) => s.on).map((s) => s.step), agent: !!v.note }))
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, asset, mk?.n]);
  const line = runSteps ? stepLine(runSteps.steps, runSteps.agent) : null;

  // the drawing (D17): shown as soon as concept/sheet.png exists. Read when a progress line names it, and once when
  // the screen opens mid-make (the events before it opened are gone); at most every two seconds while it changes.
  const mkStep = mk?.step ?? null;
  const mkN = mk?.n ?? null;
  const runDir = mkN != null ? byN.get(mkN)?.dir : undefined;
  const sheetImage = detail && detail.n === mkN ? detail.image : null;
  const [sheetTick, setSheetTick] = useState(0);
  const lastRead = useRef(0);
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (!sheetImage || pending.current) return;
    const wait = Math.max(0, lastRead.current + 2000 - Date.now());
    pending.current = setTimeout(() => {
      pending.current = null;
      lastRead.current = Date.now();
      setSheetTick((k) => k + 1);
    }, wait);
  }, [sheetImage, detail]);
  useEffect(() => () => {
    if (pending.current) clearTimeout(pending.current);
  }, []);
  useEffect(() => {
    if (mkN == null || !runDir || !mkStep || !drawingStep(mkStep, true)) return;
    let gone = false;
    let url: string | null = null;
    a.read_file(`${runDir}/${sheetImage ?? "concept/sheet.png"}`, asset)
      .then((b) => {
        if (gone) return;
        url = URL.createObjectURL(new Blob([b], { type: "image/png" }));
        setSheet((old) => {
          if (old) URL.revokeObjectURL(old.url);
          return { n: mkN, url: url! };
        });
      })
      .catch(() => undefined);
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, asset, mkN, runDir, mkStep, sheetTick]);
  useEffect(() => {
    if (mk) return;
    setDetail(null);
    setRedrawing(false);
  }, [mk]);

  const go = useCallback((b: number | null, n: number | null) => shell.go(assetHash(asset, b, n), true), [shell, asset]);

  // after going back, focus lands on the new version's row (which says what happened), not on a button that now offers
  // to undo it
  const focusRow = useRef<number | null>(null);
  const goingBack = useRef(false);
  useEffect(() => {
    if (focusRow.current == null) return;
    const row = document.querySelector<HTMLElement>(`.vcol-row[data-n="${focusRow.current}"]`);
    if (!row) return;
    focusRow.current = null;
    const at = document.activeElement;
    if (!at || at === document.body || at.closest(".twv-head")) row.focus();
  });

  if (error) {
    return (
      <main className="app-empty">
        <p>{error}</p>
      </main>
    );
  }
  if (!versions) return <main className="app-empty" aria-busy="true" />;

  const side = (role: "before" | "now", n: number | null, v: VersionEntry | undefined, glb: ArrayBuffer | null): TwinSide => ({
    role,
    label: n != null ? `Version ${n}` : "No earlier version",
    bare: n == null,
    glb,
    empty: n == null ? (versions.length > 1 ? "Press Before on a version to compare" : "Only one version so far") : emptyText(v),
    reason: v && v.state !== "waiting_for_agent" ? messageLine(v) : null,
    failed: v?.state === "failed",
  });

  // the now tile while this version draws or builds its source (D17): the loader, then the sheet with the loader under it
  const generating = mk && now === mk.n && mkStep && drawingStep(mkStep, !!(sheet && sheet.n === mk.n)) ? mk : null;
  const words = generating ? generatingWords(mkStep!, detail && detail.n === generating.n ? detail : null) : null;
  const redraw = async () => {
    if (!generating) return;
    const text = note.trim();
    const from = generating.n;
    setRedrawing(true);
    try {
      await a.stop_make();
      await waitUntilIdle(() => a.making());
      const n = await a.make_version(asset, text, pins, { from, size: picked });
      notes.sent(asset, draft);
      setPick(null);
      go(from, n);
      setRev((r) => r + 1);
    } catch (e) {
      shell.say({ kind: "refused", text: String((e as Error)?.message ?? e) });
    } finally {
      setRedrawing(false);
    }
  };
  const nowSide: TwinSide = {
    ...side("now", now, nowV, nowGlb),
    foot: <Checks key={now} checks={nowChecks} state={nowV?.state ?? null} items={items} />,
    content:
      generating && words ? (
        <SheetTile
          value={words.value}
          doing={words.doing}
          sheet={sheet && sheet.n === generating.n ? sheet.url : null}
          onRedraw={mkStep === "concept" || mkStep === "generate" ? redraw : undefined}
          noteReady={!!note.trim()}
          redrawing={redrawing}
        />
      ) : undefined,
  };

  const backTo = goBackTo(beforeV, nowV);
  const beforeSide: TwinSide = {
    ...side("before", before, beforeV, beforeGlb),
    action: backTo != null && (
      <Button
        disabled={!!mk}
        focusableWhenDisabled
        title={mk ? `Version ${mk.n} is being made: go back once it is finished` : undefined}
        onKeyDownCapture={ignoreHeld}
        onClick={(e) => {
          if (e.detail > 1 || goingBack.current) return; // a double click goes back once
          goingBack.current = true;
          void attempt(shell.say, async () => {
            const { n } = await a.go_back_to_version(asset, backTo);
            setVersions(await a.list_versions(asset));
            focusRow.current = n;
            go(now, n);
          }).finally(() => (goingBack.current = false));
        }}
      >
        Go back to Version {backTo}
      </Button>
    ),
  };

  return (
    <main className="asc" aria-label="Light table">
      <div className="asc-body">
        <VersionsColumn
          versions={versions}
          thumbs={thumbs}
          seen={seen}
          before={before}
          now={now}
          onPut={(side, n) => {
            const p = putOn(side, n, { before, now });
            go(p.before, p.now);
          }}
          reference={photo ? { src: photo, alt: "Reference picture" } : null}
        />
        <div className="asc-main" data-running={(mk && line) ? true : undefined}>
          {mk && line && (
            <StepLine n={mk.n} steps={line.labels} done={stepsDone(line.groupOf, mk)} state={stopping ? "stopping" : "running"} onStop={() => {
              setStopping(true);
              a.stop_make().catch((e) => shell.say({ kind: "refused", text: String(e?.message ?? e) }));
            }} />
          )}
          <TwinView
            before={beforeSide}
            now={nowSide}
            light={light}
            turn={turn}
            shade={{ look, wire, normals }}
          />
          {nowV && <ChangeLine key={`${before}-${now}`} change={changeBetween(beforeV, nowV)} />}
          <ViewControls light={light} turn={turn} onLightChange={setLight} onTurnChange={setTurn} look={look} onLookChange={setLook} wire={wire} normals={normals} onWireChange={setWire} onNormalsChange={setNormals} />
        </div>
      </div>
      {now != null && (
        <DecisionBar
          now={now}
          nowState={nowV?.state ?? null}
          nowAccepted={!!nowV?.accepted}
          next={nextNumber(versions)}
          note={note}
          onNoteChange={(t) => setDraft({ note: t })}
          pins={pins}
          onPinsChange={(l) => setDraft({ pins: l })}
          pinNow={() => makePin(light, turn)}
          size={size}
          picked={picked}
          onPick={(px) => setPick({ n: now, size: px })}
          onMake={async (text, ps, px) => {
            try {
              const n = await a.make_version(asset, text || null, ps, { from: now, size: px });
              notes.sent(asset, draft);
              setPick(null);
              go(now, n);
              setRev((r) => r + 1);
            } catch (e) {
              shell.say({ kind: "refused", text: String((e as Error)?.message ?? e) });
            }
          }}
          onAccept={() =>
            attempt(shell.say, async () => {
              await a.accept_version(asset, now);
              setRev((r) => r + 1);
            })
          }
          onUndoAccept={() =>
            attempt(shell.say, async () => {
              await a.unaccept_version(asset, now);
              setRev((r) => r + 1);
            })
          }
          running={shell.making ? (mk ? `Version ${mk.n}` : assetWords(shell.making.name)) : null}
          engineFilesAt={engineAt}
          onShowInFinder={a.reveal && nowDir && stem && engineAt ? () => void a.reveal!(`${asset}/${nowDir}/export/${stem}`) : undefined}
          engineNotes={engine}
          onTypingChange={shell.setTyping}
        />
      )}
    </main>
  );
}
