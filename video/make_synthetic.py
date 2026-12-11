"""TEST ONLY: a synthetic raw capture + fake timing log for testing video/assemble.py
without a screen capture. The clip is a dark terminal-coloured frame with a SYNTHETIC
label, a running clock and a few text lines at the top (so the auto-zoom has something to
measure); the timing log mimics term_runner.py using the estimates of video/timing.py
(typing speed, command run times from the --dry runs, holds from segments.json, MCP waits
shaped like the headless run). Like a real capture, the clip shows the runner's sync
markers (magenta flash after the go signal, cyan from the end of the last shot) and every
event appears LAG seconds later in the video than the log says (the ~2.45 s lag of the
2026-12-06 dry run), so assemble.py's timeline correction is exercised. Never used for the
real video.

  python video/make_synthetic.py [--out D:\\makefun\\relate2026\\video\\test\\capture_synth]
"""
import argparse
import json
import subprocess
from pathlib import Path

import sync
import timing

LAG = 2.45          # video time - log time, as measured in the 2026-12-06 dry run
MARKER_HOLD = 0.6
HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=r"D:\makefun\relate2026\video\test\capture_synth")
    ap.add_argument("--size", default="1680x1232", help="raw size (120x44 cells of Consolas 28 px)")
    ap.add_argument("--plan", default="v1", help="v1 (default) | v2 | path; assemble with the same --plan")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plan = timing.load_plan(a.plan)
    sync_start = 0.3
    t = sync_start + MARKER_HOLD + 0.1
    segs = []
    for seg in plan["segments"]:
        if seg.get("kind") == "card":
            continue
        s = {"id": seg["id"], "start": round(t, 3), "commands": []}
        t += timing.EST_LEAD
        for i, cmd in enumerate(seg["commands"]):
            c = {"type": cmd["type"], "type_start": round(t, 3)}
            t += len(cmd["type"]) / timing.EST_CPS
            c["type_end"] = round(t, 3)
            t += timing.EST_PAUSE
            c["exec_start"] = round(t, 3)
            dur = timing.EST_EXEC[seg["id"]][i]
            if seg.get("kind") == "mcp":
                st = t
                waits = [(0.6, 6.5), (7.0, 10.0), (10.5, 14.0), (14.5, 18.0), (18.5, 22.0)]
                c["speedable"] = [[round(st + x, 3), round(st + y, 3)] for x, y in waits]
            else:
                c["speedable"] = [[round(t, 3), round(t + dur, 3)]]
            t += dur
            c["exec_end"] = round(t, 3)
            c["exit_code"] = 0
            t += cmd["hold"]
            c["hold_end"] = round(t, 3)
            s["commands"].append(c)
        s["end"] = round(t, 3)
        segs.append(s)
    sync_end = round(t + 0.01, 3)
    total = sync_end + LAG + 1.0
    timing_log = {"cols": 120, "font": {"rows": 44}, "capture_start_epoch": 0, "synthetic": True,
                  "segments": segs, "end": round(t, 3),
                  "sync": {"start": sync_start, "end": sync_end,
                           "start_rgb": list(sync.MARKER_START), "end_rgb": list(sync.MARKER_END)}}
    (out / "timing.json").write_text(json.dumps(timing_log, indent=1), encoding="utf-8")
    (out / "mcp_events.json").write_text(json.dumps({"mode": "synthetic-test", "synthetic": True,
                                                     "result": "success", "tool_errors": 0}), encoding="utf-8")
    lines = out / "lines.txt"
    lines.write_text("PS axiom-trace> axiomtrace why zorn ax-ac2\n" +
                     "\n".join(f"| {i} | synthetic output row {i:02d} | https://us.metamath.org/mpeuni/x.html |"
                               for i in range(1, 15)), encoding="utf-8", newline="\n")
    font = "C\\:/Windows/Fonts/consola.ttf"
    vf = (f"drawtext=fontfile='{font}':text='SYNTHETIC TEST CLIP  t=%{{pts\\:hms}}':fontsize=28:"
          f"fontcolor=0xB8D7A3:x=10:y=6,"
          f"drawtext=fontfile='{font}':textfile='{lines.name}':fontsize=28:line_spacing=0:"
          f"fontcolor=0xD4D4D4:x=10:y=40,"
          f"drawbox=x=0:y=0:w=iw:h=ih:t=fill:color=0xFF00FF:"
          f"enable='between(t,{sync_start + LAG:.3f},{sync_start + LAG + MARKER_HOLD:.3f})',"
          f"drawbox=x=0:y=0:w=iw:h=ih:t=fill:color=0x00FFFF:enable='gte(t,{sync_end + LAG:.3f})'")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color=c=0x161616:size={a.size}:rate=30:duration={total:.3f}", "-vf", vf,
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
                    "raw.mkv"], check=True, cwd=out)
    print(f"synthetic capture {total:.1f} s (video = log + {LAG} s, sync markers drawn) -> {out}")


if __name__ == "__main__":
    main()
