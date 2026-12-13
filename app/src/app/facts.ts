// The inspector's numbers, each read from the asset's own files (app/core/src/state.rs): reports in out/maps,
// the model's GLB, asset.json, the export folders. Nothing here is a sample; a number the flow does not measure
// is shown as "not measured".
import type { Fact } from "../kit/readouts/Readouts";
import type { Checks } from "../kit/run-log/steps";
import type { AssetState, Json, StepState } from "./types";

export const n = (x: number) => x.toLocaleString("en-US");
export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)} %`;
export function bytes(b: number): string {
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(0)} KB`;
  return `${(b / 1024 / 1024).toFixed(1)} MB`;
}
const num = (v: Json): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

export function step(s: AssetState, name: string): StepState | undefined {
  return s.steps.find((x) => x.step === name);
}

/** One fact per flow step of a stage: done, missing, or off by the asset's settings. */
export function stepFacts(s: AssetState, steps: string[]): Fact[] {
  return steps.map((name) => {
    const st = step(s, name);
    if (!st) return { label: name, value: "unknown", tone: "off" as const };
    if (!st.on) return { label: name, value: "off in settings", tone: "off" as const };
    if (!st.outputs.length) return { label: name, value: "prints only (log)", tone: "off" as const };
    if (st.done) return { label: name, value: st.modified ? `made ${when(st.modified)}` : "made", tone: "ok" as const };
    return { label: name, value: `${st.missing.length} of ${st.outputs.length} files missing`, tone: "warn" as const };
  });
}

