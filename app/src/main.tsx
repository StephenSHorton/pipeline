import { lazy, StrictMode, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./kit/tokens.css";
import { api } from "./api/client";
import { App } from "./screens/App";
import { LicenceGate } from "./screens/LicenceGate";
import { parseRoute } from "./screens/logic";

// The app's screens live at #/asset?asset=<folder>&before=N&now=M and #/set?set=<folder>; an empty hash opens the last
// asset. In development every other hash is the kit lab, one page per part at #/<part> (app/README.md); a built app
// has no lab (it is not even in the bundle) and opens the last asset instead.
const Lab = import.meta.env.DEV ? lazy(() => import("./lab/Lab").then((m) => ({ default: m.Lab }))) : null;

function Root() {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener("hashchange", on);
    window.addEventListener("popstate", on);
    return () => {
      window.removeEventListener("hashchange", on);
      window.removeEventListener("popstate", on);
    };
  }, []);
  const route = parseRoute(hash);
  // every route of the app is behind the licences (D29); only the lab, which is not in a built app, is not
  if (route || !Lab)
    return (
      <LicenceGate api={api()}>
        <App route={route ?? { kind: "home" }} />
      </LicenceGate>
    );
  return (
    <Suspense fallback={null}>
      <Lab />
    </Suspense>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
