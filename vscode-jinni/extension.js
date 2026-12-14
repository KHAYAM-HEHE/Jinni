// Jinni Terminal: adds "Jinni" to VS Code's terminal profiles (+ ▾ menu) and runs the local Jinni shell in it.
//
// Self-contained: the Jinni engine ships inside this extension as a Python wheel (engine/*.whl). On first use the
// extension creates a private virtual environment in VS Code's global storage and installs the wheel there, so a
// friend only needs Python 3.10+ installed. The optional local AI model is a separate one-click install.
//
// Dev builds (tools/build_vsix.py --dev) instead carry engine.json pointing at a local checkout.
"use strict";

const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");
const cp = require("child_process");

const PROFILE_NAME = "Jinni";
const IS_WIN = process.platform === "win32";
let output;
let setupPromise = null;

function log(msg) {
  if (!output) output = vscode.window.createOutputChannel("Jinni");
  output.appendLine(msg);
}

// ------------------------------------------------------------------ locating the engine

function devEngine() {
  try {
    return JSON.parse(fs.readFileSync(path.join(__dirname, "engine.json"), "utf8"));
  } catch {
    return null;
  }
}

function bundledWheel() {
  const dir = path.join(__dirname, "engine");
  try {
    const whl = fs.readdirSync(dir).filter((f) => f.endsWith(".whl")).sort().pop();
    return whl ? path.join(dir, whl) : null;
  } catch {
    return null;
  }
}

function venvDir(context) {
  return path.join(context.globalStorageUri.fsPath, "venv");
}

function venvPython(context) {
  return IS_WIN ? path.join(venvDir(context), "Scripts", "python.exe") : path.join(venvDir(context), "bin", "python");
}

function stampPath(context) {
  return path.join(context.globalStorageUri.fsPath, "installed.json");
}

function readStamp(context) {
  try {
    return JSON.parse(fs.readFileSync(stampPath(context), "utf8"));
  } catch {
    return {};
  }
}

function run(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    log(`$ ${cmd} ${args.join(" ")}`);
    const p = cp.spawn(cmd, args, Object.assign({ windowsHide: true }, opts));
    let out = "";
    p.stdout && p.stdout.on("data", (d) => { out += d; log(String(d).trimEnd()); });
    p.stderr && p.stderr.on("data", (d) => { out += d; log(String(d).trimEnd()); });
    p.on("error", (e) => resolve({ code: -1, out: String(e) }));
    p.on("close", (code) => resolve({ code, out }));
  });
}

async function findBasePython() {
  const tries = IS_WIN ? [["py", ["-3"]], ["python", []], ["python3", []]] : [["python3", []], ["python", []]];
  const probe = "import sys; print(sys.version_info >= (3, 10), sys.executable)";
  for (const [exe, pre] of tries) {
    const r = await run(exe, [...pre, "-c", probe]);
    if (r.code === 0 && r.out.trim().startsWith("True")) return [exe, pre];
  }
  return null;
}

/** -> {python, env} ready to launch `python -m jinni`, or null if setup failed / was declined. */
async function ensureEngine(context) {
  const cfg = vscode.workspace.getConfiguration("jinni");
  const env = { PYTHONIOENCODING: "utf-8" };
  if (cfg.get("pythonPath")) return { python: cfg.get("pythonPath"), env };
  const dev = devEngine();
  if (dev) {
    env.PYTHONPATH = dev.root + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : "");
    return { python: dev.python, env };
  }
  const wheel = bundledWheel();
  const stamp = readStamp(context);
  if (wheel && stamp.wheel === path.basename(wheel) && fs.existsSync(venvPython(context))) {
    return { python: venvPython(context), env };
  }
  if (!setupPromise) setupPromise = setup(context, wheel).finally(() => { setupPromise = null; });
  const ok = await setupPromise;
  return ok ? { python: venvPython(context), env } : null;
}

async function setup(context, wheel) {
  if (!wheel) {
    vscode.window.showErrorMessage("Jinni: this build of the extension has no bundled engine.");
    return false;
  }
  return vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "Setting up Jinni (one time)", cancellable: false },
    async (progress) => {
      progress.report({ message: "looking for Python 3.10+…" });
      const base = await findBasePython();
      if (!base) {
        const get = "Get Python";
        const pick = await vscode.window.showErrorMessage(
          "Jinni needs Python 3.10 or newer. Install it (tick 'Add to PATH'), then open a Jinni terminal again.", get);
        if (pick === get) vscode.env.openExternal(vscode.Uri.parse("https://www.python.org/downloads/"));
        return false;
      }
      fs.mkdirSync(context.globalStorageUri.fsPath, { recursive: true });
      if (!fs.existsSync(venvPython(context))) {
        progress.report({ message: "creating a private environment…" });
        const r = await run(base[0], [...base[1], "-m", "venv", venvDir(context)]);
        if (r.code !== 0) return fail("could not create the virtual environment");
      }
      progress.report({ message: "installing Jinni (about a minute)…" });
      const py = venvPython(context);
      await run(py, ["-m", "pip", "install", "--disable-pip-version-check", "-q", "--upgrade", "pip"]);
      const r = await run(py, ["-m", "pip", "install", "--disable-pip-version-check", "--force-reinstall",
        "--no-warn-script-location", wheel]);
      if (r.code !== 0) return fail("pip could not install Jinni");
      fs.writeFileSync(stampPath(context), JSON.stringify({ wheel: path.basename(wheel), at: Date.now() }));
      const ai = "Add the local AI model";
      vscode.window
        .showInformationMessage("Jinni is ready. Type what you want, press → for a ghost suggestion, → again to make it real.", ai)
        .then((pick) => { if (pick === ai) vscode.commands.executeCommand("jinni.enableAI"); });
      return true;
    });
}

