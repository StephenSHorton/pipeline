import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./kit/tokens.css";
import { isWorkbench } from "./app/stages";
import { Workbench } from "./app/Workbench";
import { Lab } from "./lab/Lab";

// The app opens on the Workbench; the kit lab lives at #/<part> (app/README.md).
function Root() {
  const [wb, setWb] = useState(() => isWorkbench(window.location.hash));
  useEffect(() => {
    const on = () => setWb(isWorkbench(window.location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return wb ? <Workbench /> : <Lab />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
