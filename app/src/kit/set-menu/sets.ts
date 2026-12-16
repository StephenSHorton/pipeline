// Which sets the menu lists, free of React so bun tests cover it.
import type { KnownSet } from "../../api/contract";

export type SetChoice = KnownSet & { /** Its folder, only when another set in the list has the same name. */ where: string | null };

/** The known sets, with the open one first if they do not hold it yet. */
export function setChoices(open: KnownSet, sets: KnownSet[]): SetChoice[] {
  const all = sets.some((s) => s.path === open.path) ? sets : [open, ...sets];
  return all.map((s) => {
    const twin = all.some((o) => o.path !== s.path && o.name === s.name);
    return { ...s, where: twin ? s.path.split("/").slice(-2).join("/") : null };
  });
}
