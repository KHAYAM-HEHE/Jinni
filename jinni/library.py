"""The long tail: about 33,000 example commands for thousands of tools, searched offline.

Jinni's own recipes (kb.py) are tested and come first. When they don't cover a request - terraform, elixir, ffmpeg,
zig, redis-cli, anything - this finds the closest documented example and fits your file names, ports and names into it.

* The bundled examples come from tldr-pages (CC BY 4.0, see THIRD_PARTY.md), prepared by tools/build_library.py.
* `:learn TOOL` adds a tool that isn't in there by reading its own --help (see learn.py).
"""

from __future__ import annotations

import gzip
import json
import math
import os
import re
import threading
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .quoting import Val, render_template
from .retriever import normalize
from .store import log

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# basic Unix tools: in PowerShell and cmd Jinni translates these instead (unless you installed them)
UNIX_ONLY = set("""ls cat cp mv rm grep egrep fgrep awk sed find head tail wc sort uniq cut tr tee xargs touch chmod chown ln
du df ps kill killall pkill top man which whereis less more echo printf test true false yes env export sudo su id whoami who
uname date cal sleep time watch nohup bg fg jobs crontab apt apt-get dpkg yum dnf pacman zypper brew systemctl service
journalctl ifconfig ip netstat ss mount umount fdisk tar gzip gunzip zip unzip file stat diff patch dd sh bash zsh fish
source alias history install clear mkdir rmdir pwd cd open xdg-open""".split())

# these count as everyday words by how often other tools mention them, but in a request they do name the tool
TOOLS_ANYWAY = set("bash brightnessctl docker git grep gzip java lvm mysql nix npm pacman php pipewire powershell python rpm ruby ssh sudo zsh".split())

# asking about these words says nothing about which tool you mean
_WEAK = set(normalize("the a an of in on to for with my this that it all from into show list get run make file folder "
                      "only just use using command tool program please how do i").split())


# what you call it -> the programs that do it
FAMILY = {"postgres": "psql createdb dropdb pg_dump pg_restore", "postgresql": "psql createdb dropdb pg_dump pg_restore", "kubernetes": "kubectl",
          "k8s": "kubectl", "mongo": "mongosh mongodump mongorestore", "mongodb": "mongosh mongodump mongorestore", "redis": "redis-cli", "mysql": "mysqldump",
          "imagemagick": "magick", "azure": "az", "google-cloud": "gcloud", "github": "gh", "gitlab": "glab", "android": "adb", "sqlite": "sqlite3",
          "psql": "createdb dropdb", "elixir": "mix iex", "haskell": "cabal stack ghc", "scala": "sbt scala-cli", "golang": "go", "leiningen": "lein"}

# the verb decides: "list merge requests" is never `mr create`
_ACTS = [re.compile(r"\b(?:" + w + r")\b", re.I) for w in (
    r"list|ls|lists|show|shows|display|displays|view|print|prints|status|describe|get|see|which|what|inspect|info",
    r"creates?|creating|make|new|add|adds|adding|generates?|init|initiali[sz]es?|genrsa|genpkey",
    r"deletes?|deleting|removes?|removing|rm|uninstalls?|drops?|destroys?|purge|prune",
    r"stops?|kills?|halts?|terminates?|shut\s?down|down", r"installs?|installing",
    r"updates?|updating|upgrades?|upgrading|up", r"builds?|building|compiles?", r"tests?|testing", r"deploys?|deploying|publish(?:es)?|push",
    r"starts?|starting|launch(?:es)?|up|boots?", r"restarts?|reboots?|reloads?", r"downloads?|pull|fetch(?:es)?|clones?|dumps?|exports?|backs?\s?up|backup",
    r"uploads?|imports?|restores?|put|cp", r"formats?|fmt|prettify", r"lints?|checks?|validates?|verif(?:y|ies)|scans?|analy[sz]es?", r"log\s?in|login|authenticate|auth",
    r"logs?|journal", r"converts?|to|transcodes?|turn", r"connects?|open|attach", r"renames?|moves?|mv", r"searc\w+|finds?|look", r"clos(?:e|es|ing)", r"forks?", r"approv\w+", r"invok\w+|calls?", r"merg\w+|joins?|combin\w+",
    r"undo|undoes|roll\s?back|reverts?|earlier", r"scal\w+|resiz\w+", r"copy|copies", r"shares?|expos\w+")]


