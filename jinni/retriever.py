"""Hybrid retrieval over the command KB and the user's personal memory.

* Sparse: TF-IDF over word (1-2 gram, synonym-normalised) and char (3-5 gram) features.
  Always available, builds in milliseconds.
* Dense: sentence-transformers/all-MiniLM-L6-v2 (via plain ``transformers``), loaded in a
  background thread. Once ready, scores become a weighted blend.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import store
from .kb import ENTRIES, Entry, PLACEHOLDER_RE
from .store import log
from .tfidf import TfIdf, char_grams, word_grams

SYN = {
    "directory": "folder", "directories": "folder", "dir": "folder", "dirs": "folder", "folders": "folder",
    "subfolders": "subfolder", "subdirectories": "subfolder", "subdirectory": "subfolder",
    "remove": "delete", "erase": "delete", "rm": "delete", "del": "delete", "wipe": "delete",
    "display": "show", "view": "show", "print": "show", "see": "show", "output": "show",
    "search": "find", "locate": "find", "look": "find", "grep": "find",
    "terminate": "kill", "end": "kill", "stop": "kill",
    "create": "make", "new": "make", "generate": "make", "add": "make",
    "big": "large", "bigger": "large", "biggest": "large", "larger": "large", "largest": "large", "huge": "large",
    "smaller": "small", "smallest": "small", "tiny": "small",
    "files": "file", "documents": "file", "document": "file",
    "launch": "start", "run": "start", "execute": "start", "open": "start",
    "app": "program", "apps": "program", "application": "program", "applications": "program", "software": "program",
    "computer": "pc", "machine": "pc", "laptop": "pc", "system": "pc",
    "modified": "changed", "edited": "changed", "updated": "changed", "altered": "changed",
    "contents": "content", "inside": "in", "within": "in",
    "storage": "space", "disk": "drive", "drives": "drive",
    "duplicate": "copy", "clone": "copy",
    "recent": "recently", "latest": "recently", "newest": "recently",
    "ram": "memory", "mem": "memory",
    "pc's": "pc", "processes": "process", "tasks": "process", "task": "process",
    "ip": "ip", "address": "ip",
    "count": "number", "many": "number",
    # language names people spell many ways
    "golang": "go", "c++": "cpp", "cxx": "cpp", "cplusplus": "cpp", "g++": "gpp", "python3": "python", "py": "python",
    "jdk": "java", "javac": "javac", "c#": "csharp", "dotnet": "csharp", ".net": "csharp", "ts": "typescript",
    "js": "javascript", "nodejs": "node", "rs": "rust", "kt": "kotlin", "rb": "ruby",
}


def _stem(w: str) -> str:
    for suf in ("ing", "es", "ed", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def normalize(text: str) -> str:
    toks = re.findall(r"[a-z0-9+#.\-]+", text.lower())
    return " ".join(_stem(SYN.get(t, t)) for t in toks)


@dataclass
class Doc:
    owner: int       # index of entry (KB) or memory item
    text: str
    weight: float    # down-weight command-text docs


class Index:
    def __init__(self, texts: list[str], owners: list[int], weights: list[float]):
        self.owners = np.array(owners)
        self.weights = np.array(weights, dtype=np.float32)
        self.texts = texts
        self.n_owners = (max(owners) + 1) if owners else 0
        norm = [normalize(t) for t in texts]
        self.words = TfIdf(norm, word_grams)
        self.chars = TfIdf(norm, char_grams)
        self.dense: np.ndarray | None = None

    def sparse_scores(self, query: str) -> np.ndarray:
        if not self.texts:
            return np.zeros(0)
        qn = normalize(query)
        return 0.55 * self.words.scores(qn) + 0.45 * self.chars.scores(qn)

    def owner_scores(self, query: str, qvec: np.ndarray | None) -> np.ndarray:
        """Per-owner score = max over that owner's docs."""
        s = self.sparse_scores(query)
        if qvec is not None and self.dense is not None and len(s):
            d = self.dense @ qvec
            # MiniLM cosines live roughly in [0.1, 0.9]; stretch a bit
            d = np.clip((d - 0.15) / 0.75, 0, 1)
            s = 0.35 * s + 0.65 * d
        s = s * self.weights
        out = np.zeros(self.n_owners, dtype=np.float32)
        np.maximum.at(out, self.owners, s)
        return out


