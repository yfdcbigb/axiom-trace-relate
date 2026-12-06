"""Assemble the demo video from the raw terminal capture, the runner's timing log and the
narration.

For every captured segment the matching footage is cut from the raw capture and fitted to
its narration (lead-in + speech + tail):
  1. footage shorter than that: freeze the last frame (tpad clone);
  2. longer: speed up only command-execution waits (<= 2.5x; never typing or reading),
     then trim idle reading holds down to --min-hold seconds; if still longer, the segment
     keeps its minimal length (the narration is followed by silence) and a warning is printed.
Footage is scaled into a 1920x910 box at the top of a 1920x1080 frame (the band below is
for subtitles). Title and end cards are drawn with ffmpeg (color + drawtext). Narration
is mixed at each segment's start + lead-in, loudness-normalised (-16 LUFS), subtitles
are burned in (libass). Output: H.264 + AAC, 1080p30.

  python video/assemble.py --capture D:\\makefun\\relate2026\\video\\capture_YYYYmmdd_HHMMSS
         [--voice-dir D:\\makefun\\relate2026\\video\\voice] [--output FILE] [--work DIR]
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_srt  # noqa: E402

OUT = Path(r"D:\makefun\relate2026\video")
W, H, FPS = 1920, 1080, 30
BOX_W, BOX_H, BOX_Y = 1920, 910, 8
BG = "0x161616"
MAX_SPEED = 2.5
FONT_UI = "C\\:/Windows/Fonts/segoeui.ttf"
FONT_UI_BOLD = "C\\:/Windows/Fonts/segoeuib.ttf"
FONT_MONO = "C\\:/Windows/Fonts/consola.ttf"
SUB_STYLE = ("FontName=Segoe UI,FontSize=12,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,"
             "BackColour=&H80000000,BorderStyle=3,Outline=1.2,Shadow=0,Alignment=2,MarginV=8")

# Card text: docs/video-script.md (numbers: validation/report.md, eval/results.md)
TITLE_CARD = [
    ("Which axioms does this theorem really need?", FONT_UI_BOLD, 66, "white", -120),
    ("set.mm @ e8e6354   ·   48,591 theorems   ·   126 axioms", FONT_MONO, 40, "0xB8D7A3", 10),
    ("Axiom Trace  ·  one Relate graph store  ·  checked against metamath-exe", FONT_UI, 32, "0x9A9A9A", 90),
]
END_CARD = [
    ("Vector search recall@10 57%   ·   hybrid 47%", FONT_UI_BOLD, 52, "white", -140),
    ("(30 questions, trend only)", FONT_UI, 32, "0x9A9A9A", -75),
    ("github.com/yfdcbigb/axiom-trace-relate", FONT_MONO, 46, "0x9CDCFE", 20),
    ("No API key needed", FONT_UI_BOLD, 44, "0xB8D7A3", 110),
]


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-3000:])
        raise SystemExit(f"command failed: {' '.join(map(str, cmd))[:300]}")
    return r


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
             "-of", "json", str(path)])
    return json.loads(r.stdout)


def even(x):
    return int(round(x / 2.0)) * 2


# ---------------------------------------------------------------- footage plan
def pieces(seg):
    """Split a segment's footage into (t0, t1, kind): fixed | speed | hold."""
    out, cur = [], seg["start"]

    def add(a, b, kind):
        if b - a > 0.005:
            out.append([a, b, kind])

    for c in seg["commands"]:
        if c.get("skipped"):
            continue
        add(cur, c["type_start"], "fixed")
        add(c["type_start"], c["type_end"], "fixed")
        add(c["type_end"], c["exec_start"], "fixed")
        t = c["exec_start"]
        for a, b in sorted(c.get("speedable", [])):
            a, b = max(a, c["exec_start"]), min(b, c["exec_end"])
            if b <= t:
                continue
            add(t, max(t, a), "fixed")
            add(max(t, a), b, "speed")
            t = b
        add(t, c["exec_end"], "fixed")
        add(c["exec_end"], c["hold_end"], "hold")
        cur = c["hold_end"]
    add(cur, seg["end"], "hold")
    return out


def fit(ps, target, min_hold):
    """Return (pieces with speed factors and trimmed ends, final length, info)."""
    fixed = sum(b - a for a, b, k in ps if k == "fixed")
    speed = sum(b - a for a, b, k in ps if k == "speed")
    holds = [b - a for a, b, k in ps if k == "hold"]
    natural = fixed + speed + sum(holds)
    s, r = 1.0, 0.0
    if natural > target:
        need = natural - target
        max_cut = speed * (1 - 1 / MAX_SPEED)
        if need <= max_cut:
            s = speed / (speed - need) if speed > 0 else 1.0
        else:
            s = MAX_SPEED if speed > 0 else 1.0
            need -= max_cut
            reducible = sum(max(0.0, h - min_hold) for h in holds)
            r = min(1.0, need / reducible) if reducible > 0 else 0.0
    plan = []
    for a, b, k in ps:
        if k == "speed":
            plan.append((a, b, s))
        elif k == "hold":
            h = b - a
            plan.append((a, a + h - max(0.0, h - min_hold) * r, 1.0))
        else:
            plan.append((a, b, 1.0))
    length = sum((b - a) / sp for a, b, sp in plan)
    info = {"natural": round(natural, 2), "speed_factor": round(s, 2), "hold_trim": round(r, 2),
            "fitted": round(length, 2)}
    return plan, length, info


