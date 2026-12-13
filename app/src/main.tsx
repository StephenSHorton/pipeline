import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./kit/tokens.css";
import { Lab } from "./lab/Lab";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Lab />
  </StrictMode>,
);