/** A file time as "13 Dec 6:42 AM" (12-hour). */
export function when(secs: number): string {
  const d = new Date(secs * 1000);
  const day = d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const t = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day} ${t}`;
}

export type ReduceNumbers = { source: number | null; cut: number | null; limit: number | null; facts: Fact[]; unwrap: Fact[] };

export function reduceNumbers(s: AssetState): ReduceNumbers {
  const r = s.reports.reduce?.result ?? {};
  const source = num(r.input_triangles);
  const cut = num(r.triangles);
  const limit = num(s.settings.faces);
  const facts: Fact[] = [];
  if (source != null) facts.push({ label: "Source mesh triangles", value: n(source) });
  if (cut != null) {
    facts.push({ label: "Cut triangles", value: limit != null ? `${n(cut)} of ${n(limit)}` : n(cut), tone: limit == null || cut <= limit ? "ok" : "bad" });
    if (source) facts.push({ label: "Kept", value: `1 in ${Math.round(source / cut)}` });
  }
  if (num(r.pieces) != null) facts.push({ label: "Pieces", value: n(r.pieces) });
  if (num(r.open_edges) != null) facts.push({ label: "Open edges", value: n(r.open_edges), tone: r.open_edges ? "warn" : "ok" });
  if (num(r.holes_filled) != null) facts.push({ label: "Holes filled / tunnels closed", value: `${n(r.holes_filled)} / ${n(r.tunnels_closed ?? 0)}` });
  if (num(r.error_after_refine) != null) facts.push({ label: "Shape error after refine", value: r.error_after_refine.toExponential(1), hint: "sculta reduce's own measure (report.result.error_after_refine)." });
  const ms = num(s.reports.reduce?.elapsed_ms);
  if (ms != null) facts.push({ label: "Reduce took", value: `${(ms / 1000).toFixed(1)} s` });
  facts.push({ label: "Silhouette match", value: "not measured", tone: "off", hint: "sculta reduce reports no silhouette score yet." });

  const u = s.reports.unwrap;
  const unwrap: Fact[] = [];
  if (u) {
    const lay = u.layout ?? {};
    if (num(lay.charts) != null) unwrap.push({ label: "UV charts", value: n(lay.charts) });
    if (num(lay.used_share) != null) unwrap.push({ label: "Texture used", value: pct(lay.used_share) });
    if (num(u.stretch_mean) != null) unwrap.push({ label: "Stretch mean / max", value: `${u.stretch_mean.toFixed(2)} / ${(u.stretch_max ?? 0).toFixed(2)}` });
    if (num(u.texel_density?.median) != null) unwrap.push({ label: "Texels per metre (median)", value: n(Math.round(u.texel_density.median)) });
    if (Array.isArray(lay.flipped_triangles)) {
      const bad = lay.flipped_triangles.length + (lay.overlapping_triangle_pairs ?? 0);
      unwrap.push({ label: "Flipped / overlapping", value: `${lay.flipped_triangles.length} / ${n(lay.overlapping_triangle_pairs ?? 0)}`, tone: bad ? "bad" : "ok" });
    }
  }
  return { source, cut, limit, facts, unwrap };
}

/** Slider range around the asset's limit: a quarter of it to two and a half times, in steps of 50. */
export function budgetRange(limit: number): { min: number; max: number } {
  const r = (x: number) => Math.max(50, Math.round(x / 50) * 50);
  return { min: r(limit / 4), max: r(limit * 2.5) };
}

export function bakeFacts(s: AssetState): { bake: Fact[]; paint: Fact[]; parts: Fact[]; delit: boolean } {
  const b = s.reports.bake;
  const bake: Fact[] = [];
  if (b) {
    const c = b.centre ?? {};
    if (num(c.texels) && num(c.hit) != null) bake.push({ label: "Texels the ray hit", value: pct(c.hit / c.texels), tone: c.hit / c.texels > 0.95 ? "ok" : "warn" });
    if (num(c.fell_back_no_hit) != null) bake.push({ label: "Fell back (no hit / facing away)", value: `${n(c.fell_back_no_hit)} / ${n(c.fell_back_facing_away ?? 0)}` });
    if (num(b.low_triangles) != null && num(b.dense_triangles) != null) bake.push({ label: "Low / dense triangles", value: `${n(b.low_triangles)} / ${n(b.dense_triangles)}` });
    if (num(b.mean_ao) != null) bake.push({ label: "Mean AO", value: b.mean_ao.toFixed(3) });
    if (num(b.color_bits) != null) bake.push({ label: "Colour bits per channel", value: String(b.color_bits) });
    if (num(b.relief) != null) bake.push({ label: "Normal relief", value: String(b.relief) });
    if (b.roughness_from) bake.push({ label: "Roughness from", value: String(b.roughness_from) });
    if (b.metallic_from) bake.push({ label: "Metallic", value: `${b.metallic} (${b.metallic_from})` });
    const w = Array.isArray(b.warnings) ? b.warnings.length : 0;
    bake.push({ label: "Bake warnings", value: String(w), tone: w ? "warn" : "ok" });
  }
  const paint: Fact[] = [];
  const un = s.reports.unspill;
  if (step(s, "unspill")?.on === false) paint.push({ label: "Unspill (key colour out)", value: "off", tone: "off" });
  else if (un) paint.push({ label: "Unspill: paint changed", value: pct(un.changed_share), tone: "ok" });
  const delit = !!step(s, "delight")?.on;
  const li = s.reports.light;
  if (!delit) paint.push({ label: "Delight (light out)", value: "off", tone: "off", hint: "Albedo keeps the painted-in light." });
  else if (li) {
    paint.push({ label: "Delight strength", value: String(li.settings?.strength ?? s.settings.delight), tone: "ok" });
    if (num(li.hue_replaced_share) != null) paint.push({ label: "Delight: hue replaced", value: pct(li.hue_replaced_share) });
  }
  const pr = s.reports.parts;
  const parts: Fact[] = [];
  if (pr?.parts) {
    for (const [name, p] of Object.entries(pr.parts as Record<string, Json>)) {
      parts.push({ label: name, value: `rough ${p.roughness} · ${pct(p.surface_share)}` });
    }
  }
  return { bake, paint, parts, delit };
}

/** The bake's map files as the inspector lists them: name, size in pixels, bytes. */
export function mapFiles(s: AssetState): Fact[] {
  return s.maps.map((m) => ({
    label: m.rel.split("/").pop()!,
    value: `${m.size ? `${m.size[0]}×${m.size[1]} · ` : ""}${bytes(m.bytes)}`,
  }));
}

export function modelFacts(s: AssetState): Fact[] {
  const m = s.model?.summary;
  if (!m) return [{ label: "Finished model", value: s.model?.error ?? "not made yet", tone: "warn" }];
  const tex = m.textures;
  const near = tex.every((t) => t.nearest);
  const limit = num(s.settings.faces);
  return [
    { label: "Triangles", value: limit ? `${n(m.triangles)} of ${n(limit)}` : n(m.triangles), tone: !limit || m.triangles <= limit ? "ok" : "bad" },
    { label: "Vertices", value: n(m.vertices) },
    { label: "Textures", value: tex.map((t) => t.map.replace("metallicRoughness", "MR")).join(", ") || "none" },
    { label: "Texture size", value: tex[0] ? `${tex[0].width}×${tex[0].height}` : "none" },
    { label: "Sampling", value: near ? "nearest, no mips" : "not nearest", tone: near ? "ok" : "bad" },
  ];
}

/** The silhouette overlap parts.py measured between the dense paint and the photo, if it ran. */
export function photoFit(s: AssetState): { overlap: number; az: number; el: number } | null {
  const f = s.reports.parts?.photo_fit;
  return f && num(f.overlap) != null && num(f.az) != null && num(f.el) != null ? { overlap: f.overlap, az: f.az, el: f.el } : null;
}

export function exportFacts(s: AssetState): { master: Fact[]; engines: Fact[] } {
  const a = s.asset_json;
  const master: Fact[] = [];
  if (a) {
    master.push({ label: "master.glb", value: bytes(a.master?.bytes ?? 0) });
    if (a.master?.sha256) master.push({ label: "sha256", value: `${String(a.master.sha256).slice(0, 12)}…` });
    if (a.mesh) master.push({ label: "Triangles / vertices", value: `${n(a.mesh.triangles)} / ${n(a.mesh.vertices)}` });
    if (a.textures?.size) master.push({ label: "Textures", value: `${a.textures.size.join("×")} · ${a.textures.sampling ?? ""}` });
    if (a.size_m) master.push({ label: "Size (m)", value: `${a.size_m.x} × ${a.size_m.y} × ${a.size_m.z}` });
    if (a.axes?.front) master.push({ label: "Front", value: a.axes.front, tone: a.axes.front === "+z" ? "ok" : "warn", hint: a.axes.front_note });
    if (num(a.made) != null) master.push({ label: "Made", value: when(a.made) });
  } else {
    master.push({ label: "master.glb", value: "not made yet", tone: "warn" });
  }
  const engines: Fact[] = s.export.map((e) =>
    !e.on
      ? { label: e.engine, value: "off in settings", tone: "off" as const }
      : e.files
        ? { label: e.engine, value: `${e.files} files · ${bytes(e.bytes)}`, tone: "ok" as const }
        : { label: e.engine, value: "not written yet", tone: "warn" as const },
  );
  const v = step(s, "verify");
  engines.push(v?.on ? { label: "verify", value: "on (results in the run log)", tone: "ok" } : { label: "verify", value: "off in settings", tone: "off" });
  return { master, engines };
}

/** A run's checker lines as one verdict fact. */
export function checksFact(label: string, c: Checks | null): Fact {
  if (!c) return { label, value: "no run yet", tone: "off" };
  const all = c.ok + c.note + c.warn + c.fail;
  return {
    label,
    value: `${c.ok} ok · ${c.warn} warn · ${c.fail} FAIL`,
    tone: c.fail ? "bad" : c.warn ? "warn" : all ? "ok" : "off",
  };
}
