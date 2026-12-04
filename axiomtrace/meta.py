"""Tiny helper for reading/updating data/meta.json (build metadata)."""
import json

from . import META_PATH


def load_meta():
    if META_PATH.exists():
        return json.loads(META_PATH.read_text(encoding="utf-8"))
    return {}


def update_meta(drop=(), **fields):
    """Merge `fields` into data/meta.json (removing keys in `drop`) and write it back."""
    meta = load_meta()
    meta.update(fields)
    for key in drop:
        meta.pop(key, None)
    META_PATH.parent.mkdir(parents=True, exist_ok=True)
    META_PATH.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return meta
