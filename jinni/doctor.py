"""`jinni doctor`: is everything Jinni needs here and working? Changes nothing and uses no network."""

from __future__ import annotations

import importlib.util
import os
import platform
import subprocess
import sys
import tempfile

from . import __version__, store

OK, WARN, BAD = "ok", "warn", "FAIL"


def _tilde(p) -> str:
    """Paths without your user name, so the report is safe to paste into an issue."""
    p, home = str(p), os.path.expanduser("~")
    return "~" + p[len(home):] if p.lower().startswith(home.lower()) else p


def _state(home: str):
    import json
    try:
        os.makedirs(home, exist_ok=True)
        with tempfile.TemporaryFile(dir=home):
            pass
        yield OK, "data folder", _tilde(home)
    except OSError as ex:
        yield BAD, "data folder", f"can't write to {_tilde(home)}: {ex.strerror}"
    for name in ("config.json", "memory.jsonl", "sequences.json", "commands.json", "learned.json"):
        path = os.path.join(home, name)
        if not os.path.exists(path):
            continue
        try:
            text = store.read_text(path)
            for part in (text.splitlines() if name.endswith("l") else [text]):
                if part.strip():
                    json.loads(part)
            yield OK, name, f"{os.path.getsize(path):,} bytes"
        except (OSError, ValueError) as ex:
            yield BAD, name, f"unreadable ({type(ex).__name__}); Jinni will move it aside and start fresh"
    broken = [n for n in os.listdir(home) if ".broken-" in n] if os.path.isdir(home) else []
    if broken:
        yield WARN, "damaged files", "kept for you: " + ", ".join(broken[:4])
    n = 0
    for name in ("history", "memory.jsonl", "sequences.json"):
        try:
            n += sum(store.has_secret(line) for line in store.read_text(os.path.join(home, name)).splitlines())
        except (OSError, ValueError):
            pass
    if n:
        yield WARN, "secrets", f"{n} saved line(s) look like they hold a password or token (from before 0.5.0?): " \
                               f"check history, memory.jsonl and sequences.json in {_tilde(home)}"
    else:
        yield OK, "secrets", "none found in history or memory"


def _shells():
    from .executor import IS_WIN, Executor
    ex = Executor("ps" if IS_WIN else "sh")
    for flavor, label in (("ps", "PowerShell"), ("cmd", "cmd"), ("sh", "bash")):
        if flavor == "cmd" and not IS_WIN:
            continue
        main = flavor == ("ps" if IS_WIN else "sh")
        try:
            r = subprocess.run(ex.argv("echo jinni-ok", flavor), capture_output=True, timeout=30)
            good = b"jinni-ok" in r.stdout
            yield (OK if good else BAD if main else WARN), label, \
                (ex.bash_style if flavor == "sh" else "works") if good else f"didn't answer (exit {r.returncode})"
        except (OSError, RuntimeError):
            yield (BAD if main else WARN), label, "not installed" + ("" if main else " (optional)")
        except subprocess.TimeoutExpired:
            yield (BAD if main else WARN), label, "no answer in 30 s"


def _models(home: str, config: dict):
    from .minilm import find_model_dir
    from .retriever import Memory, Retriever
    r = Retriever(Memory(os.path.join(home, "doctor-unused.jsonl")), os.path.join(home, "cache"))
    hit = r.search_kb("list files")
    yield (OK if hit and hit[0][0].id == "ls" else BAD), "recipes", f"{r.kb.n_owners} loaded, keyword search works"
    from .library import Library
    lib = Library(r, os.path.join(home, "learned.json"))
    yield (OK, "library", f"{len(lib.ex):,} examples for {len(lib.by_head):,} tools" + (f", {len(lib.learned)} learned" if lib.learned else "")) \
        if lib.load() else (BAD, "library", "missing or damaged: reinstall jinni-shell")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    if find_model_dir(download=False):
        yield OK, "search model", "downloaded"
    else:
        yield WARN, "search model", "not downloaded yet: Jinni fetches it (~90 MB, once) when it starts; until then, keywords only"
    if not config.get("ai") or config.get("llm_backend") == "off":
        yield OK, "local AI", "turned off"
    elif config.get("llm_backend") == "ollama":
        yield OK, "local AI", "uses Ollama on this computer (localhost)"
    elif importlib.util.find_spec("torch") and importlib.util.find_spec("transformers"):
        yield OK, "local AI", "installed"
    else:
        yield WARN, "local AI", 'not installed (optional): pip install "jinni-shell[ai]"'


def run(home: str, config: dict) -> int:
    print(f"jinni {__version__}   python {platform.python_version()}   {platform.system()} {platform.release()}\n")
    worst = OK
    colour = {OK: "32", WARN: "33", BAD: "31"}
    tty = sys.stdout.isatty()
    for check in (lambda: _state(home), _shells, lambda: _models(home, config)):
        try:
            for level, name, text in check():
                mark = f"\x1b[{colour[level]}m{level:<4}\x1b[0m" if tty else f"{level:<4}"
                print(f"  {mark}  {name:<14} {text}")
                worst = BAD if BAD in (level, worst) else WARN if WARN in (level, worst) else OK
        except Exception as ex:
            store.log.exception("doctor check failed")
            print(f"  {BAD}  {type(ex).__name__}: {ex}")
            worst = BAD
    log = os.path.join(home, "jinni.log")
    print("\n" + {OK: "everything works.", WARN: "works; see the notes marked warn.",
                  BAD: "something is broken; see the lines marked FAIL."}[worst]
          + (f"   log: {_tilde(log)}" if os.path.exists(log) else ""))
    return 1 if worst == BAD else 0