function fail(why) {
  const show = "Show log";
  vscode.window.showErrorMessage(`Jinni setup failed: ${why}.`, show).then((p) => { if (p === show) output.show(); });
  return false;
}

// ------------------------------------------------------------------ terminals

function shellArgs() {
  const cfg = vscode.workspace.getConfiguration("jinni");
  const args = ["-m", "jinni"];
  if (cfg.get("shell")) args.push("--shell", cfg.get("shell"));
  if (!cfg.get("localModel")) args.push("--no-ai");
  return args;
}

async function terminalOptions(context, cwd) {
  const eng = await ensureEngine(context);
  if (!eng) return null;
  const opts = { name: PROFILE_NAME, shellPath: eng.python, shellArgs: shellArgs(), env: eng.env,
    iconPath: new vscode.ThemeIcon("sparkle") };
  if (cwd) opts.cwd = cwd;
  return opts;
}

function workspaceCwd() {
  const f = vscode.workspace.workspaceFolders;
  return f && f.length ? f[0].uri.fsPath : undefined;
}

function platformKey() {
  return IS_WIN ? "windows" : process.platform === "darwin" ? "osx" : "linux";
}

async function makeDefault(context) {
  const eng = await ensureEngine(context);
  if (!eng) return;
  const term = vscode.workspace.getConfiguration("terminal.integrated");
  const key = platformKey();
  const profiles = Object.assign({}, term.get(`profiles.${key}`) || {});
  profiles[PROFILE_NAME] = { path: eng.python, args: shellArgs(), env: eng.env, icon: "sparkle" };
  await term.update(`profiles.${key}`, profiles, vscode.ConfigurationTarget.Global);
  await term.update(`defaultProfile.${key}`, PROFILE_NAME, vscode.ConfigurationTarget.Global);
  vscode.window.showInformationMessage("Jinni is now your default terminal. New terminals (Ctrl+`) open in Jinni.");
}

async function restoreDefault() {
  const term = vscode.workspace.getConfiguration("terminal.integrated");
  const key = platformKey();
  if (term.get(`defaultProfile.${key}`) === PROFILE_NAME) {
    await term.update(`defaultProfile.${key}`, undefined, vscode.ConfigurationTarget.Global);
  }
  vscode.window.showInformationMessage("New terminals use VS Code's usual default shell again.");
}

async function enableAI(context) {
  const eng = await ensureEngine(context);
  if (!eng) return;
  const ok = await vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "Jinni: installing the local AI model runtime (~1 GB)" },
    async () => {
      const pip = [eng.python, ["-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location"]];
      const torch = process.platform === "darwin" ? ["torch"]
        : ["torch", "--index-url", "https://download.pytorch.org/whl/cpu"];  // CPU build: much smaller
      let r = await run(pip[0], [...pip[1], ...torch], { env: Object.assign({}, process.env, eng.env) });
      if (r.code !== 0) return false;
      r = await run(pip[0], [...pip[1], "transformers"], { env: Object.assign({}, process.env, eng.env) });
      return r.code === 0;
    });
  if (!ok) return fail("could not install torch/transformers");
  await vscode.workspace.getConfiguration("jinni").update("localModel", true, vscode.ConfigurationTarget.Global);
  vscode.window.showInformationMessage(
    "Local AI enabled. New Jinni terminals add a ✦ model suggestion (the ~1 GB model downloads on first use).");
}

async function editCommands() {
  const home = process.env.JINNI_HOME || path.join(os.homedir(), ".jinni");
  const file = path.join(home, "commands.json");
  if (!fs.existsSync(file)) {
    fs.mkdirSync(home, { recursive: true });
    fs.writeFileSync(file, JSON.stringify({ commands: [] }, null, 2));
  }
  await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(file));
}

function activate(context) {
  context.subscriptions.push(
    vscode.window.registerTerminalProfileProvider("jinni.terminal", {
      async provideTerminalProfile() {
        const opts = await terminalOptions(context);
        return opts ? new vscode.TerminalProfile(opts) : undefined;
      },
    }),
    vscode.commands.registerCommand("jinni.open", async () => {
      const opts = await terminalOptions(context, workspaceCwd());
      if (opts) vscode.window.createTerminal(opts).show();
    }),
    vscode.commands.registerCommand("jinni.makeDefault", () => makeDefault(context)),
    vscode.commands.registerCommand("jinni.restoreDefault", restoreDefault),
    vscode.commands.registerCommand("jinni.enableAI", () => enableAI(context)),
    vscode.commands.registerCommand("jinni.editCommands", editCommands),
    vscode.commands.registerCommand("jinni.reinstall", async () => {
      try { fs.rmSync(stampPath(context), { force: true }); } catch { /* ignore */ }
      if (await ensureEngine(context)) vscode.window.showInformationMessage("Jinni engine reinstalled.");
    })
  );
  // first install: say hello once, with the shortest possible tour
  if (!context.globalState.get("welcomed")) {
    context.globalState.update("welcomed", true);
    const open = "Open Jinni";
    vscode.window
      .showInformationMessage("Jinni installed: a terminal you talk to. Try “start python program”, then press →.", open)
      .then((p) => { if (p === open) vscode.commands.executeCommand("jinni.open"); });
  }
}

function deactivate() {}

module.exports = { activate, deactivate };
