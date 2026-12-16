// The app (docs/design-ui.md, "Screens"): the top bar on every screen, then the Asset screen (the light table) or the
// Set screen (the lineup). Routes: #/asset?asset=<folder>&before=N&now=M and #/set?set=<folder>; an empty hash opens
// the last asset (no home screen in between, D16). Everything is read from the core through src/api/client.ts:
// Tauri invoke in the window, the dev bridge in a browser.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, inTauri } from "../api/client";
import type { AppEvent, Making, ModelView, PendingShow, SetPiece } from "../api/contract";
import { Button } from "../kit/button/Button";
import { NEW_ASSET_SIZE } from "../kit/size-picker/sizes";
import { type MakeMessage, TopBar } from "../kit/top-bar/TopBar";
import { statusLine } from "../kit/top-bar/top";
import { stillWaiting } from "../kit/models/models";
import { dropKind, oneAtATime, SAVE_AS_PNG } from "../kit/words";
import { AssetScreen } from "./AssetScreen";
import { assetHash, baseName, leadsToSettings, makingStep, modelsRefusal, needsList, parentDir, type Route, secondsSince, setHash, settingsHash } from "./logic";
import { useLicenceGate } from "./LicenceGate";
import { SetScreen } from "./SetScreen";
import { SettingsScreen } from "./SettingsScreen";
import "./screens.css";

type Listen = (cb: (e: AppEvent) => void) => () => void;

