"""Assemble the demo video from the raw terminal capture, the runner's timing log and the
plan (video/segments.json). Subtitles only: no voiceover, no music, no audio track.

Segment lengths follow the reading rule of video/timing.py (one place, unit-tested):
  terminal shot = lead + typing + pause + command run (waits sped up SPEED x)
                  + BETWEEN_HOLD between commands + reading_hold(subtitle) after the last one
  card          = max(CARD_MIN, reading_hold(subtitle)) + CARD_FADE
Editing is cutting only: waits while a command runs are played faster (blank screen while
the store opens, Claude Code thinking), reading holds are trimmed to the rule, a hold that
was recorded too short is extended by freezing the last frame. Typing and output are never
altered. If the total exceeds timing.TARGET_MAX, waits are sped up further (at most
FIT_MAX_SPEED x); a total above timing.HARD_MAX (120 s) is reported as an error.

Timeline: timing.json is relative to an estimated capture start that lagged ~2.45 s in the
2026-12-06 dry run. Before cutting, every logged time is moved onto the real timestamps of
raw.mkv (video/sync.py: the runner's start/end sync markers, else the first visible change
vs the first type_start). Cuts end strictly at the last scripted hold (corrected time) and
no source frame after the start of the end marker / console close is used (checked; the
assembly aborts otherwise).

Layout (1920x1080, 30 fps): the footage is scaled into the box above a reserved subtitle
band (y < make_srt.BAND_TOP), so subtitles never cover the typed command or its output.
Auto-zoom: per segment the used height of the terminal (last frame of the segment,
ffmpeg cropdetect) decides the scale, so short outputs are shown larger; the top-left
of the terminal stays anchored and nothing of the output is cut (--no-autozoom to disable).
Cards: title/end drawn with drawtext, the chain card shows docs/img/zorn-ax-ac2-chain.png
(the project's own rendering, scripts/render_chain_png.py). Subtitles: ASS (libass,
burned in) + .srt next to the mp4. Output: H.264, no audio stream.

  python video/assemble.py --capture D:\\makefun\\relate2026\\video\\capture_YYYYmmdd_HHMMSS
         [--plan v1|v2|FILE] [--output FILE] [--work DIR] [--no-autozoom] [--keep-work]

--plan: v1 (default) = video/segments.json, the uploaded video, -> axiom-trace-demo.mp4;
v2 = video/segments-v2.json (docs/video-script-v2.md; explorer image cards instead of the
chain card) -> axiom-trace-demo-v2.mp4. The capture must have been recorded with the same plan.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_srt  # noqa: E402
import sync  # noqa: E402
import timing  # noqa: E402

OUT = Path(r"D:\makefun\relate2026\video")
CODE = HERE.parent
W, H, FPS = 1920, 1080, 30
BOX_Y = 10
BOX_H = make_srt.BAND_TOP - 16 - BOX_Y        # footage box ends 16 px above the highest subtitle pixel
BOX_W = W
BG = "0x161616"
FIT_MAX_SPEED = 8.0
FONT_UI = "C\\:/Windows/Fonts/segoeui.ttf"
FONT_UI_BOLD = "C\\:/Windows/Fonts/segoeuib.ttf"
FONT_MONO = "C\\:/Windows/Fonts/consola.ttf"
CARD_STYLE = {           # role -> (font, px, colour)
    "title": (FONT_UI_BOLD, 66, "white"),
    "head": (FONT_UI_BOLD, 54, "white"),
    "mono": (FONT_MONO, 40, "0xB8D7A3"),
    "url": (FONT_MONO, 46, "0x9CDCFE"),
    "accent": (FONT_UI_BOLD, 44, "0xB8D7A3"),
    "note": (FONT_UI, 32, "0x9A9A9A"),
    "explorer": (FONT_MONO, 36, "0x9CDCFE"),     # V2 end card: second, longer URL line
}


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-3000:])
        raise SystemExit(f"command failed: {' '.join(map(str, cmd))[:300]}")
    return r


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate", "-of", "json", str(path)])
    return json.loads(r.stdout)


def even(x):
    return int(round(x / 2.0)) * 2


# ---------------------------------------------------------------- footage plan
def pieces(seg):
    """A captured segment -> [t0, t1, kind, hold_index]; kind: fixed | speed | hold."""
    out, cur = [], seg["start"]

    def add(a, b, kind, hi=None):
        if b - a > 0.005:
            out.append([a, b, kind, hi])

    cmds = [c for c in seg["commands"] if not c.get("skipped")]
    for i, c in enumerate(cmds):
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
        add(c["exec_end"], c["hold_end"], "hold", i)
        cur = c["hold_end"]
    # anything recorded after the last hold (e.g. a caption) is not used
    return out


def fit(ps, hold_targets, speed=timing.SPEED):
    """-> (plan [(t0, t1, speed)], freeze seconds at the end, info). Holds are cut to their
    targets; a final hold recorded shorter than its target becomes a freeze."""
    plan, freeze = [], 0.0
    for a, b, kind, hi in ps:
        if kind == "speed":
            plan.append((a, b, speed))
        elif kind == "hold":
            tgt = hold_targets[min(hi, len(hold_targets) - 1)]
            plan.append((a, min(b, a + tgt), 1.0))
            if hi == len(hold_targets) - 1:
                freeze += max(0.0, tgt - (b - a))
        else:
            plan.append((a, b, 1.0))
    length = sum((b - a) / sp for a, b, sp in plan) + freeze
    natural = sum(b - a for a, b, _, _ in ps)
    info = {"natural": round(natural, 2), "speed": speed, "freeze": round(freeze, 2), "fitted": round(length, 2)}
    return plan, freeze, length, info


# ---------------------------------------------------------------- auto-zoom
def content_bottom(raw, t, raw_h):
    """Lowest used pixel row of the terminal at time t (cropdetect), or raw_h if unknown."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{max(0.0, t):.3f}", "-i", str(raw), "-frames:v", "1",
                        "-vf", "cropdetect=limit=48:round=2:reset=1:skip=0", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    # thin text on a dark console can leave no column above the limit: cropdetect then
    # reports a negative width (crop=-1678:190:1680:8), but its rows (y, h) are still right
    m = re.findall(r"crop=(-?\d+):(\d+):(\d+):(\d+)", r.stderr)
    if not m:
        return raw_h
    _, h, _, y = map(int, m[-1])
    return min(raw_h, y + h)


