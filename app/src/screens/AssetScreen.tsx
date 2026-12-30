// The Asset screen, the light table (docs/design-ui.md, "Asset screen"): versions down the left, two versions side by
// side under one camera, light and turn, the step line while a make runs, and the decision bar. Every number and
// model comes from the core (list_versions, read_version, read_file); nothing here is a sample.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { InsideView } from "../kit/inside-view/inside";
import type { Asked, EditSession, Engine, FilesSize, Front, Height, PickSheet, RunDetail, VersionEntry, VersionModel, VersionView } from "../api/contract";
import { Button } from "../kit/button/Button";
import { ChangeLine } from "../kit/change-line/ChangeLine";
import { changeBetween } from "../kit/change-line/change";
import { type CheckItem, Checks } from "../kit/checks/Checks";
import { DecisionBar } from "../kit/decision-bar/DecisionBar";
import { heightWords } from "../kit/height/height";
import { HeightLine } from "../kit/height/HeightLine";
import { ignoreHeld } from "../kit/held";
import type { MakeMessage } from "../kit/message-line/MessageLine";
import { Drawing, MakingTile, Redraw, SHEET_VIEWS } from "../kit/sheet-tile/SheetTile";
import { PickDrawing } from "../kit/pick-drawing/PickDrawing";
import type { Shot } from "../kit/pick-drawing/pick";
import { madeSize, pickedSize } from "../kit/size-picker/sizes";
import { StepLine } from "../kit/step-line/StepLine";
import { Trouble } from "../kit/trouble/Trouble";
import { TwinView, type TwinSide } from "../kit/twin-view/TwinView";
import { START_LIGHT } from "../kit/twin-view/camera";
import type { Look } from "../kit/twin-view/stage";
import { modelKey } from "../kit/version-thumbs/thumbs";
import { useThumbs } from "../kit/version-thumbs/useThumbs";
import { VersionsColumn } from "../kit/versions-column/VersionsColumn";
import { ViewControls } from "../kit/view-controls/ViewControls";
import { assetWords, checksToRead, type ConceptJson, pickLines, makePin, waitingName, waitingWords } from "../kit/words";
import { useShell } from "./App";
import { notes, useNote } from "./notes";
import { asksForFiles, assetHash, attempt, besideRetry, canRedraw, checkItems, doingWords, goBackTo, heard, nextNumber, pickPair, putOn, robloxNote, samePath, saying, sboxNote, stepLine, stepsDone, tileState } from "./logic";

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

/** The file with a version's inside parts (D77), read the first time they are `wanted`. */
function useInside(asset: string, v: VersionEntry | undefined, wanted: boolean, failed: (n: number) => void): TwinSide["inside"] {
  const [got, setGot] = useState<{ key: string; glb: ArrayBuffer; front: Front | null } | null>(null);
  const f = v?.model ? v.inside : null;
  const key = f ? modelKey(f) : null;
  useEffect(() => {
    if (!v || !f || !wanted || got?.key === key) return;
    let gone = false;
    api()
      .read_file(f.rel, asset)
      .then((glb) => !gone && setGot({ key: key!, glb, front: f.front }))
      .catch(() => !gone && failed(v.n));
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, key, wanted]);
  return got && got.key === key ? got : null;
}

const NONE: VersionEntry[] = [];
/** How long a press on Stop is believed. */
const STOP_WAIT = 15_000;

/** A picture in the asset's folder as a URL the page can show; read again when `tick` changes. The old one stays up until
 *  the new one is here. */
function usePicture(asset: string, rel: string | null | undefined, tick = 0): string | null {
  const [pic, setPic] = useState<{ rel: string; url: string } | null>(null);
  useEffect(() => {
    if (!rel) return setPic(null);
    let gone = false;
    api()
      .read_file(rel, asset)
      .then((b) => !gone && setPic({ rel, url: URL.createObjectURL(new Blob([b])) }))
      .catch(() => undefined);
    return () => {
      gone = true;
    };
  }, [asset, rel, tick]);
  const url = pic?.url;
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url]);
  return pic && pic.rel === rel ? pic.url : null;
}

