"""Query -> ranked, slot-filled command candidates."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .kb import Entry
from .retriever import Retriever, normalize
from .slots import STOPWORDS, extract, fill, render, retrieval_text, Extraction

# words that carry no "which thing" information when comparing two requests
_FILLER = {normalize(w) for w in STOPWORDS | {"check", "whats", "what's", "tell", "know", "see", "run", "do", "go",
                                             "quick", "quickly", "again", "real", "actually", "installed"}}


def content_tokens(text: str) -> list[tuple[str, str]]:
    """[(normalized, surface)] for the meaningful words of a request."""
    out = []
    for w in re.findall(r"[A-Za-z0-9+#._\-]+", text):
        n = normalize(w)
        if n and n not in _FILLER:
            out.append((n, w))
    return out


_VOCAB: dict[str, set] = {}


def entry_words(e: Entry) -> set:
    v = _VOCAB.get(e.id)
    if v is None:
        from .kb import PLACEHOLDER_RE
        text = " ".join(e.intents) + " " + e.comment + " " + e.id.replace("_", " ") + " " + \
            " ".join(PLACEHOLDER_RE.sub(" ", c) for c in e.cmds.values())
        v = set(normalize(text).split())
        _VOCAB[e.id] = v
    return v


def adapt_memory(old_query: str, new_query: str, command: str, comment: str):
    """Analogy over your own history.

    If the new request differs from a remembered one by exactly one word, and that word appears in the remembered
    command, swap it: ("check python version" -> python --version) + "check docker version" -> docker --version.
    Returns (command, comment, penalty); command is None when the memory doesn't transfer.
    """
    old, new = content_tokens(old_query), content_tokens(new_query)
    on, nn = {n for n, _ in old}, {n for n, _ in new}
    gone, added = on - nn, nn - on
    if not gone and not added:
        return command, comment, 0.0
    if len(gone) == 1 and len(added) == 1:
        g, a = next(iter(gone)), next(iter(added))
        g_surf = next(w for n, w in old if n == g)
        a_surf = next(w for n, w in new if n == a)
        pat = re.compile(r"(?<![\w])" + re.escape(g_surf) + r"(?![\w])", re.I)
        if pat.search(command):
            return pat.sub(lambda m: a_surf, command), pat.sub(lambda m: a_surf, comment or ""), 0.04
        return None, None, 0.0
    # differs in several meaningful words: only keep it if the command doesn't depend on the words that changed
    pen = 0.0
    for g in gone:
        surf = next(w for n, w in old if n == g)
        pen += 0.3 if re.search(r"(?<![\w])" + re.escape(surf) + r"(?![\w])", command, re.I) else 0.08
    pen += 0.22 * len(added)
    return command, comment, pen

DANGER_RE = re.compile(
    r"\b(rm\s+-\w*[rf]|rmdir\s+/s|del\s|erase\s|Remove-Item|format\s+[a-z]:|shutdown|Stop-Computer|Restart-Computer|"
    r"reboot|taskkill|Stop-Process|pkill|kill\s+-9|git\s+reset\s+--hard|git\s+clean|prune|mkfs|dd\s+if=|Clear-RecycleBin|"
    r"diskpart|reg\s+delete)", re.I)

DESTRUCTIVE_WORDS = re.compile(
    r"\b(delete|remove|rm|del|erase|wipe|clean|clear|kill|stop|end|terminate|force|shut|shutdown|restart|reboot|"
    r"reset|discard|throw|uninstall|prune|purge|empty|drop|undo|revert|free|get rid|nuke|destroy|close|abort)\b", re.I)

# file extension in the query -> tool that a matching recipe would use
EXT_TOOL = {"py": "python", "js": "node", "mjs": "node", "ts": "node", "ps1": "powershell", "sh": "bash",
            "ipynb": "jupyter", "zip": "Archive|tar|zip", "gz": "tar", "tgz": "tar", "json": "json", "csv": "Csv|column"}

KIND_PREFIX = {"python": ("pip_", "py_", "venv", "pytest"), "node": ("npm_", "node_", "npx"),
               "docker": ("docker_",), "compose": ("compose_", "docker_"), "rust": ("cargo",), "go": ("go_",),
               "dotnet": ("dotnet",), "make": ("make",), "flutter": ("flutter",)}

TYPE_EVIDENCE = {  # slot type -> extraction field that is evidence for it
    "size": "sizes", "ext": "exts", "port": "ports", "url": "urls", "host": "hosts", "days": "days", "secs": "secs",
    "file": "files", "path": "paths",
}


@dataclass
class Candidate:
    command: str
    comment: str
    source: str = "kb"          # kb | memory | ai
    score: float = 0.0
    entry_id: str = ""
    danger: bool = False
    missing: list[str] = field(default_factory=list)


class Engine:
    def __init__(self, retriever: Retriever, context=None, available=None):
        self.retriever = retriever
        self.context = context            # ProjectContext: commands that come from the current folder
        self.available = available        # word -> bool: is this program installed?

    def suggest(self, query: str, flavor: str, cwd: str | None = None, k: int = 7) -> tuple[list[Candidate], Extraction]:
        cwd = cwd or os.getcwd()
        ex = extract(query, cwd)
        rq = retrieval_text(ex)
        hits = self.retriever.search_kb(query, alt=rq, k=24)
        evidence = ex.evidence()
        destructive_ask = bool(DESTRUCTIVE_WORDS.search(query))
        in_git = _in_git(cwd)
        file_exts = {f.rsplit(".", 1)[-1].lower() for f in ex.files if "." in f}
        q_content = list(dict.fromkeys(n for n, _ in content_tokens(query)))
        kinds = set()
        if self.context is not None:
            try:
                kinds = set(self.context.project(cwd)[0].kinds)
            except Exception:
                pass

        cands: list[Candidate] = []
        for e, sim in hits:
            tmpl = e.template(flavor)
            if not tmpl:
                continue
            f = fill(e, flavor, ex, cwd)
            slots = e.slots(flavor)
            types = {e.slot_info(s)[0] for s in slots}
            score = sim
            required = [s for s in slots if e.slot_info(s)[1] is None]
            score += 0.05 * len([s for s in required if s in f.from_query])
            score -= 0.09 * len(f.missing)
            score += 0.06 * len(f.rx_hits & set(slots))  # entry-specific pattern matched the query
            # typed evidence in the query that this entry can / cannot consume
            for typ, fld in TYPE_EVIDENCE.items():
                if fld in evidence:
                    if typ in types and any(e.slot_info(s)[0] == typ and s in f.from_query for s in slots):
                        score += 0.07 if typ not in ("path", "file") else 0.03
                    elif fld in ("sizes", "exts", "ports", "urls", "days"):
                        score -= 0.05
            # context: git recipes only make sense inside a repository
            if e.tags == "git" and not in_git and e.id not in ("git_init", "git_clone", "git_config"):
                score -= 0.15
            # the file type in the query matches the tool this recipe uses (script.py -> python)
            for fx in file_exts:
                tool = EXT_TOOL.get(fx)
                if tool and re.search(tool, tmpl, re.I):
                    score += 0.08
            # never offer destructive recipes unless the user asked for something destructive
            if e.danger and not destructive_ask:
                score -= 0.3
            # the folder you're in disambiguates: "install requests" means pip in a python project
            if kinds and any(e.id.startswith(pfx) for k in kinds for pfx in KIND_PREFIX.get(k, ())):
                score += 0.07
            # coverage: every meaningful word you typed should be explained by the recipe or end up in a slot
            filled = " ".join(normalize(str(f.values[x])) for x in f.from_query if f.values.get(x))
            vocab = entry_words(e)
            unexplained = [n for n in q_content if n not in vocab and n not in filled
                           and not (e.danger and DESTRUCTIVE_WORDS.fullmatch(n))]
            score -= 0.11 * min(2, len(unexplained))
            # optional slots that got real values from the query
            score += 0.02 * len([s for s in slots if s not in required and s in f.from_query])
            cmd, comment = render(e, flavor, f)
            # environment: a recipe whose program isn't installed here is a worse bet
            if self.available and flavor != "sh":
                first = re.split(r"\s", cmd.strip(), 1)[0]
                if re.fullmatch(r"[A-Za-z][\w.+]*", first) and not self.available(first):
                    score -= 0.15
                    comment += f"  ({first} isn't installed)"
            cands.append(Candidate(cmd, comment, "kb", score, e.id, e.danger or bool(DANGER_RE.search(cmd)), f.missing))

        # personal memory (exact past choices for similar requests)
        here = os.path.normcase(os.path.abspath(cwd)) if cwd else None
        for it, sim in self.retriever.search_memory(query, flavor, min_score=0.45):
            command, comment, pen = adapt_memory(it["query"], query, it["command"], it.get("comment") or "")
            if command is None:
                continue
            adapted = command != it["command"]
            boost = 0.15 + 0.03 * min(5, it.get("count", 1)) - pen
            dirs = it.get("dirs") or {}
            if here and dirs:  # "run it" means different things in different projects
                boost += 0.12 if here in dirs else -0.04
            if it.get("taught"):
                boost += 0.1
            if adapted:
                comment = (comment or f"like what you ran for \"{it['query']}\"")
            cands.append(Candidate(command, comment or "you ran this before for: " + it["query"],
                                   "memory", sim + boost, "", bool(DANGER_RE.search(command)), []))

        # the folder you're in: package.json scripts, venv python, compose services, README commands...
        if self.context is not None:
            try:
                qv = self.retriever.qvec(query)
                for pc, cmd, sim in self.context.search(query, flavor, cwd, qvec=qv)[:6]:
                    cands.append(Candidate(cmd, pc.comment, "project", sim + 0.12 + pc.boost, "",
                                           bool(DANGER_RE.search(cmd)), []))
            except Exception:
                pass

        # dedupe by command, keep best
        best: dict[str, Candidate] = {}
        for c in cands:
            key = c.command.strip()
            if key not in best or c.score > best[key].score:
                best[key] = c
        out = sorted(best.values(), key=lambda c: -c.score)
        kb_scores = [c.score for c in out if c.source == "kb"]  # floor is relative to the best recipe
        if kb_scores:  # drop recipes that are clearly unrelated to the best recipe (memory hits always stay)
            floor = max(0.12, kb_scores[0] - 0.6)
            out = [c for c in out if c.source != "kb" or c.score >= floor] or out[:1]
        return out[:k], ex


def _in_git(cwd: str) -> bool:
    d = cwd
    for _ in range(30):
        if os.path.exists(os.path.join(d, ".git")):
            return True
        nd = os.path.dirname(d)
        if nd == d:
            return False
        d = nd
    return False

