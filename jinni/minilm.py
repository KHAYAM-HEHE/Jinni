"""all-MiniLM-L6-v2 sentence embeddings in pure numpy.

Importing transformers/torch costs 3-25 s on some machines; this needs only
``tokenizers`` + ``safetensors`` + numpy and loads in well under a second.
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

from .store import log

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"  # the exact files Jinni was tested with


def _gelu(x):
    # tanh approximation: ~10x faster than scipy's erf, cosine to exact GELU output > 0.9999
    return 0.5 * x * (1.0 + np.tanh(math.sqrt(2.0 / math.pi) * (x + 0.044715 * x ** 3)))


def _layernorm(x, w, b, eps):
    mu = x.mean(-1, keepdims=True)
    var = ((x - mu) ** 2).mean(-1, keepdims=True)
    return (x - mu) / np.sqrt(var + eps) * w + b


FILES = ["config.json", "tokenizer.json", "model.safetensors"]


def find_model_dir(model_id: str = MODEL_ID, download: bool = True) -> str | None:
    """The model's folder in the Hugging Face cache; fetched once if it isn't there and that's allowed.

    Only the three files used here count: recent huggingface_hub versions call a cache without the repo's *other*
    files incomplete, which would mean going online at every start.
    """
    try:
        from huggingface_hub import snapshot_download
    except ImportError as ex:
        log.warning("huggingface_hub is missing: %s", ex)
        return None
    try:
        d = snapshot_download(model_id, local_files_only=True, allow_patterns=FILES)
        if all(os.path.isfile(os.path.join(d, f)) for f in FILES):
            return d
    except Exception as ex:  # not in the cache (the exception type differs between versions)
        log.debug("not cached: %s", ex)
    if not download:
        return None
    try:
        return snapshot_download(model_id, revision=REVISION if model_id == MODEL_ID else None, allow_patterns=FILES)
    except Exception as ex:
        log.warning("embedding model not available: %s: %s", type(ex).__name__, ex)
        return None


class MiniLM:
    def __init__(self, model_dir: str):
        from safetensors.numpy import load_file
        from tokenizers import Tokenizer

        with open(os.path.join(model_dir, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.heads = cfg["num_attention_heads"]
        self.hidden = cfg["hidden_size"]
        self.layers = cfg["num_hidden_layers"]
        self.eps = cfg.get("layer_norm_eps", 1e-12)

        raw = load_file(os.path.join(model_dir, "model.safetensors"))
        self.w = {}
        for k, v in raw.items():
            k = k[5:] if k.startswith("bert.") else k
            self.w[k] = v.astype(np.float32)
        # pre-transpose linear weights
        for k in list(self.w):
            if k.endswith(".weight") and self.w[k].ndim == 2 and "embeddings" not in k:
                self.w[k] = np.ascontiguousarray(self.w[k].T)

        self.tok = Tokenizer.from_file(os.path.join(model_dir, "tokenizer.json"))
        self.tok.enable_truncation(max_length=64)
        self.tok.enable_padding(pad_id=0, pad_token="[PAD]")

    def _lin(self, x, name):
        shp = x.shape
        y = x.reshape(-1, shp[-1]) @ self.w[name + ".weight"]  # single 2-D GEMM is far faster than batched 3-D
        y += self.w[name + ".bias"]
        return y.reshape(*shp[:-1], y.shape[-1])

    def encode(self, texts: list[str], batch: int = 128) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch):
            out.append(self._encode_batch(texts[i:i + batch]))
        return np.concatenate(out) if out else np.zeros((0, self.hidden), dtype=np.float32)

    def _encode_batch(self, texts: list[str]) -> np.ndarray:
        encs = self.tok.encode_batch(texts)
        ids = np.array([e.ids for e in encs], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encs], dtype=np.float32)
        tt = np.array([e.type_ids for e in encs], dtype=np.int64)
        B, T = ids.shape
        w = self.w
        x = w["embeddings.word_embeddings.weight"][ids] + w["embeddings.position_embeddings.weight"][np.arange(T)][None] \
            + w["embeddings.token_type_embeddings.weight"][tt]
        x = _layernorm(x, w["embeddings.LayerNorm.weight"], w["embeddings.LayerNorm.bias"], self.eps)
        H, D = self.heads, self.hidden // self.heads
        bias = (1.0 - mask)[:, None, None, :] * -1e9
        for l in range(self.layers):
            p = f"encoder.layer.{l}."
            q = self._lin(x, p + "attention.self.query").reshape(B, T, H, D).transpose(0, 2, 1, 3)
            k = self._lin(x, p + "attention.self.key").reshape(B, T, H, D).transpose(0, 2, 3, 1)
            v = self._lin(x, p + "attention.self.value").reshape(B, T, H, D).transpose(0, 2, 1, 3)
            a = (q @ k) / math.sqrt(D) + bias
            a = np.exp(a - a.max(-1, keepdims=True))
            a /= a.sum(-1, keepdims=True)
            ctx = (a @ v).transpose(0, 2, 1, 3).reshape(B, T, self.hidden)
            x = _layernorm(x + self._lin(ctx, p + "attention.output.dense"),
                           w[p + "attention.output.LayerNorm.weight"], w[p + "attention.output.LayerNorm.bias"], self.eps)
            h = _gelu(self._lin(x, p + "intermediate.dense"))
            x = _layernorm(x + self._lin(h, p + "output.dense"),
                           w[p + "output.LayerNorm.weight"], w[p + "output.LayerNorm.bias"], self.eps)
        m = mask[:, :, None]
        v = (x * m).sum(1) / np.clip(m.sum(1), 1e-6, None)
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-12
        return v.astype(np.float32)
