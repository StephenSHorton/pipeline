// The app (docs/design-ui.md, "Screens"): the top bar on every screen, then the Asset screen (the light table) or the
// Set screen (the lineup). Routes: #/asset?asset=<folder>&before=N&now=M and #/set?set=<folder>; an empty hash opens
// the last asset (no home screen in between, D16), and with nothing open the start screen: the Make field alone (D30). #/present?id=<id> is what an agent presents (D58), #/presentations those still kept (D79). Everything is read from the core through src/api/client.ts:
// Tauri invoke in the window, the dev bridge in a browser.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import { listenForDrops, type PickedFile, pickFile, pickFolder } from "../api/files";
import type { AppEvent, HardwareReport, KeptPresentation, KnownSet, Making, ModelView, PendingShow, Presentation, SetPiece, Waiting } from "../api/contract";
import { NEW_ASSET_SIZE } from "../kit/size-picker/sizes";
import { canDraw, type MakeField } from "../kit/start-make/field";
import { StartMake } from "../kit/start-make/StartMake";
import { type MakeMessage, MessageLine, ShowLine } from "../kit/message-line/MessageLine";
import { MakeLine } from "../kit/make-line/MakeLine";
import { HardwareLine } from "../kit/this-mac/HardwareLine";
import { bannerShown } from "../kit/this-mac/mac";
import { TopBar } from "../kit/top-bar/TopBar";
import { presentLine, showLine, statusLine } from "../kit/top-bar/top";
import { stillWaiting } from "../kit/models/models";
import { assetWords, dropKind, SAVE_AS_PNG, shortName, startsWhen, waitingName } from "../kit/words";
import { AssetScreen } from "./AssetScreen";
import { assetHash, backHash, backWords, baseName, leadsToSettings, LINE_NEED, makingStep, modelsRefusal, needsList, offTrail, onTrail, parentDir, presentHash, PRESENTATIONS, type Route, secondsSince, setHash, settingsHash, toOpen, type Trail } from "./logic";
import { useLicenceGate } from "./LicenceGate";
import { PresentationsScreen } from "./PresentationsScreen";
import { PresentScreen } from "./PresentScreen";
import { SetScreen } from "./SetScreen";
import { SettingsScreen } from "./SettingsScreen";
import "./screens.css";

type Listen = (cb: (e: AppEvent) => void) => () => void;

/** What every screen shares: the core's events, the running make, and the typing hold (D19). */
export type Shell = {
  listen: Listen;
  making: Making | null;
  /** The makes that wait in line, in order. */
  waiting: Waiting[];
  setTyping: (t: boolean) => void;
  /** A plain line under the top bar (a refusal, an error). */
  say: (m: MakeMessage | null) => void;
  /** Take that line away, if it is still the one that shows. */
  unsay: (m: MakeMessage) => void;
  go: (hash: string, replace?: boolean) => void;
  /** The open set's name, once it is read. */
  setName: string | null;
};

const ShellContext = createContext<Shell | null>(null);
export const useShell = () => useContext(ShellContext)!;

