// One still screenshot in headless Chrome, taken once the page says it is ready. Plain `--screenshot` fires at
// load, before a GLB has been read and drawn; this waits for `--wait` (a CSS selector, default
// "[data-shot-ready]") to match `--count` elements (default 1), then shoots.
//   bun scripts/shot.ts URL OUT.png [--wait SELECTOR] [--count N] [--size 1440x900] [--timeout 30000]
// Headless only: no window opens. Reduced motion is forced so animations are at rest.
import puppeteer from "puppeteer-core";

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const args = process.argv.slice(2);
const opt = (k: string, d: string) => {
  const i = args.indexOf(k);
  return i >= 0 ? args[i + 1]! : d;
};
const [url, out] = args;
if (!url || !out) {
  console.error("usage: bun scripts/shot.ts URL OUT.png [--wait SELECTOR] [--count N] [--size WxH]");
  process.exit(2);
}
const [w, h] = opt("--size", "1440x900").split("x").map(Number) as [number, number];
const wait = opt("--wait", "[data-shot-ready]");
const count = Number(opt("--count", "1"));
const timeout = Number(opt("--timeout", "30000"));

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width: w, height: h, deviceScaleFactor: 1 },
});
let code = 0;
try {
  const page = await browser.newPage();
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  await page.goto(url, { waitUntil: "networkidle2", timeout });
  try {
    await page.waitForFunction((s, n) => document.querySelectorAll(s).length >= n, { timeout, polling: 100 }, wait, count);
  } catch {
    console.error(`not ready: ${wait} x${count} after ${timeout} ms`);
    code = 1;
  }
  await new Promise((r) => setTimeout(r, 300));
  await page.screenshot({ path: out as `${string}.png` });
  for (const e of errors) console.error(`page: ${e}`);
  console.log(out);
} finally {
  await browser.close();
}
process.exit(code);
