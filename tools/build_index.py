"""Precompute the KB's dense embeddings into khadim/data so first launch is instant.

Run after editing khadim/kb.py:   python tools/build_index.py
(Not required - Khadim computes and caches them itself - just faster on first start.)
"""

import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np

from khadim.retriever import Memory, Retriever

data = os.path.join(ROOT, "khadim", "data")
os.makedirs(data, exist_ok=True)
for old in glob.glob(os.path.join(data, "kb_emb_*.npy")):
    os.remove(old)

r = Retriever(Memory(os.path.join(data, "_unused.jsonl")), data)  # cache_dir = data -> writes there
r.start_dense().join()
if r.dense_status != "ready":
    sys.exit(f"embedder failed: {r.embedder.error}")
files = glob.glob(os.path.join(data, "kb_emb_*.npy"))
for f in files:
    print(f"wrote {os.path.relpath(f, ROOT)}  shape={np.load(f).shape}")
if os.path.exists(os.path.join(data, "_unused.jsonl")):
    os.remove(os.path.join(data, "_unused.jsonl"))
