"""Subtitles for the demo video (the only text channel: no voiceover, no music).

Each segment of video/segments.json has one 'subtitle' text, shown for the whole segment.
The text is split into cues of at most MAX_LINES lines x MAX_CHARS characters (sentence
ends first, then commas/colons, then word wrap); the cues share the segment's time in
proportion to their word counts, so each cue gets at least its reading time
(video/timing.py: the segment is at least words / WPS + READ_PAD long).

Style (burned in by video/assemble.py through libass, ASS file with PlayRes 1920x1080 so
sizes are real pixels of the 1080p output): Segoe UI Semibold 40 px, white on a 75 %
opaque black box, bottom centre, in a reserved band below the footage (the terminal is
scaled into the area above it), so a subtitle never covers the command being typed or its
output. The same cues are also written as a plain .srt next to the video.

  python video/make_srt.py [--out D:\\makefun\\relate2026\\video\\test\\plan.srt]
      -> cues of the planned timeline (video/timing.py estimate), for checking line breaks
"""
import argparse
import re
from pathlib import Path

MAX_CHARS, MAX_LINES = 40, 2
FONT, FONT_PX = "Segoe UI Semibold", 40
MARGIN_V = 26           # px from the bottom edge of the frame to the lowest box
BOX_PAD = 9             # px of box around the text (ASS Outline with BorderStyle 3)
LINE_PX = 54            # measured line height of FONT at FONT_PX in libass (incl. box overlap)
BAND_TOP = 1080 - MARGIN_V - MAX_LINES * LINE_PX - BOX_PAD   # highest pixel a subtitle can reach
SENTENCE = re.compile(r"(?<=[.?!;])\s+")
SOFT_BREAK = re.compile(r"[,:]$")
NO_BREAK_AFTER = {"Claude", "a", "the", "to", "of"}   # keep "Claude Code" etc. on one line


def split_lines(ws):
    """Words -> <= MAX_LINES balanced lines of <= MAX_CHARS, or None if impossible."""
    text = " ".join(ws)
    if len(text) <= MAX_CHARS:
        return [text]
    best = None
    for k in range(1, len(ws)):
        a, b = " ".join(ws[:k]), " ".join(ws[k:])
        if len(a) <= MAX_CHARS and len(b) <= MAX_CHARS and ws[k - 1] not in NO_BREAK_AFTER:
            # balanced, with a bonus for breaking after punctuation
            score = abs(len(a) - len(b)) - (8 if re.search(r"[,:;.]$", ws[k - 1]) else 0)
            if best is None or score < best[0]:
                best = (score, [a, b])
    return best[1] if best else None


def _split_long(ws, cues):
    """A sentence longer than one cue: append a head cue to cues, return the rest. Two cues
    when possible (balanced, preferring a break after a comma or colon), else greedy."""
    best = None
    for k in range(1, len(ws)):
        if ws[k - 1] not in NO_BREAK_AFTER and split_lines(ws[:k]) and split_lines(ws[k:]):
            a, b = len(" ".join(ws[:k])), len(" ".join(ws[k:]))
            score = abs(a - b) - (25 if SOFT_BREAK.search(ws[k - 1]) else 0)
            if best is None or score < best[0]:
                best = (score, k)
    k = best[1] if best else max(k for k in range(1, len(ws) + 1) if split_lines(ws[:k]))
    cues.append(ws[:k])
    return ws[k:]


def split_cues(text):
    """Subtitle text -> list of cues, each a list of 1-2 lines."""
    cues, cur = [], []
    for sent in SENTENCE.split(text.strip()):
        ws = sent.split()
        if cur and split_lines(cur + ws):
            cur += ws
            continue
        if cur:
            cues.append(cur)
            cur = []
        while ws and not split_lines(ws):
            ws = _split_long(ws, cues)
        cur = ws
    if cur:
        cues.append(cur)
    out = [split_lines(c) for c in cues]
    assert all(out), text
    return out


def segment_cues(text, start, end, lead=0.15, tail=0.1, gap=0.04):
    """Cues of one segment between start and end (seconds in the video)."""
    parts = split_cues(text)
    if not parts:
        return []
    weights = [max(1, len(" ".join(p).split())) for p in parts]
    t0, t1 = start + lead, end - tail
    span, total, acc, cues = t1 - t0, sum(weights), 0, []
    for p, wgt in zip(parts, weights):
        a = t0 + span * acc / total
        acc += wgt
        b = t0 + span * acc / total
        cues.append({"start": round(a, 3), "end": round(b - (gap if acc < total else 0), 3), "lines": p})
    return cues


def fmt_srt(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_ass(t):
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def write_srt(cues, path):
    blocks = [f"{i}\n{fmt_srt(c['start'])} --> {fmt_srt(c['end'])}\n" + "\n".join(c["lines"]) + "\n"
              for i, c in enumerate(cues, 1)]
    Path(path).write_text("\n".join(blocks), encoding="utf-8")


def write_ass(cues, path):
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # BorderStyle 3 = opaque box drawn in OutlineColour; &H40000000 = black, alpha 0x40 (75 % opaque)
        f"Style: Sub,{FONT},{FONT_PX},&H00FFFFFF,&H00FFFFFF,&H40000000,&H40000000,"
        f"0,0,0,0,100,100,0,0,3,{BOX_PAD},0,2,60,60,{MARGIN_V},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = [f"Dialogue: 0,{fmt_ass(c['start'])},{fmt_ass(c['end'])},Sub,,0,0,0,,"
          + "\\N".join(l.replace("{", "(").replace("}", ")") for l in c["lines"]) for c in cues]
    Path(path).write_text(head + "\n".join(ev) + "\n", encoding="utf-8-sig")


def main():
    import timing
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=r"D:\makefun\relate2026\video\test\plan.srt")
    a = ap.parse_args()
    rows, _ = timing.estimate(timing.load_plan())
    plan = {s["id"]: s for s in timing.load_plan()["segments"]}
    cues, t = [], 0.0
    for r in rows:
        cues += segment_cues(plan[r["id"]]["subtitle"], t, t + r["total"])
        t += r["total"]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    write_srt(cues, a.out)
    for c in cues:
        print(f"{c['start']:6.1f}-{c['end']:6.1f}  " + " | ".join(c["lines"]))
    print(f"{len(cues)} cues, longest line {max(len(l) for c in cues for l in c['lines'])} chars -> {a.out}")


if __name__ == "__main__":
    main()