_RISKY = {2, 3}
_GENERIC_SUB = re.compile(r"list|show|get|view|create|new|add|delete|remove|update|search|info|status|open|download|convert|generate")


def acts(text: str) -> set[int]:
    return {i for i, rx in enumerate(_ACTS) if rx.search(text)}


def embed_text(tool: str, summary: str, desc: str) -> str:
    return f"{desc} - {tool}: {summary}"[:260]


def sparse_terms(tool: str, summary: str, desc: str) -> dict[str, float]:
    """Word weights of one example: what it does counts fully, its tool's name more, the tool's description less."""
    w: dict[str, float] = {}
    for t, k in Counter(normalize(summary).split()).items():
        w[t] = 0.45
    for t, k in Counter(normalize(desc).split()).items():
        w[t] = max(w.get(t, 0), 1 + math.log(k))
    for t in normalize(tool.replace("-", " ") + " " + tool).split():
        w[t] = max(w.get(t, 0), 1.6)
    return {t: x for t, x in w.items() if len(t) > 1 or t in "crvd"}


@dataclass
class Hit:
    tool: str
    desc: str
    command: str
    score: float
    missing: list[str] = field(default_factory=list)
    named: bool = False      # you said the tool's name
    installed: bool | None = None
    unexplained: int = 0
    typed: bool = False      # it is exactly what you typed


# ------------------------------------------------------------------ which shell can run it

# words PowerShell keeps for itself
_PS_WORDS = set("""begin break catch class continue data define do dynamicparam else elseif end enum exit filter finally for foreach from
function hidden if in inlinescript param parallel process return sequence static switch throw trap try until using var while workflow""".split())


def _outside_quotes(cmd: str) -> str:
    return re.sub(r"'[^']*'|\"[^\"]*\"", "_", cmd)


def fits(cmd: str, where: str, tool: str, flavor: str, platform: str) -> bool:
    """Can this example, written for `where`, be used in this shell on this system?"""
    from .executor import CMD_BUILTINS
    if cmd[0] in "<!" or cmd == "{{command}}":
        return False      # key presses and history tricks, not commands
    if re.search(r"[$<>]\([^)]*\{\{|`[^`]*\{\{", cmd) or tool in ("compgen", "eval", "coproc") \
            or re.search(r"^(?:\[\[|for |while |until |case |select |function |(?:create|alter) table|desc |#!|Example|\{ |\{\{\w+\}\} \|)|<Ctrl|<<-?\s*[\w\'\"{]|\(\)\s*\{", cmd):
        return False      # a blank inside $( ... ) is code, whatever is put in it
    if flavor == "sh":
        return where in ("common", "any") or where == ("mac" if platform == "mac" else "linux")
    if not re.match(r"[A-Za-z]|\d+(?![dl]-)[A-Za-z]", cmd) or tool[0] in "[!$%^:." or tool.lower() in _PS_WORDS \
            or re.search(r"<\s*\{\{|:::|\}\}\}|\"@", cmd):
        return False      # `[ -f x ]`, `!!`; and `3d-viewer` starts with what PowerShell reads as a number
    if where in ("linux", "mac") or where == "ps" and flavor != "ps" or where == "cmd" and flavor != "cmd":
        return False
    if where in ("windows", "cmd") and flavor == "ps" and tool.split()[0].lower() in CMD_BUILTINS:
        return False  # `dir /b` isn't PowerShell's dir
    if where in ("windows", "ps", "cmd"):
        return True
    bare = re.sub(r"\{\{.*?\}\}", "x", cmd)
    if cmd.startswith("sudo ") or re.search(r"[|;&`$\\<>!]|~/|/dev/|/etc/|\s/\w", bare.replace("\\{\\{", "").replace("\\}\\}", "")):
        return False
    if flavor == "cmd":
        return "'" not in bare and "%" not in bare
    return not re.search(r"[{},()]|(?:^|\s)@|(?:^|\s)#", _outside_quotes(bare))


