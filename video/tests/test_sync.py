"""Unit tests for fix 1/2 of the 2026-12-06 dry run: the corrected video timeline
(video/sync.py) and the strict end trim in video/assemble.py. Stdlib only; the one ffmpeg
test is skipped when ffmpeg is not on PATH.

  D:\\makefun\\relate2026\\video\\.venv\\Scripts\\python.exe -m unittest discover -s video\\tests
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

VIDEO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(VIDEO))

import assemble  # noqa: E402
import sync  # noqa: E402


# 2026-12-06 dry run (D:\makefun\relate2026\video\dryrun_20261206_150631, no markers yet):
# timing.json values and the visible changes video/sync.py measured offline in raw.mkv.
DRYRUN_LOG = {"type_start": 1.173, "exec_start": 2.153, "exec_end": 10.425, "hold_end": 13.426}
DRYRUN_VIDEO = {"first_change": 3.633, "exec_start": 4.633, "output": 12.833, "window_closing": 15.9}


def px(rgb, n=64):
    return bytes(rgb) * n


class Sync(unittest.TestCase):
    def test_one_point_is_an_offset(self):
        tl = sync.Timeline.from_points([(1.0, 3.5)], "x")
        self.assertEqual((tl.offset, tl.scale), (2.5, 1.0))
        self.assertEqual(tl.to_video(10.0), 12.5)

    def test_two_points_linear_and_implausible_drift_ignored(self):
        tl = sync.Timeline.from_points([(1.0, 3.0), (101.0, 103.1)], "markers")
        self.assertAlmostEqual(tl.scale, 1.001, places=6)
        self.assertAlmostEqual(tl.to_video(101.0), 103.1, places=3)
        bad = sync.Timeline.from_points([(1.0, 3.0), (11.0, 23.0)], "markers")
        self.assertEqual(bad.scale, 1.0)
        self.assertEqual(bad.to_video(11.0), 13.0)

    def test_map_segments_moves_every_time(self):
        seg = {"id": "s", "start": 1.0, "end": 9.0, "commands": [
            {"type": "x", "type_start": 1.5, "type_end": 2.0, "exec_start": 2.5, "exec_end": 5.0,
             "speedable": [[2.5, 5.0]], "hold_end": 9.0, "exit_code": 0}]}
        m = sync.map_segments([seg], sync.Timeline(2.45))[0]
        c = m["commands"][0]
        self.assertEqual((m["start"], m["end"]), (3.45, 11.45))
        self.assertEqual((c["type_start"], c["exec_end"], c["hold_end"]), (3.95, 7.45, 11.45))
        self.assertEqual(c["speedable"], [[4.95, 7.45]])
        self.assertEqual((c["type"], c["exit_code"]), ("x", 0))
        self.assertEqual(seg["start"], 1.0, "input must not be modified")

    def test_colour_and_change_detection(self):
        grey, mag, cyan = (22, 22, 22), sync.MARKER_START, sync.MARKER_END
        self.assertTrue(sync.is_colour(px((240, 20, 230)), mag))       # after h264 round trip
        self.assertFalse(sync.is_colour(px(grey), mag))
        half = px(mag, 32) + px(grey, 32)
        self.assertFalse(sync.is_colour(half, mag))
        frames = [(0.0, px(grey)), (0.5, px(grey)), (1.0, px(mag)), (1.5, px(grey)),
                  (2.0, px(cyan)), (2.5, px(grey)), (3.0, px(cyan)), (3.5, px(cyan))]
        self.assertEqual(sync.find_marker(frames, mag), 1.0)
        self.assertEqual(sync.find_last_run(frames, cyan, after=1.1), 3.0)
        self.assertIsNone(sync.find_last_run(frames[:2], cyan))
        typed = bytearray(px(grey))
        typed[5] = 200                                                   # one sample: a short prompt
        self.assertEqual(sync.first_change([(0.0, px(grey)), (0.1, px((24, 23, 22))), (0.2, bytes(typed))]), 0.2)

    def test_build_timeline_with_markers(self):
        grey, mag, cyan = (22, 22, 22), sync.MARKER_START, sync.MARKER_END
        frames = [(t / 10, px(grey)) for t in range(0, 28)] + [(2.8, px(mag)), (2.9, px(mag))] + \
                 [(t / 10, px(grey)) for t in range(30, 150)] + [(t / 10, px(cyan)) for t in range(150, 170)]
        tj = {"sync": {"start": 0.35, "end": 12.6}, "end": 12.59,
              "segments": [{"id": "a", "start": 1.0, "end": 12.59, "commands": [{"type_start": 1.4}]}]}
        tl, content_end, notes = sync.build_timeline(tj, frames)
        self.assertEqual(tl.method, "markers")
        self.assertEqual(notes, [])
        self.assertAlmostEqual(tl.to_video(0.35), 2.8, places=3)
        self.assertAlmostEqual(tl.to_video(12.6), 15.0, places=3)
        self.assertEqual(content_end, 15.0)

    def test_fallback_reproduces_the_dryrun_offset(self):
        """Old capture without markers: first visible change (prompt) vs first type_start."""
        tl = sync.Timeline.from_points([(DRYRUN_LOG["type_start"], DRYRUN_VIDEO["first_change"])], "first-change")
        self.assertAlmostEqual(tl.offset, 2.46, places=2)                # report: ~2.45 s
        self.assertLess(abs(tl.to_video(DRYRUN_LOG["exec_start"]) - DRYRUN_VIDEO["exec_start"]), 0.1)
        self.assertLess(abs(tl.to_video(DRYRUN_LOG["exec_end"]) - DRYRUN_VIDEO["output"]), 0.1)
        # the last scripted frame (hold_end) maps to before the window started to close
        self.assertLessEqual(tl.to_video(DRYRUN_LOG["hold_end"]), DRYRUN_VIDEO["window_closing"])
        # uncorrected, subtitles/cuts would have been ~2.4 s early
        self.assertGreater(DRYRUN_VIDEO["output"] - DRYRUN_LOG["exec_end"], 2.3)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not on PATH")
    def test_markers_survive_h264_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            clip = Path(d) / "m.mkv"
            vf = ("drawbox=x=0:y=0:w=iw:h=ih:t=fill:color=0xFF00FF:enable='between(t,1.0,1.6)',"
                  "drawbox=x=0:y=0:w=iw:h=ih:t=fill:color=0x00FFFF:enable='gte(t,4.0)'")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x161616:s=320x180:r=20:d=5",
                            "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
            frames = sync.decode_frames(clip)
            tj = {"sync": {"start": 0.2, "end": 3.2}, "end": 3.19, "segments": []}
            tl, content_end, notes = sync.build_timeline(tj, frames)
            self.assertEqual((tl.method, notes), ("markers", []))
            self.assertAlmostEqual(tl.offset, 0.8, delta=0.06)
            self.assertAlmostEqual(content_end, 4.0, delta=0.06)


class EndTrim(unittest.TestCase):
    """Fix 2: nothing after the last scripted shot (end marker / console close) is used."""
    SEG = {"id": "x", "start": 1.0, "end": 14.0, "commands": [
        {"type_start": 1.4, "type_end": 2.0, "exec_start": 2.6, "exec_end": 8.0,
         "speedable": [[2.6, 8.0]], "hold_end": 14.0}]}

    def test_cut_check(self):
        self.assertEqual(sync.last_cut_check([5.0, 16.0], 16.0), [])
        self.assertEqual(sync.last_cut_check([5.0, 16.2], 16.0), [16.2])
        with self.assertRaises(SystemExit):
            assemble.check_cuts({"a": [(1.0, 5.0, 1.0)], "b": [(10.0, 16.5, 1.0)]}, 16.0)
        assemble.check_cuts({"a": [(1.0, 5.0, 1.0)], "b": [(10.0, 16.0, 1.0)]}, 16.0)

    def test_plan_ends_at_last_hold_on_the_video_timeline(self):
        tl = sync.Timeline(2.45)
        seg = sync.map_segments([self.SEG], tl)[0]
        for target in (3.0, 30.0):                                     # trimmed, and too short (freeze)
            plan, freeze, _, _ = assemble.fit(assemble.pieces(seg), [target])
            last = max(b for _, b, _ in plan)
            self.assertLessEqual(last, seg["commands"][0]["hold_end"] + 1e-9)
            content_end = tl.to_video(14.0 + 0.01)                     # end marker drawn right after
            self.assertEqual(sync.last_cut_check([last], content_end), [])
        # the uncorrected plan would cut 2.45 s too early into the shot
        raw_plan, _, _, _ = assemble.fit(assemble.pieces(self.SEG), [30.0])
        self.assertAlmostEqual(max(b for _, b, _ in plan) - max(b for _, b, _ in raw_plan), 2.45, places=3)

    def test_source_window_never_reads_past_limit(self):
        self.assertAlmostEqual(assemble.source_window(3.0, 10.0, 20.0), 7.1)
        self.assertAlmostEqual(assemble.source_window(3.0, 10.0, 10.05), 7.05)


if __name__ == "__main__":
    unittest.main()
