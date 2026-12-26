"""The Jinni shell: wires retrieval, slot filling, the local model, the UI and execution."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading

from . import __version__, store
from .danger import DANGER_RE, is_dangerous
from .engine import Candidate, Engine
from .executor import IS_WIN, Executor, which
from .llm import Generator
from .retriever import Memory, Retriever
from .store import log
from .context import ProjectContext
from .slots import GENERIC, STOPWORDS
from .habits import Sequences, suggest_fix
from .library import Library
from .usercmds import MissingArgs, UserCommandError, UserCommands, parse_definition

FLAVOR_ALIASES = {"cmd": "cmd", "bat": "cmd", "ps": "ps", "pwsh": "ps", "powershell": "ps",
                  "sh": "sh", "bash": "sh", "wsl": "sh", "linux": "sh"}

DEFAULT_CONFIG = {
    "flavor": "ps" if IS_WIN else "sh",
    "ai": True,                                   # use the local generator for an extra suggestion
    "llm_backend": "transformers",                # transformers | ollama | off
    "llm_model": "Qwen/Qwen2.5-Coder-0.5B-Instruct",
    "ollama_model": "qwen2.5:0.5b",
    "dense": True,                                # MiniLM dense retrieval
    "max_suggestions": 6,
}

HELP = """\
Jinni - say what you want, get a real command.

  type a request  e.g. "start python program", "kill chrome", "what is using port 3000"
  ->              show the suggestion as faded ghost text (comment on the line below)
  up / down       swap in the next / previous suggestion   (in the prompt: history)
  ->              accept: the ghost turns into a real, editable command
  <-              step back (solid -> ghost -> prompt).  esc jumps straight to the prompt
  tab             in a solid command: jump to the next <placeholder>; otherwise path completion
  enter           run it (destructive commands ask twice)
  !cmd            run text as a raw command, no guessing      ?text   force suggestions

  YOUR OWN COMMANDS (combos with variables)
  :def go app mode=debug = npm run build && node {app} --{mode}   # build and run an app
      then:  go server  |  go server prod  |  go server mode=prod
      steps are joined with &&, run in order, and stop at the first failure;
      a step may call another of your commands.  {x} in a step = variable x
  :def NAME                 define step by step (asks you)
  :def NAME from last 3     make a combo out of the last 3 commands you ran
  :mine                     list your commands          :undef NAME   delete one
  :examples [LANG]          what you can say for python, c++, go, java, rust, c#, ...
  :learn TOOL               read a tool's --help and suggest its commands from now on
  :teach PHRASE = COMMAND   "start my server = npm run dev" - suggested first from now on

  :ps  :cmd  :bash          switch shell (also :shell cmd|ps|bash)
  :ai on|off                toggle the local model suggestion
  :status                   model / retrieval status        :doctor   check that everything works
  :memory                   what Jinni learned from you    :forget   wipe it
  :help                     this text                       exit      quit