# ------------------------------------------------------------------ fitting your values in

_PH = re.compile(r"\{\{(.*?)\}\}")
_TEXTY = re.compile(r"message|text|string|pattern|regex|query|expression|title|comment|description|search|keyword|phrase|term")
_DIR = re.compile(r"direc|folder|\bdir\b")
_OUTPUT = re.compile(r"output|out\b|dest|target|new|result|save|archive|compressed")


_NOUNS = ("image|package|module|database|db|table|container|pod|service|cluster|branch|remote|host|server|user|bucket|namespace|group|project|"
          "repo|repository|workspace|environment|env|role|topic|queue|volume|network|plugin|formula|crate|gem|channel|tag|release|chart|app|session|stack")


class Values:
    """The concrete things in a request, each used once."""

    def __init__(self, ex, cwd: str, explained: set[str], tools: set[str] = frozenset(), is_tool=None, is_word=None):
        from .slots import GENERIC
        self.cwd = cwd
        self.query = ex.query
        self.is_tool = is_tool or (lambda w: False)
        self.explained = explained
        self.asks = bool(acts(ex.query))     # "asdf qwer" asks for nothing, so qwer isn't a name either
        self.is_word = is_word or (lambda w: False)
        m = re.search(r"\b([\w-]+)\s+(?:called|named|titled)\s+\S", ex.query, re.I)
        self.noun = m.group(1).lower() if m else ""     # "a database called shop": shop is a database, not a template
        self.q = {k: [str(v) for v in getattr(ex, k)] for k in
                  ("paths", "files", "exts", "ports", "hosts", "numbers", "quoted", "urls", "named", "envvars")}
        for f in [f for f in self.q["files"] if re.fullmatch(r"\d+(?:\.\d+)+", f)]:   # "python 3.11" is a version, not a file
            self.q["files"].remove(f)
            self.q["numbers"].append(f)
        for f in [f for f in self.q["files"] if re.fullmatch(r"v\d+(?:\.\d+)+[\w.-]*", f)]:   # a tag
            self.q["files"].remove(f)
            self.q["named"].append(f)
        self.words = [t for t in ex.residual if t.lower() not in GENERIC and (normalize(t) not in explained or self.is_name(t))
                      and normalize(t) not in _WEAK and t.lower() not in tools and t not in self.q["named"]]
        self.total = len(self.words) + sum(len(self.q[k]) for k in ("files", "ports", "hosts", "numbers", "quoted", "urls", "named"))
        self.used = 0

    def pop(self, *keys):
        for k in keys:
            if k == "named" and self.wants_other:
                continue
            if k == "words":
                for w in self.words:
                    if self.is_name(w):
                        self.used += 1
                        self.words.remove(w)
                        return w
            elif self.q[k]:
                self.used += 1
                return self.q[k].pop(0)
        return None

    wants_other = False     # another blank of this command is the one the name is for

    def is_name(self, w: str) -> bool:
        """Is this word a value (nginx, shop) and not part of the request? Ordinary words stay out of commands."""
        from .engine import KNOWN_NPM, KNOWN_PY
        from .understand import known
        low = w.lower()
        if low in KNOWN_NPM or low in KNOWN_PY or re.search(r"[\d_@:]|\w-\w|\w\.\w", w) and not self.is_word(low):
            return True
        if re.search(rf"\b(?:new|create|add|make|delete|remove|switch|use)\b.*\b(?:{_NOUNS})\s+(?:new\s+)?" + re.escape(w) + r"\s*$", self.query, re.I) \
                and not acts(low) and not re.fullmatch(rf"(?:{_NOUNS})s?", low) and normalize(w) not in self.explained:
            return True     # "create kubernetes namespace staging": last, right after what it is
        if re.search(rf"\b(?:{_NOUNS})\s+" + re.escape(w) + r"\s*(?:$|\b(?:in|on|to|from|with|and|for|using|as)\b)", self.query, re.I):
            return low not in known() or self.is_tool(low)
        return self.asks and len(low) > 3 and low not in known() and not self.is_word(low)     # "helm rollback myapp": not a word, so it must be a name

    def said(self) -> str | None:
        """The text after "for", "containing", "saying"..."""
        m = re.search(r"\b(?:containing|matching|saying|says|message|titled?|about|for)\s+(?!the\b|a\b|all\b)(.+)$", self.query, re.I)
        if not m or not self.words:
            return None
        t = m.group(1).strip()
        n = [w for w in self.words if w in t]
        if not n:
            return None
        self.used += len(n)
        self.words = [w for w in self.words if w not in n]
        return t

    def file(self, ext: str, guess: bool):
        files = self.q["files"]
        for f in files:
            if not ext or f.lower().endswith(ext):
                files.remove(f)
                self.used += 1
                return f
        if ext and guess:  # the only .tf / .ex / .jl file here is the one you mean
            try:
                here = [n for n in os.listdir(self.cwd) if n.lower().endswith(ext) and os.path.isfile(os.path.join(self.cwd, n))]
            except OSError:
                here = []
            if len(here) == 1:
                return here[0]
        return None


