# Jinni: a terminal you talk to

![Jinni demo](https://raw.githubusercontent.com/KHAYAM-HEHE/jinni-assets/main/demo.gif)

Type what you want in plain English. Jinni shows a faded **ghost** command with a comment underneath. Press **→** and it becomes a real command you can edit; press **Enter** to run it.

```
C:\project> start the dev server
C:\project> pnpm run dev                     ← → : ghost suggestion (↑/↓ for the next one)
# package.json script "dev": vite
C:\project> pnpm run dev                     ← → again: real, editable. Enter runs it.
```

- **Runs locally.** It works offline and sends nothing to the cloud. Suggestions come from over 600 hand-written recipes and a built-in library of about 31,000 documented commands, with an optional 0.5B code model.
- **Reads your project.** It picks up package.json scripts, Python virtual environments, Docker Compose services, Makefile targets, Cargo/Go/.NET/Flutter, Rails, Laravel, Terraform, Helm, Elixir, Zig and dozens more, and commands quoted in your README.
- **Learns you.** It remembers your phrasing and your edits per folder. Press **→** on an empty line to predict your next command, and it fixes typos (`gti status` becomes `git status`).
- **Any tool.** If it doesn't know a tool, `:learn TOOL` reads that tool's `--help` and suggests its commands from then on.
- **Your own combos.** `:def go app = npm run build && node {app}` lets you run `go server`.
- **Works in any shell.** It covers PowerShell, cmd and bash/WSL; switch with `:ps`, `:cmd` or `:bash`.

## Getting started

1. You need **Python 3.10+** ([python.org](https://www.python.org/downloads/); tick *Add to PATH*).
2. Open the terminal **+ ▾** menu and pick **Jinni**, or press `Ctrl+Alt+K`. The first launch sets up a private environment, which takes about a minute.
3. Optionally, run **Jinni: Add the Local AI Model** from the command palette to get an extra AI suggestion.

**Jinni: Make Jinni the Default Terminal** makes `` Ctrl+` `` open Jinni. Inside Jinni, type `:help` for every key and command.

## Credits

Created by [Muhammad Ammar Hussain](https://www.linkedin.com/in/muhammad-ammar-hussain-0a20bb326).
