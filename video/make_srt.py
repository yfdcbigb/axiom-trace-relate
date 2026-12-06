"""Subtitles from the narration, timed with edge-tts word boundary events.

Cues: at most 2 lines of at most 42 characters, broken preferably at sentence ends.
Each subtitle word is timed from the word boundaries of the spoken text; when the spoken
form differs from the subtitle text ('speak' in voiceover.json), times are mapped by the
relative character position in the sentence (interpolated between boundary events).

Writes <out>/voice/subtitles.json (cues per segment, seconds from the start of that
segment's narration) and <out>/voice/narration.srt (narration played back to back, for
preview). video/assemble.py calls `final_srt()` with the real segment offsets.

  python video/make_srt.py [--out D:\\makefun\\relate2026\\video]
"""
import argparse
import bisect
import json
import re
from pathlib import Path

DEFAULT_OUT = Path(r"D:\makefun\relate2026\video")
MAX_CHARS, MAX_LINES = 42, 2
SENTENCE_END = re.compile(r"[.?!:;]\"?$")


def word_positions(text):
    return [(m.group(0), m.start()) for m in re.finditer(r"\S+", text)]


def boundary_fractions(speak, words):
    """(char fraction, start, end) for every boundary word, located in the spoken text."""
    out, pos, low = [], 0, speak.lower()
    for w in words:
        i = low.find(w["text"].lower(), pos)
        if i < 0:
            i = pos
        out.append((i / max(1, len(speak)), w["start"], w["end"]))
        pos = i + len(w["text"])
    return out


def time_words(text, speak, words):
    """[(word, start, end)] for the subtitle text."""
    disp = word_positions(text)
    if not words:
        return [(w, 0.0, 0.0) for w, _ in disp]
    spk = [w["text"] for w in words]
    norm = lambda s: re.sub(r"[^\w]", "", s.lower())
    if len(spk) == len(disp) and all(norm(a) == norm(b) for a, (b, _) in zip(spk, disp)):
        return [(d, w["start"], w["end"]) for (d, _), w in zip(disp, words)]
    bf = boundary_fractions(speak, words)
    fr = [b[0] for b in bf]

    def at(f):
        k = bisect.bisect_right(fr, f) - 1
        if k < 0:
            return bf[0][1]
        if k >= len(bf) - 1:
            return bf[-1][1] + (bf[-1][2] - bf[-1][1]) * min(1.0, (f - fr[-1]) / max(1e-6, 1 - fr[-1]))
        f0, f1 = fr[k], fr[k + 1]
        t0, t1 = bf[k][1], bf[k + 1][1]
        return t0 + (t1 - t0) * ((f - f0) / (f1 - f0) if f1 > f0 else 0)

    n = max(1, len(text))
    starts = [at(p / n) for _, p in disp]
    ends = starts[1:] + [words[-1]["end"]]
    return [(d, s, e) for (d, _), s, e in zip(disp, starts, ends)]


def split_lines(ws):
    """Split a word list into <= MAX_LINES balanced lines of <= MAX_CHARS; None if impossible."""
    text = " ".join(ws)
    if len(text) <= MAX_CHARS:
        return [text]
    best = None
    for k in range(1, len(ws)):
        a, b = " ".join(ws[:k]), " ".join(ws[k:])
        if len(a) <= MAX_CHARS and len(b) <= MAX_CHARS:
            score = abs(len(a) - len(b))
            if best is None or score < best[0]:
                best = (score, [a, b])
    return best[1] if best else None


def make_cues(text, speak, words):
    timed = time_words(text, speak, words)
    cues, cur = [], []
    for i, (w, s, e) in enumerate(timed):
        if cur and split_lines([x[0] for x in cur] + [w]) is None:
            # full: cut after the last comma if that keeps both parts reasonable
            cut = max((k for k, x in enumerate(cur) if x[0].endswith(",") and k >= 2), default=None)
            if cut is not None and len(cur) - cut - 1 <= 5:
                cues.append(cur[:cut + 1])
                cur = cur[cut + 1:]
            else:
                cues.append(cur)
                cur = []
        cur.append((w, s, e))
        if SENTENCE_END.search(w) and len(cur) >= 3 and i < len(timed) - 1:
            # end the cue at a sentence end unless the next sentence fragment is tiny
            cues.append(cur)
            cur = []
    if cur:
        if cues and len(cur) <= 2 and split_lines([x[0] for x in cues[-1] + cur]):
            cues[-1] += cur
        else:
            cues.append(cur)
    out = []
    for c in cues:
        out.append({"start": round(c[0][1], 3), "end": round(c[-1][2], 3),
                    "lines": split_lines([x[0] for x in c])})
    for a, b in zip(out, out[1:]):          # small hold, never overlapping
        a["end"] = round(min(max(a["end"] + 0.25, a["start"] + 1.0), b["start"] - 0.04), 3)
    if out:
        out[-1]["end"] = round(max(out[-1]["end"] + 0.3, out[-1]["start"] + 1.0), 3)
    return out


def fmt(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(cues, path):
    blocks = [f"{i}\n{fmt(c['start'])} --> {fmt(c['end'])}\n" + "\n".join(c["lines"]) + "\n"
              for i, c in enumerate(cues, 1)]
    Path(path).write_text("\n".join(blocks), encoding="utf-8")


def segment_cues(voice_timing):
    res = {}
    for s in voice_timing["segments"]:
        words = json.loads(Path(s["words"]).read_text(encoding="utf-8"))
        res[s["id"]] = make_cues(s["text"], s["speak"], words)
    return res


def final_srt(subs, offsets, path, ends=None):
    """subs: {id: cues}; offsets: {id: absolute start of that narration in the video}."""
    cues = []
    for sid, off in offsets.items():
        for c in subs.get(sid, []):
            end = c["end"] + off
            if ends and sid in ends:
                end = min(end, ends[sid])
            cues.append({"start": c["start"] + off, "end": end, "lines": c["lines"]})
    write_srt(cues, path)
    return cues


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    a = ap.parse_args()
    vdir = Path(a.out) / "voice"
    vt = json.loads((vdir / "voice_timing.json").read_text(encoding="utf-8"))
    subs = segment_cues(vt)
    (vdir / "subtitles.json").write_text(json.dumps(subs, indent=1, ensure_ascii=False), encoding="utf-8")
    offsets, t = {}, 0.0
    for s in vt["segments"]:
        offsets[s["id"]] = t
        t += s["duration"]
    cues = final_srt(subs, offsets, vdir / "narration.srt")
    longest = max(len(l) for c in cues for l in c["lines"])
    print(f"{len(cues)} cues, longest line {longest} chars, max lines "
          f"{max(len(c['lines']) for c in cues)} -> {vdir / 'subtitles.json'}, {vdir / 'narration.srt'}")


if __name__ == "__main__":
    main()
