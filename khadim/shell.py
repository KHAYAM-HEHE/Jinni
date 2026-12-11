"""The Khadim shell: wires retrieval, slot filling, the local model, the UI and execution."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading

from . import __version__
from .engine import Candidate, Engine
from .executor import IS_WIN, Executor
from .llm import Generator
from .retriever import Memory, Retriever
from .context import ProjectContext
from .habits import Sequences, suggest_fix
from .usercmds import MissingArgs, UserCommandError, UserCommands, parse_definition

FLAVOR_ALIASES = {"cmd": "cmd", "bat": "cmd", "ps": "ps", "pwsh": "ps", "powershell": "ps",
                  "sh": "sh", "bash": "sh", "wsl": "sh", "linux": "sh"}

DEFAULT_CONFIG = {
    "flavor": "ps" if IS_WIN else "sh",
    "ai": True,                                   # use the local generator for an extra suggestion
    "llm_backend": "transformers",                # transformers | ollama | off
    "llm_model": "Qwen/Qwen2.5-0.5B-Instruct",
    "ollama_model": "qwen2.5:0.5b",
    "dense": True,                                # MiniLM dense retrieval
    "max_suggestions": 6,
}

HELP = """\
Khadim - say what you want, get a real command.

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
  :teach PHRASE = COMMAND   "start my server = npm run dev" - suggested first from now on

  :ps  :cmd  :bash          switch shell (also :shell cmd|ps|bash)
  :ai on|off                toggle the local model suggestion
  :status                   model / retrieval status
  :memory                   what Khadim learned from you    :forget   wipe it
  :help                     this text                       exit      quit
