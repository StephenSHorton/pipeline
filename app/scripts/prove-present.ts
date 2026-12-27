// Proves a presentation (docs/decisions.md D58) in headless Chrome: an agent presents models of open edit sessions, saved
// versions and files over HTTP; the app comes forward with them, or keeps them on the line while a note is typed. It
// starts its own bridge and Vite on new scratch settings. No model runs, no window opens, nothing given is written to.
//
//   bun scripts/prove-present.ts BRIDGE_BINARY NEW_SCRATCH_DIR OUT_DIR PORT --py PYTHON [--clip Walk]
//     --model "Name=MASTER_GLB,BEFORE,NOW" ...
//
// BEFORE and NOW are an edit worker's model/ folders (mesh.npz, state.json): they become the first and the last snapshot
// of a session on Version 1, whose master is MASTER_GLB. Give three or more. PORT is the bridge's; Vite takes the next.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import puppeteer, { type Page } from "puppeteer-core";

const argv = process.argv.slice(2);
const opts = (k: string) => argv.flatMap((a, i) => (a === k ? [argv[i + 1]!] : []));
const [bin, scratch, out, port] = argv;
const py = opts("--py")[0];
const clip = opts("--clip")[0] ?? "Walk";
const models = opts("--model").map((m) => {
  const [name, rest] = m.split("=") as [string, string];
  const [master, before, now] = rest.split(",") as [string, string, string];
  return { name, id: `${name.toLowerCase()}-edit`, master, before, now };
});
if (!port || !py || models.length < 3 || existsSync(scratch!)) {
  console.error('usage: bun scripts/prove-present.ts BRIDGE_BINARY NEW_SCRATCH_DIR OUT_DIR PORT --py PYTHON --model "Name=MASTER_GLB,BEFORE,NOW" (three or more)');
  process.exit(2);
}
const dir = resolve(scratch!);
const p = Number(port);
mkdirSync(out!, { recursive: true });

let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const json = (file: string, v: unknown) => writeFileSync(file, JSON.stringify(v));

// a set of finished pieces, each with an open edit session of two snapshots
const at = "2026-01-01T09:00:00Z";
const set = join(dir, "farm");
for (const m of models) {
  const asset = join(set, m.name.toLowerCase());
  const stem = m.name.toLowerCase();
  mkdirSync(join(asset, "takes/1/export", stem), { recursive: true });
  const settings = { stem, faces: null, kind: "animal", size: 512 };
  json(join(asset, "settings.json"), settings);
  json(join(asset, "takes/1/settings.json"), settings);
  json(join(asset, "takes/1/version.json"), { n: 1, made: at, state: "done", why: { kind: "first", text: "First version", by: "you" }, accepted: true });
  cpSync(m.master, join(asset, "takes/1/export", stem, "master.glb"));
  const s = join(asset, "edits", m.id);
  for (const [k, from] of [m.before, m.now].entries()) cpSync(from, join(s, "snaps", String(k)), { recursive: true });
  cpSync(m.now, join(s, "model"), { recursive: true });
  json(join(s, "session.json"), {
    id: m.id, asset, name: stem, stem, from: 1, by: "Claude Code", opened: at, history: [0, 1], tags: { walks: 0 }, next_k: 2, seq: 2,
    kind: "animal", budget: 1107, size: 512, summary: {}, last: "skinned again", last_look: null, last_frames: null,
  });
}
json(join(set, "set.json"), { name: "farm", brief: "" });
json(join(dir, "settings.json"), { pipeline: resolve(import.meta.dir, "../.."), py, note_agent: "off" });
const bridge = Bun.spawn([resolve(bin!), "--port", String(p), "--settings", join(dir, "settings.json"), "--allow-accept"], { stdout: "ignore", stderr: Bun.file(join(dir, "bridge.log")) });
const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(p + 1), "--host", "127.0.0.1"], { cwd: resolve(import.meta.dir, ".."), env: { ...process.env, PIPELINE_BRIDGE: String(p) }, stdout: "ignore", stderr: Bun.file(join(dir, "vite.log")) });
const url = `http://127.0.0.1:${p + 1}`;
const ask = async (name: string, body: Record<string, unknown> = {}) => {
  const r = await fetch(`http://127.0.0.1:${p}/api/${name}`, { method: "POST", body: JSON.stringify(body) });
  return { ok: r.ok, v: await r.json() };
};
const call = async (name: string, body: Record<string, unknown> = {}) => {
  const { ok, v } = await ask(name, body);
  if (!ok) throw new Error(`${name}: ${v?.error}`);
  return v;
};
const up = async (u: string) => {
  for (let i = 0; i < 100; i++) {
    if (await fetch(u).then((r) => r.ok, () => false)) return;
    await wait(200);
  }
  throw new Error(`${u} did not start: see ${dir}`);
};

