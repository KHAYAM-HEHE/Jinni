# Changelog

## Unreleased

Linux and macOS:
- An activated virtualenv is really used. Before, the profile files reset PATH for every command, so `python3` was still the system one. Variables you `export` are kept in the same way.
- `mkdir app && cd app` (and any other `cd` inside a longer command) moves you there.
- `cd My\ Folder`, `cd $(…)`, `cd src*`, `export A=1 B=2`, `export DAY=$(date)` and `unset A B` work. So does `popd`.
- A folder you can't enter, or one that gets deleted while you're in it, no longer breaks the prompt.
- `copy`, `move` and other Windows names are no longer offered as commands in bash.

## 0.6.1

- New description and demo on the extension page.

## 0.6.0
- Works with far more stacks: 40 more languages, about 45 project starters ("new nextjs app called shop") and about 90 more kinds of project folder (Rails, Laravel, Terraform, Helm, Elixir, Zig, uv, PlatformIO, Godot...).
- A built-in library of about 31,000 documented commands answers what the hand-written recipes don't cover. It works offline.
- `:learn TOOL` teaches Jinni a tool it doesn't know by reading that tool's own `--help`.
- Tools you use often, and tools the current project uses, are suggested first.
- More destructive commands ask twice (`vagrant destroy`, `php artisan migrate:fresh`, `podman rm`...).

## 0.5.0
- **Security: file names can't run code.** In earlier versions a file called `$(something).txt` could run `something` when you accepted a suggestion containing it. Every value is now escaped for PowerShell, cmd and bash. Please update.
- More commands ask twice: force pushes, `git checkout -- .`, `find -delete`, `terraform destroy`, `kubectl delete`, `chmod -R`, `curl … | sh`, `iex`, and `>` onto an existing file.
- Lines that look like they contain a password or token are no longer saved to history, memory or habits.
- Settings saved by Windows editors (with a BOM) are read instead of silently ignored, and bad settings are reported.
- Really works offline: with newer `huggingface_hub` versions, Jinni went online at every start and lost its search model without a connection.
- Files are saved in one step, shared safely between terminals, and set aside if damaged. An unexpected error no longer closes the shell.
- `jinni doctor` (or `:doctor`) checks your setup. Errors are logged to `~/.jinni/jinni.log`.
- scikit-learn and scipy are gone, which makes the install about 180 MB smaller, with identical search results.
- `jinni -q` answers without loading the AI model. Add `--ai` to ask it too.
- README commands under a heading are found again, and folder names with spaces work in more recipes.

## 0.4.0
- Understands messy requests. Typos are fixed and the comment says so ("instal reqests" → `pip install requests`). Filler and politeness are ignored, and contractions are understood. Only the words that choose the command are corrected; names are never changed.
- Vague requests ("run", "build it", "test") are read through the folder you're in.
- Bash you already know (`grep`, `which`, `cat`…) is translated in PowerShell and cmd. A real command for an installed tool is offered as typed, except for dangerous tools.
- Says nothing rather than guessing wrong. Nonsense, chatter and low-confidence matches get a one-line reply or hint. Small talk, jokes and arithmetic are answered inline.
- Safer:
  - wiping a root or home folder is never offered;
  - overwriting an existing file asks twice;
  - recipes that rename, move or rewrite files need you to say so;
  - harmless recipes no longer win over a "kill" or "delete" request.
- About 60 new recipes:
  - **Web:** open sites, Google and YouTube search, speed test.
  - **Media:** ffmpeg and ImageMagick conversions, CSV→JSON.
  - **Files:** several folders at once, copy everything, copy or move by type, back up a file, a single line of a file, reverse a file, unzip all, replace across files.
  - **Git:** tag, push tags, rebase, cherry-pick, restore, init + first commit, config, `.gitignore`.
  - **npm:** audit, update, outdated, uninstall, dev dependencies, production start, ESLint, create-next-app.
  - **Other tools:** pip self-upgrade, Python projects, background runs, Docker port mapping, kubectl, Spring Initializr, installing Git and Docker.
  - **System:** wifi on/off, volume, calculator, screenshots, USB devices, MAC address, disk cleanup, timers.
  - **Hello-world starters** in seven languages.
- cmd zip recipes call Windows' own `tar.exe`, so they work even when Git's GNU tar is first on PATH.
- New tests:
  - `test_understand.py`: 63 messy requests plus unit checks.
  - `test_write_recipes_run.py`: runs every file-changing recipe for real in PowerShell, cmd and bash, checks the result, and compiles and runs the hello-worlds.

## 0.3.0
- Every common language: C/C++, Go, Java (javac, jar, Maven, Gradle), Python (pytest, black, ruff, mypy, pdb, PyInstaller, Jupyter), Rust (rustc, Cargo), TypeScript, C#/.NET, Kotlin, Ruby and PHP. Covers run, build, test, format, lint, debug, new project, add dependency, version and installing the toolchain.
- The file you name decides the toolchain: "run main.rs" is rustc, "run app.jar" is `java -jar`.
- Folder-aware: loose `hello.cpp`, `main.go`, `Main.java`… are detected, and → on an empty line offers compile-and-run.
- Commands that need a project file (`go run .` needs `go.mod`, `cargo` needs `Cargo.toml`, …) aren't offered without one.
- "install X" picks pip, npm or winget from the folder and well-known package names.
- `:examples [language]` lists what you can say.
- Linux and macOS: about 55 bash recipes have their own Linux-desktop or macOS version (xdg-open/open, xclip/pbcopy, brew, launchd, BSD `du`/`sed`/`find` flags). On Linux, apt is swapped for dnf, pacman or zypper when that's what the distro uses. Python venvs use `.venv/bin/python`.
- "make file ammar.cpp" creates the file, even in a C++ folder. In cmd an existing file is no longer emptied.
- "open this folder" opens it instead of suggesting `cd .`.
- Fix: compiled programs are started as `.\prog.exe` in cmd as well, so they run even when the current folder isn't searched.

## 0.2.1
- C and C++: "g++ compile", "compile and run my c++ program", gcc, CMake and make. Jinni picks the `.cpp`/`.c` file in the folder and names the program after it.
- Folders with C/C++ sources or a `CMakeLists.txt` are recognised as C/C++ projects.

## 0.2.0
- Self-contained: the Jinni engine ships inside the extension and installs itself into a private environment on first use.
- Optional local AI model, added with one command.
- Project awareness, next-command prediction, typo fixes, and your own `:def` combos.

## 0.1.0
- First version: the Jinni terminal profile.
