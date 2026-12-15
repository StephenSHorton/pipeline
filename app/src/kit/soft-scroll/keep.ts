/** Scroll a soft scroll area just enough that a row in it clears the edge bands. Only that area moves, never the page. */
export function keepInSight(row: Element | null) {
  const view = row?.closest(".sfs-viewport");
  if (!row || !view) return;
  const r = row.getBoundingClientRect();
  const v = view.getBoundingClientRect();
  if (r.top < v.top + 24) view.scrollTop += r.top - v.top - 24;
  else if (r.bottom > v.bottom - 24) view.scrollTop += r.bottom - v.bottom + 24;
}
