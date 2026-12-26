<p align="center"><img src="docs/icon.png" width="96" alt="Jinni icon"></p>

<h1 align="center">Jinni</h1>
<p align="center"><b>A terminal you talk to.</b> Type what you want and press → to get the command.<br>
It learns your habits, reads your project, and runs 100% locally.</p>

<p align="center"><img src="docs/demo.gif" alt="Jinni demo: type a request, get a faded ghost command, press right arrow to make it real"></p>

```
C:\project> start the dev server          <- you type a request
C:\project> npm run dev                    <- press ->: one faded "ghost" on the same line,
# package.json script "dev": vite           its comment underneath (up/down swap in the next one)
C:\project> npm run dev                    <- press -> again: real, editable text. Enter runs it.
```

There's no cloud and no API key, and nothing leaves your machine. Jinni combines over 600 hand-written recipes, a searchable library of about 31,000 documented commands for thousands of tools, small embeddings running in pure numpy, your own history and your project's files. An optional 0.5B code model adds one extra suggestion.

## Install

**VS Code (easiest).** Download `jinni-terminal-<version>.vsix` from [Releases](https://github.com/KHAYAM-HEHE/Jinni/releases) and install it:

```
code --install-extension jinni-terminal-0.6.0.vsix
```

or open the Extensions view, click **…**, then **Install from VSIX…**. Then pick **Jinni** in the terminal **+ ▾** menu (or press `Ctrl+Alt+K`). The first launch sets up its own private Python environment, which takes about a minute. You only need [Python 3.10+](https://www.python.org/downloads/) installed.

**Any terminal, on Windows, Linux or macOS (pip):**

```
pip install jinni-shell
jinni
```

On Windows it starts in PowerShell; on Linux and macOS it starts in bash. Commands that differ between systems are adjusted for yours:

| | Windows (PowerShell) | Linux | macOS |
|---|---|---|---|
| "open this folder" | `Invoke-Item .` | `xdg-open .` | `open .` |
| "install go" | `winget install GoLang.Go` | `sudo apt install -y golang-go` (or dnf / pacman / zypper) | `brew install go` |
| "copy notes.txt to clipboard" | `Get-Content notes.txt -Raw \| Set-Clipboard` | `xclip -selection clipboard < notes.txt` | `pbcopy < notes.txt` |
| "compile and run main.cpp" | `g++ … -o main.exe; if ($?) { .\main.exe }` | `g++ … -o main && ./main` | same as Linux |

Add the optional local AI model with `pip install "jinni-shell[ai]"`, or in VS Code run **Jinni: Add the Local AI Model**.

**From a checkout on Windows** (adds a Windows Terminal profile, the `jinni` command and a dev build of the extension):

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1        # -Uninstall to remove
```

Everything Jinni learns lives in `~/.jinni`, which the VS Code terminal, the `jinni` command and the Windows Terminal profile all share.

## Your own commands

Merge several steps into one command with variables:

```
:def go app mode=debug = npm run build -- --mode {mode} && node {app} --{mode}   # build and run an app
go server                 # app=server, mode=debug
go server release         # positional
go server mode=release    # by name
```

- Steps are joined with `&&`. They run in order and stop at the first failure.
- `{x}` is a variable. Variables you don't declare in the header become required ones.
- A step can call another of your commands, so `:def ship target = build && test && deploy {target}` works.
- `:def NAME` asks for the steps one at a time. `:def NAME from last 3` turns your last 3 commands into a combo.
- `:mine` lists your commands and `:undef NAME` deletes one. They are stored in `~/.jinni/commands.json`.
- Natural language finds them too: once `go` has the description "build and run an app", typing "build and run the server" suggests `go <app>`.
- `:teach start my server = npm run dev` makes that phrase suggest that command first.

**Shells:** PowerShell is the default. Switch with `:ps`, `:cmd` or `:bash`. A combo always runs in the shell it was defined in.

## Every language you use

Say it the way you'd say it. Jinni finds the source file in the folder, names the program after it, and uses the right toolchain for your shell. In PowerShell, "then run it" is written `; if ($?) { … }`, so the program only runs if the build worked.

| Language | You type | Jinni suggests |
|---|---|---|
| C++ | "compile and run my c++ program" (in a folder with `hello.cpp`) | `g++ -std=c++17 -Wall -g hello.cpp -o hello.exe; if ($?) { .\hello.exe }` |
| C | "gcc compile" | `gcc -Wall -g prog.c -o prog.exe` |
| Go | "run the go program" / "go get github.com/gin-gonic/gin" | `go run main.go` / `go get github.com/gin-gonic/gin` |
| Java | "compile and run" (with `Main.java`) / "run app.jar" | `javac Main.java; if ($?) { java Main }` / `java -jar app.jar` |
| Python | "make an exe from app.py" / "run pytest" | `pyinstaller --onefile app.py` / `python -m pytest` |
| Rust | "run main.rs" / "add rust crate serde" | `rustc main.rs; if ($?) { .\main.exe }` / `cargo add serde` |
| TypeScript, C#, Kotlin, Ruby, PHP | "run index.ts", "new c# project called api", "run script.rb"… | `npx tsx index.ts`, `dotnet new console -n api`, `ruby script.rb`… |
| Julia, R, Lua, Perl, Elixir, Erlang, Haskell, Scala, Clojure, Groovy, Swift, Zig, Nim, Dart, OCaml, F#, Crystal, D, V, Odin, Mojo, Racket, Lisp, Scheme, Prolog, Tcl, Raku, Fortran, Pascal, COBOL, Ada, CUDA, Solidity, Octave, assembly, LaTeX, Typst… | "run fib.jl", "compile and run sim.f90", "elixir repl" | `julia fib.jl`, `gfortran sim.f90 -o sim.exe; if ($?) { .\sim.exe }`, `iex.bat` |

Build tools are covered too: CMake, make, Maven, Gradle, Cargo, `go mod`, npm/pnpm and dotnet. So are versions ("go version" gives `go version`, not `go --version`) and installing a toolchain ("install go" gives `winget install GoLang.Go`, or `apt` in bash).

Starting something new works the same way: "new nextjs app called shop", "create a rails app named store", "new flutter app called todo" and about 40 more.

## Every other tool

When its own recipes don't cover a request, Jinni searches a library of about 31,000 documented commands on your computer and fits your file names, ports and names into the closest one:

| You type | Jinni suggests |
|---|---|
| "terraform list workspaces" | `terraform workspace list` |
| "extract audio from clip.mp4 with ffmpeg" | an `ffmpeg -i clip.mp4 …` command |
| "create a postgres database called shop" | `createdb shop` |
| "helm list releases" | `helm list` |

These come from [tldr-pages](https://github.com/tldr-pages/tldr) (CC BY 4.0, see [THIRD_PARTY.md](THIRD_PARTY.md)) plus our own additions. They're checked for shell and system, but unlike the recipes they aren't run by our tests, so read the comment before you press Enter. They're marked `◦` in `jinni -q`. Tools you use often, and tools the current project uses, rank higher.

**Your company's own tool, or something brand new?** `:learn TOOL` runs `TOOL --help` once, reads the commands and options out of it, and suggests them from then on. `:learn` lists what you added, `:unlearn TOOL` forgets it.

**`:examples`** lists what you can say for each language. **`:examples go`** shows every Go phrase with the command it produces.

## It knows the folder you're in

Jinni reads the current folder and turns it into ready-made commands. After a `cd`, a faded one-line summary such as `# pnpm project (vite) · scripts: dev, build, test` shows what it found.

| Found | Example request → suggestion |
|---|---|
| `package.json` scripts and lockfile | "start the dev server" → `pnpm run dev`. Plain `npm …` recipes are rewritten to pnpm, yarn or bun |
| `node_modules` missing | press **→** on an empty line → `pnpm install` |
| Python venv (`.venv`, `venv`…) | "run the tests" → `.\.venv\Scripts\python -m pytest`. "activate the venv" → `.\.venv\Scripts\Activate.ps1` |
| FastAPI / Flask / Streamlit / Django | "start the server" → `… -m uvicorn main:app --reload`, `manage.py runserver`… |
| `docker-compose.yml` services | "show logs of db" → `docker compose logs -f db` |
| Makefile / justfile targets | "deploy" → `make deploy` |
| Cargo, Go, .NET, Maven/Gradle, CMake, Flutter | "run it" → `cargo run`, `go run .`, `dotnet run`, `flutter run`… |
| Rails, Laravel, Symfony, Phoenix, Angular, Expo, Nx, Turborepo, Prisma… | "migrate the database" → `php artisan migrate`, `bundle exec rails db:migrate`, `npx prisma migrate dev`… |
| Terraform, Pulumi, CDK, Ansible, Helm, Kustomize, Vagrant, Cloudflare, Firebase, Fly.io… | "what would change" → `terraform plan`. "deploy it" → `kubectl apply -k .`, `fly deploy`… |
| uv, Poetry, PDM, Pipenv, conda, tox, dbt, DVC, Alembic… | "install dependencies" → `uv sync`, `poetry install`… |
| Elixir, Haskell, Scala, Zig, Swift, Clojure, OCaml, Nim, Gleam, Julia, R… projects | "run the tests" → `mix test`, `stack test`, `zig build test`… |
| Bazel, Meson, Conan, PlatformIO, ESP-IDF, Godot, Foundry, Hugo, Nix… | "flash the board" → `pio run -t upload` |
| Task files (Taskfile, mise, Rakefile, Deno tasks, Composer scripts) | "seed" → `task seed` |
| Loose source files (`hello.cpp`, `main.go`, `Main.java`…) | press **→** on an empty line → compile-and-run for that language |
| README code blocks | "seed the database" → the `pnpm run db:seed` line from the README |

The folder also settles ambiguous requests: "install requests" means `pip install requests` in a Python project. Recipes whose program isn't installed are ranked lower and say so.

## Talk to it however you talk

You don't have to phrase things nicely. Everything below runs locally, in plain Python, before any model is involved.

| You type | Jinni does |
|---|---|
| `instal reqests`, `delte notes.txt`, `opne youtube` | Fixes the typo, and says so in the comment: `(read "instal" as "install")`. Only the words that choose the command are corrected. Your names are never changed (`switch to mian` stays `mian`). |
| `yo jinni can you please list everything in here thanks` | Ignores the filler and shows `Get-ChildItem .` |
| `run`, `build it`, `test` | Reads it through the folder you're in: `g++ … && .\main.exe` next to `main.cpp`, `npm run test` in a Node project. |
| `grep TODO app.py`, `which python`, `cat notes.txt` | Translates the bash you already know into PowerShell or cmd. |
| `kubectl get pods` | A real command for a tool you have installed is offered exactly as typed (never for `format`, `del`, `shutdown` and the like). |
| `hi`, `thanks`, `tell me a joke`, `what is 12*(3+4)`, `how do i exit vim` | Answers in one line under the prompt instead of inventing a command. |
| `asdkjhasd`, `order a pizza`, `format c drive` | Shows nothing rather than a wrong guess, and the local model gets a turn if it's on. Wiping `/`, `C:\` or your home folder is never offered. |

It also covers everyday jobs: opening sites (`open github`), searching Google or YouTube, converting media (`convert video.mp4 to gif` with ffmpeg, images with ImageMagick), timers, volume, wifi, screenshots, `.gitignore`, hello-world starters in seven languages, tags, rebases and cherry-picks.

## It learns your habits

- **Next command:** press **→** on an **empty** line. It shows what you usually run next, learned per folder from your own command sequences (after `git add .` comes your usual `git commit …`).
- **Typo fixes:** `gti status` shows `git status` as a ghost straight away. A failed command whose file or folder name was wrong (`python rnu.py`, `cd tset`) brings up the corrected command as a ghost on the next prompt. Press **→** and **⏎**.
- **Memory by analogy:** if you once ran `python --version` for "check python version", then "check docker version" gives `docker --version`. The remembered command is adapted to the one word that changed; remembered commands are not reused for requests that only look similar.
- **Per folder:** "run it" learns a different command in each project.

## How it works

| Stage | What you see | Keys |
|---|---|---|
| **Prompt** | You type a request, e.g. `kill chrome` or `what is using port 3000` | **→** at the end of the line (or **⏎** on plain English) shows suggestions. **↑↓** browses history |
| **Ghost** | Your request is replaced on the same line by one faded suggestion. Its faded `# comment` is on the line below. ↑↓ swap in the next one | **↑↓** cycles through suggestions. **→** accepts one. **←**/**esc** goes back to your text. Typing anything edits the request |
| **Solid** | The command becomes real, editable text and the comment disappears | **⏎** runs it. **←** (on unedited text, or at column 0) goes back to the ghost. **tab** jumps to the next `<placeholder>`. **esc** returns to the prompt |

Other behaviour:
- **Raw commands work as usual.** `git status`, `dir /b`, `Get-Process` and `ls -la` run directly. To force raw mode, prefix the line with `!`. To force suggestions, prefix it with `?`.
- **Destructive suggestions need two presses.** Deleting, killing, `git reset --hard`, force pushes, `terraform destroy`, `kubectl delete`, `curl … | sh` and `>` onto an existing file all need **⏎** twice. A command you type yourself and run directly is not held up. Destructive recipes are only suggested when your request uses a destructive word (delete, kill, wipe…).
- **Missing slots appear as placeholders.** For example, `<file>` is highlighted and Jinni won't run the command until you fill it in (**tab** jumps to it).
- **Builtins act on the shell itself.** These are `cd` (including `cd -`, `cd /d`, `Set-Location`), `set X=Y`, `$env:X = ...`, `export X=Y`, and venv `activate`/`deactivate`. They update Jinni's own state, just like a real shell. On Linux and macOS that includes `pushd`/`popd`, a `cd` inside a longer command (`mkdir app && cd app`), and anything bash has to work out first (`cd $(git rev-parse --show-toplevel)`, `export A=1 B=2`).

Suggestion sources, as listed by `jinni -q`: `•` one of Jinni's own recipes, `◦` an example from the library, `★` something you ran before, `◆` this folder's project, `↻` your habits, `✚` a typo fix, `⚙` one of your own commands, `›` your own command line as typed, and `✦` the local language model.

**Ranking:** besides embedding similarity, each recipe is scored on *coverage*. Every meaningful word you type must either be explained by the recipe or be consumed as a slot value; otherwise the recipe loses points. This is why "docker version" no longer turns into `docker build -t version`.

## Architecture

```
request ──► slot extractor ──► hybrid retriever ──► slot filler + ranker ──► ghost suggestions
             (paths, files,     TF-IDF word+char      (fills {{slots}} per       ▲
              exts, sizes,      + MiniLM dense         shell flavor, scores      │ async, appended
              durations, ports, over 600 recipes       evidence, danger,         │ when ready
              hosts, quotes…)   + 31k library          context)                  │
                                + personal memory                                │
                                        └──── top recipes as few-shot ──► local LLM (Qwen2.5-Coder 0.5B)
```

- **`jinni/kb.py`** is the knowledge base: over 600 recipes. Each recipe has intents, a comment template and templates for `cmd`, `ps` and `sh` with typed `{{slots}}`. The slot type comes from the slot name (`file`, `path`, `ext`, `size`, `days`, `port`, `host`, `pattern`…). A recipe can also set per-entry defaults and regexes. If a recipe has no `cmd` template, its PowerShell one is wrapped automatically.
- **`jinni/stacks.py`** holds the languages, installers, project starters and project types as plain tables. Adding support for another one is a single row.
- **`jinni/library.py`** searches the bundled examples (vectors reduced to 128 dimensions and stored as bytes, about 6 MB in all), filters them by shell and system, and fits your values in. **`jinni/learn.py`** adds tools from their `--help`.
- **`jinni/slots.py`** handles slot extraction and filling. It pulls typed values from the request: `"larger than 1.5gb"` becomes a size, `"last 3 days"` becomes days, `the src folder` becomes a path, `python files` becomes `py`, and `port 8080`, `google.com`, quoted text and existing filenames are all recognized. It then renders each value for the active shell (WSL `/mnt/c/...` paths, `%USERPROFILE%`, `-size +100M`, `100MB`, quoting).
- **`jinni/retriever.py`** does hybrid retrieval. TF-IDF uses synonym-normalized word n-grams plus char n-grams. **all-MiniLM-L6-v2** embeddings run in **pure numpy** (`jinni/minilm.py`, no torch import), so the model loads in about 2 s and embeds a query in about 15 ms. The personal **memory** stores every request→command pair you actually ran, and later retrieval ranks those first.
- **`jinni/llm.py`** is an optional generator. **Qwen2.5-Coder-0.5B-Instruct** runs in a separate worker process (transformers), so its slow imports never stutter the prompt. The top retrieved recipes become its few-shot context. Its output is checked against the real list of installed cmdlets and executables before it is shown as a `✦` suggestion. An Ollama backend is also supported.
- **`jinni/ui.py`** is a prompt_toolkit line editor that implements the three-stage state machine.
- **`jinni/executor.py`** runs commands through `cmd.exe /s /c`, `powershell -EncodedCommand` (robust quoting) or bash. For bash it prefers the first real WSL distro (skipping `docker-desktop`) and falls back to Git Bash, and it renders paths to match: `/mnt/c/...` under WSL, `/c/...` under Git Bash. It also handles the builtins and the "is this English or a command?" classifier.

Retrieval eval (`tests/eval_retrieval.py`, 76 paraphrased requests): hybrid gets **100% top-1** with every slot filled correctly. Sparse-only gets 91% top-1 and 97% top-3. The language test (`tests/test_languages.py`) checks 69 requests across 10 languages in real project folders.

## Run it

```bat
cd jinni
python -m jinni                 :: or double-click / PATH-add jinni.bat
python -m jinni --shell cmd     :: generate & run cmd.exe commands   (also: ps, bash)
python -m jinni --no-ai         :: skip the local LLM (retrieval only, lightest)
python -m jinni -q "find files larger than 100mb"   :: one-shot: print suggestions (add --ai to ask the local model too)
python -m jinni doctor         :: check that everything works
```

Inside the shell: `:help`, `:shell cmd|ps|bash`, `:learn TOOL`, `:ai on|off`, `:status`, `:doctor`, `:memory`, `:forget`, `exit`.

**Use it as your default terminal.** In Windows Terminal, open Settings → Add a new profile, and set the command line to:
```
python -m jinni
```
with the starting directory set to this folder (or use the full path to `jinni.bat`).

**Requirements:** Python 3.10+ with `prompt_toolkit numpy pygments tokenizers safetensors huggingface_hub`. The `✦` generator also needs `torch transformers`. On first use, the models download from Hugging Face: MiniLM is about 90 MB and Qwen2.5-0.5B about 1 GB. After that, Jinni works offline.

**Choosing the local model.** These numbers come from `tests/eval_llm.py`, which sends 12 requests through the real RAG path on a CPU-only Core Ultra 9:

| `llm_model` | size | valid commands | avg latency | notes |
|---|---|---|---|---|
| `Qwen/Qwen2.5-Coder-0.5B-Instruct` (default) | ~1 GB | 12/12 | ~4.4 s | code-tuned, same size. Composes extra flags well (e.g. `--author`) |
| `Qwen/Qwen2.5-0.5B-Instruct` | ~1 GB | 11/12 | ~3.6 s | the previous default |
| `Qwen/Qwen2.5-1.5B-Instruct` | ~3 GB | 12/12 | ~7.4 s | noticeably better at compound requests |

To switch, set `"llm_model"` in `~/.jinni/config.json`. The model's output is always just one extra `✦` option. Retrieval results appear instantly and never wait for it.

**Config** lives in `~/.jinni/config.json` (`flavor`, `ai`, `llm_backend`: `transformers`|`ollama`|`off`, `llm_model`, `ollama_model`, `dense`, `max_suggestions`). History, memory and logs are kept in the same folder.

## Safety and privacy

- **Names can't become commands.** A file called `$(something).txt` or `a & b.txt` is escaped for the shell and the exact spot it lands in. The same goes for names from a project you just cloned. `tests/test_quoting.py` attacks every recipe in all three shells.
- **Passwords and tokens aren't saved.** Lines that look like they contain one stay out of history, memory and habits. This is pattern matching, so it won't catch every secret. If you put one in a `:def` or `:teach`, Jinni saves it but warns you.
- **Your files survive crashes.** They're written in one step, several terminals can share them, and a damaged file is set aside instead of overwritten.
- **When something breaks,** run `jinni doctor`. Errors go to `~/.jinni/jinni.log`, which stays on your computer.

## Tests

```
python tests/test_ui_flow.py        # drives the 3-stage UI with simulated keystrokes
python tests/test_executor.py       # cmd / PowerShell / bash execution + builtins + classifier
python tests/test_unix_shell.py     # Linux / macOS: folders, variables and virtualenvs behave like in a real bash
python tests/test_memory.py         # personal memory ranks your past choices first
python tests/test_usercmds.py       # your own commands (:def combos), :teach, per-folder memory
python tests/test_context.py        # project awareness, typo fixes, next-command prediction, memory analogy
python tests/test_languages.py      # 69 requests across C/C++, Go, Java, Python, Rust, TS, C#, Ruby, PHP
python tests/test_stacks.py         # about 170 requests across 60+ stacks: languages, new projects, project folders, library
python tests/test_library.py ps cmd sh learn  # hostile values against every library example; :learn
python tests/test_languages_run.py  # writes hello-worlds, asks Jinni, runs the answer (skips missing toolchains)
python tests/test_recipes_run.py    # actually executes every read-only recipe in cmd, PowerShell and bash
python tests/test_write_recipes_run.py  # runs the recipes that change files and checks the result; builds hello-worlds
python tests/test_quoting.py        # hostile file names and values against every recipe, in all three shells
python tests/test_reliability.py    # danger rules, secrets, damaged files, two terminals at once, crash recovery
python tests/test_understand.py     # messy requests: typos, filler, slang, chatter, nonsense, dangerous text
python tests/eval_retrieval.py --dense
python tests/eval_llm.py [model]    # generator quality/latency through the RAG path
python tests/render_frames.py       # prints what each stage looks like (needs `pip install pyte`)
python tests/e2e_conpty.py          # runs the real shell in a Windows pseudo-console (needs `pip install pywinpty pyte`)
```

## Extending

To add a recipe in `jinni/kb.py`:
```python
E("ports_udp", ["list udp ports", "show open udp endpoints"],
  "List UDP endpoints",
  cmd="netstat -an -p udp", ps="Get-NetUDPEndpoint", sh="ss -ulnp")
```
For a language, framework or project type, add a row in `jinni/stacks.py` instead. For an example command of any other tool, add a line to `tools/library_extras.txt` and run `tools/build_library.py`.

Then run `python tools/build_index.py` to refresh the shipped embeddings. This step is optional; without it, Jinni recomputes and caches the embeddings on the next start.

## Credits

Created by [Muhammad Ammar Hussain](https://www.linkedin.com/in/muhammad-ammar-hussain-0a20bb326).
