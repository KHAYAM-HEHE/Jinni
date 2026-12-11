# Khadim: a natural-language shell

Khadim is a shell (like cmd, PowerShell or WSL bash) where you type what you want in plain English and get real commands back. You choose a command, edit it if you need to, and run it. It retrieves known commands from a knowledge base (RAG) and fills in their slots from your request. It runs offline on CPU.

```
C:\project> start python program          <- you type a request
C:\project> python run.py                  <- press ->: one faded suggestion on the same line,
# Run the Python script run.py               the faded comment underneath (up/down swap in the next one)
C:\project> python run.py                  <- press -> again: real, editable text, comment gone. Enter runs it.
```

It runs fully locally: no network and no cloud usage. It learns your own phrasing, your edits and your picks, folder by folder.

## Install (Windows Terminal + VS Code + `khadim` command)

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1        # -Uninstall to remove
```

This gives you `khadim` in any terminal, a **Khadim** profile in Windows Terminal, and a **Khadim** entry in VS Code's terminal **+ v** menu (`Ctrl+Alt+K`). From the VS Code command palette, **Khadim: Make Khadim the Default Terminal** makes it the default. All three share one memory in `%USERPROFILE%\.khadim`. The install is editable, so keep this folder where it is (re-run `install.ps1` if you move it).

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
- `:mine` lists your commands and `:undef NAME` deletes one. They are stored in `~/.khadim/commands.json`.
- Natural language finds them too: once `go` has the description "build and run an app", typing "build and run the server" suggests `go <app>`.
- `:teach start my server = npm run dev` makes that phrase suggest that command first.

**Shells:** PowerShell is the default. Switch with `:ps`, `:cmd` or `:bash`. A combo always runs in the shell it was defined in.

## How it works

| Stage | What you see | Keys |
|---|---|---|
| **Prompt** | You type a request, e.g. `kill chrome` or `what is using port 3000` | **→** at the end of the line (or **⏎** on plain English) shows suggestions. **↑↓** browses history |
| **Ghost** | Your request is replaced on the same line by one faded suggestion. Its faded `# comment` is on the line below. ↑↓ swap in the next one | **↑↓** cycles through suggestions. **→** accepts one. **←**/**esc** goes back to your text. Typing anything edits the request |
| **Solid** | The command becomes real, editable text and the comment disappears | **⏎** runs it. **←** (on unedited text, or at column 0) goes back to the ghost. **tab** jumps to the next `<placeholder>`. **esc** returns to the prompt |

Other behaviour:
- **Raw commands work as usual.** `git status`, `dir /b`, `Get-Process` and `ls -la` run directly. To force raw mode, prefix the line with `!`. To force suggestions, prefix it with `?`.
- **Destructive commands need two presses.** `Remove-Item`, `rm -rf`, `taskkill` and `git reset --hard` all need **⏎** twice. Destructive recipes are only suggested when your request uses a destructive word (delete, kill, wipe…).
- **Missing slots appear as placeholders.** For example, `<file>` is highlighted and Khadim won't run the command until you fill it in (**tab** jumps to it).
- **Builtins act on the shell itself.** These are `cd` (including `cd -`, `cd /d`, `Set-Location`), `set X=Y`, `$env:X = ...`, `export X=Y`, and venv `activate`/`deactivate`. They update Khadim's own state, just like a real shell.

Suggestion glyphs: `•` is a knowledge-base recipe, `★` is a command you ran before for a similar request, and `✦` comes from the local language model.

## Architecture

```
request ──► slot extractor ──► hybrid retriever ──► slot filler + ranker ──► ghost suggestions
             (paths, files,     TF-IDF word+char      (fills {{slots}} per       ▲
              exts, sizes,      + MiniLM dense         shell flavor, scores      │ async, appended
              durations, ports, over ~230 recipes      evidence, danger,         │ when ready
              hosts, quotes…)   + personal memory      context)                  │
                                        └──── top recipes as few-shot ──► local LLM (Qwen2.5 0.5B)
```

