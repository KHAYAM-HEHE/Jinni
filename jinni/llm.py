"""Optional small local LLM that *generates* a command using retrieved recipes as context (RAG).

Backends:
  * ``transformers`` - default Qwen/Qwen2.5-0.5B-Instruct (~1 GB, CPU friendly). Runs in a
                       separate worker process so torch/transformers imports (slow) never
                       block or stutter the interactive prompt.
  * ``ollama``       - any model served at http://localhost:11434
  * ``off``

Its output is only ever an extra suggestion (marked ✦); retrieval results never wait for it.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import re
import threading
import urllib.request

from .store import log

# the exact model files Jinni was tested with (other models: whatever is current)
REVISIONS = {"Qwen/Qwen2.5-Coder-0.5B-Instruct": "ea3f2471cf1b1f0db85067f1ef93848e38e88c25"}

FLAVOR_NAMES = {"cmd": "Windows cmd.exe", "ps": "Windows PowerShell 5.1", "sh": "bash (Linux / WSL)"}

SYSTEM = """You translate a user's request into ONE {shell} command.
Reply with exactly one line in the form:
<command>  # <short description of what it does>
No explanations, no markdown, no code fences. Prefer simple, safe, standard commands.
Current directory: {cwd}
Some files here: {files}"""


def build_messages(query: str, flavor: str, cwd: str, examples) -> list[dict]:
    try:
        files = ", ".join(sorted(os.listdir(cwd))[:15]) or "(empty)"
    except OSError:
        files = "(unknown)"
    msgs = [{"role": "system", "content": SYSTEM.format(shell=FLAVOR_NAMES.get(flavor, flavor), cwd=cwd, files=files)}]
    for q, cmd, comment in list(examples)[:4]:
        msgs.append({"role": "user", "content": q})
        msgs.append({"role": "assistant", "content": f"{cmd}  # {comment or 'command you used before for this'}"})
    msgs.append({"role": "user", "content": query})
    return msgs


def parse(text: str) -> tuple[str, str] | None:
    text = text.strip()
    text = re.sub(r"^```\w*\s*", "", text)
    line = next((l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("```")), "")
    if not line:
        return None
    line = line.strip("`").strip()
    if " # " in line:
        cmd, comment = line.split(" # ", 1)
    elif "  #" in line:
        cmd, comment = line.split("  #", 1)
    else:
        cmd, comment = line, ""
    cmd = cmd.strip().strip("`").strip()
    if cmd.startswith(("$ ", "> ", "PS> ")):
        cmd = cmd.split(" ", 1)[1]
    if not cmd or len(cmd) > 400:
        return None
    return cmd, (comment.strip() or "suggested by the local model")


# ------------------------------------------------------------------ worker process

def _worker(conn, model_id: str, log_path: str):
    import signal
    import sys
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C in the shell must not kill the model
    try:
        log = open(log_path, "a", encoding="utf-8", buffering=1)
        os.dup2(log.fileno(), 1)
        os.dup2(log.fileno(), 2)
        sys.stdout = sys.stderr = log
    except OSError:
        pass
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        torch.set_num_threads(max(1, min(8, (os.cpu_count() or 4))))
        try:
            tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
            model = AutoModelForCausalLM.from_pretrained(model_id, local_files_only=True, dtype=torch.float32)
        except Exception:
            rev = REVISIONS.get(model_id, "main")
            tok = AutoTokenizer.from_pretrained(model_id, revision=rev)
            model = AutoModelForCausalLM.from_pretrained(model_id, revision=rev, dtype=torch.float32)
        model.eval()

        def gen(messages, max_new_tokens=96):
            with torch.inference_mode():
                prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
                enc = tok(prompt, return_tensors="pt")
                kw = dict(max_new_tokens=max_new_tokens, do_sample=False, pad_token_id=tok.eos_token_id)
                try:
                    out = model.generate(**enc, stop_strings=["\n"], tokenizer=tok, **kw)
                except Exception:
                    out = model.generate(**enc, **kw)
                return tok.decode(out[0][enc["input_ids"].shape[1]:], skip_special_tokens=True)

        gen([{"role": "user", "content": "hi"}], max_new_tokens=2)  # warm-up
        conn.send(("ready", None))
    except Exception as ex:
        conn.send(("error", f"{type(ex).__name__}: {ex}"))
        return
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            return
        if msg is None:
            return
        try:
            conn.send(("ok", gen(msg)))
        except Exception as ex:
            conn.send(("error", str(ex)))


class Generator:
    def __init__(self, backend: str = "transformers", model: str = "Qwen/Qwen2.5-0.5B-Instruct",
                 ollama_model: str = "qwen2.5:0.5b", ollama_url: str = "http://localhost:11434",
                 log_path: str | None = None):
        self.backend = backend
        self.model_id = model
        self.ollama_model = ollama_model
        self.ollama_url = ollama_url
        self.log_path = log_path or os.path.join(os.path.expanduser("~"), ".jinni", "llm.log")
        self.status = "off" if backend == "off" else "idle"
        self.error: str | None = None
        self._lock = threading.Lock()
        self._conn = None
        self._proc = None

    def start(self, on_ready=None):
        if self.backend == "off" or self.status in ("loading", "ready"):
            return None
        if self.backend == "transformers":
            import importlib.util
            if not (importlib.util.find_spec("torch") and importlib.util.find_spec("transformers")):
                self.status = "unavailable"
                self.error = "local model not installed (pip install \"jinni-shell[ai]\")"
                if on_ready:
                    on_ready()
                return None

        def run():
            self.status = "loading"
            try:
                if self.backend == "ollama":
                    urllib.request.urlopen(self.ollama_url + "/api/tags", timeout=2).read()
                else:
                    os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
                    ctx = mp.get_context("spawn")
                    parent, child = ctx.Pipe()
                    self._proc = ctx.Process(target=_worker, args=(child, self.model_id, self.log_path),
                                             daemon=True, name="jinni-llm")
                    self._proc.start()
                    kind, payload = parent.recv()
                    if kind != "ready":
                        raise RuntimeError(payload)
                    self._conn = parent
                self.status = "ready"
            except Exception as ex:
                self.error = f"{type(ex).__name__}: {ex}"
                self.status = "unavailable"
                log.warning("local AI unavailable: %s", self.error)
            if on_ready:
                on_ready()
        th = threading.Thread(target=run, daemon=True, name="jinni-llm-start")
        th.start()
        return th

    def stop(self):
        try:
            if self._conn:
                self._conn.send(None)
            if self._proc:
                self._proc.join(timeout=1)
                if self._proc.is_alive():
                    self._proc.terminate()
        except (OSError, ValueError, AssertionError) as ex:
            log.warning("local AI didn't stop cleanly: %s", ex)

    def _gen_ollama(self, messages) -> str:
        body = json.dumps({"model": self.ollama_model, "messages": messages, "stream": False,
                           "options": {"temperature": 0, "num_predict": 96, "stop": ["\n"]}}).encode()
        req = urllib.request.Request(self.ollama_url + "/api/chat", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["message"]["content"]

    def raw(self, messages) -> str | None:
        if self.status != "ready":
            return None
        try:
            if self.backend == "ollama":
                return self._gen_ollama(messages)
            with self._lock:
                self._conn.send(messages)
                kind, payload = self._conn.recv()
            return payload if kind == "ok" else None
        except Exception as ex:
            self.error = str(ex)
            log.warning("local AI failed: %s: %s", type(ex).__name__, ex)
            if self.backend != "ollama" and self._proc and not self._proc.is_alive():
                self.status = "unavailable"  # the worker died: stop asking it
            return None

    def generate(self, query: str, flavor: str, cwd: str, examples) -> tuple[str, str] | None:
        out = self.raw(build_messages(query, flavor, cwd, examples))
        return parse(out) if out else None
