// The run log's state, built from the app's run events (app/core/src/runner.rs). Pure, so bun tests cover it.

export type StepRunState = "waiting" | "running" | "done" | "failed" | "cancelled";
export type Checks = { ok: number; note: number; warn: number; fail: number };
export type StepRow = { step: string; state: StepRunState; lines: string[]; checks: Checks };
export type RunStatus = "running" | "ok" | "failed" | "cancelled";
export type RunView = {
  run: number;
  title: string;
  status: RunStatus;
  commands: string[];
  /** Lines before the first step starts. */
  preamble: string[];
  steps: StepRow[];
  error: string | null;
};

export type RunEventLike =
  | { kind: "started"; run: number; commands: string[]; steps: string[] }
  | { kind: "log"; run: number; stream: string; line: string }
  | { kind: "progress"; run: number; step: string; index: number; total: number }
  | { kind: "finished"; run: number; ok: boolean; code: number | null; cancelled: boolean; error: string | null };

const MAX_LINES = 400;
const noChecks = (): Checks => ({ ok: 0, note: 0, warn: 0, fail: 0 });

/** A checker's verdict line ("  ok    1106 triangles", "warn  [front] ...", "46 ok, 0 FAIL" is not one). */
export function checkKind(line: string): keyof Checks | null {
  const m = /^\s*(ok|note|warn|FAIL)(\s{2,}|\s+\[)/.exec(line);
  if (!m) return null;
  return m[1] === "FAIL" ? "fail" : (m[1] as keyof Checks);
}

export function reduceRun(view: RunView | null, e: RunEventLike, title = "Run"): RunView | null {
  if (e.kind === "started") {
    return {
      run: e.run,
      title,
      status: "running",
      commands: e.commands,
      preamble: [],
      steps: e.steps.map((step) => ({ step, state: "waiting", lines: [], checks: noChecks() })),
      error: null,
    };
  }
  if (!view || view.run !== e.run) return view;
  if (e.kind === "progress") {
    const steps = view.steps.map((s, i) =>
      i < e.index ? { ...s, state: s.state === "running" || s.state === "waiting" ? ("done" as const) : s.state } : i === e.index ? { ...s, state: "running" as const } : s,
    );
    return { ...view, steps };
  }
  if (e.kind === "log") {
    const at = view.steps.findIndex((s) => s.state === "running");
    if (at < 0) return { ...view, preamble: [...view.preamble, e.line].slice(-MAX_LINES) };
    const steps = view.steps.slice();
    const s = steps[at]!;
    const k = checkKind(e.line);
    steps[at] = { ...s, lines: [...s.lines, e.line].slice(-MAX_LINES), checks: k ? { ...s.checks, [k]: s.checks[k] + 1 } : s.checks };
    return { ...view, steps };
  }
  // finished
  const status: RunStatus = e.cancelled ? "cancelled" : e.ok ? "ok" : "failed";
  const steps = view.steps.map((s) =>
    s.state === "running" ? { ...s, state: status === "ok" ? ("done" as const) : status === "cancelled" ? ("cancelled" as const) : ("failed" as const) } : s,
  );
  return { ...view, status, steps, error: e.error };
}

/** How far the run is, 0..100: done steps count whole, the running one half. */
export function runPercent(v: RunView): number {
  if (!v.steps.length) return v.status === "running" ? 0 : 100;
  if (v.status === "ok") return 100;
  const done = v.steps.filter((s) => s.state === "done").length;
  const running = v.steps.some((s) => s.state === "running") ? 0.5 : 0;
  return Math.round(((done + running) / v.steps.length) * 100);
}

/** Every check line of a run, summed. */
export function totalChecks(v: RunView): Checks {
  return v.steps.reduce((a, s) => ({ ok: a.ok + s.checks.ok, note: a.note + s.checks.note, warn: a.warn + s.checks.warn, fail: a.fail + s.checks.fail }), noChecks());
}