def zoom_geometry(raw_w, raw_h, used_h, rows):
    """Scale and crop height for a terminal whose content ends at used_h (px)."""
    row_px = raw_h / max(1, rows)
    need = min(raw_h, max(used_h + row_px, raw_h * 0.35))      # one spare row, at most ~3x zoom
    sc = min(BOX_W / raw_w, BOX_H / need)
    crop_h = min(raw_h, even(BOX_H / sc))
    return sc, crop_h


# ---------------------------------------------------------------- rendering
def source_window(t0, end, limit):
    """Duration of raw input read for one segment: up to the last cut (+0.1 s for the last
    frame), never past limit (start of the end marker / console close, video time)."""
    return max(0.05, min(end + 0.1, limit) - max(0.0, t0))


def check_cuts(plans, content_end):
    """plans: {id: plan [(t0, t1, speed)]} on the video timeline -> SystemExit if any cut
    would use a frame after content_end."""
    bad = {sid: sync.last_cut_check([b for _, b, _ in plan], content_end) for sid, plan in plans.items()}
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        raise SystemExit(f"cuts reach past the end of the scripted content (video t {content_end:.3f} s): {bad}")


def render_footage(raw, raw_w, raw_h, seg, plan, freeze, total, out, sc, crop_h, limit):
    t0 = seg["start"]
    w2, h2 = even(raw_w * sc), even(crop_h * sc)
    x, y = (W - w2) // 2, BOX_Y
    n = len(plan)
    parts = [f"[0:v]split={n}" + "".join(f"[s{i}]" for i in range(n))] if n > 1 else []
    src = (lambda i: f"[s{i}]") if n > 1 else (lambda i: "[0:v]")
    for i, (a, b, sp) in enumerate(plan):
        parts.append(f"{src(i)}trim=start={a - t0:.3f}:end={b - t0:.3f},setpts=(PTS-STARTPTS)/{sp:.4f}[p{i}]")
    parts.append("".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[cat]")
    parts.append(f"[cat]fps={FPS},tpad=stop_mode=clone:stop_duration={freeze + 0.2:.3f},"
                 f"crop={raw_w}:{crop_h}:0:0,scale={w2}:{h2}:flags=lanczos,pad={W}:{H}:{x}:{y}:color={BG},"
                 f"trim=duration={total:.3f},setsar=1,format=yuv420p[v]")
    script = out.with_suffix(".filter.txt")
    script.write_text(";\n".join(parts), encoding="utf-8")
    end = max(b for _, b, _ in plan)
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{source_window(t0, end, limit):.3f}",
         "-i", str(raw), "-/filter_complex", str(script), "-map", "[v]", "-r", str(FPS),
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-an", str(out)])


def card_layout(lines):
    """[(text, role)] -> [(text, font, px, colour, y_top)] stacked around the box centre."""
    gap = [int(CARD_STYLE[r][1] * 0.75) for _, r in lines]
    hs = [CARD_STYLE[r][1] for _, r in lines]
    total = sum(hs) + sum(gap[1:])
    y = BOX_Y + (BOX_H - total) // 2
    out = []
    for i, (text, role) in enumerate(lines):
        if i:
            y += gap[i]
        font, px, col = CARD_STYLE[role]
        out.append((text, font, px, col, y))
        y += px
    return out


def render_card(lines, total, out, work, fade_in=0.4, fade_out=0.0):
    chain = [f"color=c={BG}:s={W}x{H}:r={FPS}:d={total:.3f}"]
    for i, (text, font, size, color, y) in enumerate(card_layout(lines)):
        tf = work / f"{out.stem}_line{i}.txt"
        tf.write_text(text, encoding="utf-8")
        chain.append(f"drawtext=fontfile='{font}':textfile='{tf.name}':expansion=none:"
                     f"fontsize={size}:fontcolor={color}:x=(w-text_w)/2:y={y}")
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


def render_image_card(image, total, out, fade=0.3):
    vf = (f"scale={BOX_W}:{BOX_H}:force_original_aspect_ratio=decrease:flags=lanczos,"
          f"pad={W}:{H}:(ow-iw)/2:{BOX_Y}+({BOX_H}-ih)/2:color={BG},fps={FPS},"
          f"fade=t=in:st=0:d={fade},fade=t=out:st={total - fade:.3f}:d={fade},setsar=1,format=yuv420p")
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(image), "-vf", vf,
         "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         "-r", str(FPS), "-an", str(out)])


# ---------------------------------------------------------------- checks
def checks(capture):
    warn = []
    wc = capture / "web_check.json"
    if wc.exists():
        d = json.loads(wc.read_text(encoding="utf-8"))
        if d.get("error") or not d.get("web_has_axiom") or d.get("web_count") != 22:
            warn.append(f"web check differs from the subtitle (22 axioms incl. ax-ac2): {d}")
    ev = capture / "mcp_events.json"
    if ev.exists():
        d = json.loads(ev.read_text(encoding="utf-8"))
        if d.get("mode") != "live" and not d.get("synthetic"):
            warn.append(f"MCP shot was not a live run: mode={d.get('mode')}")
        if d.get("result") != "success" or d.get("tool_errors"):
            warn.append(f"MCP run: result={d.get('result')} tool_errors={d.get('tool_errors')}")
        if d.get("mode") == "live" and not d.get("mcp_json_removed", False):
            warn.append(".mcp.json was not removed after the MCP shot")
    for s in json.loads((capture / "timing.json").read_text(encoding="utf-8"))["segments"]:
        for c in s["commands"]:
            if c.get("exit_code") not in (0, None):
                warn.append(f"segment {s['id']}: '{c['type'][:40]}' exited with {c.get('exit_code')}")
    return warn


def plan_segments(order, segs, speed):
    """Fit every terminal segment at the given wait speed -> {id: (plan, freeze, length, info)}."""
    res = {}
    for p in order:
        if p.get("kind") == "card":
            continue
        res[p["id"]] = fit(pieces(segs[p["id"]]), timing.hold_targets(p), speed)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--capture", required=True, help="capture dir with raw.mkv + timing.json")
    ap.add_argument("--raw", help="raw capture file (default: <capture>/raw.mkv)")
    ap.add_argument("--plan", default="v1", help="v1 (default, video/segments.json) | v2 (video/segments-v2.json) | path")
    ap.add_argument("--output", help="default: <video dir>/axiom-trace-demo.mp4 (v1), axiom-trace-demo-v2.mp4 (v2)")
    ap.add_argument("--work", help="temp dir (default: <capture>/assemble)")
    ap.add_argument("--no-autozoom", action="store_true")
    ap.add_argument("--keep-work", action="store_true")
    a = ap.parse_args()
    if not a.output:
        a.output = str(OUT / timing.OUTPUT_NAMES.get(a.plan, "axiom-trace-demo.mp4"))
    print(f"plan {timing.plan_path(a.plan)}")

    capture = Path(a.capture)
    raw = Path(a.raw) if a.raw else capture / "raw.mkv"
    tj = json.loads((capture / "timing.json").read_text(encoding="utf-8"))
    order = timing.load_plan(a.plan)["segments"]
    # move every logged time onto the real video timeline (sync markers / first change)
    frames = sync.decode_frames(raw)
    tl, content_end, sync_notes = sync.build_timeline(tj, frames)
    raw_end = frames[-1][0] if frames else 0.0
    content_end = min(content_end, raw_end)
    print(f"timeline: {tl.method}, video = {tl.offset:+.3f} s + {tl.scale:.5f} x log; "
          f"scripted content ends at video {content_end:.3f} s (raw ends {raw_end:.3f} s)")
    segs = {s["id"]: s for s in sync.map_segments(tj["segments"], tl)}
    missing = [p["id"] for p in order if p.get("kind") != "card" and p["id"] not in segs]
    if missing:
        raise SystemExit(f"capture has no footage for segments {missing}")
    rows = (tj.get("font") or {}).get("rows") or 44
    work = Path(a.work) if a.work else capture / "assemble"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    vs = next(s for s in probe(raw)["streams"] if s["codec_type"] == "video")
    raw_w, raw_h = vs["width"], vs["height"]
    warnings = checks(capture) + sync_notes
    if tl.method != "markers":
        warnings.append(f"timeline from '{tl.method}' only (both sync markers expected)")

    # wait speed: timing.SPEED, raised (<= FIT_MAX_SPEED) only if the total would exceed TARGET_MAX
    cards = sum(timing.card_length(p["subtitle"]) for p in order if p.get("kind") == "card")
    speed = timing.SPEED
    fitted = plan_segments(order, segs, speed)
    total_est = cards + sum(f[2] for f in fitted.values())
    while total_est > timing.TARGET_MAX and speed < FIT_MAX_SPEED:
        speed = min(FIT_MAX_SPEED, speed + 0.5)
        fitted = plan_segments(order, segs, speed)
        total_est = cards + sum(f[2] for f in fitted.values())
    check_cuts({sid: f[0] for sid, f in fitted.items()}, content_end)
    if speed > timing.SPEED:
        warnings.append(f"waits sped up {speed}x (not {timing.SPEED}x) to stay within {timing.TARGET_MAX:.0f} s")

    report, clips, cues, t = [], [], [], 0.0
    for p in order:
        sid = p["id"]
        clip = work / f"{len(clips):02d}_{sid}.mp4"
        if p.get("kind") == "card":
            total = timing.card_length(p["subtitle"])
            if p.get("image"):
                render_image_card(CODE / p["image"], total, clip)
            else:
                first, last = p is order[0], p is order[-1]
                render_card(p["lines"], total, clip, work, fade_in=0.6 if first else 0.3,
                            fade_out=0.8 if last else 0.0)
            info = {"card": True}
        else:
            plan, freeze, length, info = fitted[sid]
            total = round(length, 3)
            sc, crop_h = (min(BOX_W / raw_w, BOX_H / raw_h), raw_h)
            if not a.no_autozoom:
                last_t = max(b for _, b, _ in plan) - 0.15
                used = content_bottom(raw, last_t, raw_h)
                sc, crop_h = zoom_geometry(raw_w, raw_h, used, rows)
                info["used_px"] = used
            info["scale"] = round(sc, 3)
            render_footage(raw, raw_w, raw_h, segs[sid], plan, freeze, total, clip, sc, crop_h, content_end)
        cues += make_srt.segment_cues(p["subtitle"], t, t + total)
        report.append({"id": sid, "start": round(t, 2), "duration": round(total, 2),
                       "words": timing.words(p["subtitle"]), "reading_hold": timing.reading_hold(p["subtitle"]),
                       **info})
        clips.append(clip)
        t += total

    (work / "concat.txt").write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy",
         "video_nosub.mp4"], cwd=work)
    make_srt.write_ass(cues, work / "final.ass")
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-i", "video_nosub.mp4", "-vf", "ass=final.ass",
         "-map", "0:v", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(out.resolve())], cwd=work)
    make_srt.write_srt(cues, out.with_suffix(".srt"))
    pr = probe(out)
    dur = float(pr["format"]["duration"])
    audio = [s for s in pr["streams"] if s["codec_type"] == "audio"]
    if audio:
        warnings.append(f"output has {len(audio)} audio stream(s); expected none")
    if dur > timing.HARD_MAX:
        warnings.append(f"ERROR: duration {dur:.1f} s exceeds the {timing.HARD_MAX:.0f} s limit")
    elif not (timing.TARGET_MIN <= dur <= timing.TARGET_MAX):
        warnings.append(f"duration {dur:.1f} s outside target {timing.TARGET_MIN:.0f}-{timing.TARGET_MAX:.0f} s")
    last_cut = max((b for f in fitted.values() for _, b, _ in f[0]), default=0.0)
    rep = {"output": str(out), "plan": timing.plan_path(a.plan).name, "duration": round(dur, 2), "audio_streams": len(audio), "wait_speed": speed,
           "timeline": tl.as_dict(), "content_end": round(content_end, 3), "last_source_t": round(last_cut, 3),
           "segments": report, "cues": len(cues), "warnings": warnings, "streams": pr["streams"]}
    out.with_suffix(".report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for r in report:
        extra = "card" if r.get("card") else (f"natural {r['natural']:5.1f} s  freeze {r['freeze']} s"
                                              f"  scale {r['scale']}")
        print(f"{r['id']:8s} {r['start']:6.1f}  {r['duration']:5.1f} s  ({r['words']:2d} words, "
              f"reading {r['reading_hold']:4.1f} s)  {extra}")
    m, s = divmod(dur, 60)
    print(f"output {out}  duration {dur:.2f} s ({int(m)}:{s:05.2f}), audio streams: {len(audio)}, "
          f"{len(cues)} subtitle cues (+ {out.with_suffix('.srt').name})")
    for w_ in warnings:
        print("WARNING:", w_)
    if not a.keep_work:
        for f in work.glob("*.filter.txt"):
            f.unlink()
    return 1 if dur > timing.HARD_MAX else 0


if __name__ == "__main__":
    sys.exit(main())