const NO_SHEETS: PickSheet[] = [];

/**
 * The drawings to pick from (D74) as the page shows them: each one's picture as soon as it is there, and once it is
 * finished the picture again (one that was cut off is drawn anew in its place) with what its concept.json says is wrong.
 */
function useShots(asset: string, sheets: PickSheet[]): Shot[] {
  const [got, setGot] = useState<Record<number, { key: string; src: string; flaws: string[] }>>({});
  const urls = useRef<string[]>([]);
  useEffect(
    () => () => {
      for (const u of urls.current) URL.revokeObjectURL(u);
    },
    [],
  );
  const keyOf = (s: PickSheet) => `${s.sheet}|${s.done}`;
  const want = sheets.map(keyOf).join("\n");
  useEffect(() => {
    let gone = false;
    for (const s of sheets) {
      const { k, sheet } = s;
      const key = keyOf(s);
      if (!sheet || got[k]?.key === key) continue;
      void (async () => {
        const png = await api().read_file(sheet, asset);
        const doc = s.done ? await api().read_file(sheet.replace(/sheet\.png$/, "concept.json"), asset).catch(() => null) : null;
        if (gone) return;
        const src = URL.createObjectURL(new Blob([png], { type: "image/png" }));
        urls.current.push(src);
        const flaws = doc ? pickLines(JSON.parse(new TextDecoder().decode(doc)) as ConceptJson) : [];
        setGot((m) => ({ ...m, [k]: { key, src, flaws } }));
      })().catch(() => undefined);
    }
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, want]);
  return sheets.map(({ k, sheet, done, usable, tried }) => ({ k, tried, src: sheet ? (got[k]?.src ?? null) : null, done, usable, flaws: got[k]?.flaws ?? [] }));
}

/**
 * The AI edit sessions on this asset (D36), each with its newest look as a URL: read on mount (a session may have been
 * open before this screen, or before the app), then kept by edit-event. A save or a close drops the row; a save also
 * reads the versions again, so the saved version stands where the row was.
 */
