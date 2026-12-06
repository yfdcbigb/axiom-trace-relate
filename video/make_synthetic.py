"""TEST ONLY: a synthetic raw capture + fake timing log for testing video/assemble.py
without a screen capture. The clip is a dark terminal-coloured frame with a SYNTHETIC
label, a running clock and a few text lines at the top (so the auto-zoom has something to
measure); the timing log mimics term_runner.py using the estimates of video/timing.py
(typing speed, command run times from the --dry runs, holds from segments.json, MCP waits
shaped like the headless run). Never used for the real video.

  python video/make_synthetic.py [--out D:\\makefun\\relate2026\\video\\test\\capture_synth]
"""
import argparse
import json
import subprocess
from pathlib import Path

import timing

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=r"D:\makefun\relate2026\video\test\capture_synth")
    ap.add_argument("--size", default="1680x1232", help="raw size (120x44 cells of Consolas 28 px)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plan = timing.load_plan()
    t = 1.0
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
    total = t + 1.0
    timing_log = {"cols": 120, "font": {"rows": 44}, "capture_start_epoch": 0, "synthetic": True,
                  "segments": segs, "end": round(t, 3)}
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
          f"fontcolor=0xD4D4D4:x=10:y=40")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color=c=0x161616:size={a.size}:rate=30:duration={total:.3f}", "-vf", vf,
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
                    "raw.mkv"], check=True, cwd=out)
    print(f"synthetic capture {total:.1f} s -> {out}")


if __name__ == "__main__":
    main()
