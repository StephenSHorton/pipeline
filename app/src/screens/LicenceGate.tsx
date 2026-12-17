// The gate in front of the app (docs/decisions.md D29): while any model licence is not accepted, only the agreements
// screen. The app is not mounted before the first pass, so nothing of it shows or runs: the route it was heading to
// stays in the address, and an agent's show stays pending in the core until the app asks for it.
// If a licence changes or can no longer be read while the app is open, a refused make asks again (useLicenceGate) and the
// screen comes back in front of the app, which stays as it was, hidden and inert, so typed words and notes are still
// there after it.
// It also reads this Mac (D32), beside the licences and never waited on: when the Mac has something to warn about, the
// screen says the banner's first warning over Accept all. A Mac that cannot be read says nothing there.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { HardwareReport, LicencesDue, VersionsApi } from "../api/contract";
import { Agreements, AgreementsProblem } from "../kit/agreements/Agreements";
import { type AcceptRefusal, acceptRefusal } from "../kit/models/models";
import { agreementsLine } from "../kit/this-mac/mac";

type Gate = {
  /** Read again what needs accepting; true when the agreements screen (or its problem) is now in front. */
  check: () => Promise<boolean>;
  /** It is in front of the app now. */
  front: boolean;
};
const GateContext = createContext<Gate>({ check: async () => false, front: false });
export const useLicenceGate = () => useContext(GateContext);

export function LicenceGate({ api: a, children }: { api: VersionsApi; children: ReactNode }) {
  const [due, setDue] = useState<LicencesDue | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [entered, setEntered] = useState(false);
  const [mac, setMac] = useState<HardwareReport | null>(null);
  // an error after a good read closes the gate too: a licence that cannot be read cannot stand as accepted
  const clear = !error && due?.models.length === 0;
  if (clear && !entered) setEntered(true);

  // where the keyboard was in the app when the screen came in front, to put it back there
  const was = useRef<HTMLElement | null>(null);
  const read = useCallback(async (): Promise<LicencesDue | null> => {
    const keep = () => {
      const at = document.activeElement;
      if (at instanceof HTMLElement && at.closest(".app-behind:not([inert])")) was.current = at;
    };
    try {
      const d = await a.licences_due();
      if (d.models.length) keep();
      setDue(d);
      setError(null);
      return d;
    } catch (e) {
      keep();
      setError(String((e as Error)?.message ?? e));
      return null;
    }
  }, [a]);
  const check = useCallback(async () => (await read())?.models.length !== 0, [read]);
  useEffect(() => void read(), [read]);
  useEffect(() => {
    let gone = false;
    a.read_hardware().then(
      (r) => !gone && setMac(r),
      () => undefined,
    );
    return () => {
      gone = true;
    };
  }, [a]);

  // after Accept all: back to where the keyboard was, else the app itself (the start screen takes it to its field)
  const stood = useRef(false);
  useEffect(() => {
    if (!clear) {
      if (due || error) stood.current = true;
      return;
    }
    if (!stood.current) return;
    stood.current = false;
    was.current?.focus();
    if (!was.current || document.activeElement !== was.current) document.querySelector<HTMLElement>(".app")?.focus({ preventScroll: true });
    was.current = null;
  }, [clear, due, error]);

  const accept = async (): Promise<AcceptRefusal | null> => {
    const shown = due!;
    try {
      await a.accept_licences(shown.models.map((m) => ({ id: m.id, sha256: m.licence.sha256 })));
    } catch (e) {
      // the list shown may be the stale one: read it again, and say which of the two happened
      const now = await read();
      return now && acceptRefusal(shown, now, String((e as Error)?.message ?? e));
    }
    await read();
    return null;
  };

  const gate = useMemo(() => ({ check, front: !clear }), [check, clear]);
  return (
    <GateContext.Provider value={gate}>
      {(entered || clear) && (
        <div className="app-behind" inert={!clear}>
          {children}
        </div>
      )}
      {clear ? null : error ? (
        <AgreementsProblem why={error} onRetry={read} />
      ) : due ? (
        <Agreements due={due} mac={agreementsLine(mac)} onAccept={accept} readLicence={a.read_licence} onOpenPage={a.open_licence_page} />
      ) : (
        <main className="agr" aria-busy="true" />
      )}
    </GateContext.Provider>
  );
}
