// The degree ruler of the light and turn sliders: one tick every 7.5°, a taller one every 45°.
export const TICKS = 48;

/** "major" ticks are every 45°; "on" ticks are at or below the value. */
export function tickKind(i: number, value: number): string {
  const at = (i * 360) / TICKS;
  const major = i % 6 === 0;
  const on = at <= value;
  return `${major ? "major" : "minor"} ${on ? "on" : "off"}`;
}

/** The Shaded menu's button says what is on: "Shaded", "Shaded · Wire", "Shaded · Wire, Normals". */
export function shadedLabel(wire: boolean, normals: boolean): string {
  const on = [wire && "Wire", normals && "Normals"].filter(Boolean);
  return on.length ? `Shaded · ${on.join(", ")}` : "Shaded";
}
