"""Build jinni/data/library.* from a tldr-pages release: commands for thousands of tools, searchable offline.

    python tools/build_library.py path/to/tldr-pages.en.zip VERSION

Get the zip from https://github.com/tldr-pages/tldr/releases (content is CC BY 4.0, see THIRD_PARTY.md).
Writes:
  library.json.gz   the pages: [tool, platform, summary, [[description, command], ...]]
  library.npz       embeddings (reduced to 128 dimensions, int8) and a ready-made word index
"""

import collections
import gzip
import json
import math
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from jinni.library import normalize, sparse_terms, embed_text  # noqa: E402
from jinni.quoting import has_hidden  # noqa: E402
from jinni.retriever import Embedder  # noqa: E402

DIMS = 128
LINUX_ONLY = {"journalctl"}
PLATFORMS = {"common": "common", "linux": "linux", "osx": "mac", "windows": "windows"}
DATA = os.path.join(ROOT, "jinni", "data")


def parse(md: str):
    title = re.search(r"^# (.+)$", md, re.M)
    notes = re.findall(r"^> (.+)$", md, re.M)
    summary = notes[0] if notes else ""
    ps_only = any("only be used through PowerShell" in n or "only be run through PowerShell" in n for n in notes)
    cmd_only = any(re.search(r"only be used (?:through|in|from) (?:the )?(?:Command Prompt|cmd)", n) for n in notes)
    ex = []
    for d, c in re.findall(r"^- (.+?):?\n\n`(.+)`$", md, re.M):
        d = re.sub(r"\[(\w)\]", r"\1", d).replace("`", "").strip().rstrip(":")
        if len(c) > 170 or len(d) > 170 or has_hidden(c) or has_hidden(d) or c.startswith("tldr ") or "`" in c and "``" in c:
            continue
        if re.match(r"(?i)(?:display|show|print|get|view) (?:the )?(?:detailed |general |full )?help\b", d):
            continue
        ex.append([d, c])
    return (title.group(1).strip() if title else ""), re.sub(r"[`\[\]]", "", summary).strip(), ps_only, cmd_only, ex


def bare(cmd: str) -> str:
    """The command without its values, to spot the same example twice."""
    return re.sub(r"\s+", " ", re.sub(r"\{\{(?!\[).*?\}\}", "{}", re.sub(r"\{\{\[.*?([^|\]]+)\]\}\}", r"\1", cmd))).strip()


def extras(pages: list) -> list:
    """Our own additions. Where the pages have the same command, our plainer description replaces theirs."""
    out = []
    with open(os.path.join(ROOT, "tools", "library_extras.txt"), encoding="utf-8") as f:
        for line in f.read().splitlines():
            if line.startswith("== "):
                tool, summary = line[3:].split(" | ")
                out.append([tool, "linux" if tool in LINUX_ONLY else "common", summary, []])
            elif " :: " in line and not line.startswith("#"):
                d, c = line.split(" :: ")
                out[-1][3].append([d, c])
            elif line.strip() and not line.startswith("#"):
                sys.exit(f"library_extras.txt: can't read {line!r}")
    mine = {bare(c) for p in out for _, c in p[3]}
    for p in pages:
        if p[1] == "common":
            p[3] = [e for e in p[3] if bare(e[1]) not in mine]
    pages[:] = [p for p in pages if p[3]]
    return out


