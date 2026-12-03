import { copyFileSync, mkdirSync, readdirSync, rmSync, statSync } from "node:fs";
import { dirname, extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const frontendScripts = dirname(fileURLToPath(import.meta.url));
const desktop = join(frontendScripts, "..", "..");
const repo = join(desktop, "..");
const src = join(repo, "scripts");
const dest = join(desktop, "internal", "runtime", "fs", "scripts");
const keepExt = new Set([".py", ".sh", ".json", ".md"]);  // .md: the workbench playbook its MCP server reads
// The Swift helpers stay out (two are built into the app binary), except bodypose: Animate (animate.py) builds
// bin/bodypose from this copy on a Mac with swiftc, so the installed app's skeleton fit runs too.
const keepFiles = new Set(["bodypose.swift"]);

function copyDir(from, to) {
  mkdirSync(to, { recursive: true });
  for (const name of readdirSync(from)) {
    if (name === "__pycache__" || name.startsWith(".")) continue;
    const fp = join(from, name);
    const st = statSync(fp);
    if (st.isDirectory()) {
      copyDir(fp, join(to, name));
      continue;
    }
    if (!keepExt.has(extname(name).toLowerCase()) && !keepFiles.has(name)) continue;
    copyFileSync(fp, join(to, name));
  }
}

rmSync(dest, { recursive: true, force: true });
copyDir(src, dest);
const fsRoot = join(desktop, "internal", "runtime", "fs");
mkdirSync(fsRoot, { recursive: true });
copyFileSync(join(desktop, "deps.json"), join(fsRoot, "deps.json"));
console.log("copied factory scripts -> internal/runtime/fs/scripts");
console.log("copied deps.json");
// What the installed app's own Python (the data folder's .venv) is set up from on first run.
copyFileSync(join(repo, "requirements.txt"), join(fsRoot, "requirements.txt"));
console.log("copied requirements.txt");