- **`khadim/kb.py`** is the knowledge base: about 230 recipes. Each recipe has intents, a comment template and templates for `cmd`, `ps` and `sh` with typed `{{slots}}`. The slot type comes from the slot name (`file`, `path`, `ext`, `size`, `days`, `port`, `host`, `pattern`…). A recipe can also set per-entry defaults and regexes. If a recipe has no `cmd` template, its PowerShell one is wrapped automatically.
- **`khadim/slots.py`** handles slot extraction and filling. It pulls typed values from the request: `"larger than 1.5gb"` becomes a size, `"last 3 days"` becomes days, `the src folder` becomes a path, `python files` becomes `py`, and `port 8080`, `google.com`, quoted text and existing filenames are all recognized. It then renders each value for the active shell (WSL `/mnt/c/...` paths, `%USERPROFILE%`, `-size +100M`, `100MB`, quoting).
- **`khadim/retriever.py`** does hybrid retrieval. TF-IDF uses synonym-normalized word n-grams plus char n-grams. **all-MiniLM-L6-v2** embeddings run in **pure numpy** (`khadim/minilm.py`, no torch import), so the model loads in about 2 s and embeds a query in about 15 ms. The personal **memory** stores every request→command pair you actually ran, and later retrieval ranks those first.
- **`khadim/llm.py`** is an optional generator. **Qwen2.5-0.5B-Instruct** runs in a separate worker process (transformers), so its slow imports never stutter the prompt. The top retrieved recipes become its few-shot context. Its output is checked against the real list of installed cmdlets and executables before it is shown as a `✦` suggestion. An Ollama backend is also supported.
- **`khadim/ui.py`** is a prompt_toolkit line editor that implements the three-stage state machine.
- **`khadim/executor.py`** runs commands through `cmd.exe /s /c`, `powershell -EncodedCommand` (robust quoting) or bash. For bash it prefers the first real WSL distro (skipping `docker-desktop`) and falls back to Git Bash, and it renders paths to match: `/mnt/c/...` under WSL, `/c/...` under Git Bash. It also handles the builtins and the "is this English or a command?" classifier.

Retrieval eval (`tests/eval_retrieval.py`, 72 paraphrased requests): hybrid gets **99% top-1** with every slot filled correctly. Sparse-only gets 85% top-1 and 97% top-3.

## Run it

```bat
cd khadim
python -m khadim                 :: or double-click / PATH-add khadim.bat
python -m khadim --shell cmd     :: generate & run cmd.exe commands   (also: ps, bash)
python -m khadim --no-ai         :: skip the local LLM (retrieval only, lightest)
python -m khadim -q "find files larger than 100mb"   :: one-shot: print suggestions
```

Inside the shell: `:help`, `:shell cmd|ps|bash`, `:ai on|off`, `:status`, `:memory`, `:forget`, `exit`.

**Use it as your default terminal.** In Windows Terminal, open Settings → Add a new profile, and set the command line to:
```
python -m khadim
```
with the starting directory set to this folder (or use the full path to `khadim.bat`).

**Requirements:** Python 3.10+ with `prompt_toolkit numpy scikit-learn pygments tokenizers safetensors huggingface_hub`. The `✦` generator also needs `torch transformers`. On first use, the models download from Hugging Face: MiniLM is about 90 MB and Qwen2.5-0.5B about 1 GB. After that, Khadim works offline.

**Choosing the local model.** These numbers come from `tests/eval_llm.py`, which sends 12 requests through the real RAG path on a CPU-only Core Ultra 9:

| `llm_model` | size | valid commands | avg latency | notes |
|---|---|---|---|---|
| `Qwen/Qwen2.5-0.5B-Instruct` (default) | ~1 GB | 11/12 | ~3.6 s | light. Good when the retrieved recipes are close to the request |
| `Qwen/Qwen2.5-1.5B-Instruct` | ~3 GB | 12/12 | ~7.4 s | noticeably better at compound requests |

To switch, set `"llm_model"` in `~/.khadim/config.json`. The model's output is always just one extra `✦` option. Retrieval results appear instantly and never wait for it.

**Config** lives in `~/.khadim/config.json` (`flavor`, `ai`, `llm_backend`: `transformers`|`ollama`|`off`, `llm_model`, `ollama_model`, `dense`, `max_suggestions`). History, memory and logs are kept in the same folder.

## Tests

```
python tests/test_ui_flow.py        # drives the 3-stage UI with simulated keystrokes
python tests/test_executor.py       # cmd / PowerShell / bash execution + builtins + classifier
python tests/test_memory.py         # personal memory ranks your past choices first
python tests/test_recipes_run.py    # actually executes every read-only recipe in cmd, PowerShell and bash
python tests/eval_retrieval.py --dense
python tests/eval_llm.py [model]    # generator quality/latency through the RAG path
python tests/render_frames.py       # prints what each stage looks like (needs `pip install pyte`)
python tests/e2e_conpty.py          # runs the real shell in a Windows pseudo-console (needs `pip install pywinpty pyte`)
```

## Extending

To add a recipe in `khadim/kb.py`:
```python
E("ports_udp", ["list udp ports", "show open udp endpoints"],
  "List UDP endpoints",
  cmd="netstat -an -p udp", ps="Get-NetUDPEndpoint", sh="ss -ulnp")
```
Then run `python tools/build_index.py` to refresh the shipped embeddings. This step is optional; without it, Khadim recomputes and caches the embeddings on the next start.
