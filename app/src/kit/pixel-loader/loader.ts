// Pixel loader timing (docs/design-ui.md, "Generating state").

export const LOOP_S = 1.8;

/** Delay in seconds for the cell at (column, row): the wave runs diagonally from the top left. */
export function cellDelay(col: number, row: number): number {
  return (col + row) * 0.65 * 0.085;
}

/** The cells of an n x n grid with their delays. */
export function cells(n = 6): { col: number; row: number; delay: number }[] {
  return Array.from({ length: n * n }, (_, i) => {
    const col = i % n;
    const row = Math.floor(i / n);
    return { col, row, delay: cellDelay(col, row) };
  });
}