"""


# how a builtin's message starts when it failed
BUILTIN_ERRORS = ("cd: ", "pushd: ", "popd: ", "activate: ")

# words that show up in sentences, almost never as arguments
PROSE_WORDS = {"on", "to", "the", "a", "an", "my", "for", "with", "into", "in", "of", "please", "me", "it", "this",
               "that", "and", "is", "are", "from", "how", "what", "which", "why"}

# programs that can wreck a machine: never offered verbatim from loose text
NEVER_AS_TYPED = {"format", "diskpart", "del", "erase", "rd", "rmdir", "rm", "shutdown", "reg", "bcdedit", "cipher",
                  "takeown", "icacls", "mkfs", "dd", "fdisk", "chkdsk", "sfc", "dism", "wmic", "vssadmin", "net", "sc",
                  "taskkill", "kill", "pkill", "killall", "reboot", "halt", "poweroff", "chmod", "chown", "mv", "move"}


def jinni_home() -> str:
    if os.environ.get("JINNI_HOME"):
        return os.environ["JINNI_HOME"]
    home = os.path.join(os.path.expanduser("~"), ".jinni")
    old = os.path.join(os.path.expanduser("~"), ".khadim")  # the project's previous name: keep what it learned
    if os.path.isdir(old) and not os.path.exists(os.path.join(home, "memory.jsonl")):
        import shutil
        try:
            os.makedirs(home, exist_ok=True)
            for name in os.listdir(old):  # old data wins over a freshly created default config
                src, dst = os.path.join(old, name), os.path.join(home, name)
                if os.path.isdir(src):
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dst)
            os.rename(old, old + "-migrated-to-jinni")
        except OSError:
            pass
    return home


def load_config(home: str) -> dict:
    """Your settings over the defaults. A setting with a value that can't work is reported and ignored."""
    cfg = dict(DEFAULT_CONFIG)
    path = os.path.join(home, "config.json")
    there = os.path.exists(path)
    try:
        data = store.read_json(path)
    except OSError as ex:
        log.error("could not read config.json: %s", ex)
        data = None
    if data is None:
        if there:
            print("jinni: config.json couldn't be read, so the default settings are used"
                  + ("" if os.path.exists(path) else " (your file was kept next to it as config.json.broken-...)"),
                  file=sys.stderr)
        if not os.path.exists(path):
            save_config(home, cfg)
        return cfg
    for k, v in data.items():
        if k in DEFAULT_CONFIG:
            why = None
            if type(v) is not type(DEFAULT_CONFIG[k]):
                why = f"should look like {json.dumps(DEFAULT_CONFIG[k])}"
            elif k == "flavor" and v.lower() not in FLAVOR_ALIASES:
                why = "should be ps, cmd or bash"
            elif k == "llm_backend" and v not in ("transformers", "ollama", "off"):
                why = "should be transformers, ollama or off"
            elif k == "max_suggestions" and not 1 <= v <= 20:
                why = "should be 1 to 20"
            if why:
                print(f"jinni: config.json: {k} {why}; using {json.dumps(DEFAULT_CONFIG[k])}", file=sys.stderr)
                continue
        cfg[k] = v
    return cfg


def save_config(home: str, cfg: dict):
    store.save(os.path.join(home, "config.json"), json.dumps(cfg, indent=2))