# ---------------------------------------------------------------- rendering
def render_footage(raw, raw_w, raw_h, seg, plan, total, out):
    t0 = seg["start"]
    sc = min(BOX_W / raw_w, BOX_H / raw_h)
    w2, h2 = even(raw_w * sc), even(raw_h * sc)
    x, y = (W - w2) // 2, BOX_Y + (BOX_H - h2) // 2
    n = len(plan)
    parts = [f"[0:v]split={n}" + "".join(f"[s{i}]" for i in range(n))] if n > 1 else []
    src = (lambda i: f"[s{i}]") if n > 1 else (lambda i: "[0:v]")
    for i, (a, b, sp) in enumerate(plan):
        parts.append(f"{src(i)}trim=start={a - t0:.3f}:end={b - t0:.3f},setpts=(PTS-STARTPTS)/{sp:.4f}[p{i}]")
    parts.append("".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[cat]")
    length = sum((b - a) / sp for a, b, sp in plan)
    pad = max(0.0, total - length)
    parts.append(f"[cat]fps={FPS},tpad=stop_mode=clone:stop_duration={pad + 0.1:.3f},"
                 f"scale={w2}:{h2}:flags=lanczos,pad={W}:{H}:{x}:{y}:color={BG},"
                 f"trim=duration={total:.3f},setsar=1,format=yuv420p[v]")
    script = out.with_suffix(".filter.txt")
    script.write_text(";\n".join(parts), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t0):.3f}",
         "-t", f"{seg['end'] - t0 + 1.0:.3f}", "-i", str(raw),
         "-/filter_complex", str(script), "-map", "[v]", "-r", str(FPS),
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-an", str(out)])


def render_card(lines, total, out, work, fade_in=0.6, fade_out=0.0):
    chain = [f"color=c={BG}:s={W}x{H}:r={FPS}:d={total:.3f}"]
    for i, (text, font, size, color, dy) in enumerate(lines):
        tf = work / f"{out.stem}_line{i}.txt"
        tf.write_text(text, encoding="utf-8")
        chain.append(f"drawtext=fontfile='{font}':textfile='{tf.name}':expansion=none:"
                     f"fontsize={size}:fontcolor={color}:x=(w-text_w)/2:y=(h-text_h)/2+({dy})")
    if fade_in:
        chain.append(f"fade=t=in:st=0:d={fade_in}")
    if fade_out:
        chain.append(f"fade=t=out:st={total - fade_out:.3f}:d={fade_out}")
    chain.append("format=yuv420p")
    script = work / f"{out.stem}.filter.txt"
    script.write_text(",".join(chain), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-/filter_complex", script.name, "-t", f"{total:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
         out.name], cwd=work)


def mix_audio(voice_segs, offsets, total, out):
    cmd = ["ffmpeg", "-y", "-v", "error"]
    parts = []
    for i, s in enumerate(voice_segs):
        cmd += ["-i", s["mp3"]]
        ms = int(round(offsets[s["id"]] * 1000))
        parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,adelay={ms}:all=1[a{i}]")
    n = len(voice_segs)
    parts.append("".join(f"[a{i}]" for i in range(n)) +
                 f"amix=inputs={n}:normalize=0:duration=longest,apad=whole_dur={total:.3f},"
                 f"atrim=duration={total:.3f},loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[out]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[out]", "-ac", "2", "-c:a", "pcm_s16le", str(out)]
    run(cmd)


