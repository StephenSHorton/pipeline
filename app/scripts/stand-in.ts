// The stand-in for a Mac that makes assets, for prove-making.ts and prove-walk.ts: a scratch checkout whose make-asset plays
// a make back, step by step, from a finished version's files, with its own settings, home, download server, dev bridge and
// Vite. No model runs, nothing is downloaded, and the version's folder is only read.
import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const sha = (s: string) => createHash("sha256").update(s).digest("hex");

// `ctl/hold` names the step to stay in; `ctl/flat` makes the shape come out flat. "start" and "end" lines in ctl/log show
// that no two ran at once.
const makeAsset = (ctl: string, gives: string) => `#!/bin/sh
asset=$1; while [ $# -gt 0 ]; do case $1 in --out) out=$2;; --reuse-from) base=$2;; esac; shift; done
name=$(basename "$asset"); ctl="${ctl}"; gives="${gives}"
echo "start $name $(basename "$out")" >> "$ctl/log"; trap 'echo "end $name $(basename "$out")" >> "$ctl/log"' EXIT; trap 'exit 143' TERM
at() { echo "+ py $1"; while [ "$(cat "$ctl/hold" 2>/dev/null)" = "$2" ]; do sleep 0.05; done; sleep 0.1; }
says() { echo "@progress {\\"step\\": \\"$1\\", \\"done\\": $2, \\"what\\": \\"$3\\"\${4:-}}"; }
mkdir -p "$out/concept" "$out/maps"
at "stages/concept/run.py" none; says concept 0.5 "Drawing four views"; at "x" drawing
cp "$gives/sheet.png" "$out/concept/sheet.png"; echo '{"views": []}' > "$out/concept/concept.json"; says concept 1 "Drawing four views" ', "image": "concept/sheet.png"'
at "stages/generate/run.py" none; says generate 0.1 "Getting ready to cut out the drawings"; at "x" early
says generate 0.6 "Cutting out drawing 2 of 4" ", \\"part\\": \\"cut\\", \\"started\\": $(date +%s), \\"usual\\": [739, 1092], \\"note\\": \\"The bar stands still until this drawing is done.\\""; at "x" generate
at "stages/generate/source.py" none
[ -e "$ctl/flat" ] && { echo "  ok    [source] faces: 120,000"; echo "  FAIL  [source] flat card: thinnest side 0.094 of the longest, and 0.12 of the height where the drawing has 0.88 (limit 0.02; setting flat_ratio, null turns it off)"; exit 1; }
at "stages/bake/match.py" none
echo "+ sculta reduce --in x"; cp "$gives/cut.glb" "$out/cut.glb"; echo '{}' > "$out/maps/reduce.json"
echo "+ sculta unwrap --in x"; at "x" unwrap
[ -e "$ctl/mirrored" ] && { echo "ERR: unwrap: the layout failed its own check: 31 charts are mirrored" >&2; echo "step failed (1): sculta unwrap" >&2; exit 1; }
echo "+ sculta bake --low x"; at "x" bake
cp "$gives/model.glb" "$out/$name.glb"; echo "  ok    stand-in"
[ -d "$gives/export" ] && { mkdir -p "$out/export"; cp -R "$gives/export" "$out/export/$name"; }
exit 0
`;

/** Stands in for stages/export/rewrite.py, run by /bin/sh. */
export const REWRITE = `v=$1; shift
while [ $# -gt 0 ]; do case $1 in --stem) stem=$2; shift;; --height) h=$2; shift;; esac; shift; done
for m in "$v/export/$stem"/*/manifest.json; do echo "{\\"height_m\\": $h}" > "$m"; done
`;

