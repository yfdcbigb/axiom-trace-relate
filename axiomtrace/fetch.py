"""FR-01: download set.mm at a pinned commit and verify size + SHA-256."""
import datetime as dt
import hashlib
import time
import urllib.request

from . import SETMM_PATH
from .meta import update_meta

SETMM_SHA = "e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33"
SETMM_URL = f"https://raw.githubusercontent.com/metamath/set.mm/{SETMM_SHA}/set.mm"
SETMM_BYTES = 52_294_133
SETMM_SHA256 = "dc5ae229d8c4b6d0b97111d6c527b2a87739222bd5625772b05a5caddf6ed4b0"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_valid(path):
    return path.exists() and path.stat().st_size == SETMM_BYTES and sha256_of(path) == SETMM_SHA256


def download(url, dest, retries=4):
    tmp = dest.with_suffix(".part")
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "axiomtrace-fetch"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
            tmp.replace(dest)
            return
        except Exception as exc:  # network errors: retry with backoff
            print(f"download attempt {attempt}/{retries} failed: {exc}")
            if attempt == retries:
                raise
            time.sleep(5 * attempt)


def fetch(force=False):
    """Ensure .cache/set.mm is the pinned file. Raises on any mismatch."""
    SETMM_PATH.parent.mkdir(parents=True, exist_ok=True)
    if force or not is_valid(SETMM_PATH):
        print(f"downloading {SETMM_URL}")
        download(SETMM_URL, SETMM_PATH)
    size = SETMM_PATH.stat().st_size
    digest = sha256_of(SETMM_PATH)
    if size != SETMM_BYTES or digest != SETMM_SHA256:
        raise SystemExit(
            f"set.mm mismatch: size {size} (want {SETMM_BYTES}), sha256 {digest} (want {SETMM_SHA256})"
        )
    update_meta(
        setmmSha=SETMM_SHA,
        setmmSha256=digest,
        setmmBytes=size,
        setmmUrl=SETMM_URL,
        fetchedAt=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    )
    print(f"ok: {SETMM_PATH} ({size} bytes, sha256 {digest})")
    return SETMM_PATH
