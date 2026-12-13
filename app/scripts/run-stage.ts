// Run one stage through the Workbench in headless Chrome, the way a person would: open the stage, shoot it, press
// "Run <stage>", wait for the run to end, shoot the refreshed screen and the run log. Needs the dev bridge and Vite.
//   bun scripts/run-stage.ts URL OUT_PREFIX [--timeout 600000]
// Writes OUT_PREFIX-before.png, OUT_PREFIX-after.png, OUT_PREFIX-log.png. Headless only: no window opens.
import puppeteer from "puppeteer-core";

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url, out] = process.argv.slice(2);
const ti = process.argv.indexOf("--timeout");
const timeout = ti > 0 ? Number(process.argv[ti + 1]) : 600_000;
if (!url || !out) {
  console.error("usage: bun scripts/run-stage.ts URL OUT_PREFIX");
  process.exit(2);
}
const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
});
let code = 0;
try {
  const page = await browser.newPage();
  await page.goto(url, { waitUntil: "networkidle2" });
  await page.waitForSelector(".wb-viewport[data-shot-ready]", { timeout: 60_000 });
  await page.screenshot({ path: `${out}-before.png` });
  const t0 = Date.now();
  const pressed = await page.evaluate(() => {
    const b = [...document.querySelectorAll<HTMLButtonElement>(".wb-header button")].find((x) => /^Run /.test(x.textContent ?? ""));
    if (!b || b.disabled) return null;
    b.click();
    return b.textContent;
  });
  if (!pressed) throw new Error("no enabled Run button");
  console.log(`pressed: ${pressed}`);
  await page.waitForSelector(".rlg", { timeout: 30_000 });
  await page.waitForFunction(() => document.querySelector(".rlg")?.getAttribute("data-status") !== "running", { timeout, polling: 500 });
  const status = await page.$eval(".rlg", (e) => e.getAttribute("data-status"));
  console.log(`run ${status} after ${((Date.now() - t0) / 1000).toFixed(1)} s`);
  if (status !== "ok") code = 1;
  // the folder is read again when a run ends; let the viewport draw the refreshed file
  await new Promise((r) => setTimeout(r, 1500));
  await page.waitForSelector(".wb-viewport[data-shot-ready]", { timeout: 60_000 });
  await page.screenshot({ path: `${out}-after.png` });
  // the run log sits at the foot of the inspector: scroll to it and open every step
  await page.evaluate(() => {
    document.querySelectorAll<HTMLButtonElement>(".rlg-row[aria-expanded='false']:not([data-disabled])").forEach((b) => b.click());
  });
  await new Promise((r) => setTimeout(r, 400));
  await page.evaluate(() => {
    const body = document.querySelector(".wb-insp-body");
    const log = document.querySelector(".rlg");
    if (body && log) body.scrollTop = (log as HTMLElement).offsetTop - 40;
  });
  await new Promise((r) => setTimeout(r, 300));
  await page.screenshot({ path: `${out}-log.png` });
  console.log(`${out}-before.png\n${out}-after.png\n${out}-log.png`);
} catch (e) {
  console.error(String(e));
  code = 1;
} finally {
  await browser.close();
}
process.exit(code);