def _name_of(raw: str) -> str:
    """What to call a blank: path/to/file.zip -> file, container_name -> container_name"""
    low = raw.lower().replace("\\", "/")
    if "path/to" in low:
        last = low.rsplit("/", 1)[-1]
        return "folder" if _DIR.search(last) or last in ("to", "") else "files" if "..." in low else \
            "output" if _OUTPUT.search(last) else "file"
    if low.startswith("/dev/"):
        return "device"
    if low.startswith(("http://", "https://")):
        return "url"
    n = re.sub(r"\W+", "_", re.sub(r"\d+\b", "", low.split(" ")[0] if "..." in low else low)).strip("_")
    return n[:28] or "value"


def bind(cmd: str, v: Values, query_words: set[str]) -> tuple[str, dict[str, Val], list[str]]:
    """Turn {{placeholders}} into slots: -> (template, values, names of the blanks left)."""
    vals: dict[str, Val] = {}
    missing: list[str] = []
    cmd = re.sub(r"(?<=\s)>(?=\{\{)", "> ", cmd)
    cmd = cmd.replace("\\{\\{", "\x01").replace("\\}\\}", "\x02")
    about = [m for m in _PH.findall(cmd) if v.noun and v.noun in m.lower()]

    again: dict[str, str] = {}      # {{example.com}} twice in one command is the same thing twice

    def one(m):
        if m.group(1) not in again:
            again[m.group(1)] = fill(m)
        return again[m.group(1)]

    def fill(m):
        raw = m.group(1).strip()
        v.wants_other = bool(about) and m.group(1) not in about
        opt = re.fullmatch(r"\[(.+)\]", raw)
        if opt and "|" in raw:  # {{[-d|--detach]}}: the long form explains itself
            return opt.group(1).split("|")[-1]
        low = raw.lower()
        x, kind = None, "word"
        if re.fullmatch(r"com\d+|/dev/\S+", low):
            x = v.pop("envvars") if re.search(r"\bCOM\d+\b", v.query) else None
            low = "port_value"       # which port the board is on: only you know
        if "|" in raw:
            alts = [a.strip() for a in raw.split("|")]
            x = next((a for a in alts if a.lower() in query_words), None)
            if x is None:
                low = raw = "_or_".join(alts[:3]) if len(alts) <= 3 else "choice"
        elif "path" in low and "/" in low.replace("\\", "/") or re.fullmatch(r"[\w-]+\.[a-z]\w{0,4}", low) and not re.search(r"\.(?:com|org|net|io)$", low):
            kind = "path"
            last = low.replace("\\", "/").rsplit("/", 1)[-1]
            ext = os.path.splitext(last)[1]
            if _DIR.search(last) or last == "to":
                x = v.pop("paths")
            else:
                x = v.file(re.sub(r"\d+$", "", ext) if re.fullmatch(r"\.\w{1,6}", ext) else "", guess=not _OUTPUT.search(last))
                if x is None and not ext:
                    x = v.pop("paths", "named") if v.noun in ("file", "folder", "directory", "dir", "") else v.pop("paths")
                after = cmd[m.end():]
                if x and not ext and os.path.splitext(x)[1] and after.lower().startswith(os.path.splitext(x)[1].lower()):
                    x = os.path.splitext(x)[0]   # {{path/to/file}}.apk
        elif low.startswith(("http://", "https://")) or re.search(r"\burl\b", low):
            x = v.pop("urls") or (f"https://{h}" if (h := v.pop("hosts")) else None)
        elif re.search(r"port\b", low) or low in ("8080", "80", "443", "3000", "8000"):
            x = v.pop("ports", "numbers") or (raw if raw.isdigit() else None)
        elif re.fullmatch(r"\d+(?:\.\d+)?", low):
            x = v.pop("numbers") or raw     # a sample value that works as it is
        elif re.search(r"example\.(?:com|org)|host|domain|ip_addr|server|\d+\.\d+\.\d+\.\d+", low):
            x = v.pop("hosts", "named", "words")
        elif re.search(r"\bimage", low):
            x = v.pop("named", "quoted", "words")
        elif re.search(r"_id\b|\bpid\b|number|count|seconds|minutes|size|\bn\b|lines|depth|level|width|height", low):
            x = v.pop("numbers")
        elif re.search(r"password|secret|token|key\b|/dev/|command|subcommand|value|option|config", low):
            x = None                        # never guess these
        elif _TEXTY.search(low):
            x = v.pop("quoted", "named") or v.said()
        else:
            x = v.pop("named", "quoted", "words")
            if x and "..." in raw:
                while (y := v.pop("words")):
                    x += " " + y
        slot = f"p{len(vals)}"
        if x is None:
            name = _name_of(raw)
            if name not in missing:
                missing.append(name)
            vals[slot] = Val(f"<{name}>", "done")
        elif "..." in raw and " " in x:   # several values: a slot each, so every one is escaped for where it stands
            parts = x.split()
            for i, part in enumerate(parts):
                vals[f"{slot}_{i}"] = Val(part, kind)
            vals[slot] = Val("", "done")
            return " ".join("{{" + f"{slot}_{i}" + "}}" for i in range(len(parts)))
        else:
            vals[slot] = Val(x, kind)
        return "{{" + slot + "}}"
    return _PH.sub(one, cmd), vals, missing