class Shell:
    def __init__(self, flavor: str | None = None, ai: bool | None = None, dense: bool | None = None):
        self.home = jinni_home()
        os.makedirs(self.home, exist_ok=True)
        if not IS_WIN:
            try:
                os.chmod(self.home, 0o700)  # your history is yours
            except OSError:
                pass
        store.setup_log(self.home)
        self.config = load_config(self.home)
        self.flavor = FLAVOR_ALIASES.get((flavor or self.config["flavor"]).lower(), "ps" if IS_WIN else "sh")
        if ai is not None:
            self.config["ai"] = ai
        if dense is not None:
            self.config["dense"] = dense
        self.memory = Memory(os.path.join(self.home, "memory.jsonl"))
        self.retriever = Retriever(self.memory, os.path.join(self.home, "cache"))
        self.usercmds = UserCommands(os.path.join(self.home, "commands.json"))
        self._sync_user_index()
        self.ran: list[tuple[str, str]] = []   # (command line, flavor) actually executed, newest last
        self.executor = Executor(self.flavor)
        self.context = ProjectContext(self.retriever)
        self.library = Library(self.retriever, os.path.join(self.home, "learned.json"))
        self.engine = Engine(self.retriever, self.context, self.executor.available, self.library)
        self.seq = Sequences(os.path.join(self.home, "sequences.json"))
        self.last_cmd: str | None = None
        self.pending_ghost: list[Candidate] | None = None
        backend = self.config["llm_backend"] if self.config["ai"] else "off"
        self.generator = Generator(backend, self.config["llm_model"], self.config["ollama_model"],
                                   log_path=os.path.join(self.home, "llm.log"))
        self.ui = None

    # -------------------------------------------------- background loading
    def start_background(self):
        if IS_WIN:
            threading.Thread(target=self.executor.load_ps_commands, args=(os.path.join(self.home, "ps_commands.txt"),),
                             daemon=True, name="jinni-pscmds").start()

        threading.Thread(target=self.library.load, daemon=True, name="jinni-library").start()

        def chain():
            if self.config.get("dense", True):
                th = self.retriever.start_dense(on_ready=self._invalidate)
                th.join()
                self.context.warm(os.getcwd())
            self._invalidate()
            if self.config.get("ai") and self.generator.backend != "off":
                th = self.generator.start(on_ready=self._invalidate)
                if th:
                    th.join()
            self._invalidate()
        threading.Thread(target=chain, daemon=True, name="jinni-bg").start()

    def _invalidate(self):
        if self.ui:
            self.ui.invalidate()

    # -------------------------------------------------- engine facade
    def _sync_user_index(self):
        self._user_list = list(self.usercmds.items.values())
        self.retriever.set_user_docs([u.retrieval_text() for u in self._user_list])

    def small_talk(self, query: str) -> str | None:
        from .understand import small_talk
        if self.usercmds.is_call(query):
            return None
        return small_talk(query)

    def no_match_hint(self, query: str) -> str:
        talk = self.small_talk(query)
        tool = None if talk else self.unknown_tool(query)
        if tool:
            return f"I don't know {tool} yet - `:learn {tool}` reads its --help so I can suggest its commands"
        return talk or \
            "not sure what you mean - try other words, :examples for ideas, or :teach PHRASE = COMMAND"

    def unknown_tool(self, text: str) -> str | None:
        """An installed program you mention that Jinni has no examples for."""
        for w in re.findall(r"[A-Za-z][\w.+-]+", text)[:3]:
            low = w.lower()
            if low not in STOPWORDS and low not in GENERIC and low not in NEVER_AS_TYPED and not self.library.knows(low) \
                    and low not in self.executor.builtin_names() and which(w):
                return w
        return None

    def learn(self, tool: str):
        """:learn TOOL - read a tool's own --help and suggest its commands from now on."""
        from .learn import LearnError, learn
        if not tool:
            for p in self.library.learned:
                print(f"  {p[0]:<16} {len(p[3])} commands   {p[2]}")
            print(("" if self.library.learned else "nothing yet.  ") + "usage: :learn TOOL   (:unlearn TOOL forgets it again)")
            return
        name = os.path.basename(tool).lower().removesuffix(".exe")
        path = which(tool)
        if not re.fullmatch(r"[\w][\w.+-]*", name) or name in NEVER_AS_TYPED:
            print(f"jinni: I'd rather not run {tool}")
        elif not path:
            print(f"jinni: {tool} isn't installed (or not on your PATH)")
        else:
            print(f"reading `{name} --help` ...")
            try:
                page = learn(name, path)
                self.library.add_learned(page)
            except (LearnError, OSError) as ex:
                print(f"jinni: couldn't learn {name}: {ex}")
                return
            print(f"learned {len(page[3])} {name} commands, for example:")
            for desc, cmd in page[3][:4]:
                shown = re.sub(r"{{(.+?)}}", r"<\1>", cmd)
                print(f"  {shown:<34} \x1b[38;5;242m# {desc[:80]}\x1b[0m")

    def suggest(self, query: str) -> list[Candidate]:
        k = self.config.get("max_suggestions", 6)
        if self.small_talk(query):
            return []
        cands, _ = self.engine.suggest(query, self.flavor, os.getcwd(), k=k)
        mine: list[Candidate] = []
        if self.usercmds.is_call(query):
            line = self.usercmds.fill_template(query)
            mine.append(Candidate(line, self.usercmds.preview(query), "user", 9.0, "", False,
                                  [m for m in re.findall(r"<(\w+)>", line)]))
        else:
            for i, sc in self.retriever.search_user(query):
                if i < len(self._user_list):
                    u = self._user_list[i]
                    line = u.template_call()
                    mine.append(Candidate(line, u.summary(), "user", sc + 0.25, "", False,
                                          [p for p in u.params if p not in u.defaults]))
        fix = self.typo_fix(query)
        if fix:
            mine.insert(0, fix)
        typed = self.as_typed(query, cands)
        if typed:
            mine.append(typed)
        if not mine:
            return cands
        seen = {c.command.strip() for c in mine}
        merged = mine + [c for c in cands if c.command.strip() not in seen]
        merged.sort(key=lambda c: -c.score)
        return merged[:k]

    def as_typed(self, text: str, cands: list[Candidate]) -> Candidate | None:
        """`kubectl get pods`, `ffmpeg -i a.mp4 b.gif`: you typed a real command - offer it as is."""
        from .slots import STOPWORDS
        toks = text.strip().split()
        if len(toks) < 2 or any(c.command.strip() == text.strip() for c in cands):
            return None
        first = toks[0]
        if not re.fullmatch(r"[\w.+-]+", first) or first.lower() in STOPWORDS or not self.executor.available(first):
            return None
        if first.lower() == "install" and "-" not in text:
            return None  # "install express" is a request, not the Unix program of that name
        if first.lower().removesuffix(".exe") in NEVER_AS_TYPED or DANGER_RE.search(text):
            return None  # "format c drive" is never run just because format.exe exists
        if self.flavor != "sh" and first.lower() in self.engine_unix_heads():
            return None  # `grep x f` in PowerShell: the translation is the answer
        rest = [t.lower() for t in toks[1:]]
        if sum(t in STOPWORDS for t in rest) > len(rest) // 2 or set(rest) & PROSE_WORDS:
            return None  # "python version please", "rebase on main": a request, not a command line
        best = cands[0].score if cands else 0.0
        about = self.library.describe(text) or "exactly as you typed it" + (
            f"  (:learn {first} teaches me this tool)" if self.unknown_tool(first) else "")
        if cands and cands[0].source == "lib" and cands[0].command.startswith(text.strip() + " "):
            best += 0.06    # what you typed is complete; the library only knows longer forms of it
        return Candidate(text.strip(), about, "typed", max(0.5, best - 0.05), "",
                         is_dangerous(text, os.getcwd()), [])

    @staticmethod
    def engine_unix_heads():
        from .engine import unix_heads
        return unix_heads()

    def typo_fix(self, text: str) -> Candidate | None:
        """`gti status` -> `git status`: only for near-typos of well-known tools in command-looking text."""
        from .habits import POPULAR, _damerau
        from .slots import STOPWORDS
        toks = text.strip().split()
        if not toks:
            return None
        first = toks[0]
        low = first.lower()
        if len(low) < 3 or low in STOPWORDS or not re.fullmatch(r"[a-z][\w.+-]*", low):
            return None
        if self.executor.available(first) or self.usercmds.get(first):
            return None
        rest = toks[1:]
        commandish = bool(re.search(r"(?:^|\s)--?\w|[|><=]", text)) or \
            (len(rest) <= 2 and not any(t.lower() in STOPWORDS for t in rest))
        if not commandish:
            return None
        near = [p for p in POPULAR if abs(len(p) - len(low)) <= 1 and _damerau(low, p) == 1 and self.executor.available(p)]
        if not near:
            return None
        fixed = near[0] + text.strip()[len(first):]
        return Candidate(fixed, f"did you mean {near[0]}? ({first} isn't a command)", "fix", 9.5, "",
                         is_dangerous(fixed, os.getcwd()), [])

    def predict_next(self) -> list[Candidate]:
        """Empty line + right arrow: what you'll probably run next (your habits, then what this folder needs)."""
        cwd = os.getcwd()
        out, seen = [], set()
        for cmd, score, why in self.seq.predict(self.last_cmd, cwd):
            if cmd not in seen:
                seen.add(cmd)
                out.append(Candidate(cmd, why, "habit", score))
        try:
            proj = self.context.project(cwd)[0]
            extras = sorted(proj.cmds, key=lambda c: -c.boost)
            for pc in extras:
                cmd = pc.command(self.flavor)
                if cmd and cmd not in seen and (pc.boost > 0 or len(out) < 3):
                    seen.add(cmd)
                    out.append(Candidate(cmd, pc.comment, "project", pc.boost))
                if len(out) >= 6:
                    break
        except Exception:
            log.exception("folder ideas skipped")
        # nothing learned here yet: offer what this kind of folder is usually for
        if len(out) < 3:
            from .examples import KIND_IDEAS
            try:
                kinds = self.context.project(cwd)[0].kinds
            except Exception:
                log.exception("folder scan skipped")
                kinds = []
            for kind in kinds:
                for q in KIND_IDEAS.get(kind, ()):
                    best = next(iter(self.engine.suggest(q, self.flavor, cwd, k=1)[0]), None)
                    if best and best.command not in seen and not best.missing:
                        seen.add(best.command)
                        out.append(Candidate(best.command, best.comment, "project", 0.0))
                    if len(out) >= 6:
                        break
        return out[:6]

    def examples(self, lang: str = ""):
        """:examples [language] - things you can say, with what Jinni would run for them right here."""
        from .examples import EXAMPLES, lookup
        key = lookup(lang) if lang else None
        if lang and not key:
            print(f"no examples for {lang!r}.  try one of: {', '.join(EXAMPLES)}")
            return
        if not key:
            print("say any of these in plain words.  :examples LANG shows what each one runs, e.g. :examples go")
            for k, qs in EXAMPLES.items():
                print(f"  \x1b[1m{k:<11}\x1b[0m " + "  ·  ".join(qs[:4]))
            return
        import shutil
        import tempfile
        from .examples import SAMPLE_FILES
        files = SAMPLE_FILES.get(key, {})
        d = tempfile.mkdtemp(prefix="jinni_ex_")
        try:
            for fn in files:
                open(os.path.join(d, fn), "w").close()
            where = f"a folder with {', '.join(files)}" if files else "an empty folder"
            print(f"\x1b[1m{key}\x1b[0m  (as if you were in {where}, using {self.flavor})")
            for q in EXAMPLES[key]:
                cands, _ = self.engine.suggest(q, self.flavor, d, k=1)
                c = cands[0].command if cands else "?"
                print(f"  {q:<44} \x1b[38;5;242m->\x1b[0m {c}")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def project_line(self) -> str:
        try:
            s = self.context.project(os.getcwd())[0].summary()
        except Exception:
            log.exception("folder scan skipped")
            return ""
        return f"\x1b[38;5;242m# {s}  (-> on an empty line for ideas)\x1b[0m" if s else ""

    def generator_ready(self) -> bool:
        return bool(self.config.get("ai")) and self.generator.status == "ready"

    def examples_for(self, cands: list[Candidate]):
        """Few-shot RAG context: (example request, command, comment) from the top retrieved recipes."""
        from .kb import by_id
        out = []
        for c in cands[:5]:
            if c.missing or c.source not in ("kb", "project"):
                continue
            e = by_id(c.entry_id) if c.source == "kb" else None
            out.append((e.intents[0] if e else c.comment, c.command, c.comment))
        return out[:3]

    def generate(self, query: str, examples):
        mem = [(it["query"], it["command"], it.get("comment", "")) for it, _ in
               self.retriever.search_memory(query, self.flavor, k=2, min_score=0.3)]
        res = self.generator.generate(query, self.flavor, os.getcwd(), mem + list(examples))
        if res and self.executor.plausible(res[0]):
            return res
        return None

    def status_fragments(self):
        d = self.retriever.dense_status
        g = self.generator.status if self.config.get("ai") else "off"
        def cls(s):
            return {"ready": "class:status.ok", "loading": "class:status.wait"}.get(s, "class:status.off")
        rag = "rag:" + ("hybrid" if d == "ready" else "sparse" + ("…" if d == "loading" else ""))
        ai = "ai:" + {"ready": "on", "loading": "loading…", "off": "off", "idle": "…"}.get(g, "n/a")
        return [(cls(d if d != "off" else "ready"), rag), ("class:hint", "  "), (cls(g), ai)]

    # -------------------------------------------------- internal commands
    def internal(self, text: str) -> bool:
        """Handle :commands. Returns False if the shell should exit."""
        raw = text.strip().lstrip(":")
        parts = raw.split()
        cmd = parts[0].lower() if parts else "help"
        arg = parts[1].lower() if len(parts) > 1 else ""
        rest = raw[len(parts[0]):].strip() if parts else ""
        if cmd in ("ps", "pwsh", "powershell", "cmd", "bash", "wsl", "sh"):
            cmd, arg = "shell", cmd
        if cmd in ("exit", "quit", "q"):
            return False
        if cmd in ("help", "h", "?"):
            print(HELP)
        elif cmd in ("def", "define", "alias"):
            self.define(rest)
        elif cmd in ("undef", "undefine", "unalias"):
            if not rest:
                print("usage: :undef NAME")
            elif self._undefine(rest.split()[0]):
                self._sync_user_index()
                print(f"removed {rest.split()[0]}")
            else:
                print(f"no command named {rest.split()[0]!r}")
        elif cmd in ("examples", "ex", "langs", "languages"):
            self.examples(rest)
        elif cmd in ("mine", "commands", "defs", "aliases"):
            if not self.usercmds.items:
                print("no commands of your own yet.  try:  :def go app = npm run build && node {app}")
            for u in self.usercmds.items.values():
                print(f"  {u.signature():<28} {' && '.join(u.steps)}" + (f"   # {u.desc}" if u.desc else "")
                      + (f"   [{u.flavor}]" if u.flavor != self.flavor else ""))
        elif cmd == "teach":
            bits = rest.split(" = ", 1) if " = " in rest else rest.split("=", 1)
            if len(bits) != 2 or not bits[0].strip() or not bits[1].strip():
                print("usage: :teach start my server = npm run dev")
            else:
                phrase, command = bits[0].strip().strip("\"'"), bits[1].strip()
                self.memory.record(phrase, command, self.flavor, "taught by you", os.getcwd(), taught=True)
                self.retriever.refresh_memory()
                print(f"learned: {phrase!r} -> {command}")
                self._warn_secret(rest)
        elif cmd == "learn":
            self.learn(rest)
        elif cmd == "unlearn":
            ok = bool(rest) and self.library.forget_learned(rest.split()[0])
            print(f"forgot {rest.split()[0]}" if ok else "usage: :unlearn TOOL   (:learn lists the ones you added)")
        elif cmd in ("shell", "flavor", "mode"):
            if arg in FLAVOR_ALIASES:
                self.flavor = FLAVOR_ALIASES[arg]
                self.executor.flavor = self.flavor
                self.config["flavor"] = self.flavor
                save_config(self.home, self.config)
                if self.flavor == "sh" and not self.executor.bash_exe:
                    print("warning: no bash found (install WSL or Git for Windows)")
                print(f"shell → {self.flavor}")
            else:
                print(f"current shell: {self.flavor}.  usage: :shell cmd|ps|bash")
        elif cmd == "ai":
            if arg in ("on", "off"):
                self.config["ai"] = arg == "on"
                save_config(self.home, self.config)
                if self.config["ai"] and self.generator.status in ("off", "idle", "unavailable"):
                    if self.generator.backend == "off":
                        self.generator.backend = self.config["llm_backend"]
                    self.generator.start(on_ready=self._invalidate)
                print(f"ai → {arg}")
            else:
                print(f"ai is {'on' if self.config['ai'] else 'off'} ({self.generator.status})")
        elif cmd == "status":
            print(f"jinni {__version__}   shell={self.flavor}   home={self.home}")
            print(f"  retrieval: sparse tf-idf + dense={self.retriever.dense_status}"
                  + (f" ({self.retriever.embedder.error})" if self.retriever.embedder.error else ""))
            print(f"  generator: {self.generator.backend} {self.generator.model_id if self.generator.backend == 'transformers' else self.generator.ollama_model}"
                  f" status={self.generator.status}" + (f" ({self.generator.error})" if self.generator.error else ""))
            print(f"  memory: {len(self.memory.items)} learned commands")
            print(f"  library: {len(self.library.ex)} examples for {len(self.library.by_head)} tools, {len(self.library.learned)} learned with :learn"
                  if self.library.load() else "  library: not available")
            print(f"  bash: {self.executor.bash_exe} ({self.executor.bash_style})   powershell: {self.executor.ps_exe}")
        elif cmd == "doctor":
            from .doctor import run
            run(self.home, self.config)
        elif cmd in ("memory", "mem"):
            if not self.memory.items:
                print("nothing learned yet — accept a suggestion and run it, and Jinni remembers.")
            for it in self.memory.items[-30:]:
                print(f"  [{it['flavor']}] {it['query']!r} -> {it['command']}  (x{it.get('count', 1)})")
        elif cmd == "forget":
            if rest:  # forget one phrase
                n = self.memory.forget(lambda it: it["query"].lower() == rest.strip().strip("\"'").lower())
                print(f"forgot {n} item(s)")
            else:
                self.memory.clear()
                print("memory cleared")
            self.retriever.refresh_memory()
        else:
            print(f"unknown command :{cmd} — try :help")
        return True

    def _undefine(self, name: str) -> bool:
        try:
            return self.usercmds.remove(name)
        except OSError as ex:
            print(f"jinni: couldn't save that: {ex.strerror or ex}")
            return False

    def define(self, rest: str):
        rest = rest.strip()
        if not rest:
            print("usage: :def NAME [var var=default ...] = step1 && step2 {var}   # description")
            print("       :def NAME                (asks for the steps)")
            print("       :def NAME from last N    (the last N commands you ran)")
            return
        m = re.fullmatch(r"(\S+)\s+from\s+last(?:\s+(\d+))?", rest, re.I)
        try:
            if m:
                n = int(m.group(2) or 1)
                recent = self.ran[-n:]
                if not recent:
                    print("you haven't run anything yet in this session")
                    return
                flavors = {f for _, f in recent}
                if len(flavors) > 1:
                    print("those commands ran in different shells; define them separately")
                    return
                uc = parse_definition(f"{m.group(1)} = " + " && ".join(c for c, _ in recent), recent[0][1])
            elif " = " not in rest and len(rest.split()) >= 1 and "=" not in rest.split()[0]:
                uc = self._define_interactive(rest)
                if uc is None:
                    return
            else:
                uc = parse_definition(rest, self.flavor)
        except UserCommandError as ex:
            print(f"jinni: {ex}")
            return
        existed = self.usercmds.get(uc.name) is not None
        from .executor import which
        if not existed and which(uc.name):
            print(f"note: {uc.name} shadows the program {which(uc.name)} (use !{uc.name} to run that one)")
        try:
            self.usercmds.add(uc)
        except OSError as ex:
            print(f"jinni: couldn't save it: {ex.strerror or ex}")
            return
        self._sync_user_index()
        self._warn_secret(rest)
        print(("updated " if existed else "defined ") + uc.signature() + "  =  " + " && ".join(uc.steps))

    @staticmethod
    def _warn_secret(text: str):
        if store.has_secret(text):
            print("note: that looks like it contains a password or token, and it's now saved as plain text. "
                  "Safer: put it in an environment variable and use the variable here.")

    def _define_interactive(self, head: str):
        print(f"defining {head.split()[0]}: enter one step per line, use {{name}} for variables, empty line to finish")
        steps = []
        try:
            while True:
                line = input(f"  step {len(steps) + 1}> ").strip()
                if not line:
                    break
                steps.append(line)
            if not steps:
                print("cancelled")
                return None
            desc = input("  what does it do? (optional)> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\ncancelled")
            return None
        return parse_definition(f"{head} = " + " && ".join(steps) + (f"   # {desc}" if desc else ""), self.flavor)

    # -------------------------------------------------- main loop
    def banner(self):
        names = {"ps": "PowerShell", "cmd": "cmd", "sh": "bash"}
        print(f"Jinni {__version__} [{names.get(self.flavor, self.flavor)}]  "
              f"\x1b[38;5;245mtype what you want, press -> for a suggestion, :help for more\x1b[0m\n")

    def loop(self):
        from .ui import ShellUI
        self.ui = ShellUI(self)
        self.start_background()
        self.banner()
        pl = self.project_line()
        if pl:
            print(pl)
        failures = 0
        while True:
            try:
                if not self._turn():
                    break
                failures = 0
            except KeyboardInterrupt:
                continue
            except EOFError:
                break
            except Exception as ex:  # a bug must not take your terminal down
                failures += 1
                log.exception("unexpected error")
                print(f"jinni: something went wrong ({type(ex).__name__}). Details are in {os.path.join(self.home, 'jinni.log')}",
                      file=sys.stderr)
                if failures >= 3:
                    print("jinni: that keeps happening, so I'm stopping. `jinni doctor` may tell you why.", file=sys.stderr)
                    raise SystemExit(1)

    def _turn(self) -> bool:
        """One prompt: read a line and act on it. False = leave."""
        ghost, self.pending_ghost = self.pending_ghost, None
        self._check_cwd()
        res = self.ui.read(ghost=ghost)
        self._check_cwd()   # another terminal may have deleted it while you were typing
        if res.kind == "eof":
            return False
        if res.kind == "internal":
            t = res.text.strip()
            if t.lower() in ("exit", "quit"):
                return False
            return self.internal(":help" if t.lower() in ("help", "?") else t)
        if res.kind == "run":
            self.run_command(res.text, res.query, res.cand)
        return True

    def _check_cwd(self):
        moved = self.executor.check_cwd()
        if moved:
            print(f"jinni: the folder you were in is gone; now in {moved}")

    def run_command(self, command: str, query: str | None = None, cand: Candidate | None = None):
        cwd = os.getcwd()
        if self.usercmds.is_call(command):
            ok = self.run_user(command)
        else:
            ok = self._run_one(command, self.flavor)
        self._check_cwd()   # the command may have deleted it
        if command.strip():
            self.ran.append((command.strip(), self.flavor))
            del self.ran[:-50]
        if ok:
            self._learn(command, query, cand, cwd)
            self.seq.record(self.last_cmd, command, cwd)
            self.last_cmd = command.strip()
        elif not self.usercmds.is_call(command):
            fix = suggest_fix(command, cwd, self.executor, self.usercmds)
            if fix:
                self.pending_ghost = [fix]
        if ok and os.getcwd() != cwd:
            self.context.warm(os.getcwd())
            pl = self.project_line()
            if pl:
                print(pl)

    def run_user(self, line: str) -> bool:
        try:
            steps = self.usercmds.expand(line)
        except MissingArgs as ex:
            print(f"jinni: {ex}   (usage: {ex.cmd.signature()})")
            self.executor.last_code = 2
            return False
        except UserCommandError as ex:
            print(f"jinni: {ex}")
            self.executor.last_code = 2
            return False
        for i, (step, flavor) in enumerate(steps):
            if len(steps) > 1:
                print(f"\x1b[38;5;242m[{i + 1}/{len(steps)}] {step}\x1b[0m")
            if not self._run_one(step, flavor):
                if i < len(steps) - 1:
                    print(f"\x1b[38;5;242mstopped: step {i + 1} failed, {len(steps) - i - 1} step(s) skipped\x1b[0m")
                return False
        return True

    def _run_one(self, command: str, flavor: str) -> bool:
        low = command.strip().lower()
        if low in ("exit", "quit", "logout"):
            raise SystemExit(0)
        if low in ("cls", "clear", "clear-host"):
            os.system("cls" if IS_WIN else "clear")
            self.executor.last_code = 0
            return True
        handled, msg = self.executor.try_builtin(command)
        if handled:
            if msg:
                print(msg)
            self.executor.last_code = 1 if msg and msg.startswith(BUILTIN_ERRORS) else 0
        else:
            code = self.executor.run(command, flavor)
            if code != 0:
                print(f"\x1b[38;5;203mexit {code}\x1b[0m")
            elif self.executor.last_duration > 3:
                print(f"\x1b[38;5;242mdone in {self.executor.last_duration:.1f}s\x1b[0m")
        return self.executor.last_code == 0

    def _learn(self, command, query, cand, cwd=None):
        if not query:
            return
        comment = cand.comment if cand and cand.command == command else ""
        self.memory.record(query, command, self.flavor, comment, cwd or os.getcwd())
        self.retriever.refresh_memory()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="jinni", description="Natural-language, slot-filling RAG shell.")
    ap.add_argument("command", nargs="?", choices=["doctor"], metavar="doctor", help="check that everything works, then exit")
    ap.add_argument("--shell", "-s", help="cmd | ps | bash (default from ~/.jinni/config.json)")
    ap.add_argument("--no-ai", action="store_true", help="disable the local generator")
    ap.add_argument("--no-dense", action="store_true", help="sparse retrieval only (no torch)")
    ap.add_argument("--suggest", "-q", metavar="QUERY", help="print suggestions for QUERY and exit")
    ap.add_argument("--ai", action="store_true", help="with -q: also ask the local model (loading it takes a while)")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)

    if IS_WIN:
        os.system("")  # enable VT sequences in legacy consoles
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass

    if args.command == "doctor":
        home = jinni_home()
        os.makedirs(home, exist_ok=True)
        store.setup_log(home)
        from .doctor import run
        cfg = dict(DEFAULT_CONFIG)
        try:
            cfg.update(json.loads(store.read_text(os.path.join(home, "config.json"))))
        except (OSError, ValueError, TypeError):
            pass  # doctor reports it
        return run(home, cfg)
    sh = Shell(args.shell, ai=False if args.no_ai else True if args.ai else None, dense=False if args.no_dense else None)
    if os.environ.get("JINNI_FAULT"):  # debug aid: dump all thread stacks after N seconds
        import faulthandler
        faulthandler.dump_traceback_later(int(os.environ["JINNI_FAULT"]), repeat=False,
                                          file=open(os.path.join(sh.home, "fault.log"), "w"))
    if args.suggest:
        if sh.config.get("dense") and not args.no_dense:
            sh.retriever.start_dense(download=False).join()  # a one-shot answer never waits for a download
        found = sh.suggest(args.suggest)
        if not found:
            print("# " + sh.no_match_hint(args.suggest))
        for c in found:
            g = {"kb": "•", "lib": "◦", "memory": "★", "ai": "✦", "user": "⚙", "project": "◆", "habit": "↻", "fix": "✚", "typed": "›"}.get(c.source, "•")
            print(f"{g} {c.command}\n    # {c.comment}{'  ⚠' if c.danger else ''}   ({c.score:.2f})")
        if args.ai and not args.no_ai and not sh.small_talk(args.suggest):
            if IS_WIN:
                sh.executor.load_ps_commands(os.path.join(sh.home, "ps_commands.txt"))
            th = sh.generator.start()
            if th:
                th.join(timeout=180)
            if sh.generator.status != "ready":
                print(f"# local AI: {sh.generator.error or 'still loading, gave up waiting'}")
            if sh.generator.status == "ready":
                cands = sh.suggest(args.suggest)
                r = sh.generate(args.suggest, sh.examples_for(cands))
                if r:
                    print(f"✦ {r[0]}\n    # {r[1]}")
        sh.generator.stop()
        return 0
    try:
        sh.loop()
    except SystemExit as ex:
        return ex.code if isinstance(ex.code, int) else 0
    finally:
        sh.generator.stop()
    return 0



