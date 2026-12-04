"""FR-32 / spec 9.1: local embeddings with fastembed + BAAI/bge-small-en-v1.5 (384-d).

Vectors are cached in .cache/embeddings-<model>-<setmmsha8>.npy (float32, L2
normalised, one row per entry of the companion .json: labels + per-text SHA-1),
so a rebuild only re-embeds texts that changed. Nothing here needs network
access once the model is in .cache/fastembed/.

Quantisation used for the committed store (spec 5.3 option 1), see quantize():
  1. L2-normalise each float32 vector (fastembed output is already unit length);
  2. multiply by 127, round to nearest, clip to [-127, 127], store as INT8.
Cosine similarity is scale-invariant, so the stored INT8 vectors keep each
vector's direction up to a rounding error of at most 0.5/127 per coordinate.
"""
import hashlib
import json
import os
import threading
import time

import numpy as np

from . import CACHE_DIR

MODEL = "BAAI/bge-small-en-v1.5"
MODEL_SLUG = "bge-small-en-v1.5"
DIM = 384
MODEL_CACHE = CACHE_DIR / "fastembed"
# bge v1.5 recommends this instruction for short queries against passages
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_model = None
_model_lock = threading.Lock()


def get_model(threads=None):
    """Load the model once; thread-safe (the MCP server preloads it in a background
    thread while tool calls may already ask for it)."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from fastembed import TextEmbedding
                MODEL_CACHE.mkdir(parents=True, exist_ok=True)
                _model = TextEmbedding(model_name=MODEL, cache_dir=str(MODEL_CACHE),
                                       threads=threads)
    return _model


def model_revision():
    """HF snapshot revision of the downloaded ONNX model (for the Build node)."""
    for root, dirs, _files in os.walk(MODEL_CACHE):
        if os.path.basename(root) == "snapshots" and dirs:
            return sorted(dirs)[0]
    return None


def normalize(vecs):
    vecs = np.asarray(vecs, dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


def quantize(vecs):
    """float vectors -> INT8 (per-vector L2 normalise, scale by 127, round, clip)."""
    q = np.rint(normalize(vecs) * 127.0)
    return np.clip(q, -127, 127).astype(np.int8)


def dequantize(q):
    return normalize(np.asarray(q, dtype=np.float32))


def embed_texts(texts, batch_size=16, threads=None, progress=True):
    """Embed in length-sorted order: batches pad to their longest text, so sorting
    by length cut the 1k-theorem trial from 79 s (batch 256, file order) to 3.9 s."""
    model = get_model(threads)
    out = np.zeros((len(texts), DIM), dtype=np.float32)
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    t0 = time.perf_counter()
    step = 4096
    for i in range(0, len(order), step):
        idx = order[i:i + step]
        out[idx] = np.stack(list(model.embed([texts[j] for j in idx], batch_size=batch_size)))
        if progress:
            print(f"  embedded {i + len(idx)}/{len(texts)} ({time.perf_counter() - t0:.0f}s)",
                  flush=True)
    return normalize(out)


def embed_query(query, prefix=True):
    model = get_model()
    text = (QUERY_PREFIX + query) if prefix else query
    return normalize(np.stack(list(model.embed([text]))))[0]


def theorem_items(records):
    """(label, text) for every Theorem with a non-empty cleaned description.
    The embedded text is the cleaned description alone (see docs/phaseB-notes.md
    for the section-prefix experiment of spec 9.2)."""
    from .clean import clean
    out = []
    for r in records:
        if r["cls"] == "Theorem":
            text = clean(r["comment"])
            if text:
                out.append((r["label"], text))
    return out


def cache_paths(setmm_sha):
    base = f"embeddings-{MODEL_SLUG}-{(setmm_sha or 'unknown')[:8]}"
    return CACHE_DIR / (base + ".npy"), CACHE_DIR / (base + ".json")


def text_hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def load_cache(setmm_sha):
    npy, side = cache_paths(setmm_sha)
    if not (npy.exists() and side.exists()):
        return None
    info = json.loads(side.read_text(encoding="utf-8"))
    vecs = np.load(npy)
    if vecs.shape != (len(info["labels"]), DIM):
        return None
    return {lab: (h, vecs[i]) for i, (lab, h) in enumerate(zip(info["labels"], info["hashes"]))}


def embed_items(items, setmm_sha, threads=None):
    """items: list of (label, text). Returns (labels, float32 matrix, stats).
    Reuses cached vectors whose text hash is unchanged; writes the cache back."""
    cached = load_cache(setmm_sha) or {}
    labels = [lab for lab, _ in items]
    hashes = [text_hash(t) for _, t in items]
    vecs = np.zeros((len(items), DIM), dtype=np.float32)
    todo = []
    for i, (lab, h) in enumerate(zip(labels, hashes)):
        hit = cached.get(lab)
        if hit is not None and hit[0] == h:
            vecs[i] = hit[1]
        else:
            todo.append(i)
    t0 = time.perf_counter()
    if todo:
        vecs[todo] = embed_texts([items[i][1] for i in todo], threads=threads)
    secs = round(time.perf_counter() - t0, 1)
    npy, side = cache_paths(setmm_sha)
    npy.parent.mkdir(parents=True, exist_ok=True)
    np.save(npy, vecs)
    side.write_text(json.dumps({"model": MODEL, "labels": labels, "hashes": hashes}),
                    encoding="utf-8")
    return labels, vecs, {"embedded": len(todo), "reused": len(items) - len(todo),
                          "seconds": secs, "cache": npy.name}