function go(hash: string, replace = false) {
  if (window.location.hash === hash) return;
  if (replace) window.history.replaceState(null, "", hash);
  else window.history.pushState(null, "", hash);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

export function App({ route }: { route: Route }) {
  const a = api();
  const [making, setMaking] = useState<Making | null>(null);
  const [line, setLine] = useState<Waiting[]>([]);
  const [lineOpen, setLineOpen] = useState(false);
  const [shows, setShows] = useState<PendingShow[]>([]);
  const [presents, setPresents] = useState<Presentation[]>([]);
  // those still kept, opened or not (D79)
  const [kept, setKept] = useState<KeptPresentation[]>([]);
  const [pieces, setPieces] = useState<SetPiece[]>([]);
  const [setName, setSetName] = useState<string | null>(null);
  const [sets, setSets] = useState<KnownSet[]>([]);
  const [msg, setMsg] = useState<MakeMessage | null>(null);
  // the models the last refused make needed, and the list as the core reports it
  const [needed, setNeeded] = useState<string[]>([]);
  const [models, setModels] = useState<ModelView[]>([]);
  // that make's own message, kept true while it shows (modelsRefusal)
  const waits = useRef<MakeMessage | null>(null);
  // "It waits in line" is true only while it does: the message goes when that make leaves the line
  const queued = useRef<{ id: string; message: MakeMessage } | null>(null);
  // the new asset's texture size (D28): back to the default once its make starts
  const [size, setSize] = useState(NEW_ASSET_SIZE);
  // "Draw 4, I'll pick" (D74): off again once its make starts
  const [four, setFour] = useState(false);
  // what is in the Make field, on the start screen and in the top bar: kept until its make starts, so a refused make can
  // be sent again as it is
  const [words, setWords] = useState("");
  const [file, setFile] = useState<PickedFile | null>(null);
  const [dragging, setDragging] = useState(false);
  const sending = useRef(false);
  // nothing is open: the start screen holds the Make field, not the top bar
  const [nothing, setNothing] = useState(false);
  const [, setClock] = useState(0);
  // this Mac's hardware against what a make needs (D32): one line under the top bar until it is closed for these facts
  const [hardware, setHardware] = useState<HardwareReport | null>(null);
  const typing = useRef(false);

  // one subscription to the core's events, fanned out to the screens
  const subs = useRef(new Set<(e: AppEvent) => void>());
  const listen = useCallback<Listen>((cb) => {
    subs.current.add(cb);
    return () => subs.current.delete(cb);
  }, []);

  // the set a make goes into: the open asset's or the open set; Settings and a presentation keep the one open before them
  const lastSet = useRef<string | null>(null);
  const here = route.kind === "asset" ? parentDir(route.asset) : route.kind === "set" ? route.set : null;
  if (here) lastSet.current = here;
  const set = here ?? (route.kind === "settings" || route.kind === "present" || route.kind === "presentations" ? lastSet.current : null);
  // where Settings or a presentation was opened from: closing it goes back there (the window has no back button)
  const trail = useRef<Trail>([]);
  trail.current = onTrail(trail.current, route.kind, window.location.hash);

  const refreshMaking = useCallback(() => a.making().then(setMaking).catch(() => undefined), [a]);
  const refreshShows = useCallback(() => a.pending_show().then(setShows).catch(() => undefined), [a]);
  const refreshSet = useCallback(() => {
    if (!set) return;
    a.list_set(set).then(setPieces).catch(() => setPieces([]));
    a.read_set(set).then((s) => setSetName(s.name)).catch(() => setSetName(baseName(set)));
  }, [a, set]);

  const open = useCallback((s: PendingShow) => {
    go(assetHash(s.asset, s.before, s.now));
    // gone already (React mounts twice in development): nothing left to dismiss
    void a.dismiss_show(s.id).catch(() => undefined).then(refreshShows);
  }, [a, refreshShows]);

  const refreshKept = useCallback(() => a.list_presentations().then(setKept).catch(() => undefined), [a]);
  const refreshPresents = useCallback(() => {
    void refreshKept();
    return a.pending_presentations().then(setPresents).catch(() => undefined);
  }, [a, refreshKept]);
  /** Another round in the place of the one on screen: no step on the way back. */
  const openRound = (id: string) => {
    trail.current = offTrail(trail.current, onScreen);
    go(presentHash(id), true);
  };
  const openPresent = useCallback((p: Presentation) => {
    // in the place of the one it replaces; over any other, which stays a step on the way back
    trail.current = offTrail(trail.current, p.replaces);
    go(presentHash(p.id), p.replaces != null && window.location.hash === presentHash(p.replaces));
  }, []);
  // it waits no more once it is on screen: one that another came over before it was drawn still waits
  const onScreen = route.kind === "present" ? route.id : null;
  useEffect(() => {
    if (onScreen) void a.dismiss_presentation(onScreen).catch(() => undefined).then(refreshPresents);
  }, [a, onScreen, refreshPresents]);

  // a show that is not held came forward: open it at once (D19); a held one waits in the top bar
  const take = useCallback((list: PendingShow[]) => {
    const forward = list.filter((s) => !s.held);
    const last = forward[forward.length - 1];
    if (last) open(last);
    for (const s of forward.slice(0, -1)) void a.dismiss_show(s.id);
  }, [a, open]);

  const refreshHardware = useCallback(() => a.read_hardware().then(setHardware, () => undefined), [a]);

  useEffect(() => {
    void refreshMaking();
    void refreshHardware();
    void refreshKept();
    a.waiting_makes().then(setLine).catch(() => undefined);
    a.pending_show().then((l) => {
      setShows(l);
      take(l);
    }).catch(() => undefined);
    a.pending_presentations().then((l) => {
      setPresents(l);
      const p = toOpen(l);
      if (p) openPresent(p);
    }).catch(() => undefined);
    const stop = a.listen((e) => {
      if (e.channel === "show") {
        if (e.event.held) void refreshShows();
        else take([e.event]);
      } else if (e.channel === "present") {
        // also when it is held: it may have taken the place of one that waits
        void refreshPresents();
        const p = toOpen([e.event]);
        if (p) openPresent(p);
      } else if (e.channel === "presentation-event") {
        if (e.event.what === "talk") void refreshKept();
      } else if (e.channel === "line-event") {
        setLine(e.event);
        void refreshMaking();
      } else if (e.channel === "model-event") {
        // only the end of an install changes what a make waits on, and what this Mac still needs room for
        if (e.event.state !== "downloading" && e.event.state !== "checking") {
          void refreshModels();
          void refreshHardware();
        }
      } else {
        // a step's own progress (detail) comes many times a second: it changes nothing the shell shows
        const kind = e.channel === "run-event" ? e.event.kind : null;
        if (e.channel === "version-event" || (kind && kind !== "log" && kind !== "detail")) void refreshMaking();
        if (e.channel === "version-event" || kind === "finished") refreshSet();
      }
      for (const s of subs.current) s(e);
    });
    return stop;
  }, [a, refreshMaking, refreshShows, refreshSet, take, refreshHardware, refreshPresents, refreshKept, openPresent]);

  useEffect(refreshSet, [refreshSet]);
  // the set menu's list: here before it is opened, and read again each time it is
  const refreshSets = useCallback(() => {
    void a.list_sets().then(setSets).catch(() => undefined);
    void refreshKept();
  }, [a, refreshKept]);
  useEffect(refreshSets, [refreshSets, set]);

  const refreshModels = useCallback(() => a.list_models().then(setModels).catch(() => undefined), [a]);
  // the list is only needed while a refused make waits on it ("Models ready")
  useEffect(() => {
    if (needed.length) void refreshModels();
  }, [needed, refreshModels]);
  const waiting = needed.length && models.length ? stillWaiting(models, needed).length : needed.length;

  // the status line's clock
  useEffect(() => {
    if (!making) return;
    const t = setInterval(() => setClock((c) => c + 1), 1000);
    return () => clearInterval(t);
  }, [making]);

  useEffect(() => {
    const q = queued.current;
    if (!q || line.some((w) => w.id === q.id)) return;
    queued.current = null;
    setMsg((m) => (m === q.message ? null : m));
  }, [line]);

  const setTyping = useCallback((t: boolean) => {
    if (typing.current === t) return;
    typing.current = t;
    void a.set_typing(t);
  }, [a]);

  // a licence that changed or came new while the app is open: the agreements screen is back in front, and says it all (D29)
  const { check: licences, front: behind } = useLicenceGate();
  const checkLicences = useCallback(
    () =>
      licences().then((due) => {
        if (due) setMsg(null);
      }),
    [licences],
  );
  const say = useCallback(
    (m: MakeMessage | null) => {
      setMsg(m && leadsToSettings(m.text) ? { ...m, action: { label: "Open Settings", onClick: () => go(settingsHash()) } } : m);
      if (m?.kind === "refused") void checkLicences();
    },
    [checkLicences],
  );
  const unsay = useCallback((m: MakeMessage) => setMsg((c) => (c === m ? null : c)), []);
  const onModelsChange = useCallback(
    (l: ModelView[]) => {
      setModels(l);
      if (l.some((m) => !m.accept_valid)) void checkLicences();
    },
    [checkLicences],
  );

  const shell = useMemo<Shell>(() => ({ listen, making, waiting: line, setTyping, say, unsay, go, setName }), [listen, making, line, setTyping, say, unsay, setName]);

  /** Make from what the field holds: a picked or dropped file, else the words. */
  const make = async () => {
    const what = file ? file.path : words.trim();
    if (!what || sending.current) return;
    setMsg(null);
    sending.current = true;
    try {
      const r = await a.start_make_from_file(what, set, size, four && canDraw({ file }));
      if (!r.ok) {
        const text = r.message ?? "Pipeline could not start that make";
        if (!r.needs.length) return say({ kind: "refused", text });
        // one line naming the models, with the way to them
        const m: MakeMessage = { kind: "refused", text, action: { label: "Open Settings", onClick: () => go(settingsHash(r.needs)) } };
        waits.current = m;
        setNeeded(r.needs);
        setMsg(m);
        void checkLicences();
        return;
      }
      setNeeded([]);
      setSize(NEW_ASSET_SIZE);
      setFour(false);
      if (file) setFile((cur) => (cur === file ? null : cur));
      else setWords((cur) => (cur.trim() === what ? "" : cur));
      if (r.asset) go(assetHash(r.asset, null, r.n));
      else if (r.waits) {
        // it starts later, and this screen stays: the person may be in the middle of something here
        const now = await a.waiting_makes().catch(() => line);
        const at = now.findIndex((w) => w.id === r.waits);
        if (at < 0) return; // its turn came already
        const ahead = now.slice(0, at).filter((w) => !w.held).map(waitingName);
        const message: MakeMessage = { kind: "info", text: `“${shortName(file ? file.name : what)}” waits in line. ${startsWhen(making ? assetWords(making.name) : null, ahead)}` };
        queued.current = { id: r.waits, message };
        setLine(now);
        setMsg(message);
      }
    } catch (e) {
      say({ kind: "refused", text: String((e as Error).message ?? e) });
    } finally {
      sending.current = false;
    }
  };
  const makeNow = useRef(make);
  makeNow.current = make;

  /** A picked or dropped file goes in the field and waits there for Make; a picture Pipeline cannot read does not. */
  const hold = useCallback((f: PickedFile) => {
    if (dropKind(f.name) === "other-picture") return setMsg({ kind: "refused", text: `${f.name}: ${SAVE_AS_PNG}` });
    setMsg(null);
    setFile(f);
  }, []);
  const refuse = useCallback((e: unknown) => setMsg({ kind: "refused", text: String((e as Error)?.message ?? e) }), []);

  // a file dropped anywhere on the window; nothing gets in while the agreements are in front (D29)
  useEffect(() => {
    if (behind) return setDragging(false);
    return listenForDrops({
      over: setDragging,
      drop: (l) => {
        hold(l[0]!);
        if (l.length > 1) setMsg({ kind: "info", text: `One file makes one asset: ${l[0]!.name} is in the field` });
      },
      failed: refuse,
    });
  }, [behind, hold, refuse]);

  /** Open a set: one from the menu, or a folder the person picks. The core remembers it as the one opened last. */
  const openSet = async (path?: string) => {
    setMsg(null);
    try {
      const p = path ?? (await pickFolder("Open a set"));
      if (!p) return;
      const s = await a.open_set(p);
      go(s.asset ? assetHash(s.asset) : setHash(s.path));
    } catch (e) {
      refuse(e);
    }
  };
  const newSet = async () => {
    setMsg(null);
    try {
      go(setHash((await a.create_set()).path));
    } catch (e) {
      refuse(e);
    }
  };

  // every model the refused make needed is ready now: say so, with Make again (the field still holds the input)
  const allReady = needed.length > 0 && models.length > 0 && waiting === 0;
  useEffect(() => {
    if (!allReady) return;
    setNeeded([]);
    setMsg({
      kind: "info",
      text: "Models ready",
      action: file || words.trim() ? { label: "Make again", onClick: () => void makeNow.current() } : undefined,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [allReady]);

  const status = making
    ? {
        name: assetWords(making.name),
        line: statusLine(making.name, making.n, makingStep(making), secondsSince(making.started)),
        onOpen: () => go(assetHash(making.asset, null, making.n)),
      }
    : null;
  const unseen = presents.filter((p) => p.id !== onScreen);
  const needs = needsList(pieces, shows, line, unseen);
  // the refusal stays true as models get ready, and needs no "Open Settings" there
  const shown: MakeMessage | null =
    msg && msg === waits.current && needed.length > 0
      ? { kind: "refused", text: modelsRefusal(msg.text, waiting, needed.length), action: route.kind === "settings" ? undefined : msg.action }
      : msg;
  const field: MakeField = {
    words,
    onWordsChange: setWords,
    file,
    onRemoveFile: () => setFile(null),
    onPick: () => pickFile().then((f) => f && hold(f), refuse),
    dragging,
    size,
    onSizeChange: setSize,
    four,
    onFourChange: setFour,
    onMake: make,
  };
  const past = kept.length > 0 ? () => go(PRESENTATIONS) : undefined;
  const starting = route.kind === "home" && nothing;
  // the newest that waits, a show or a presentation; the others are in Needs you
  const heldShow = [...shows].reverse().find((s) => s.held);
  const heldPresent = [...unseen].reverse().find((p) => p.held);
  const held =
    heldPresent && (heldShow?.at ?? "") <= heldPresent.at
      ? { text: presentLine(heldPresent), open: () => openPresent(heldPresent), drop: () => a.dismiss_presentation(heldPresent.id).then(refreshPresents) }
      : heldShow && { text: showLine(heldShow), open: () => open(heldShow), drop: () => a.dismiss_show(heldShow.id).then(refreshShows) };

  return (
    <ShellContext.Provider value={shell}>
      <div className="app" tabIndex={-1}>
        <div className="app-top">
          <TopBar
            set={set ? { name: setName ?? baseName(set), path: set, sets, onGo: openSet, onNew: newSet, onFolder: () => openSet(), onPresentations: past, onOpening: refreshSets } : null}
            assetTitle={route.kind === "asset" ? baseName(route.asset) : undefined}
            assetName={route.kind === "asset" ? assetWords(baseName(route.asset)) : route.kind === "settings" ? "Settings" : route.kind === "present" ? "Presentation" : route.kind === "presentations" ? "Presentations" : null}
            make={starting ? null : field}
            status={status}
            line={
              <MakeLine
                waiting={line}
                open={lineOpen}
                onOpenChange={setLineOpen}
                onRemove={(id) => a.remove_waiting(id).catch(refuse)}
                onStart={(id) => a.start_waiting(id).catch(refuse)}
                onGo={(w) => {
                  setLineOpen(false);
                  go(assetHash(w.asset!, null, w.from));
                }}
              />
            }
            needs={needs}
            onNeed={(id) => {
              // once the menu has closed and given the keyboard back
              if (id === LINE_NEED) return void setTimeout(() => setLineOpen(true), 0);
              const n = needs.find((x) => x.id === id);
              if (!n) return;
              const s = id.startsWith("show:") ? shows.find((x) => `show:${x.id}` === id) : null;
              const p = presents.find((x) => `present:${x.id}` === id);
              if (p) openPresent(p);
              else if (s) open(s);
              else go(assetHash(n.asset, n.before, n.now));
            }}
            onSettings={() => go(route.kind === "settings" ? backHash(trail.current) : settingsHash(needed))}
            settingsOpen={route.kind === "settings"}
          />
          {/* this Mac first: it is about every make, and stands on the start screen too, where a new person lands */}
          {hardware && bannerShown(hardware) && (
            <HardwareLine
              report={hardware}
              onMore={route.kind === "settings" ? null : () => go(settingsHash(needed))}
              onClose={() => {
                setHardware({ ...hardware, dismissed: true });
                void a.dismiss_hardware(hardware.key).then(setHardware, refuse);
              }}
            />
          )}
          {/* the start screen says its own answers, under its field */}
          {held && <ShowLine text={held.text} onShowMe={held.open} onDismiss={() => void held.drop()} />}
          {shown && !starting && <MessageLine message={shown} onClose={() => setMsg(null)} />}
        </div>
        {route.kind === "asset" && <AssetScreen key={route.asset} asset={route.asset} before={route.before} now={route.now} />}
        {route.kind === "set" && <SetScreen key={route.set} set={route.set} />}
        {route.kind === "present" && <PresentScreen key={route.id} id={route.id} back={backWords(trail.current)} onBack={() => go(backHash(trail.current))} onRound={openRound} />}
        {route.kind === "presentations" && <PresentationsScreen list={kept} back={backWords(trail.current)} onBack={() => go(backHash(trail.current))} onOpen={(id) => go(presentHash(id))} />}
        {route.kind === "settings" && (
          <SettingsScreen
            api={a}
            listen={listen}
            need={route.need}
            model={route.model}
            onSelect={(id) => go(settingsHash(route.need, id), true)}
            onModelsChange={onModelsChange}
          />
        )}
        {route.kind === "home" && <Home nothing={nothing} onNothing={setNothing} field={field} message={shown} onOpenSet={() => openSet()} onPresentations={past} />}
      </div>
    </ShellContext.Provider>
  );
}

type HomeProps = { nothing: boolean; onNothing: (b: boolean) => void; field: MakeField; message: MakeMessage | null; onOpenSet: () => unknown; onPresentations?: () => void };

/** An empty hash opens the last asset, or its set when the asset is gone; with nothing open, the start screen. */
function Home({ nothing, onNothing, field, message, onOpenSet, onPresentations }: HomeProps) {
  const a = api();
  useEffect(() => {
    // a show request at launch (`pipeline show` with the app closed) may open an asset first: then stay there
    const start = location.hash;
    a.last_place()
      .then((p) => {
        if (location.hash !== start) return;
        onNothing(!p.asset && !p.set);
        if (p.asset) go(assetHash(p.asset), true);
        else if (p.set) go(setHash(p.set), true);
      })
      .catch(() => onNothing(true));
  }, [a, onNothing]);
  // the field is the one thing here to do: the keyboard starts in it, unless it is somewhere already
  useEffect(() => {
    const at = document.activeElement;
    if (nothing && (!at || at === document.body || at.matches(".app"))) document.querySelector<HTMLElement>(".stm-words")?.focus();
  }, [nothing]);
  if (!nothing) return <main className="app-empty" aria-busy="true" />;
  return <StartMake field={field} message={message} onOpenSet={onOpenSet} onPresentations={onPresentations} />;
}