"""


def khadim_home() -> str:
    return os.environ.get("KHADIM_HOME") or os.path.join(os.path.expanduser("~"), ".khadim")


def load_config(home: str) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    path = os.path.join(home, "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        os.makedirs(home, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except (OSError, json.JSONDecodeError):
        pass
    return cfg


def save_config(home: str, cfg: dict):
    try:
        with open(os.path.join(home, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


class Shell:
    def __init__(self, flavor: str | None = None, ai: bool | None = None, dense: bool | None = None):
        self.home = khadim_home()
        os.makedirs(self.home, exist_ok=True)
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
        self.engine = Engine(self.retriever, self.context, self.executor.available)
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
                             daemon=True, name="khadim-pscmds").start()

        def chain():
            if self.config.get("dense", True):
                th = self.retriever.start_dense(on_ready=self._invalidate)
                th.join()
            self._invalidate()
            if self.config.get("ai") and self.generator.backend != "off":
                th = self.generator.start(on_ready=self._invalidate)
                if th:
                    th.join()
            self._invalidate()
        threading.Thread(target=chain, daemon=True, name="khadim-bg").start()

    def _invalidate(self):
        if self.ui:
            self.ui.invalidate()

    # -------------------------------------------------- engine facade
    def _sync_user_index(self):
        self._user_list = list(self.usercmds.items.values())
        self.retriever.set_user_docs([u.retrieval_text() for u in self._user_list])

    def suggest(self, query: str) -> list[Candidate]:
        k = self.config.get("max_suggestions", 6)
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
        if not mine:
            return cands
        seen = {c.command.strip() for c in mine}
        merged = mine + [c for c in cands if c.command.strip() not in seen]
        merged.sort(key=lambda c: -c.score)
        return merged[:k]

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
            pass
        return out[:6]

    def project_line(self) -> str:
        try:
            s = self.context.project(os.getcwd())[0].summary()
        except Exception:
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
            elif self.usercmds.remove(rest.split()[0]):
                self._sync_user_index()
                print(f"removed {rest.split()[0]}")
            else:
                print(f"no command named {rest.split()[0]!r}")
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
            print(f"khadim {__version__}   shell={self.flavor}   home={self.home}")
            print(f"  retrieval: sparse tf-idf + dense={self.retriever.dense_status}"
                  + (f" ({self.retriever.embedder.error})" if self.retriever.embedder.error else ""))
            print(f"  generator: {self.generator.backend} {self.generator.model_id if self.generator.backend == 'transformers' else self.generator.ollama_model}"
                  f" status={self.generator.status}" + (f" ({self.generator.error})" if self.generator.error else ""))
            print(f"  memory: {len(self.memory.items)} learned commands")
            print(f"  bash: {self.executor.bash_exe} ({self.executor.bash_style})   powershell: {self.executor.ps_exe}")
        elif cmd in ("memory", "mem"):
            if not self.memory.items:
                print("nothing learned yet — accept a suggestion and run it, and Khadim remembers.")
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
            print(f"khadim: {ex}")
            return
        existed = self.usercmds.get(uc.name) is not None
        from .executor import which
        if not existed and which(uc.name):
            print(f"note: {uc.name} shadows the program {which(uc.name)} (use !{uc.name} to run that one)")
        self.usercmds.add(uc)
        self._sync_user_index()
        print(("updated " if existed else "defined ") + uc.signature() + "  =  " + " && ".join(uc.steps))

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
        print(f"Khadim {__version__} [{names.get(self.flavor, self.flavor)}]  "
              f"\x1b[38;5;245mtype what you want, press -> for a suggestion, :help for more\x1b[0m\n")

    def loop(self):
        from .ui import ShellUI
        self.ui = ShellUI(self)
        self.start_background()
        self.banner()
        pl = self.project_line()
        if pl:
            print(pl)
        while True:
            try:
                ghost, self.pending_ghost = self.pending_ghost, None
                res = self.ui.read(ghost=ghost)
            except KeyboardInterrupt:
                continue
            except EOFError:
                break
            if res.kind == "eof":
                break
            if res.kind == "noop":
                continue
            if res.kind == "internal":
                t = res.text.strip()
                if t.lower() in ("exit", "quit"):
                    break
                if t.lower() in ("help", "?"):
                    t = ":help"
                if not self.internal(t):
                    break
                continue
            if res.kind == "run":
                self.run_command(res.text, res.query, res.cand)

    def run_command(self, command: str, query: str | None = None, cand: Candidate | None = None):
        cwd = os.getcwd()
        if self.usercmds.is_call(command):
            ok = self.run_user(command)
        else:
            ok = self._run_one(command, self.flavor)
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
            pl = self.project_line()
            if pl:
                print(pl)

    def run_user(self, line: str) -> bool:
        try:
            steps = self.usercmds.expand(line)
        except MissingArgs as ex:
            print(f"khadim: {ex}   (usage: {ex.cmd.signature()})")
            self.executor.last_code = 2
            return False
        except UserCommandError as ex:
            print(f"khadim: {ex}")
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
            self.executor.last_code = 0 if not (msg and ("no such" in msg or "no virtualenv" in msg)) else 1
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
    ap = argparse.ArgumentParser(prog="khadim", description="Natural-language, slot-filling RAG shell.")
    ap.add_argument("--shell", "-s", help="cmd | ps | bash (default from ~/.khadim/config.json)")
    ap.add_argument("--no-ai", action="store_true", help="disable the local generator")
    ap.add_argument("--no-dense", action="store_true", help="sparse retrieval only (no torch)")
    ap.add_argument("--suggest", "-q", metavar="QUERY", help="print suggestions for QUERY and exit")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)

    if IS_WIN:
        os.system("")  # enable VT sequences in legacy consoles
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    sh = Shell(args.shell, ai=False if args.no_ai else None, dense=False if args.no_dense else None)
    if os.environ.get("KHADIM_FAULT"):  # debug aid: dump all thread stacks after N seconds
        import faulthandler
        faulthandler.dump_traceback_later(int(os.environ["KHADIM_FAULT"]), repeat=False,
                                          file=open(os.path.join(sh.home, "fault.log"), "w"))
    if args.suggest:
        if sh.config.get("dense") and not args.no_dense:
            sh.retriever.start_dense().join()
        for c in sh.suggest(args.suggest):
            g = {"kb": "•", "memory": "★", "ai": "✦", "user": "⚙", "project": "◆", "habit": "↻", "fix": "✚"}.get(c.source, "•")
            print(f"{g} {c.command}\n    # {c.comment}{'  ⚠' if c.danger else ''}   ({c.score:.2f})")
        if sh.config.get("ai") and not args.no_ai:
            if IS_WIN:
                sh.executor.load_ps_commands(os.path.join(sh.home, "ps_commands.txt"))
            sh.generator.start().join()
            if sh.generator.status == "ready":
                cands = sh.suggest(args.suggest)
                r = sh.generate(args.suggest, sh.examples_for(cands))
                if r:
                    print(f"✦ {r[0]}\n    # {r[1]}")
        sh.generator.stop()
        return 0
    try:
        sh.loop()
    except SystemExit:
        pass
    finally:
        sh.generator.stop()
    return 0