# ---------------------------------------------------------------- main
def checks(capture):
    warn = []
    wc = capture / "web_check.json"
    if wc.exists():
        d = json.loads(wc.read_text(encoding="utf-8"))
        if d.get("error") or not d.get("web_has_axiom") or d.get("web_count") != 22:
            warn.append(f"web check differs from the narration (22 axioms incl. ax-ac2): {d}")
    ev = capture / "mcp_events.json"
    if ev.exists():
        d = json.loads(ev.read_text(encoding="utf-8"))
        if d.get("mode") != "live" and not d.get("synthetic"):
            warn.append(f"MCP shot was not a live run: mode={d.get('mode')}")
        if d.get("result") != "success" or d.get("tool_errors"):
            warn.append(f"MCP run: result={d.get('result')} tool_errors={d.get('tool_errors')}")
        if d.get("mode") == "live" and not d.get("mcp_json_removed", False):
            warn.append(".mcp.json was not removed after the MCP shot")
    return warn


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--capture", required=True, help="capture dir with raw.mkv + timing.json")
    ap.add_argument("--raw", help="raw capture file (default: <capture>/raw.mkv)")
    ap.add_argument("--voice-dir", default=str(OUT / "voice"))
    ap.add_argument("--output", default=str(OUT / "axiom-trace-demo.mp4"))
    ap.add_argument("--work", help="temp dir (default: <capture>/assemble)")
    ap.add_argument("--lead", type=float, default=0.4, help="narration starts this far into a segment")
    ap.add_argument("--tail", type=float, default=0.6, help="silence after a segment's narration")
    ap.add_argument("--min-hold", type=float, default=1.2, help="reading holds are never cut below this")
    ap.add_argument("--target-min", type=float, default=100.0)
    ap.add_argument("--target-max", type=float, default=110.0)
    ap.add_argument("--keep-work", action="store_true")
    a = ap.parse_args()

    capture = Path(a.capture)
    raw = Path(a.raw) if a.raw else capture / "raw.mkv"
    timing = json.loads((capture / "timing.json").read_text(encoding="utf-8"))
    vdir = Path(a.voice_dir)
    vt = json.loads((vdir / "voice_timing.json").read_text(encoding="utf-8"))
    voice = {s["id"]: s for s in vt["segments"]}
    subs = make_srt.segment_cues(vt)
    work = Path(a.work) if a.work else capture / "assemble"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    pr = probe(raw)
    vs = next(s for s in pr["streams"] if s["codec_type"] == "video")
    raw_w, raw_h = vs["width"], vs["height"]

    warnings = checks(capture)
    segs = {s["id"]: s for s in timing["segments"]}
    order = ["title"] + [s["id"] for s in timing["segments"]] + ["end"]
    missing = [i for i in order if i not in voice]
    if missing:
        raise SystemExit(f"no narration for segments {missing}")

    report, clips, offsets, ends, t = [], [], {}, {}, 0.0
    for sid in order:
        v = voice[sid]
        target = a.lead + v["speech_end"] + a.tail
        clip = work / f"{len(clips):02d}_{sid}.mp4"
        if sid in ("title", "end"):
            total = round(target + (0.4 if sid == "end" else 0.0), 3)
            render_card(TITLE_CARD if sid == "title" else END_CARD, total, clip, work,
                        fade_in=0.6 if sid == "title" else 0.3, fade_out=0.8 if sid == "end" else 0.0)
            info = {"card": True}
        else:
            plan, length, info = fit(pieces(segs[sid]), target, a.min_hold)
            total = round(max(length, target), 3)
            info["pad"] = round(max(0.0, target - length), 2)
            if length > target + 0.05:
                warnings.append(f"segment {sid}: footage needs {length:.1f} s > narration slot "
                                f"{target:.1f} s even at {MAX_SPEED}x waits and minimal holds")
            render_footage(raw, raw_w, raw_h, segs[sid], plan, total, clip)
        offsets[sid] = t + a.lead
        ends[sid] = t + total
        report.append({"id": sid, "start": round(t, 2), "duration": total, "narration": v["duration"],
                       "target": round(target, 2), **info})
        clips.append(clip)
        t += total

    total = round(t, 3)
    (work / "concat.txt").write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy",
         "video_nosub.mp4"], cwd=work)
    mix_audio([voice[i] for i in order], offsets, total, work / "audio.wav")
    srt = work / "final.srt"
    make_srt.final_srt(subs, offsets, srt, ends)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-i", "video_nosub.mp4", "-i", "audio.wav",
         "-vf", f"subtitles=final.srt:force_style='{SUB_STYLE}'",
         "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", "-shortest", str(out.resolve())], cwd=work)
    shutil.copy(srt, out.with_suffix(".srt"))
    p = probe(out)
    dur = float(p["format"]["duration"])
    rep = {"output": str(out), "duration": round(dur, 2), "segments": report, "warnings": warnings,
           "streams": p["streams"]}
    out.with_suffix(".report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for r in report:
        extra = "" if r.get("card") else (f"natural {r['natural']:5.1f} s  speed x{r['speed_factor']}"
                                          f"  hold-trim {r['hold_trim']}  pad {r['pad']} s")
        print(f"{r['id']:7s} {r['start']:6.1f}  {r['duration']:5.1f} s  (narration {r['narration']:4.1f})  {extra}")
    m, s = divmod(dur, 60)
    print(f"output {out}  duration {dur:.2f} s ({int(m)}:{s:05.2f})")
    if not (a.target_min <= dur <= a.target_max):
        warnings.append(f"duration {dur:.1f} s outside target {a.target_min:.0f}-{a.target_max:.0f} s")
    for w_ in warnings:
        print("WARNING:", w_)
    if not a.keep_work:
        for f in work.glob("*.filter.txt"):
            f.unlink()


if __name__ == "__main__":
    main()
