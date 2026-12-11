# Khadim Terminal for VS Code

Adds **Khadim** to the terminal **+ ▾** menu. Khadim is a local, offline shell where you type what you want in plain English:

```
C:\project> start python program
C:\project> python run.py                      ← press →: a faded suggestion
# Run the Python script run.py                   (↑/↓ swap in the next one)
C:\project> python run.py                      ← press → again: a real, editable command. Enter runs it.
```

- **Khadim: Open Terminal** (`Ctrl+Alt+K`) opens one in your workspace folder.
- **Khadim: Make Khadim the Default Terminal** makes `` Ctrl+` `` open Khadim. **Stop Using Khadim as the Default Terminal** undoes it.
- **Khadim: Edit My Commands** opens `~/.khadim/commands.json`, where your own combos (`:def`) live.

The extension only launches the Khadim program, so the VS Code terminal, the `khadim` command and the Windows Terminal profile all share what Khadim learns from you.

Settings: `khadim.pythonPath`, `khadim.shell` (`ps` | `cmd` | `bash`), `khadim.localModel`.
