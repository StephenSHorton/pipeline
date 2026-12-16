// The gate in front of the app (docs/decisions.md D29): while any model licence is not accepted, only the agreements
// screen. The app is not mounted before the first pass, so nothing of it shows or runs: the route it was heading to
// stays in the address, and an agent's show stays pending in the core until the app asks for it.
// If a licence changes while the app is open, a refused make asks again (useLicenceCheck) and the screen comes back in
// front of the app, which stays as it was, hidden and inert, so typed words and notes are still there after it.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import type { LicencesDue, VersionsApi } from "../api/contract";
import { Agreements, AgreementsProblem } from "../kit/agreements/Agreements";

const Check = createContext<() => Promise<boolean>>(async () => false);
/** Read again what needs accepting; true when the agreements screen is now in front. */
export const useLicenceCheck = () => useContext(Check);

export function LicenceGate({ api: a, children }: { api: VersionsApi; children: ReactNode }) {
  const [due, setDue] = useState<LicencesDue | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [entered, setEntered] = useState(false);
  const clear = due?.models.length === 0;
  if (clear && !entered) setEntered(true);

  const check = useCallback(
    () =>
      a.licences_due().then(
        (d) => {
          setDue(d);
          setError(null);
          return d.models.length > 0;
        },
        (e) => {
          setError(String(e?.message ?? e));
          return false;
        },
      ),
    [a],
  );
  useEffect(() => void check(), [check]);

  const accept = async () => {
    try {
      await a.accept_licences(due!.models.map((m) => ({ id: m.id, sha256: m.licence.sha256 })));
    } finally {
      // after a refusal too: the list shown may be the stale one
      await check();
    }
  };

  return (
    <Check.Provider value={check}>
      {(entered || clear) && (
        <div className="app-behind" inert={!clear}>
          {children}
        </div>
      )}
      {clear ? null : error ? (
        <AgreementsProblem why={error} onRetry={check} />
      ) : due ? (
        <Agreements due={due} onAccept={accept} readLicence={a.read_licence} onOpenPage={a.open_licence_page} />
      ) : (
        <main className="app-empty" aria-busy="true" />
      )}
    </Check.Provider>
  );
}