class Embedder:
    """MiniLM sentence embeddings (pure numpy, see minilm.py). Loads lazily in a thread."""

    MODEL = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(self):
        self.ready = False
        self.error: str | None = None
        self._lock = threading.Lock()
        self.model = None

    def load(self, download: bool = True):
        try:
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
            from .minilm import MiniLM, find_model_dir
            d = find_model_dir(self.MODEL, download)
            if not d:
                raise RuntimeError("embedding model not found and could not be downloaded")
            self.model = MiniLM(d)
            self.ready = True
        except Exception as ex:  # pragma: no cover - optional dependency
            self.error = f"{type(ex).__name__}: {ex}"
            log.warning("embedding model unavailable: %s", self.error)

    def encode(self, texts: list[str], batch: int = 64) -> np.ndarray:
        # lock per batch, so a single query encode can slip in between batches of a bulk job
        out = []
        for i in range(0, len(texts), batch):
            with self._lock:
                out.append(self.model._encode_batch(texts[i:i + batch]))
        return np.concatenate(out) if out else np.zeros((0, 384), dtype=np.float32)


# ---------------------------------------------------------------- memory

class Memory:
    """Personal RAG store: (natural-language query -> command actually run)."""

    LIMIT = 5000

    def __init__(self, path: str):
        self.path = path
        self.items: list[dict] = []
        self.load()

    def load(self) -> bool:
        """False: the file is there but can't be opened right now, so it must not be saved over."""
        try:
            text = store.read_text(self.path)
        except FileNotFoundError:
            self.items = []
            return True
        except UnicodeError as ex:
            store.keep_broken(self.path, ex)
            self.items = []
            return True
        except OSError as ex:
            log.error("could not read memory: %s", ex)
            return False
        self.items = []
        bad = 0
        for line in text.split("\n"):
            if not line.strip():
                continue
            try:
                it = json.loads(line)
                if not all(isinstance(it.get(k), str) for k in ("query", "command", "flavor")):
                    raise ValueError
                self.items.append(it)
            except (ValueError, AttributeError):
                bad += 1
        if bad:  # keep the damaged original next to the clean copy
            store.keep_broken(self.path, f"{bad} unreadable line(s)")
            self.save()
        return True

    def save(self):
        if len(self.items) > self.LIMIT:  # forget what you haven't used for longest (never what you taught)
            keep = sorted(self.items, key=lambda it: (bool(it.get("taught")), it.get("ts", 0)))[-self.LIMIT:]
            ids = {id(it) for it in keep}
            self.items = [it for it in self.items if id(it) in ids]
        store.save(self.path, "".join(json.dumps(it, ensure_ascii=False) + "\n" for it in self.items))

    def record(self, query: str, command: str, flavor: str, comment: str = "", cwd: str | None = None,
               taught: bool = False):
        if not taught and (store.has_secret(query) or store.has_secret(command)):
            return  # never keep a password or token you typed once
        with store.locked(self.path):
            if not self.load():  # another terminal may have learned something meanwhile
                return
            self._record(query, command, flavor, comment, cwd, taught)

    def _record(self, query, command, flavor, comment, cwd, taught):
        q = query.strip()
        cwd = os.path.normcase(os.path.abspath(cwd)) if cwd else None
        for it in self.items:
            if it["query"].lower() == q.lower() and it["command"] == command and it["flavor"] == flavor:
                it["count"] = it.get("count", 1) + 1
                it["ts"] = time.time()
                if cwd:
                    dirs = it.setdefault("dirs", {})
                    dirs[cwd] = dirs.get(cwd, 0) + 1
                if comment and not it.get("comment"):
                    it["comment"] = comment
                self.save()
                return
        it = {"query": q, "command": command, "flavor": flavor, "comment": comment, "count": 1, "ts": time.time()}
        if cwd:
            it["dirs"] = {cwd: 1}
        if taught:
            it["taught"] = True
        self.items.append(it)
        self.save()

    def forget(self, pred) -> int:
        with store.locked(self.path):
            if not self.load():
                return 0
            n = len(self.items)
            self.items = [it for it in self.items if not pred(it)]
            if len(self.items) != n:
                self.save()
            return n - len(self.items)

    def clear(self):
        with store.locked(self.path):
            self.items = []
            self.save()


# ---------------------------------------------------------------- retriever

