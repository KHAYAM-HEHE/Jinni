"""Two small habit models that make Jinni feel like it knows you.

* `Sequences`: what you usually run *next*. A per-folder + global bigram model over the commands you actually
  run ("after `git add .` you run `git commit -m ...`"). Press → on an empty line to get it as a ghost.
* `suggest_fix`: when a command fails because of a typo (unknown program, wrong git subcommand, a file or folder
  name that doesn't exist), the corrected command appears as a ghost on the next prompt, ready for →.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import time

from . import store
from .danger import is_dangerous
from .engine import Candidate
from .quoting import quote

SKIP = {"cls", "clear", "exit", "quit", "clear-host", ""}
GIT_SUBS = """add am archive bisect blame branch bundle checkout cherry-pick citool clean clone commit config describe
diff fetch format-patch gc grep gui init log ls-files merge mv notes pull push range-diff rebase reflog remote repack
replace reset restore revert rm shortlog show sparse-checkout stash status submodule switch tag worktree help version
lfs flow""".split()


def _key(cmd: str) -> str:
    return re.sub(r"\s+", " ", cmd.strip())


class Sequences:
    def __init__(self, path: str):
        self.path = path
        self.data = {"next": {}, "dirnext": {}, "dir": {}}
        self.load()

    def load(self) -> bool:
        """False: the file can't be opened right now, so it must not be saved over."""
        try:
            d = store.read_json(self.path) or {}
        except OSError as ex:
            store.log.error("could not read habits: %s", ex)
            return False
        self.data = {k: d[k] if isinstance(d.get(k), dict) else {} for k in ("next", "dirnext", "dir")}
        return True

    def save(self):
        store.save(self.path, json.dumps(self.data, ensure_ascii=False))

    @staticmethod
    def _bump(table: dict, key: str, val: str, cap: int = 40):
        row = table.setdefault(key, {})
        row[val] = row.get(val, 0) + 1
        if len(row) > cap:  # forget the rarest
            for k in sorted(row, key=row.get)[: len(row) - cap]:
                row.pop(k, None)

    def record(self, prev: str | None, cmd: str, cwd: str):
        cmd = _key(cmd)
        if cmd.lower() in SKIP or store.has_secret(cmd):
            return
        if prev and store.has_secret(prev):
            prev = None
        with store.locked(self.path):
            if self.load():  # another terminal may have added to it
                self._record(prev, cmd, cwd)

    def _record(self, prev: str | None, cmd: str, cwd: str):
        d = os.path.normcase(os.path.abspath(cwd))
        self._bump(self.data["dir"], d, cmd, cap=60)
        if prev and _key(prev).lower() not in SKIP:
            prev = _key(prev)
            self._bump(self.data["next"], prev, cmd)
            self._bump(self.data["dirnext"].setdefault(d, {}), prev, cmd)
        if len(self.data["next"]) > 3000:
            for k in list(self.data["next"])[:500]:
                self.data["next"].pop(k, None)
        self.save()

    def predict(self, prev: str | None, cwd: str, k: int = 5) -> list[tuple[str, float, str]]:
        """-> [(command, score, why)]"""
        d = os.path.normcase(os.path.abspath(cwd))
        scores: dict[str, float] = {}
        why: dict[str, str] = {}
        if prev:
            p = _key(prev)
            for cmd, n in self.data["dirnext"].get(d, {}).get(p, {}).items():
                scores[cmd] = scores.get(cmd, 0) + 3.0 * n
                why[cmd] = f"you usually run this next here ({n}x after {p[:40]})"
            for cmd, n in self.data["next"].get(p, {}).items():
                scores[cmd] = scores.get(cmd, 0) + 1.0 * n
                why.setdefault(cmd, f"you usually run this next ({n}x after {p[:40]})")
        for cmd, n in self.data["dir"].get(d, {}).items():
            scores[cmd] = scores.get(cmd, 0) + 0.35 * n
            why.setdefault(cmd, f"you often run this in this folder ({n}x)")
        if prev:
            scores.pop(_key(prev), None) if scores.get(_key(prev), 0) < 2 else None
        ranked = sorted(scores, key=lambda c: -scores[c])[:k]
        return [(c, scores[c], why[c]) for c in ranked]


# ------------------------------------------------------------------ fixes

