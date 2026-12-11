"""The one place for the video's timing rule (subtitles only, no narration).

Every segment shows one subtitle text for its whole length. A segment lasts

    terminal shot:  lead + typing + pause + (command runtime, waits shortened <= SPEED x)
                    + BETWEEN_HOLD after every command but the last
                    + reading_hold(subtitle)                          after the last command
    card:           max(CARD_MIN, reading_hold(subtitle)) + CARD_FADE

    reading_hold(text) = max(MIN_HOLD, words / WPS + READ_PAD)

so the viewer gets the full reading time on the finished output, on top of the time the
command needs to type and run. Total target: TARGET_MIN..TARGET_MAX s, never above
HARD_MAX (rules: video <= 2 minutes).

  python video/timing.py              # estimate per segment from EST_* below + segments.json (V1)
  python video/timing.py --plan v2    # the same for segments-v2.json (docs/video-script-v2.md)
"""
import argparse
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Named plans. "v1" = the recorded and uploaded video (default everywhere); "v2" = the next cut.
PLANS = {"v1": "segments.json", "v2": "segments-v2.json"}
# Output file (in the video output dir) per named plan; V1 keeps its original name.
OUTPUT_NAMES = {"v1": "axiom-trace-demo.mp4", "v2": "axiom-trace-demo-v2.mp4"}

WPS = 2.5             # reading speed, words per second
READ_PAD = 0.6        # s added to every reading time (eye moves to the subtitle)
MIN_HOLD = 1.5        # s, shortest reading hold
BETWEEN_HOLD = 1.0    # s, hold between two commands of the same segment
SPEED = 4.0           # command-execution waits (blank screen while the store opens) play at most this fast
CARD_MIN = 4.0        # s, shortest card
CARD_FADE = 0.4       # s, added to a card for its fade
TARGET_MIN, TARGET_MAX, HARD_MAX = 100.0, 115.0, 120.0

# Estimates for the plan, from the --dry runs and README wall times (2026-12-05/06, Windows 10):
EST_CPS = 45.0 / 1.07          # typing: --cps 45 with the runner's jitter (spaces 1.25x)
EST_PAUSE = 0.6                # runner --pause-before-exec
EST_LEAD = 0.4                 # runner --lead
EST_EXEC = {"store": [5.25], "search": [6.24], "why": [4.62], "closure": [7.0], "impact": [7.3],
            "mcp": [28.0], "filter": [7.7], "verify": [4.02], "web": [5.9],
            # V2 only, measured 2026-12-11 (installed entry point, one process each):
            # verify --store 9.0-9.1 s, audit-claims --limit 2 11.6-12.5 s
            "verify_store": [9.1], "audit": [12.5]}
EST_MCP_SPEEDABLE = 21.4       # s of the MCP run spent waiting for Claude Code (gaps >= 0.8 s)

WORD = re.compile(r"\S+")


def words(text):
    return len(WORD.findall(text or ""))


def reading_hold(text):
    return round(max(MIN_HOLD, words(text) / WPS + READ_PAD), 3)


def card_length(text):
    return round(max(CARD_MIN, reading_hold(text)) + CARD_FADE, 3)


def shortened(exec_seconds, speedable_seconds):
    """On-screen length of a command run whose waits are played SPEED x faster."""
    speedable_seconds = min(speedable_seconds, exec_seconds)
    return exec_seconds - speedable_seconds + speedable_seconds / SPEED


def hold_targets(seg):
    """Hold after each command of a terminal segment: BETWEEN_HOLD ..., reading_hold(subtitle)."""
    n = len(seg["commands"])
    return [BETWEEN_HOLD] * (n - 1) + [reading_hold(seg.get("subtitle", ""))]


def estimate_segment(seg):
    if seg.get("kind") == "card":
        return {"id": seg["id"], "kind": "card", "words": words(seg["subtitle"]),
                "fixed": 0.0, "exec": 0.0, "hold": card_length(seg["subtitle"]),
                "total": card_length(seg["subtitle"])}
    typing = sum(len(c["type"]) / EST_CPS + EST_PAUSE for c in seg["commands"])
    ex = 0.0
    for i, _ in enumerate(seg["commands"]):
        e = EST_EXEC[seg["id"]][i]
        ex += shortened(e, EST_MCP_SPEEDABLE if seg.get("kind") == "mcp" else e)
    holds = sum(hold_targets(seg))
    fixed = EST_LEAD + typing
    return {"id": seg["id"], "kind": seg.get("kind", "terminal"), "words": words(seg["subtitle"]),
            "fixed": round(fixed, 2), "exec": round(ex, 2), "hold": round(holds, 2),
            "total": round(fixed + ex + holds, 2)}


def plan_path(plan=None):
    """'v1' / 'v2' (or None = 'v1') -> the plan file in video/; anything else is a path."""
    plan = plan or "v1"
    return HERE / PLANS[plan] if plan in PLANS else Path(plan)


def load_plan(path=None):
    return json.loads(plan_path(path).read_text(encoding="utf-8"))


def estimate(plan):
    rows = [estimate_segment(s) for s in plan["segments"]]
    return rows, round(sum(r["total"] for r in rows), 2)


def main(argv=None):
    ap = argparse.ArgumentParser(description="planned per-segment durations of a video plan")
    ap.add_argument("--plan", default="v1", help="v1 (default, the uploaded video) | v2 | path to a plan JSON")
    a = ap.parse_args(argv)
    rows, total = estimate(load_plan(a.plan))
    t = 0.0
    print(f"plan {plan_path(a.plan).name}")
    w = max(8, max(len(r["id"]) for r in rows))
    print(f"{'segment':{w}s} {'start':>6s} {'words':>5s} {'type':>5s} {'run':>5s} {'hold':>5s} {'total':>6s}")
    for r in rows:
        print(f"{r['id']:{w}s} {t:6.1f} {r['words']:5d} {r['fixed']:5.1f} {r['exec']:5.1f} {r['hold']:5.1f} {r['total']:6.1f}")
        t += r["total"]
    m, s = divmod(total, 60)
    print(f"total {total:.1f} s ({int(m)}:{s:04.1f}); target {TARGET_MIN:.0f}-{TARGET_MAX:.0f} s, hard max {HARD_MAX:.0f} s")


if __name__ == "__main__":
    main()