/** `scratch` must not exist yet. Three ports from `port` on: the bridge, Vite, the downloads. */
export async function standIn(bridgeBin: string, version: string, scratch: string, port: number) {
  const repo = resolve(import.meta.dir, "../..");
  const at = (p: string) => join(scratch, p);
  const [checkout, cfg, ctl, gives, home] = ["checkout", "cfg", "ctl", "gives", "home"].map(at) as [string, string, string, string, string];
  for (const d of [join(checkout, "bin"), cfg, ctl, gives, home]) mkdirSync(d, { recursive: true });
  for (const d of ["stages/flow.json", "stages/models.json", "licences"]) cpSync(join(repo, d), join(checkout, d), { recursive: true });
  const stem = basename(dirname(dirname(version)));
  cpSync(join(version, "concept/sheet.png"), join(gives, "sheet.png"));
  cpSync(join(version, "cut.glb"), join(gives, "cut.glb"));
  cpSync(join(version, `${stem}.glb`), join(gives, "model.glb"));
  // the game files keep the names they had in there: the proofs look at the folders and the Roblox note
  if (existsSync(join(version, "export", stem))) cpSync(join(version, "export", stem), join(gives, "export"), { recursive: true });
  const regFile = join(checkout, "stages/models.json");
  const reg = JSON.parse(readFileSync(regFile, "utf8")) as { models: { files: { path: string; size: number; sha256: string }[] }[] };
  for (const m of reg.models) m.files = m.files.slice(0, 1).map((f) => ({ ...f, size: f.path.length, sha256: sha(f.path) }));
  writeFileSync(regFile, JSON.stringify(reg, null, 2));
  writeFileSync(join(checkout, "bin/make-asset"), makeAsset(ctl, gives));
  // game files written again at a real height (D31): here only their manifests say so
  mkdirSync(join(checkout, "stages/export"), { recursive: true });
  writeFileSync(join(checkout, "stages/export/rewrite.py"), REWRITE);
  for (const f of ["trellis-cli", "python"]) writeFileSync(at(f), "");
  const settings = join(cfg, "settings.json");
  writeFileSync(settings, JSON.stringify({ pipeline: checkout, py: "/bin/sh", trellis_cli: at("trellis-cli"), concept_py: at("python") }));

  const hf = Bun.serve({ port: port + 2, hostname: "127.0.0.1", fetch: (r) => new Response(decodeURIComponent(new URL(r.url).pathname).split("/resolve/")[1]!.split("/").slice(1).join("/")) });
  // its own home and a short PATH: no Claude Code is on this pretend Mac
  const startBridge = () =>
    Bun.spawn([resolve(bridgeBin), "--port", String(port), "--settings", settings, "--allow-accept"], {
      env: { PATH: "/usr/bin:/bin", HOME: home, PIPELINE_HF_BASE: `http://127.0.0.1:${port + 2}`, HF_HOME: at("hf") },
      stdout: "ignore",
      stderr: Bun.file(at("bridge.log")),
    });
  let bridge = startBridge();
  const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(port + 1), "--host", "127.0.0.1"], {
    cwd: resolve(import.meta.dir, ".."),
    env: { ...process.env, PIPELINE_BRIDGE: String(port) },
    stdout: "ignore",
    stderr: Bun.file(at("vite.log")),
  });
  const base = `http://127.0.0.1:${port + 1}`;
  const call = async (cmd: string, args: object = {}) => (await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) })).json();
  const up = async () => {
    for (let i = 0; i < 100 && !(await fetch(`${base}/api/making`, { method: "POST", body: "{}" }).then((r) => r.ok, () => false)); i++) await wait(100);
  };
  const until = async (what: string, f: () => Promise<boolean>) => {
    for (let i = 0; i < 1200; i++) {
      if (await f()) return;
      await wait(50);
    }
    throw new Error(`waited for ${what}`);
  };
  await up();
  return {
    base,
    cfg,
    ctl,
    /** Where this pretend Mac's sets are made. */
    sets: join(cfg, "sets"),
    call,
    until,
    /** Stay in a step until told otherwise. */
    hold: (step: string | null) => writeFileSync(join(ctl, "hold"), step ?? ""),
    flag: (name: string, on: boolean) => (on ? writeFileSync(join(ctl, name), "") : rmSync(join(ctl, name), { force: true })),
    changeSettings: async (s: object) => call("save_settings", { settings: { ...(await call("get_settings")), ...s } }),
    /** What "Get" does for every model, at once. */
    modelsReady: () => until("the models", async () => ((await call("list_models")) as { state: string }[]).every((m) => m.state === "ready")),
    idle: () => until("the make to end", async () => !(await call("making"))),
    kill: async () => {
      bridge.kill("SIGKILL");
      await bridge.exited;
    },
    startAgain: async () => {
      bridge = startBridge();
      await up();
    },
    close: async () => {
      await fetch(`http://127.0.0.1:${port}/api/stop_make`, { method: "POST", body: "{}" }).catch(() => undefined);
      await wait(300);
      bridge.kill();
      vite.kill();
      await Promise.all([bridge.exited, vite.exited, hf.stop(true)]);
    },
  };
}