POPULAR = ["git", "python", "py", "pip", "node", "npm", "npx", "pnpm", "yarn", "docker", "code", "cargo", "go", "dotnet",
           "kubectl", "winget", "java", "mvn", "gradle", "flutter", "dart", "make", "cmake", "curl", "ssh", "scp", "wsl",
           "notepad", "explorer", "cd", "dir", "ls", "cat", "echo", "mkdir", "copy", "move", "del", "type", "where",
           "uv", "poetry", "pytest", "conda", "terraform", "helm", "az", "aws", "gcloud", "gh", "ping", "ipconfig"]


def _damerau(a: str, b: str) -> int:
    """Edit distance counting a swap of two neighbouring letters as one edit (gti -> git = 1)."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def _closest(word: str, options, cutoff: float = 0.75) -> str | None:
    w = word.lower()
    opts = set(options)
    # 1 edit away (typo / swapped letters): prefer well-known tools, then anything installed
    limit = 1 if len(w) <= 5 else 2
    near = [o for o in opts if abs(len(o) - len(w)) <= limit and _damerau(w, o) <= limit]
    if near:
        rank = {n: i for i, n in enumerate(POPULAR)}
        near.sort(key=lambda o: (rank.get(o, 999), _damerau(w, o), -difflib.SequenceMatcher(None, w, o).ratio()))
        return near[0]
    m = difflib.get_close_matches(w, list(opts), n=1, cutoff=cutoff)
    return m[0] if m else None


def suggest_fix(command: str, cwd: str, executor, usercmds, message: str | None = None) -> Candidate | None:
    s = command.strip()
    toks = re.findall(r'"[^"]*"|\'[^\']*\'|\S+', s)
    if not toks:
        return None
    first = toks[0]

    def cand(fixed: str, why: str) -> Candidate:
        return Candidate(fixed, why, "fix", 1.0, "", is_dangerous(fixed, cwd), [])

    # 1. the program itself doesn't exist -> nearest real command
    bare = first.strip("\"'")
    verb_noun = re.fullmatch(r"[A-Za-z]+-[A-Za-z]+", bare) and not executor.ps_commands
    if re.fullmatch(r"[A-Za-z][\w.+-]*", bare) and not verb_noun and not os.path.exists(os.path.join(cwd, bare)) \
            and not executor.available(bare) and not usercmds.get(bare):
        names = executor.known_names() | {n for n in usercmds.items}
        best = _closest(bare, names)
        if best and best != bare.lower():
            return cand(best + s[len(first):], f"did you mean {best}? ({bare} isn't a command here)")
        return None

    # 2. git subcommand typo
    if bare.lower() == "git" and len(toks) > 1 and not toks[1].startswith("-") and toks[1].lower() not in GIT_SUBS:
        best = _closest(toks[1], GIT_SUBS, 0.6)
        if best:
            i = s.index(toks[1], len(first))
            return cand(s[:i] + best + s[i + len(toks[1]):], f"did you mean git {best}?")

    # 3. a file/folder argument that doesn't exist -> nearest existing name
    try:
        here = os.listdir(cwd)
    except OSError:
        here = []
    is_cd = bare.lower() in ("cd", "chdir", "set-location", "sl", "pushd")
    for t in toks[1:]:
        raw = t.strip("\"'")
        if raw.startswith("-") or raw.startswith("/") and not os.sep == "/":
            continue
        looks_pathy = is_cd or bool(re.search(r"\.[A-Za-z0-9]{1,5}$", raw)) or "\\" in raw or "/" in raw
        if not looks_pathy or os.path.exists(os.path.join(cwd, os.path.expanduser(raw))):
            continue
        parent, leaf = os.path.split(raw)
        base = os.path.join(cwd, parent) if parent else cwd
        try:
            options = os.listdir(base) if parent else here
        except OSError:
            continue
        if is_cd:
            options = [o for o in options if os.path.isdir(os.path.join(base, o))]
        m = difflib.get_close_matches(leaf.lower(), [o.lower() for o in options], n=1, cutoff=0.6)
        if m:
            real = next(o for o in options if o.lower() == m[0])
            new = os.path.join(parent, real) if parent else real
            new = quote(new, executor.flavor, path=True)
            return cand(s.replace(t, new, 1), f"{raw} doesn't exist here - did you mean {real}?")
    return None