function useEditing(asset: string, listen: ReturnType<typeof useShell>["listen"], saved: () => void) {
  const [sessions, setSessions] = useState<EditSession[]>([]);
  const [pics, setPics] = useState<Record<string, { rel: string; url: string }>>({});
  const [stopping, setStopping] = useState<Record<string, boolean>>({});
  const savedRef = useRef(saved);
  savedRef.current = saved;
  useEffect(() => {
    let gone = false;
    // sessions that saved or closed while the first list was on its way: a late list must not put their rows back
    const ended = new Set<string>();
    setSessions([]);
    api()
      .edit_list()
      .then(
        (l) =>
          !gone &&
          setSessions((now) => [
            ...now.filter((s) => !l.some((x) => x.session === s.session)),
            ...l.filter((s) => samePath(s.asset, asset) && !ended.has(s.session)),
          ]),
      )
      .catch(() => undefined);
    const stop = listen((e) => {
      if (e.channel !== "edit-event" || !samePath(e.event.asset, asset)) return;
      const ev = e.event;
      if (ev.state === "saved" || ev.state === "closed") {
        ended.add(ev.session);
        setSessions((l) => l.filter((s) => s.session !== ev.session));
        if (ev.state === "saved") savedRef.current();
        return;
      }
      setSessions((l) => {
        const { state: _s, n: _n, ...s } = ev;
        const at = l.findIndex((x) => x.session === s.session);
        return at < 0 ? [...l, s] : l.map((x, i) => (i === at ? { ...x, ...s } : x));
      });
    });
    return () => {
      gone = true;
      stop();
    };
  }, [asset, listen]);
  // each session's newest look, read when it changes; the old one stays up until the new one is here
  const want = sessions.map((s) => `${s.session}\n${s.picture ?? ""}`).join("|");
  useEffect(() => {
    let gone = false;
    for (const s of sessions) {
      if (!s.picture || pics[s.session]?.rel === s.picture) continue;
      const rel = s.picture;
      api()
        .read_file(rel, asset)
        .then((b) => {
          if (gone) return;
          const url = URL.createObjectURL(new Blob([b], { type: "image/png" }));
          setPics((p) => {
            if (p[s.session]) URL.revokeObjectURL(p[s.session]!.url);
            return { ...p, [s.session]: { rel, url } };
          });
        })
        .catch(() => undefined);
    }
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asset, want]);
  const stopSession = useCallback(async (id: string) => {
    setStopping((m) => ({ ...m, [id]: true }));
    try {
      await api().edit_close(id);
      setSessions((l) => l.filter((s) => s.session !== id));
      return null;
    } catch (e) {
      return String((e as Error)?.message ?? e);
    } finally {
      setStopping((m) => ({ ...m, [id]: false }));
    }
  }, []);
  return sessions.map((s) => ({ session: s, picture: pics[s.session]?.url ?? null, stopping: !!stopping[s.session], stop: () => stopSession(s.session) }));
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
  const [view, setView] = useState<InsideView>("skin");
  // an unsent note is kept per asset while the app is open (D30)
  const [draft, setDraft] = useNote(asset);
  const { note, pins } = draft;
  // a texture size picked for the next version: dropped once that make starts, or another version is shown
  const [pick, setPick] = useState<{ n: number; size: number } | null>(null);
  const [stopping, setStopping] = useState(false);
  const [items, setItems] = useState<CheckItem[]>([]);
  const [roblox, setRoblox] = useState<string | undefined>();
  const [sbox, setSbox] = useState<string | undefined>();
  const [detail, setDetail] = useState<RunDetail | null>(null);
  // the version a redraw stops: the screen goes on to the one made in its place as soon as that starts
  const [redrawing, setRedrawing] = useState<number | null>(null);
  // the last thing said while drawing four (D74): when it changes, a drawing was finished or the next was begun
  const drawn = useRef("");
  const editing = useEditing(asset, shell.listen, useCallback(() => setRev((r) => r + 1), []));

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
          const n = ev.n ?? shell.making.n;
          if (n === shell.making.n) setDetail((d) => heard(d, { ...ev, n }));
          const at = `${ev.what}|${ev.image}`;
          if (shell.making.draws && drawn.current !== at) {
            drawn.current = at;
            setRev((r) => r + 1);
          }
          return;
        }
        if (ev.kind !== "log" && ev.n != null) setRev((r) => r + 1);
      }),
    [shell, asset],
  );

  // its real height (D31): the same for every version. An event brings the newest, and the files' sizes are read again
  const [height, setHeight] = useState<Height | null>(null);
  useEffect(() => {
    let heardIt = false;
    const stop = shell.listen((e) => {
      if (e.channel !== "height-event" || !samePath(e.event.asset, asset)) return;
      heardIt = true;
      setHeight(e.event.height);
      setRev((r) => r + 1);
    });
    a.read_height(asset)
      .then((h) => !heardIt && setHeight(h))
      .catch(() => undefined);
    return stop;
  }, [a, shell.listen, asset]);

  // a height on its way to the core: a game file button pressed meanwhile waits for it
  const saving = useRef<Promise<boolean> | null>(null);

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
  const lost = useRef<MakeMessage | null>(null);
  const unread = (n: number) => shell.say((lost.current = { kind: "refused", text: `The inside parts of Version ${n} could not be shown` }));
  const beforeInside = useInside(asset, beforeV, view !== "skin", unread);
  const nowInside = useInside(asset, nowV, view !== "skin", unread);
  // true of these versions while their insides are asked for: Skin, another version or another screen takes the line away
  const { unsay } = shell;
  useEffect(
    () => () => {
      if (lost.current) unsay(lost.current);
      lost.current = null;
    },
    [unsay, asset, before, now, view === "skin"],
  );
  const opens = [beforeV, nowV].some((v) => v?.model && v.inside);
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
  const photo = usePicture(asset, photoRel);

  // the warn and FAIL lines, for the checks under the right picture; and what Roblox needs by hand, once its files exist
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
  // an edited version's files have no make time: they are there once the core says they stand (D52)
  const engineAt = nowV?.engine_files_at ?? (nowV?.files?.state === "right" ? "written" : null);

  // a finished version with no game files and nothing writing them (an edit saved before they were written by themselves,
  // D52), or a rigged one without its s&box files (D67), gets them once, when it is shown; a failure is said by the core
  const firstAsked = useRef(new Set<string>());
  const nowDone = nowV?.state === "done";
  const nowAsks = asksForFiles(nowV?.files, !!nowOut?.export.some((e) => e.files > 0));
  useEffect(() => {
    if (now == null || !nowDone || !nowAsks || !nowOut) return;
    const key = `${asset}#${now}`;
    if (firstAsked.current.has(key)) return;
    firstAsked.current.add(key);
    a.write_files(asset, now)
      .catch(() => undefined)
      .finally(() => setRev((r) => r + 1));
  }, [a, asset, now, nowDone, nowAsks, nowOut]);
  useEffect(() => {
    setRoblox(undefined);
    setSbox(undefined);
    if (!nowDir || !stem || !engineAt) return;
    const manifest = (e: Engine) => a.read_file(`${nowDir}/export/${stem}/${e}/manifest.json`, asset).then((b) => JSON.parse(new TextDecoder().decode(b)));
    manifest("roblox").then((m) => setRoblox(robloxNote(m))).catch(() => undefined);
    manifest("sbox").then((m) => setSbox(sboxNote(m))).catch(() => undefined);
  }, [a, asset, nowDir, stem, engineAt]);

  // the step line and its bar: only while this asset's make runs
  const mk = shell.making && samePath(shell.making.asset, asset) ? shell.making : null;
  const line = mk && stepLine(mk.steps, mk.note);
  useEffect(() => {
    if (mk?.n == null) setStopping(false);
    setDetail((d) => (d && d.n === mk?.n ? d : null));
    // what was said before this screen opened: the running step may say nothing new for many minutes
    let gone = false;
    if (mk)
      a.making()
        .then((m) => {
          if (gone || !m || m.n !== mk.n || !samePath(m.asset, asset)) return;
          setDetail((d) => d ?? m.detail);
          if (m.stopping) setStopping(true);
        })
        .catch(() => undefined);
    return () => {
      gone = true;
      setStopping(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, asset, mk?.n]);
  // a make is gone seconds after Stop (the core ends it by force after three): when it is not, say so and give Stop back
  const stoppingN = stopping && mk ? mk.n : null;
  const say = shell.say;
  const notStopped = useRef(false);
  // it is over after all: the message that it is not goes
  useEffect(
    () => () => {
      if (notStopped.current) say(null);
      notStopped.current = false;
    },
    [mk?.n, say],
  );
  useEffect(() => {
    if (stoppingN == null) return;
    const t = setTimeout(() => {
      setStopping(false);
      notStopped.current = true;
      say({ kind: "refused", text: `Version ${stoppingN} has not stopped yet. Press Stop again.` });
    }, STOP_WAIT);
    return () => clearTimeout(t);
  }, [stoppingN, say]);
  const far = mk ? Math.max(mk.done, (detail?.n === mk.n && detail.overall) || 0) : 0;

  // the drawing (D17): shown as soon as there is one. A progress line names it before the list is read again, and may name
  // it again when a flawed one is drawn a second time; it is read again at most every two seconds.
  const sheetImage = mk && detail?.n === mk.n ? detail.image : null;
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
  const drawingOf = (v: VersionEntry | undefined) => v?.drawing ?? (v && mk?.n === v.n && sheetImage ? `${v.dir}/${sheetImage}` : null);
  // one version alone: what it is made from stands on the left (D30), the drawing or else the model dropped in
  const lone = versions?.length === 1 ? nowV : undefined;
  const nowSheet = usePicture(asset, drawingOf(nowV), mk?.n === now ? sheetTick : 0);
  const beforeSheet = usePicture(asset, beforeV?.model ? null : drawingOf(beforeV));
  // its drawings wait for a pick, or are being drawn for one (D74): they stand where the model will be. So they do again when
  // the build of the picked one was stopped or failed (app/core/src/draws.rs, `open`)
  const tried = nowV?.drawings?.picked != null;
  const picking = !!nowV?.drawings && nowV.state !== "done" && !(tried && nowV.state === "running");
  const shots = useShots(asset, picking ? (nowV.sheets ?? NO_SHEETS) : NO_SHEETS);
  const sourceGlb = useModel(asset, lone?.source && !lone.drawing ? { rel: lone.source, bytes: 0, modified: null, outline: [] } : null);

  const go = useCallback((b: number | null, n: number | null) => shell.go(assetHash(asset, b, n), true), [shell, asset]);

  // the redraw has started: show it, with the one it replaces beside it
  useEffect(() => {
    if (redrawing == null || !mk || mk.n <= redrawing) return;
    setRedrawing(null);
    go(redrawing, mk.n);
  }, [redrawing, mk, go]);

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

  const here = shell.waiting.filter((w) => samePath(w.asset, asset));
  /** A make of this asset was asked for: show it when it started; when it waits, the bar below says so. */
  const asked = (r: Asked, from: number | null) => {
    if (r.n != null) go(from !== r.n ? from : before, r.n); // the same number: its note is read into the version shown
    setRev((k) => k + 1);
  };
  const troubleOf = (v: VersionEntry | undefined, under = false) =>
    v?.trouble && (
      <Trouble
        key={v.n}
        trouble={v.trouble}
        stopped={v.state === "stopped"}
        under={under}
        inLine={here.some((w) => w.again === v.n)}
        onGetClaude={a.open_claude_page}
        onAgain={() => attempt(shell.say, async () => {
          const r = await a.try_again(asset, v.n);
          asked(r, r.n === v.n ? v.n : besideRetry(versions, before, v.n));
        })}
      />
    );
  const redraw =
    mk && now === mk.n && canRedraw(mk.step)
      ? {
          ready: !!note.trim(),
          busy: redrawing === mk.n,
          onRedraw: async () => {
            setRedrawing(mk.n);
            try {
              const r = await a.make_version(asset, note.trim(), pins, { from: mk.n, size: picked, instead: true });
              notes.sent(asset, draft);
              setPick(null);
              if (r.n != null) {
                setRedrawing(null);
                asked(r, mk.n);
              }
            } catch (e) {
              setRedrawing(null);
              shell.say({ kind: "refused", text: String((e as Error)?.message ?? e) });
            }
          },
        }
      : undefined;

  /** What a version's tile holds: its model; else what is happening, what went wrong, or its drawing. */
  const side = (role: "before" | "now", v: VersionEntry | undefined, glb: ArrayBuffer | null, sheet: string | null): TwinSide => {
    if (!v) return { role, label: "No earlier version", bare: true, glb: null, empty: versions.length > 1 ? "Press Before on a version to compare" : "Only one version so far" };
    const base: TwinSide = { role, label: `Version ${v.n}`, ...tileState(v), glb, empty: v.model ? "loading" : "No model in this version" };
    if (v.model) return { ...base, under: troubleOf(v, true) };
    if (mk?.n === v.n) {
      const shown = lone ? null : sheet;
      return { ...base, caption: shown && SHEET_VIEWS, content: <MakingTile {...saying(mk, detail)} label={doingWords(mk)} note={mk.phase === "agent" ? v.note : null} sheet={shown} redraw={lone ? undefined : redraw} /> };
    }
    // a stopped one's drawing is worth a look beside the next one's; a failed one says what to do in the middle
    if (v.state === "stopped" && sheet && !lone) return { ...base, content: <Drawing src={sheet} />, caption: SHEET_VIEWS, under: troubleOf(v, true) };
    return { ...base, content: troubleOf(v) };
  };
  const madeFrom = (): TwinSide | null => {
    if (!lone) return null;
    const left = { role: "before" as const, bare: true };
    const draws = !!lone.drawing || !!nowSheet || (mk?.n === lone.n && mk.steps.includes("concept"));
    if (draws)
      return {
        ...left,
        label: "The drawing it is made from",
        glb: null,
        empty: "The drawing shows here once it is drawn",
        caption: nowSheet && SHEET_VIEWS,
        content: nowSheet ? <Drawing src={nowSheet} /> : undefined,
        action: redraw && <Redraw {...redraw} />,
      };
    return lone.source ? { ...left, label: "The model it is made from", glb: sourceGlb, empty: "loading" } : null;
  };

  const nowSide: TwinSide = {
    ...side("now", nowV, nowGlb, nowSheet),
    inside: nowInside,
    foot: <Checks key={now} checks={nowChecks} state={nowV?.state ?? null} items={items} />,
  };

  const backTo = goBackTo(beforeV, nowV);
  const beforeSide: TwinSide = madeFrom() ?? {
    ...side("before", beforeV, beforeGlb, beforeSheet),
    inside: beforeInside,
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

  /** The drawings, where the model will be. What is drawn now is this version's own run, never its build. */
  const pickOne = () => {
    if (!nowV) return null;
    const { n } = nowV;
    const mine = here.filter((w) => w.again === n);
    const press = (work: () => Promise<Asked | void>) => () =>
      attempt(shell.say, async () => {
        await work();
        setRev((r) => r + 1);
      });
    const waits = nowV.state === "waiting_for_pick";
    const inLine = mine.find((w) => w.pick != null)?.pick ?? null;
    return (
      <PickDrawing
        shots={shots}
        drawing={mk?.n === n}
        picked={inLine}
        onPick={(k) => press(() => a.pick_drawing(asset, n, k))()}
        onMore={(waits || tried) && inLine == null ? press(() => a.draw_more(asset, n)) : undefined}
        onStop={waits ? press(() => a.stop_picking(asset, n)) : undefined}
        moreInLine={mine.some((w) => w.draws)}
        trouble={inLine == null ? troubleOf(nowV, true) : null}
      />
    );
  };

  return (
    <main className="asc" aria-label="Light table" data-picking={picking || undefined}>
      <div className="asc-body">
        <div className="asc-left">
        <HeightLine
          height={height}
          n={now}
          files={nowV?.files ?? null}
          making={!!mk && mk.n === now}
          onSet={(m) => {
            const p = a
              .set_height(asset, m)
              .then(
                (h) => {
                  setHeight(h);
                  setRev((r) => r + 1);
                  return true;
                },
                (e) => {
                  shell.say({ kind: "refused", text: String(e?.message ?? e) });
                  return false;
                },
              )
              .finally(() => {
                if (saving.current === p) saving.current = null;
              });
            return (saving.current = p);
          }}
          onWrite={() => now != null && a.write_files(asset, now).catch(() => undefined).then(() => setRev((r) => r + 1))}
          onTypingChange={shell.setTyping}
        />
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
          picked={Object.fromEntries(here.flatMap((w) => (w.pick != null && w.again != null ? [[w.again, w.pick]] : [])))}
          editing={editing.map((e) => ({
            ...e,
            onStop: () =>
              e.stop().then((err) => {
                shell.say(err ? { kind: "refused", text: err } : null);
              }),
          }))}
        />
        </div>
        <div className="asc-main" data-running={(mk && line) ? true : undefined} data-picking={picking || undefined}>
          {mk && line && (
            <StepLine n={mk.n} steps={line.labels} done={stepsDone(line.groupOf, mk)} value={far} long={mk.long} waiting={shell.waiting.some((w) => !w.held)} state={stopping ? "stopping" : "running"} onStop={() => {
              setStopping(true);
              shell.say(null);
              a.stop_make().catch((e) => {
                setStopping(false);
                shell.say({ kind: "refused", text: String(e?.message ?? e) });
              });
            }} />
          )}
          {picking ? (
            pickOne()
          ) : (
            <>
              <TwinView
                before={beforeSide}
                now={nowSide}
                light={light}
                turn={turn}
                shade={{ look, wire, normals }}
                view={view}
                onNoInside={(side) => unread((side === "now" ? now : before)!)}
              />
              {nowV && <ChangeLine key={`${before}-${now}`} change={changeBetween(beforeV, nowV)} />}
              <ViewControls light={light} turn={turn} onLightChange={setLight} onTurnChange={setTurn} look={look} onLookChange={setLook} wire={wire} normals={normals} onWireChange={setWire} onNormalsChange={setNormals} inside={opens ? { value: view, onChange: setView } : undefined} />
            </>
          )}
        </div>
      </div>
      {now != null && (!picking || tried) && (
        <DecisionBar
          now={now}
          // a note being read is a make going on; one nobody can read has not started
          nowState={nowV?.state === "waiting_for_agent" && !nowV.trouble ? "running" : (nowV?.state ?? null)}
          nowAccepted={!!nowV?.accepted}
          next={nextNumber(versions, here.filter((w) => !w.held && !w.reads && w.pick == null && !w.draws).length)}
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
              const r = await a.make_version(asset, text || null, ps, { from: now, size: px });
              notes.sent(asset, draft);
              setPick(null);
              asked(r, now);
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
          ahead={shell.waiting.filter((w) => !w.held).map(waitingName)}
          sent={here.map(waitingWords)}
          set={shell.setName ? { name: shell.setName, standing: versions.reduce<number | null>((m, v) => (v.accepted ? Math.max(m ?? 0, v.n) : m), null) } : null}
          files={
            nowOut?.export.some((e) => e.files > 0)
              ? {
                  n: now,
                  engines: nowOut.export.filter((e) => e.files > 0).map((e) => e.engine as Engine),
                  at: engineAt,
                  after: { roblox, sbox },
                  onOpen: async (e) => {
                    shell.say(null);
                    const open = () =>
                      a.open_files(asset, now, e).catch((x) => {
                        shell.say({ kind: "refused", text: String(x?.message ?? x) });
                        return null;
                      });
                    // a height was typed and left by this very press; when it cannot be saved, that is said, and nothing opens
                    if (saving.current && !(await saving.current)) return null;
                    // what opens has the asset's height: files with another size are written first (D31). Read now: what is
                    // drawn may be from before that height
                    const l = await a.list_versions(asset).catch(() => null);
                    const files = (l?.find((v) => v.n === now) ?? nowV)?.files;
                    if (files && files.state !== "right") {
                      try {
                        await a.write_files(asset, now);
                      } catch (x) {
                        const still = files.height;
                        shell.say({ kind: "refused", text: String((x as Error)?.message ?? x), action: { label: still ? `Open them at ${heightWords(still)}` : "Open them as they are", onClick: () => {
                          shell.say(null);
                          // said here: the row of buttons answers its own presses only
                          void open().then((r) => {
                            const text = [r && !r.opened && `The files are in ${r.folder}.`, r && e === "roblox" && roblox, r && e === "sbox" && sbox].filter(Boolean).join(" ");
                            if (text) shell.say({ kind: "info", text });
                          });
                        } } });
                        return null;
                      } finally {
                        setRev((r) => r + 1);
                      }
                    }
                    return open();
                  },
                }
              : null
          }
          noFilesWhy={filesWhy(nowV?.files ?? null)}
          onTypingChange={shell.setTyping}
        />
      )}
    </main>
  );
}

/** The line under the bar for a finished version with no game files yet (D52): being written, or the core's words why not. */
function filesWhy(files: FilesSize | null): string | null {
  if (files?.state === "writing" && files.height == null) return "Writing the game files";
  if (files?.state === "failed" && files.height == null) return files.problem;
  return null;
}
