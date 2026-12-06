"""Map the runner's timing log onto the real timestamps of the raw capture.

Why: timing.json logs every event relative to `capture_start_epoch`, which record_all.ps1
estimates from ffmpeg's `-progress` out_time. The 2026-12-06 dry run showed that this
estimate lags: every event appeared ~2.45 s later in raw.mkv than timing.json said
(ffmpeg start-up + encoder latency). So assemble.py no longer trusts that epoch alone.

Sync markers (drawn by term_runner.py, logged in timing.json["sync"]):
  start: right after the go signal the whole console is filled with MARKER_START (magenta)
         for ~0.6 s; its log time is sync.start.
  end:   after the last scripted shot the console is filled with MARKER_END (cyan) and stays
         so until record_all.ps1 has stopped ffmpeg; its log time is sync.end.
assemble.py decodes the raw capture at a tiny size, finds the first frame of each marker
and builds a Timeline: video_t = offset + scale * log_t (scale = 1 unless both markers are
found and the drift is plausible). Fallback for captures without markers (the old dry run):
the first visible change of the blank console is matched to the first `type_start`.

  python video/sync.py --capture D:\\makefun\\relate2026\\video\\dryrun_<stamp>   # offline check
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

MARKER_START = (255, 0, 255)
MARKER_END = (0, 255, 255)
MARKER_TOL = 70           # per channel, after h264/yuv420p round trip
MARKER_FRACTION = 0.85    # share of sampled pixels that must have the marker colour
CHANGE_THRESHOLD = 12     # largest per-sample difference (0..255) that counts as a visible change
MAX_DRIFT = 0.02          # |scale - 1| above this is not believed; offset-only then
SAMPLE_W, SAMPLE_H = 64, 36   # one sample ~ 30x37 physical px: a typed prompt still shows


# ---------------------------------------------------------------- pure functions (tested)
class Timeline:
    """video_t = offset + scale * log_t (log_t = seconds after capture_start_epoch)."""

    def __init__(self, offset, scale=1.0, method="none", points=()):
        self.offset, self.scale, self.method, self.points = float(offset), float(scale), method, list(points)

    @classmethod
    def from_points(cls, points, method):
        """points: [(log_t, video_t)], one or two. Two points -> linear map, unless the drift
        is implausible (then offset of the first point only)."""
        if not points:
            raise ValueError("no sync points")
        (l0, v0) = points[0]
        if len(points) >= 2:
            (l1, v1) = points[-1]
            if l1 - l0 > 5.0:
                scale = (v1 - v0) / (l1 - l0)
                if abs(scale - 1.0) <= MAX_DRIFT:
                    return cls(v0 - scale * l0, scale, method, points)
        return cls(v0 - l0, 1.0, method, points[:1])

    def to_video(self, t):
        return round(self.offset + self.scale * t, 3)

    def as_dict(self):
        return {"method": self.method, "offset": round(self.offset, 3), "scale": round(self.scale, 6),
                "points": [[round(a, 3), round(b, 3)] for a, b in self.points]}


TIME_KEYS = ("start", "end", "type_start", "type_end", "exec_start", "exec_end", "hold_end")


def map_segments(segments, tl):
    """Copy of timing.json segments with every time moved onto the video timeline."""
    out = []
    for s in segments:
        s2 = {k: (tl.to_video(v) if k in TIME_KEYS and isinstance(v, (int, float)) else v) for k, v in s.items()}
        cmds = []
        for c in s.get("commands", []):
            c2 = {k: (tl.to_video(v) if k in TIME_KEYS and isinstance(v, (int, float)) else v) for k, v in c.items()}
            if "speedable" in c:
                c2["speedable"] = [[tl.to_video(a), tl.to_video(b)] for a, b in c["speedable"]]
            cmds.append(c2)
        s2["commands"] = cmds
        out.append(s2)
    return out


def is_colour(pixels, rgb, tol=MARKER_TOL, fraction=MARKER_FRACTION):
    """pixels: bytes of rgb24 samples. True if >= fraction of them are within tol of rgb."""
    n = len(pixels) // 3
    if not n:
        return False
    hit = 0
    for i in range(n):
        r, g, b = pixels[3 * i], pixels[3 * i + 1], pixels[3 * i + 2]
        if abs(r - rgb[0]) <= tol and abs(g - rgb[1]) <= tol and abs(b - rgb[2]) <= tol:
            hit += 1
    return hit >= fraction * n


def diff(a, b):
    """Largest per-sample channel difference: one short typed line changes only a few
    samples, so the mean would hide it; h264 noise on a static console stays far below."""
    n = min(len(a), len(b))
    return max((abs(a[i] - b[i]) for i in range(n)), default=0)


def find_marker(frames, rgb, after=0.0):
    """frames: [(video_t, pixels)]. First time >= after whose frame shows the marker colour."""
    for t, px in frames:
        if t >= after and is_colour(px, rgb):
            return t
    return None


def find_last_run(frames, rgb, after=0.0):
    """Start of the LAST contiguous run of marker frames (the end marker stays on screen
    until ffmpeg stops), scanning from the back; None if the marker is not there."""
    i = len(frames) - 1
    while i >= 0 and frames[i][0] >= after and not is_colour(frames[i][1], rgb):
        i -= 1
    if i < 0 or frames[i][0] < after:
        return None
    while i > 0 and frames[i - 1][0] >= after and is_colour(frames[i - 1][1], rgb):
        i -= 1
    return frames[i][0]


def first_change(frames, threshold=CHANGE_THRESHOLD):
    """First time whose frame differs visibly from the first frame (blank console)."""
    if not frames:
        return None
    ref = frames[0][1]
    for t, px in frames[1:]:
        if diff(px, ref) >= threshold:
            return t
    return None


def changes(frames, threshold=CHANGE_THRESHOLD):
    """Times where a frame differs visibly from the previous one (scene-change list)."""
    return [t for (_, a), (t, b) in zip(frames, frames[1:]) if diff(a, b) >= threshold]


def last_cut_check(cut_ends, content_end):
    """Fix 2 guard: no source frame after content_end (start of the end marker / console
    close, video time) may be used. Returns the list of offending cut ends (empty = ok)."""
    return [round(b, 3) for b in cut_ends if b > content_end + 1e-6]


def build_timeline(tj, frames):
    """timing.json dict + decoded frames -> (Timeline, content_end_video_t, notes)."""
    notes = []
    sync = tj.get("sync") or {}
    points = []
    t_start = None
    if "start" in sync:
        t_start = find_marker(frames, tuple(sync.get("start_rgb", MARKER_START)))
        if t_start is None:
            notes.append("start marker not found in the raw capture")
        else:
            points.append((float(sync["start"]), t_start))
    t_end = None
    if "end" in sync:
        t_end = find_last_run(frames, tuple(sync.get("end_rgb", MARKER_END)), after=(t_start or 0.0) + 1.0)
        if t_end is None:
            notes.append("end marker not found in the raw capture")
        else:
            points.append((float(sync["end"]), t_end))
    if points:
        method = "markers" if len(points) == 2 else ("start-marker" if t_start is not None else "end-marker")
        tl = Timeline.from_points(points, method)
    else:
        first_type = next((c["type_start"] for s in tj.get("segments", []) for c in s.get("commands", [])
                           if "type_start" in c), None)
        ch = first_change(frames)
        if first_type is None or ch is None:
            raise SystemExit("cannot sync the raw capture: no markers and no visible first change")
        tl = Timeline.from_points([(float(first_type), ch)], "first-change")
        notes.append("no sync markers: offset from the first visible change (prompt) vs the first type_start")
    # where scripted content ends on screen: the end marker if seen, else the mapped log end
    log_end = tj.get("end") or max((s["end"] for s in tj.get("segments", [])), default=0.0)
    content_end = t_end if t_end is not None else tl.to_video(float(log_end))
    return tl, content_end, notes


# ---------------------------------------------------------------- ffmpeg (decode)
def decode_frames(raw, start=0.0, duration=None):
    """[(video_t, rgb24 bytes)] at SAMPLE_W x SAMPLE_H, every frame (VFR passthrough).
    video_t is relative to the file's start_time, i.e. the time base of `ffmpeg -ss`."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.3f}"]
    if duration:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-copyts", "-i", str(raw), "-vf", f"scale={SAMPLE_W}:{SAMPLE_H}:flags=area,showinfo",
            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise SystemExit("ffmpeg decode failed: " + r.stderr.decode("utf-8", "replace")[-800:])
    times = [float(x) for x in re.findall(rb"pts_time:\s*([-0-9.]+)", r.stderr)]
    size = SAMPLE_W * SAMPLE_H * 3
    data = r.stdout
    st = start_time(raw)
    n = min(len(times), len(data) // size)
    return [(round(times[i] - st, 4), data[i * size:(i + 1) * size]) for i in range(n)]


def start_time(raw):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=start_time", "-of",
                        "default=nw=1:nk=1", str(raw)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def sync_capture(capture, raw=None):
    capture = Path(capture)
    raw = Path(raw) if raw else capture / "raw.mkv"
    tj = json.loads((capture / "timing.json").read_text(encoding="utf-8"))
    frames = decode_frames(raw)
    tl, content_end, notes = build_timeline(tj, frames)
    return tj, frames, tl, content_end, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--capture", required=True)
    ap.add_argument("--raw")
    a = ap.parse_args()
    tj, frames, tl, content_end, notes = sync_capture(a.capture, a.raw)
    print(f"frames decoded: {len(frames)}  (video {frames[0][0]:.3f} .. {frames[-1][0]:.3f} s)")
    print("timeline:", json.dumps(tl.as_dict()))
    for n in notes:
        print("note:", n)
    print(f"scripted content ends at video t = {content_end:.3f} s")
    ch = changes(frames)
    print("visible changes (video t):", ", ".join(f"{t:.2f}" for t in ch[:12]), "..." if len(ch) > 12 else "")
    for s in tj["segments"]:
        for c in s["commands"]:
            for k in ("type_start", "type_end", "exec_end", "hold_end"):
                if k in c:
                    print(f"  {s['id']:8s} {k:10s} log {c[k]:7.3f} -> video {tl.to_video(c[k]):7.3f}")


if __name__ == "__main__":
    main()