/** What every screen shares: the core's events, the running make, and the typing hold (D19). */
export type Shell = {
  listen: Listen;
  making: Making | null;
  setTyping: (t: boolean) => void;
  /** A plain line in the top bar (a refusal, an error). */
  say: (m: MakeMessage | null) => void;
  go: (hash: string, replace?: boolean) => void;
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
  const [shows, setShows] = useState<PendingShow[]>([]);
  const [pieces, setPieces] = useState<SetPiece[]>([]);
  const [setName, setSetName] = useState<string | null>(null);
  const [msg, setMsg] = useState<MakeMessage | null>(null);
  // the models the last refused make needed, the list as the core reports it, and what that make was sent with
  const [needed, setNeeded] = useState<string[]>([]);
  const [models, setModels] = useState<ModelView[]>([]);
  const lastInput = useRef<string | null>(null);
  // that make's own message, kept true while it shows (modelsRefusal)
  const waits = useRef<MakeMessage | null>(null);
  // the new asset's texture size (D28): back to the default once its make starts
  const [size, setSize] = useState(NEW_ASSET_SIZE);
  const sizeNow = useRef(size);
  sizeNow.current = size;
  const [clearField, setClearField] = useState(0);
  const [, setClock] = useState(0);
  const typing = useRef(false);
  // paths of files dropped on the window (Tauri gives paths; a browser File has none)
  const dropped = useRef(new Map<string, string>());

  // one subscription to the core's events, fanned out to the screens
  const subs = useRef(new Set<(e: AppEvent) => void>());
  const listen = useCallback<Listen>((cb) => {
    subs.current.add(cb);
    return () => subs.current.delete(cb);
  }, []);

  // the set a make goes into: the open asset's or the open set; Settings keeps the one open before it
  const lastSet = useRef<string | null>(null);
  const here = route.kind === "asset" ? parentDir(route.asset) : route.kind === "set" ? route.set : null;
  if (here) lastSet.current = here;
  const set = here ?? (route.kind === "settings" ? lastSet.current : null);
  // where Settings was opened from: closing it goes back there (the window has no back button)
  const cameFrom = useRef("#/");
  if (route.kind !== "settings") cameFrom.current = window.location.hash || "#/";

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

  // a show that is not held came forward: open it at once (D19); a held one waits in the top bar
  const take = useCallback((list: PendingShow[]) => {
    const forward = list.filter((s) => !s.held);
    const last = forward[forward.length - 1];
    if (last) open(last);
    for (const s of forward.slice(0, -1)) void a.dismiss_show(s.id);
  }, [a, open]);

  useEffect(() => {
    void refreshMaking();
    a.pending_show().then((l) => {
      setShows(l);
      take(l);
    }).catch(() => undefined);
    const stop = a.listen((e) => {
      if (e.channel === "show") {
        if (e.event.held) void refreshShows();
        else take([e.event]);
      } else if (e.channel === "model-event") {
        // only the end of an install changes what a make waits on
        if (e.event.state !== "downloading" && e.event.state !== "checking") void refreshModels();
      } else {
        // a step's own progress (detail) comes many times a second: it changes nothing the shell shows
        const kind = e.channel === "run-event" ? e.event.kind : null;
        if (e.channel === "version-event" || (kind !== "log" && kind !== "detail")) void refreshMaking();
        if (e.channel === "version-event" || kind === "finished") refreshSet();
      }
      for (const s of subs.current) s(e);
    });
    return stop;
  }, [a, refreshMaking, refreshShows, refreshSet, take]);

  useEffect(refreshSet, [refreshSet]);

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

  // Tauri: a file dropped on the window comes with its path
  useEffect(() => {
    if (!inTauri()) return;
    let stop: (() => void) | null = null;
    void import("@tauri-apps/api/webview").then(({ getCurrentWebview }) =>
      getCurrentWebview()
        .onDragDropEvent((e) => {
          if (e.payload.type === "drop") for (const p of e.payload.paths) dropped.current.set(baseName(p), p);
        })
        .then((un) => (stop = un)),
    );
    return () => stop?.();
  }, []);

  const setTyping = useCallback((t: boolean) => {
    if (typing.current === t) return;
    typing.current = t;
    void a.set_typing(t);
  }, [a]);

  // a licence that changed or came new while the app is open: the agreements screen is back in front, and says it all (D29)
  const { check: licences } = useLicenceGate();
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
  const onModelsChange = useCallback(
    (l: ModelView[]) => {
      setModels(l);
      if (l.some((m) => !m.accept_valid)) void checkLicences();
    },
    [checkLicences],
  );

  const shell = useMemo<Shell>(() => ({ listen, making, setTyping, say, go }), [listen, making, setTyping, say]);

  /** Send a picture's path, a model's path or words to the core; true once a make started. */
  const startFrom = async (what: string): Promise<boolean> => {
    setMsg(null);
    if (making) {
      setMsg({ kind: "refused", text: oneAtATime(making.name, making.n) });
      return false;
    }
    lastInput.current = what;
    try {
      const r = await a.start_make_from_file(what, set, sizeNow.current);
      if (!r.ok) {
        if (r.needs.length) {
          // one line naming the models, with the way to them; the field keeps what was sent, so Make works again later
          const m: MakeMessage = { kind: "refused", text: r.message ?? "Some models are not ready", action: { label: "Open Settings", onClick: () => go(settingsHash(r.needs)) } };
          waits.current = m;
          setNeeded(r.needs);
          setMsg(m);
          void checkLicences();
        } else setMsg({ kind: "refused", text: r.message ?? "Pipeline could not start that make" });
        return false;
      }
      setNeeded([]);
      setSize(NEW_ASSET_SIZE);
      lastInput.current = null;
      if (r.asset) go(assetHash(r.asset, null, r.n));
      return true;
    } catch (e) {
      setMsg({ kind: "refused", text: String((e as Error).message ?? e) });
      return false;
    }
  };

  const onMakeFile = (f: File): boolean | Promise<boolean> => {
    if (making) {
      setMsg({ kind: "refused", text: oneAtATime(making.name, making.n) });
      return false;
    }
    if (dropKind(f.name) === "other-picture") {
      setMsg({ kind: "refused", text: `${f.name}: ${SAVE_AS_PNG}` });
      return false;
    }
    const path = dropped.current.get(f.name) ?? (f as File & { path?: string }).path;
    if (!path) {
      setMsg({ kind: "refused", text: `${f.name}: drop the file on the window so Pipeline knows where it is` });
      return false;
    }
    return startFrom(path);
  };

  // every model the refused make needed is ready now: say so, with Make again (the field still holds the input)
  const allReady = needed.length > 0 && models.length > 0 && waiting === 0;
  useEffect(() => {
    if (!allReady) return;
    const input = lastInput.current;
    setNeeded([]);
    setMsg({
      kind: "info",
      text: "Models ready",
      action: input
        ? {
            label: "Make again",
            onClick: () =>
              void startFrom(input).then((ok) => {
                if (ok) setClearField((c) => c + 1);
              }),
          }
        : undefined,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [allReady]);

  const status = making
    ? {
        line: statusLine(making.name, making.n, makingStep(making), secondsSince(making.started)),
        onOpen: () => go(assetHash(making.asset, null, making.n)),
      }
    : null;
  const needs = needsList(pieces, shows);
  // the refusal stays true as models get ready, and needs no "Open Settings" there
  const shown: MakeMessage | null =
    msg && msg === waits.current && needed.length > 0
      ? { kind: "refused", text: modelsRefusal(msg.text, waiting, needed.length), action: route.kind === "settings" ? undefined : msg.action }
      : msg;
  const held = [...shows].reverse().find((s) => s.held) ?? null;

  return (
    <ShellContext.Provider value={shell}>
      <div className="app">
        <TopBar
          setName={setName}
          assetName={route.kind === "asset" ? baseName(route.asset) : route.kind === "settings" ? "Settings" : null}
          onOpenSet={set && route.kind !== "set" ? () => go(setHash(set)) : undefined}
          onMakeWords={(w) => startFrom(w)}
          onMakeFile={onMakeFile}
          size={size}
          onSizeChange={setSize}
          makeMessage={shown}
          status={status}
          needs={needs}
          onNeed={(id) => {
            const n = needs.find((x) => x.id === id);
            if (!n) return;
            const s = id.startsWith("show:") ? shows.find((x) => `show:${x.id}` === id) : null;
            if (s) open(s);
            else go(assetHash(n.asset, n.before, n.now));
          }}
          onSettings={() => go(route.kind === "settings" ? cameFrom.current : settingsHash(needed))}
          settingsOpen={route.kind === "settings"}
          clearField={clearField}
          show={held}
          onShowMe={open}
          onDismissShow={(s) => void a.dismiss_show(s.id).then(refreshShows)}
        />
        {route.kind === "asset" && <AssetScreen key={route.asset} asset={route.asset} before={route.before} now={route.now} />}
        {route.kind === "set" && <SetScreen key={route.set} set={route.set} />}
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
        {route.kind === "home" && <Home />}
      </div>
    </ShellContext.Provider>
  );
}

/** An empty hash opens the last asset; with none, one plain line and the folder picker (in the window). */
function Home() {
  const a = api();
  const [none, setNone] = useState(false);
  useEffect(() => {
    // a show request at launch (`pipeline show` with the app closed) may open an asset first: then stay there
    const start = location.hash;
    a.get_settings()
      .then((s) => {
        if (location.hash !== start) return;
        if (s.last_asset) go(assetHash(s.last_asset), true);
        else setNone(true);
      })
      .catch(() => setNone(true));
  }, [a]);
  if (!none) return <main className="app-empty" aria-busy="true" />;
  return (
    <main className="app-empty">
      <p>No asset is open. Drop a picture or a model file on Make, type words, or open an asset folder.</p>
      {inTauri() && (
        <Button
          onClick={async () => {
            const { open } = await import("@tauri-apps/plugin-dialog");
            const p = await open({ directory: true, multiple: false, title: "Open an asset folder" });
            if (typeof p === "string") go(assetHash(p));
          }}
        >
          Open an asset folder
        </Button>
      )}
    </main>
  );
}