/** The GLB with a second clip: `clip` again, under another name. */
function withClip(glb: Buffer, clip: string, name: string): Buffer {
  const n = glb.readUInt32LE(12);
  const j = JSON.parse(glb.toString("utf8", 20, 20 + n));
  j.animations.push({ ...j.animations.find((a: { name: string }) => a.name === clip), name });
  const text = Buffer.from(JSON.stringify(j));
  const pad = Buffer.concat([text, Buffer.alloc((4 - (text.length % 4)) % 4, " ")]);
  const head = Buffer.from(glb.subarray(0, 20));
  head.writeUInt32LE(glb.length - n + pad.length, 8);
  head.writeUInt32LE(pad.length, 12);
  return Buffer.concat([head, pad, glb.subarray(20 + n)]);
}

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
});
try {
  await up(`http://127.0.0.1:${p}/api`);
  await up(url);
  // scratch settings only: the agreements screen is not what is proved here
  const due = (await call("licences_due")) as { models: { id: string; licence: { sha256: string } }[] };
  await call("accept_licences", { licences: due.models.map((m) => ({ id: m.id, sha256: m.licence.sha256 })) });
  const page: Page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  const shot = async (name: string) => {
    await wait(250);
    const over = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight);
    const path = join(resolve(out!), `${name}.png`) as `${string}.png`;
    await page.screenshot({ path });
    must(!over, `shot ${path}${over ? ": OVERFLOW" : ""}`);
  };
  const says = (words: string) => page.waitForFunction((w) => document.body.innerText.replace(/\s+/g, " ").includes(w), { timeout: 20_000 }, words).then(() => true, () => false);
  const press = (words: string) =>
    page.evaluate((w) => {
      const b = [...document.querySelectorAll<HTMLElement>("button, [role=radio]")].find((x) => x.innerText.trim() === w);
      b?.click();
      return b != null;
    }, words);
  const ready = () => page.waitForSelector(".prs[data-ready]", { timeout: 60_000 }).then(() => true, () => false);
  /** From here the page's frames come only from `step`, so a shot is at a chosen moment of the clip. */
  const hold = () =>
    page.evaluate(() => {
      const w = window as unknown as { frames: FrameRequestCallback[]; clock: number };
      w.frames = [];
      w.clock = performance.now();
      window.requestAnimationFrame = (f) => w.frames.push(f);
    });
  const step = (ms: number) =>
    page.evaluate((ms) => {
      const w = window as unknown as { frames: FrameRequestCallback[]; clock: number };
      for (let left = ms; left > 0; left -= 50) {
        w.clock += Math.min(50, left);
        for (const f of w.frames.splice(0)) f(w.clock);
      }
    }, ms);

  const asset = (m: (typeof models)[number]) => join(set, m.name.toLowerCase());
  await page.goto(`${url}/#/asset?${new URLSearchParams({ asset: asset(models[0]!), now: "1" })}`, { waitUntil: "networkidle2" });
  await page.waitForSelector(".vcol[data-ready]", { timeout: 60_000 });

  // an agent presents its open sessions: as opened, and now
  const sessions = models.slice(0, 3).map((m) => ({ name: m.name, before: { session: m.id, at: "opened" }, now: { session: m.id }, clip }));
  const t = performance.now();
  const first = await call("present", { title: "The back no longer squeezes in the walk", by: "Claude Code", items: sessions });
  console.log(`     present answered in ${Math.round(performance.now() - t)} ms: ${JSON.stringify(first).slice(0, 400)}`);
  must(first.held === false && (await ready()), "it comes forward and all six models are in");
  must((await call("pending_presentations")).length === 0, "opened, so it waits no more");
  must((await call("edit_list")).length === models.length, "the sessions are still open");
  await shot("walk-rest");
  await hold();
  must(await press("Play"), "Play is there, paused under reduced motion");
  await wait(100);
  for (const at of [0, 200, 400, 600, 800, 1000]) {
    await step(at ? 200 : 1);
    await shot(`walk-${String(at).padStart(4, "0")}ms`);
  }
  // orbit one tile: all six follow
  const tile = (await page.$(".prs-view"))!;
  const b = (await tile.boundingBox())!;
  await page.mouse.move(b.x + 200, b.y + 80);
  await page.mouse.down();
  await page.mouse.move(b.x + 330, b.y + 60, { steps: 4 });
  await page.mouse.up();
  await step(50);
  await shot("walk-orbited");
  await page.focus(".prs-stage");
  for (let i = 0; i < 6; i++) await page.keyboard.press("ArrowRight");
  await step(50);
  await shot("walk-turned-by-key");
  await page.setViewport({ width: 1200, height: 760, deviceScaleFactor: 1 });
  await wait(300);
  await step(100);
  await shot("walk-smallest-window");
  await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 });

  // its sources go: the copies stay
  for (const m of models) await call("edit_close", { session: m.id });
  await page.reload({ waitUntil: "networkidle2" });
  must(await ready(), "it still works with every session closed, in a window loaded again");
  await page.goto(`${url}/#/asset?${new URLSearchParams({ asset: asset(models[1]!), now: "1" })}`, { waitUntil: "networkidle2" });

  // while a note is typed it waits on the line; a saved version and files this time
  const files = join(dir, "presented", first.id);
  const many = Array.from({ length: 5 }, (_, i) => ({ name: `${models[i % 3]!.name} ${i + 1}`, before: { asset: asset(models[i % 3]!), n: 1 }, now: { file: join(files, `${(i % 3) + 1}-now.glb`) } }));
  await call("set_typing", { typing: true });
  const held = await call("present", { title: "The skin of every animal, against Version 1", by: "Claude Code", items: many });
  must(held.held && (await says("Claude Code wants to show you “The skin of every animal, against Version 1”")), "it waits as one line");
  must((await page.evaluate(() => location.hash)).startsWith("#/asset"), "and nothing moved");
  await shot("held-line");
  await call("set_typing", { typing: false });
  must((await press("Show me")) && (await ready()), "Show me opens it");
  await shot("five-rows");
  await page.evaluate(() => document.querySelector(".prs-stage .sfs-viewport")!.scrollTo(0, 1e5));
  await shot("five-rows-end");

  // the agent corrects it while it is open; then Back
  const next = await call("present", { title: "The three animals now", by: "Claude Code", replace: held.id, items: many.slice(0, 3).map(({ name, now }) => ({ name, now })) });
  must((await says("The three animals now")) && (await ready()), "the corrected one takes its place");
  must(!(await ask("read_presentation", { id: held.id })).ok && (await ask("read_presentation", { id: next.id })).ok, "and the first is gone");
  await shot("now-alone");
  const back = `Back to ${models[1]!.name}`;
  must(await press(back), `the button says "${back}"`);
  must((await page.waitForSelector(".vcol", { timeout: 20_000 }).then(() => true, () => false)) && (await page.evaluate(() => location.hash)).includes(models[1]!.name.toLowerCase()), "and leads there");

  // two agents, one after the other: the second comes forward, and Back leads to the first, then to the asset
  const now = (k: number) => join(files, `${k}-now.glb`);
  const again = join(dir, "again.glb");
  writeFileSync(again, withClip(readFileSync(now(3)), clip, "Again"));
  const one = await call("present", {
    title: "One clip more",
    by: "Agent A",
    items: [
      { name: models[2]!.name, before: { file: now(3) }, now: { file: again } },
      { name: models[0]!.name, before: { file: now(1) }, now: { file: now(1) } },
    ],
  });
  must((await says("One clip more")) && (await ready()), "agent A's presentation comes forward");
  const two = await call("present", { title: "Another agent's model", by: "Agent B", items: [{ name: models[1]!.name, now: { file: now(2) } }] });
  must((await says("Another agent's model")) && (await ready()), "agent B's comes forward over it");
  await shot("second-agent");
  must((await press("Back to the last presentation")) && (await says("One clip more")) && (await ready()), "Back leads to agent A's");
  must((await call("pending_presentations")).length === 0, "both were seen, so none waits");

  // the same model on both sides: the two tiles are one picture at every moment, and it moves
  await hold();
  await press("Play");
  await wait(100);
  // one shot of the page, then the two tiles' pixels compared: how many differ, and a sum that says if the picture changed
  const sides = async () => {
    const png = await page.screenshot({ encoding: "base64" });
    return page.evaluate(async (png) => {
      const img = await createImageBitmap(await (await fetch(`data:image/png;base64,${png}`)).blob());
      const [b, n] = ["before", "now"].map((side) => {
        const r = document.querySelector(`.prs-rows > li:nth-child(2) [data-side=${side}]`)!.getBoundingClientRect();
        const c = new OffscreenCanvas(Math.round(r.width), Math.round(r.height)).getContext("2d")!;
        c.drawImage(img, -Math.round(r.left), -Math.round(r.top));
        return new Uint32Array(c.getImageData(0, 0, c.canvas.width, c.canvas.height).data.buffer);
      }) as [Uint32Array, Uint32Array];
      return { apart: b.reduce((k, v, i) => k + (v === n[i] ? 0 : 1), 0), sum: b.reduce((k, v) => (k * 31 + v) >>> 0, 7) };
    }, png);
  };
  const seen: { apart: number; sum: number }[] = [];
  for (let k = 0; k < 4; k++) {
    await step(170);
    seen.push(await sides());
  }
  must(seen.every((x) => x.apart === 0), `before and now are the same picture at four moments of the clip (pixels apart: ${seen.map((x) => x.apart).join(", ")})`);
  must(new Set(seen.map((x) => x.sum)).size === 4, "and the clock moves them");
  must(await press("Slow"), "Slow is there");
  await page.click("[aria-label=Clip]");
  await page.waitForSelector("[role=option]");
  await page.evaluate(() => [...document.querySelectorAll<HTMLElement>("[role=option]")].find((o) => o.innerText.trim() === "Again")!.click());
  must((await says("Clip Again")) && (await says("Before has no Again")) && (await says(`Plays ${clip}`)), "a picked clip is named, and so is what each row does without it");
  await step(400);
  await shot("clip-picked");
  must((await press(back)) && (await page.waitForSelector(".vcol", { timeout: 20_000 }).then(() => true, () => false)), "and Back again to the asset");
  must((await ask("read_presentation", { id: one.id })).ok && (await ask("read_presentation", { id: two.id })).ok, "both are still kept");

  const no = await ask("present", { title: "x", items: [{ name: "Goat", now: { session: "goat-edit" } }] });
  must(!no.ok, `refused in words: ${no.v.error}`);
} finally {
  await browser.close();
  bridge.kill();
  vite.kill();
  await Promise.all([bridge.exited, vite.exited]);
}
if (!code) rmSync(join(dir, "presented"), { recursive: true, force: true });
process.exit(code);