_REDIRECT = re.compile(r"[\w\s./:=@,+{}|\[\]-]+?\s*>\s*\{\{[^{}]*\}\}")


def render(tmpl: str, vals: dict[str, Val], flavor: str) -> str:
    return render_template(tmpl, flavor, lambda slot, _fmt: vals[slot]).replace("\x01", "{{").replace("\x02", "}}")


# ------------------------------------------------------------------ the library

class Library:
    def __init__(self, retriever, learned_path: str | None = None):
        self.retriever = retriever
        self.ready = False
        self._lock = threading.Lock()
        self.version = ""
        self.ex: list[tuple[int, str, str]] = []   # (page, description, command)
        self.pages: list[list] = []
        self.by_head: dict[str, list[int]] = {}
        self.plain: set[str] = set()                # tool names that are also everyday words
        self.learned_path = learned_path
        self.learned: list[list] = []               # pages from :learn
        self._learned_index = None
        self.load_learned()

    # -------------------------------------------------- loading
    def load(self) -> bool:
        with self._lock:
            if self.ready:
                return True
            try:
                with gzip.open(os.path.join(DATA, "library.json.gz"), "rb") as f:
                    d = json.loads(f.read())
                z = np.load(os.path.join(DATA, "library.npz"))
                self.version, self.pages, self.plain = d["version"], d["pages"], set(d["plain"]) - TOOLS_ANYWAY
                self.popular = set(d["popular"])
                self.ex = [(i, a, c) for i, p in enumerate(self.pages) for a, c in p[3]]
                self.emb, self.scale, self.proj = z["emb"].astype(np.float32), float(z["scale"]), z["proj"].astype(np.float32)
                terms = z["terms"].tobytes().decode().split("\n")
                self.terms = {t: i for i, t in enumerate(terms)}
                self.ptr, self.ids, self.xs, self.idf = z["ptr"], z["ids"].astype(np.int32), z["xs"].astype(np.float32), z["idf"]
                self.page_of = np.array([e[0] for e in self.ex], dtype=np.int32)
                if len(self.ex) != len(self.emb):
                    raise ValueError("library files don't belong together")
                self.abouts = [p[2].lower() for p in self.pages]
                for i, p in enumerate(self.pages):
                    self.by_head.setdefault(p[0].split()[0].lower(), []).append(i)
                from .understand import more_known
                words = Counter(re.findall(r"[a-z]{3,}", " ".join(e[1] for e in self.ex).lower()))
                more_known({w for w, k in words.items() if k >= 4} | {h for h in self.by_head if len(h) > 3})
                self.ready = True
            except (OSError, ValueError, KeyError) as ex:
                log.error("command library not available: %s", ex)
            return self.ready

    def load_learned(self):
        from . import store
        if not self.learned_path:
            return
        try:
            d = store.read_json(self.learned_path) or {}
        except OSError as ex:
            log.error("could not read learned tools: %s", ex)
            return
        self.learned = [p for p in d.get("pages", []) if isinstance(p, list) and len(p) == 4]
        self._learned_index = None

    def add_learned(self, page: list):
        from . import store
        with store.locked(self.learned_path):
            self.load_learned()
            self.learned = [p for p in self.learned if p[0] != page[0]] + [page]
            store.atomic_write(self.learned_path, json.dumps({"pages": self.learned}, ensure_ascii=False, indent=1))
        self._learned_index = None

    def forget_learned(self, tool: str) -> bool:
        from . import store
        with store.locked(self.learned_path):
            self.load_learned()
            keep = [p for p in self.learned if p[0].lower() != tool.lower()]
            if len(keep) == len(self.learned):
                return False
            self.learned = keep
            store.atomic_write(self.learned_path, json.dumps({"pages": keep}, ensure_ascii=False, indent=1))
        self._learned_index = None
        return True

    def knows(self, tool: str) -> bool:
        t = tool.lower()
        return any(p[0].lower() == t for p in self.learned) or (self.ready and t in self.by_head)

    def is_tool_word(self, word: str) -> bool:
        """A tool's name, and not also an everyday word."""
        w = word.lower()
        return any(p[0].lower() == w for p in self.learned) or (self.ready and w in self.by_head and w not in self.plain and len(w) > 1)

    # -------------------------------------------------- searching
    def mentioned(self, query: str) -> set[str]:
        """Tools named in the request ("terraform plan", "use ffmpeg to ...")."""
        words = re.findall(r"[a-z0-9][\w.+-]*", query.lower())
        out = {w for w in words if self.is_tool_word(w) or w in FAMILY}
        # "trivy scan image nginx": nginx is what trivy looks at
        for w in list(out):
            if len(out) > 1 and re.search(rf"\b(?:{_NOUNS})\s+{re.escape(w)}(?![\w-])", query, re.I) and not query.lower().startswith(w):
                out.discard(w)
        if words and not out and self.ready and words[0] in self.by_head and re.search(r"\s--?\w", query):
            out.add(words[0])   # an everyday word used as a command: `watch -n 5`
        return out

    def _scores(self, query: str) -> np.ndarray:
        qw = {}
        for t, k in Counter(normalize(query).split()).items():
            i = self.terms.get(t)
            if i is not None:
                qw[i] = (1 + math.log(k)) * float(self.idf[i])
        s = np.zeros(len(self.ex), dtype=np.float32)
        norm = math.sqrt(sum(x * x for x in qw.values())) or 1.0
        for i, x in qw.items():
            a, b = self.ptr[i], self.ptr[i + 1]
            s[self.ids[a:b]] += self.xs[a:b] * (x / norm)
        qv = self.retriever.qvec(query)
        if qv is not None:
            p = qv @ self.proj
            p = p / (np.linalg.norm(p) + 1e-9)
            d = self.emb @ p / self.scale
            s = 0.45 * s + 0.55 * np.clip((d - 0.15) / 0.75, 0, 1)
        return s

    def _learned_scores(self, query: str):
        from .retriever import Index
        ex = [(p, d, c) for p in self.learned for d, c in p[3]]
        if not ex:
            return [], []
        if self._learned_index is None:
            texts = [f"{p[0]} {d}" for p, d, _ in ex]
            self._learned_index = Index(texts, list(range(len(ex))), [1.0] * len(ex))
        idx = self._learned_index
        qv = self.retriever.qvec(query)
        if qv is not None and idx.dense is None:
            idx.dense = self.retriever.embedder.encode(idx.texts)
        return ex, idx.owner_scores(query, qv)

    def describe(self, command: str) -> str | None:
        """What a typed command does, if it is a documented one."""
        toks = command.split()
        if not self.ready or not toks:
            return None
        for i in self.by_head.get(toks[0].lower(), []):
            for d, c in self.pages[i][3]:
                if re.sub(r"\{\{\[.*?([^|\]]+)\]\}\}", r"\1", c) == command.strip():
                    return d
        return None

    def search(self, query: str, ex, flavor: str, cwd: str, platform: str, installed=None, k: int = 5,
               here: set[str] = frozenset(), yours: set[str] = frozenset()) -> list[Hit]:
        """Best examples for this request, with your values fitted in."""
        named = self.mentioned(query)
        found = []
        if self.ready:
            s = self._scores(query)
            for tools, lift in ((yours, 0.04), (here, 0.08)):   # what you use, and what this folder uses
                rows = [i for t in tools for i in self.by_head.get(t, ())]
                if rows and not named:
                    pull = np.zeros(len(self.pages), dtype=np.float32)
                    pull[rows] = lift
                    s = s + pull[self.page_of]
            if named:
                pull = np.full(len(self.pages), -0.2, dtype=np.float32)
                for t in named:
                    for i, about in enumerate(self.abouts):
                        if t in about:
                            pull[i] = max(pull[i], -0.05)     # another tool, but it is about the one you named
                for t in named:
                    pull[self.by_head.get(t, [])] = 0.14
                    for f in FAMILY.get(t, "").split():
                        pull[self.by_head.get(f, [])] = 0.12
                s = s + pull[self.page_of]
            for i in np.argpartition(-s, min(160, len(s) - 1))[:160]:
                pg, d, c = self.ex[i]
                found.append((float(s[i]), self.pages[pg], d, c))
        lex, ls = self._learned_scores(query)
        for (p, d, c), x in zip(lex, ls):
            if x > 0.2:
                hit = p[0].lower() in named
                found.append((float(x) + (0.16 if hit else -0.1), p, d, c))
        found.sort(key=lambda t: -t[0])

        q_words = {w.lower() for w in re.findall(r"[\w.+-]+", query)}
        q_toks = query.lower().split()
        subs = {c.split()[1] for i in self.by_head.get(q_toks[0], ()) for _, c in self.pages[i][3] if len(c.split()) > 1} if q_toks and self.ready else set()
        q_all = set(normalize(query).split())
        asked = acts(" ".join(w for w in q_toks if w not in named))
        q_norm = [n for n in dict.fromkeys(normalize(query).split()) if n not in _WEAK]
        out: list[Hit] = []
        for score, (tool, where, summary, _), desc, cmd in found[:160]:
            if out and score < out[0].score - 0.35:
                break
            head = tool.split()[0].lower()
            # `pg_dump shop > shop.sql`: PowerShell's own > would re-encode the output, so cmd does it
            redirect = flavor != "sh" and where not in ("linux", "mac") and bool(_REDIRECT.fullmatch(cmd))
            if not redirect and not fits(cmd, where, tool, flavor, platform):
                continue
            prog = re.sub(r"^sudo\s+(?:-\S+\s+)*", "", cmd).split()[0]
            have = installed(prog) if installed and re.fullmatch(r"[\w.+-]+", prog) else None
            if flavor != "sh" and have is not True and head in UNIX_ONLY:
                continue
            says = set(normalize(f"{desc} {summary} {tool} {cmd}").split())
            v = Values(ex, cwd, says, named, self.is_tool_word, lambda w: normalize(w) in self.terms if self.ready else False)
            tmpl, vals, missing = bind(cmd, v, q_words)
            line = render(tmpl, vals, "cmd" if redirect else flavor)
            if redirect and flavor == "ps":
                if '"' in line or "'" in line:
                    continue
                line = f"cmd /c '{line}'"
            score += 0.05 * min(2, v.used) - 0.035 * min(2, len(missing)) - 0.01 * len(missing)
            score -= 0.07 * min(3, max(0, v.total - v.used))
            # every word you typed should be about this example, or be a value in it
            strong = set(normalize(f"{desc} {tool} {line}").split())
            miss = [n for n in q_norm if n not in strong]
            score -= sum(0.04 if n in says else 0.1 for n in miss[:4])
            # and the other way round: an example about something more specific than you asked for
            score -= 0.012 * min(6, sum(1 for n in set(normalize(desc).split()) - _WEAK if n not in q_all))
            mine = acts(f"{desc} {re.sub(r'[{][{].*?[}][}]', ' ', cmd)}")
            if asked:
                score += 0.05 if asked <= mine else 0.0 if asked & mine else -0.12
            if mine & _RISKY - asked and not asked & _RISKY:
                score -= 0.12     # you didn't ask to delete or stop anything
            # you typed the command itself
            bare = [t for t in re.sub(r"\{\{\[.*?\|?([^|\]]+)\]\}\}", r"\1", cmd).split()]
            starts = len(q_toks) > 1 and bare[:len(q_toks)] == q_toks and (q_toks[0] not in self.plain or "-" in query)
            typed = q_toks[:1] == bare[:1] and line.split() == query.split() and len(q_toks) > 1
            if starts or typed:
                score += 0.2 + 0.1 * typed
            elif q_toks[:2] == bare[:2] and len(q_toks) > 2:
                score += 0.04 if _GENERIC_SUB.fullmatch(q_toks[1]) else 0.15
            elif q_toks[:1] == bare[:1] and len(q_toks) > 2 and q_toks[1] in subs and not _GENERIC_SUB.fullmatch(q_toks[1]):
                score -= 0.15       # "bun run a script" names the subcommand, so `bun exec` isn't it
            score -= 0.015 * max(0, len(bare) - 3)   # the plain form before its variations
            is_named = head in named
            if head in self.popular:
                score += 0.07     # of two tools that do it, the one more people have
            if have is False:
                score -= 0.06 if is_named else 0.3
            elif have is None and not is_named:
                score -= 0.08
            unexplained = sum(1 for n in q_norm if n not in says)
            out.append(Hit(tool, desc, line, score, missing, is_named, have, unexplained if q_norm and unexplained == len(q_norm) else 0, typed))
        out.sort(key=lambda h: -h.score)
        return out[:k]