class Retriever:
    def __init__(self, memory: Memory, cache_dir: str):
        self.memory = memory
        self.cache_dir = cache_dir
        self.embedder = Embedder()
        self.dense_status = "off"
        self._mem_vecs: dict[str, np.ndarray] = {}
        self.user: Index | None = None
        self._user_texts: list[str] = []
        self._user_dense_for = None
        self._build_kb_index()
        self._build_mem_index()

    # -- KB
    def _kb_docs(self):
        texts, owners, weights = [], [], []
        for i, e in enumerate(ENTRIES):
            for it in e.intents:
                texts.append(it); owners.append(i); weights.append(1.0)
            texts.append(PLACEHOLDER_RE.sub(lambda m: m.group(1), e.comment)); owners.append(i); weights.append(0.95)
            cmds = " ".join(sorted(set(PLACEHOLDER_RE.sub(" ", c) for c in e.cmds.values())))
            texts.append(cmds); owners.append(i); weights.append(0.8)
        return texts, owners, weights

    def _build_kb_index(self):
        t, o, w = self._kb_docs()
        self.kb = Index(t, o, w)

    def _mem_dense(self, queries: list[str]) -> np.ndarray:
        """Embeddings for memory queries, encoding only ones not seen before."""
        new = [q for q in dict.fromkeys(queries) if q not in self._mem_vecs]
        if new:
            for q, v in zip(new, self.embedder.encode(new)):
                self._mem_vecs[q] = v
        return np.stack([self._mem_vecs[q] for q in queries])

    def _build_mem_index(self):
        items = self.memory.items
        idx = Index([it["query"] for it in items], list(range(len(items))), [1.0] * len(items))
        # only once the dense index is fully ready - never block the caller behind the KB encode
        if self.dense_status == "ready" and items:
            idx.dense = self._mem_dense([it["query"] for it in items])
        self.mem = idx

    def refresh_memory(self):
        self._build_mem_index()

    # -- your own commands (small; rebuilt whenever they change)
    def set_user_docs(self, texts: list[str]):
        self._user_texts = list(texts)
        self.user = Index(texts, list(range(len(texts))), [1.0] * len(texts)) if texts else None
        self._user_dense_for = None

    def search_user(self, query: str, min_score: float = 0.33) -> list[tuple[int, float]]:
        idx = getattr(self, "user", None)
        if idx is None:
            return []
        qv = self.qvec(query)
        if qv is not None and self._user_dense_for is not idx:
            try:
                idx.dense = self.embedder.encode(self._user_texts)
                self._user_dense_for = idx
            except Exception:
                log.exception("your commands: embeddings skipped")
                idx.dense = None
        s = idx.owner_scores(query, qv if idx.dense is not None else None)
        return [(int(i), float(s[i])) for i in np.argsort(-s) if s[i] >= min_score]

    # -- dense
    def start_dense(self, on_ready=None, download: bool = True):
        def run():
            try:
                load()
            except Exception:
                log.exception("dense retrieval failed; using keyword search")
                self.dense_status = "unavailable"

        def load():
            self.dense_status = "loading"
            self.embedder.load(download)
            if not self.embedder.ready:
                self.dense_status = "unavailable"
                return
            self.kb.dense = self._cached_embed(self.kb.texts)
            if self.memory.items:
                self._mem_dense([it["query"] for it in self.memory.items])
            self.dense_status = "ready"
            self._build_mem_index()
            if on_ready:
                on_ready()
        th = threading.Thread(target=run, daemon=True, name="jinni-embed")
        th.start()
        return th

    def _cached_embed(self, texts: list[str]) -> np.ndarray:
        h = hashlib.sha1(("\n".join(texts) + self.embedder.MODEL).encode()).hexdigest()[:16]
        path = os.path.join(self.cache_dir, f"kb_emb_{h}.npy")
        shipped = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", f"kb_emb_{h}.npy")
        for p in (path, shipped):
            if os.path.exists(p):
                try:
                    v = np.load(p)
                    if v.shape == (len(texts), 384):
                        return v
                except Exception as ex:
                    log.warning("ignoring damaged embedding cache: %s", ex)
        v = self.embedder.encode(texts)
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            np.save(path, v)
        except OSError:
            pass
        return v

    def qvec(self, text: str) -> np.ndarray | None:
        if self.dense_status != "ready":
            return None
        try:
            return self.embedder.encode([text])[0]
        except Exception:
            log.exception("query embedding failed")
            return None

    # -- search
    def search_kb(self, query: str, alt: str | None = None, k: int = 12) -> list[tuple[Entry, float]]:
        qv = self.qvec(query)
        s = self.kb.owner_scores(query, qv)
        if alt and alt != query:
            s2 = self.kb.owner_scores(alt, self.qvec(alt) if qv is not None else None)
            s = np.maximum(s, s2)
        idx = np.argsort(-s)[:k]
        return [(ENTRIES[i], float(s[i])) for i in idx]

    def search_memory(self, query: str, flavor: str, k: int = 3, min_score: float = 0.5) -> list[tuple[dict, float]]:
        if not self.memory.items:
            return []
        s = self.mem.owner_scores(query, self.qvec(query))
        out = []
        for i in np.argsort(-s)[: k * 3]:
            it = self.memory.items[i]
            if it["flavor"] != flavor or s[i] < min_score:
                continue
            out.append((it, float(s[i])))
            if len(out) >= k:
                break
        return out
