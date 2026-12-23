"""TF-IDF scoring in plain numpy: words and word pairs, or character n-grams inside words.

Same formulas as scikit-learn's TfidfVectorizer (sublinear tf, smoothed idf, L2 norm; analyzers "word" and
"char_wb"), without its ~180 MB of dependencies and seconds of import time.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np


def word_grams(text: str) -> list[str]:
    w = text.split()
    return w + [f"{a} {b}" for a, b in zip(w, w[1:])]


def char_grams(text: str, lo: int = 3, hi: int = 5) -> list[str]:
    out = []
    for w in text.split():
        w = f" {w} "
        for n in range(lo, hi + 1):
            if len(w) <= n:   # a short word counts once, whole
                out.append(w)
                break
            out += [w[i:i + n] for i in range(len(w) - n + 1)]
    return out


class TfIdf:
    def __init__(self, docs: list[str], grams):
        self.grams = grams
        self.n = len(docs)
        counts = [Counter(grams(d)) for d in docs]
        df = Counter(t for c in counts for t in c)
        self.idf = {t: math.log((1 + self.n) / (1 + k)) + 1 for t, k in df.items()}
        post: dict[str, tuple[list, list]] = {}
        for i, c in enumerate(counts):
            for t, x in self._weights(c).items():
                ids, xs = post.setdefault(t, ([], []))
                ids.append(i)
                xs.append(x)
        self.post = {t: (np.array(ids, dtype=np.int32), np.array(xs)) for t, (ids, xs) in post.items()}

    def _weights(self, counts: Counter) -> dict[str, float]:
        w = {t: (1 + math.log(k)) * self.idf[t] for t, k in counts.items() if t in self.idf}
        norm = math.sqrt(sum(x * x for x in w.values()))
        return {t: x / norm for t, x in w.items()} if norm else {}

    def scores(self, query: str) -> np.ndarray:
        """Cosine similarity of the query with every document."""
        out = np.zeros(self.n)
        for t, x in self._weights(Counter(self.grams(query))).items():
            ids, xs = self.post[t]
            out[ids] += x * xs
        return out
