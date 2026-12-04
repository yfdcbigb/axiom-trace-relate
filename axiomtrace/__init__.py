"""Axiom Trace: which axioms does a Metamath set.mm theorem really need?

Pipeline: fetch -> parse -> closure -> load (Relate store) -> verify.
"""
import os
from pathlib import Path

__version__ = "0.1.0"


def _repo_root():
    """The checkout that holds data/axiomtrace: $AXIOMTRACE_HOME, else the source tree
    this package was imported from, else the current directory (for `pip install .`,
    where the package lives in site-packages)."""
    env = os.environ.get("AXIOMTRACE_HOME")
    if env:
        return Path(env).resolve()
    src = Path(__file__).resolve().parent.parent
    if (src / "pyproject.toml").exists() and (src / "axiomtrace").is_dir():
        return src
    return Path.cwd()


REPO_ROOT = _repo_root()
CACHE_DIR = REPO_ROOT / ".cache"
BUILD_DIR = REPO_ROOT / "build"
DATA_DIR = REPO_ROOT / "data"
VALIDATION_DIR = REPO_ROOT / "validation"

SETMM_PATH = CACHE_DIR / "set.mm"
PARSED_PATH = BUILD_DIR / "parsed.jsonl"      # per-assertion records from parse.py
CLOSURE_PATH = BUILD_DIR / "closure.jsonl"    # per-theorem closure from closure.py
META_PATH = DATA_DIR / "meta.json"
STORE_PATH = DATA_DIR / "axiomtrace"
STAGING_PATH = BUILD_DIR / "staging" / "axiomtrace"
