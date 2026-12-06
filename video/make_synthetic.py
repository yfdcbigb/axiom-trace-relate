"""TEST ONLY: a synthetic raw capture + fake timing log for testing video/assemble.py
without a screen capture. The clip is an ffmpeg test pattern labelled SYNTHETIC; the
timing log mimics term_runner.py (typing at 30 chars/s, the command times measured in a
--dry run, holds from segments.json, MCP waits shaped like the 18.9 s headless run).
Never used for the real video.

  python video/make_synthetic.py [--out D:\\makefun\\relate2026\\video\\test\\capture_synth]
"""
import argparse
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXEC = {"store": [5.25], "search": [6.24], "why": [4.62], "mcp": [28.0], "web": [5.9],
        "alt": [4.95, 6.86], "verify": [4.02]}       # seconds, from the --dry run (mcp: estimate)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=r"D:\makefun\relate2026\video\test\capture_synth")
    ap.add_argument("--size", default="1680x924")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads((HERE / "segments.json").read_text(encoding="utf-8"))
    t = 1.0
    segs = []
    for seg in plan["segments"]:
        s = {"id": seg["id"], "start": round(t, 3), "commands": []}
        t += 0.5
        for i, cmd in enumerate(seg["commands"]):
            c = {"type": cmd["type"], "type_start": round(t, 3)}
            t += len(cmd["type"]) / 30.0
            c["type_end"] = round(t, 3)
            t += 0.6
            c["exec_start"] = round(t, 3)
            dur = EXEC[seg["id"]][i]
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
        if seg.get("caption"):
            t += 3.0
        s["end"] = round(t, 3)
        segs.append(s)
    total = t + 1.0
    timing = {"cols": 120, "capture_start_epoch": 0, "synthetic": True, "segments": segs, "end": round(t, 3)}
    (out / "timing.json").write_text(json.dumps(timing, indent=1), encoding="utf-8")
    (out / "mcp_events.json").write_text(json.dumps({"mode": "synthetic-test", "synthetic": True,
                                                     "result": "success", "tool_errors": 0}), encoding="utf-8")
    font = "C\\:/Windows/Fonts/consola.ttf"
    vf = (f"drawtext=fontfile='{font}':text='SYNTHETIC TEST CLIP  t=%{{pts\\:hms}}':fontsize=48:"
          f"fontcolor=white:box=1:boxcolor=black@0.6:x=40:y=40")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc2=size={a.size}:rate=30:duration={total:.3f}", "-vf", vf,
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
                    str(out / "raw.mkv")], check=True)
    print(f"synthetic capture {total:.1f} s -> {out}")


if __name__ == "__main__":
    main()
