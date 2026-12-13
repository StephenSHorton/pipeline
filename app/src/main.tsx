import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./kit/tokens.css";
import { Lab } from "./lab/Lab";
import { App } from "./screens/App";
import { parseRoute } from "./screens/logic";

// The app's screens live at #/asset?asset=<folder>&before=N&now=M and #/set?set=<folder>; an empty hash opens the last
// asset. Every other hash is the kit lab, one page per part at #/<part> (app/README.md).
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
  return route ? <App route={route} /> : <Lab />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
