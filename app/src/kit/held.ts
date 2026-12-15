import type { KeyboardEvent } from "react";

/**
 * Enter or Space held down counts once. A capture handler for a part whose press moves focus elsewhere (Go back) and
 * for the part that gets it (the versions list), so a key still down neither repeats the first nor picks in the second.
 */
export const ignoreHeld = (e: KeyboardEvent) => {
  if (!e.repeat || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  e.stopPropagation();
};