def main():
    src, version = sys.argv[1:3]
    cache = os.path.join(tempfile.gettempdir(), "jinni_library_embeddings.npz")  # only new texts are embedded next time
    pages = []
    with zipfile.ZipFile(src) as z:
        for n in sorted(z.namelist()):
            m = re.search(r"([\w-]+)[\\/][^\\/]+\.md$", n)
            if not m or m.group(1) not in PLATFORMS:
                continue
            tool, summary, ps_only, cmd_only, ex = parse(z.read(n).decode("utf-8"))
            where = PLATFORMS[m.group(1)]
            if where == "windows":
                where = "ps" if ps_only else "cmd" if cmd_only else "windows"
            if tool and ex:
                pages.append([tool, where, summary, ex])
    mine = extras(pages)
    print("our own additions:", sum(len(p[3]) for p in mine), flush=True)
    pages = mine + pages
    texts, weights = [], []
    for tool, _, summary, ex in pages:
        for d, c in ex:
            texts.append(embed_text(tool, summary, d))
            weights.append(sparse_terms(tool, summary, d))
    n = len(texts)
    print(f"{len(pages)} pages, {n} commands", flush=True)

    # tool names that are also everyday words (find, watch, split...): used in the descriptions of many other tools
    used = collections.defaultdict(set)
    for tool, _, summary, ex in pages:
        for w in set(re.findall(r"[a-z][\w-]+", " ".join(d for d, _ in ex).lower() + " " + summary.lower())):
            used[w].add(tool.split()[0].lower())
    heads = {p[0].split()[0].lower() for p in pages}
    plain = sorted(h for h in heads if len(used[h] - {h}) >= 12)
    print("everyday words:", len(plain), " ".join(plain)[:1500], flush=True)

    # word index
    df = collections.Counter(t for w in weights for t in w)
    idf = {t: math.log((1 + n) / (1 + k)) + 1 for t, k in df.items()}
    post = collections.defaultdict(list)
    for i, w in enumerate(weights):
        v = {t: x * idf[t] for t, x in w.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        for t, x in v.items():
            post[t].append((i, x / norm))
    terms = sorted(post)
    ptr = np.cumsum([0] + [len(post[t]) for t in terms]).astype(np.int32)
    ids = np.array([i for t in terms for i, _ in post[t]], dtype=np.uint16 if n < 65536 else np.int32)
    xs = np.array([x for t in terms for _, x in post[t]], dtype=np.float16)

    # embeddings, reduced: 384 -> 128 dimensions
    emb = Embedder()
    emb.load()
    if not emb.ready:
        sys.exit(f"embedder failed: {emb.error}")
    known = {}
    if os.path.exists(cache):
        z = np.load(cache)
        known = dict(zip(z["texts"].tobytes().decode().split("\n"), z["full"]))
    full = np.zeros((n, 384), dtype=np.float32)
    for i, t in enumerate(texts):
        if t in known:
            full[i] = known[t]
    order = sorted((i for i in range(n) if texts[i] not in known), key=lambda i: len(texts[i]))  # similar lengths together: far less padding
    print(f"embedding {len(order)} new texts", flush=True)
    for a in range(0, len(order), 128):
        idx = order[a:a + 128]
        full[idx] = emb.encode([texts[i] for i in idx], batch=128)
        if a % (128 * 32) == 0:
            print(f"  {a}/{len(order)}", flush=True)
    np.savez(cache, texts=np.frombuffer("\n".join(texts).encode(), dtype=np.uint8), full=full.astype(np.float16))
    cov = full.T @ full / n
    _, vec = np.linalg.eigh(cov)
    P = vec[:, ::-1][:, :DIMS].astype(np.float32)
    small = full @ P
    small /= np.linalg.norm(small, axis=1, keepdims=True)
    scale = 127 / np.abs(small).max()
    os.makedirs(DATA, exist_ok=True)
    np.savez_compressed(os.path.join(DATA, "library.npz"), emb=np.round(small * scale).astype(np.int8), scale=np.float32(scale),
                        proj=P.astype(np.float16), terms=np.frombuffer("\n".join(terms).encode(), dtype=np.uint8), ptr=ptr, ids=ids,
                        xs=xs, idf=np.array([idf[t] for t in terms], dtype=np.float32))
    with open(os.path.join(DATA, "library.json.gz"), "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
        f.write(json.dumps({"version": version, "plain": plain, "popular": sorted({p[0].split()[0].lower() for p in mine}), "pages": pages}, ensure_ascii=False, separators=(",", ":")).encode())
    for f in ("library.npz", "library.json.gz"):
        print(f, f"{os.path.getsize(os.path.join(DATA, f)) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
