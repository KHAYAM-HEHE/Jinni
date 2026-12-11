// Khadim Terminal: adds "Khadim" to VS Code's terminal profiles (+ ▾ menu) and runs the local Khadim shell in it.
// The shell itself is the Python program in the Khadim folder; this extension only launches it, so the terminal,
// the standalone `khadim` command and the Windows Terminal profile all share one memory (~/.khadim).
"use strict";

const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");
const cp = require("child_process");

const PROFILE_NAME = "Khadim";

function readEngine() {
  // written by tools/build_vsix.py: where the Khadim engine lives and which Python ran the installer
  try {
    return JSON.parse(fs.readFileSync(path.join(__dirname, "engine.json"), "utf8"));
  } catch {
    return {};
  }
}

function settings() {
  const cfg = vscode.workspace.getConfiguration("khadim");
  const engine = readEngine();
  const python = cfg.get("pythonPath") || engine.python || (process.platform === "win32" ? "python" : "python3");
  const args = ["-m", "khadim"];
  const shell = cfg.get("shell");
  if (shell) args.push("--shell", shell);
  if (!cfg.get("localModel", true)) args.push("--no-ai");
  const env = { PYTHONIOENCODING: "utf-8" };
  if (engine.root) {
    env.PYTHONPATH = engine.root + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : "");
  }
  return { python, args, env, root: engine.root };
}

function terminalOptions(cwd) {
  const s = settings();
  const opts = {
    name: PROFILE_NAME,
    shellPath: s.python,
    shellArgs: s.args,
    env: s.env,
    iconPath: new vscode.ThemeIcon("sparkle"),
  };
  if (cwd) opts.cwd = cwd;
  return opts;
}

let checked = false;

function checkEngine() {
  if (checked) return;
  checked = true;
  const s = settings();
  cp.execFile(s.python, ["-c", "import khadim, prompt_toolkit, numpy, sklearn"],
    { env: Object.assign({}, process.env, s.env), timeout: 30000, windowsHide: true },
    (err) => {
      if (!err) return;
      const install = "Install Khadim";
      vscode.window
        .showErrorMessage(
          `Khadim can't start with ${s.python}: the Khadim engine or its packages are missing.`,
          ...(s.root ? [install] : []),
          "Settings"
        )
        .then((pick) => {
          if (pick === install) {
            const t = vscode.window.createTerminal({ name: "Khadim setup" });
            t.show();
            t.sendText(`& "${s.python}" -m pip install --user -e "${s.root}"`);
            checked = false;
          } else if (pick === "Settings") {
            vscode.commands.executeCommand("workbench.action.openSettings", "khadim.");
          }
        });
    });
}

function platformKey() {
  return process.platform === "win32" ? "windows" : process.platform === "darwin" ? "osx" : "linux";
}

async function makeDefault() {
  const s = settings();
  const term = vscode.workspace.getConfiguration("terminal.integrated");
  const key = platformKey();
  const profiles = Object.assign({}, term.get(`profiles.${key}`) || {});
  profiles[PROFILE_NAME] = { path: s.python, args: s.args, env: s.env, icon: "sparkle" };
  await term.update(`profiles.${key}`, profiles, vscode.ConfigurationTarget.Global);
  await term.update(`defaultProfile.${key}`, PROFILE_NAME, vscode.ConfigurationTarget.Global);
  vscode.window.showInformationMessage("Khadim is now your default terminal. New terminals (Ctrl+`) open in Khadim.");
}

async function restoreDefault() {
  const term = vscode.workspace.getConfiguration("terminal.integrated");
  const key = platformKey();
  if (term.get(`defaultProfile.${key}`) === PROFILE_NAME) {
    await term.update(`defaultProfile.${key}`, undefined, vscode.ConfigurationTarget.Global);
  }
  vscode.window.showInformationMessage("New terminals use VS Code's usual default shell again.");
}

async function editCommands() {
  const home = process.env.KHADIM_HOME || path.join(os.homedir(), ".khadim");
  const file = path.join(home, "commands.json");
  if (!fs.existsSync(file)) {
    fs.mkdirSync(home, { recursive: true });
    fs.writeFileSync(file, JSON.stringify({ commands: [] }, null, 2));
  }
  const doc = await vscode.workspace.openTextDocument(file);
  await vscode.window.showTextDocument(doc);
}

function workspaceCwd() {
  const f = vscode.workspace.workspaceFolders;
  return f && f.length ? f[0].uri.fsPath : undefined;
}

function activate(context) {
  context.subscriptions.push(
    vscode.window.registerTerminalProfileProvider("khadim.terminal", {
      provideTerminalProfile() {
        checkEngine();
        return new vscode.TerminalProfile(terminalOptions());
      },
    }),
    vscode.commands.registerCommand("khadim.open", () => {
      checkEngine();
      const t = vscode.window.createTerminal(terminalOptions(workspaceCwd()));
      t.show();
    }),
    vscode.commands.registerCommand("khadim.makeDefault", makeDefault),
    vscode.commands.registerCommand("khadim.restoreDefault", restoreDefault),
    vscode.commands.registerCommand("khadim.editCommands", editCommands)
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
