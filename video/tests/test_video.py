"""Unit tests for the demo-video pipeline (stdlib only, no ffmpeg, no capture).

  D:\\makefun\\relate2026\\video\\.venv\\Scripts\\python.exe -m unittest discover -s video\\tests
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

VIDEO = Path(__file__).resolve().parent.parent
REPO = VIDEO.parent
sys.path.insert(0, str(VIDEO))

import assemble  # noqa: E402
import make_srt  # noqa: E402
import sync  # noqa: E402
import term_runner  # noqa: E402
import timing  # noqa: E402

PLAN = timing.load_plan()

# Every number shown in a subtitle or on a card -> (file, exact text that must be in it).
VERIFIED = {
    "48,591": [("README.md", "48,591 `:Theorem`"), ("validation/report.md", "500/500")],
    "126": [("README.md", "126 `:Axiom`")],
    "e8e6354": [("README.md", "e8e63547")],
    "4": [("README.md", "`zorn → numth3 → cardeqv → axac3 → ax-ac2` (4 hops)")],
    "22": [("README.md", "in-graph: 22 axioms"), ("README.md", "stored: 22 (match)")],
    "339": [("README.md", "339 theorems depend on it")],
    "10": [("eval/results.md", "(10 constraint questions)"), ("eval/results.md", "recall@10")],
    "29/100": [("eval/results.md", "| vector | 29/100 | 0/100 |"), ("README.md", "29/100")],
    "0/100": [("eval/results.md", "| vector | 29/100 | 0/100 |")],
    "500": [("README.md", "stratified 500"), ("validation/report.md", "ax-* equal: **500/500**")],
    "57%": [("eval/results.md", "| vector | 20% | 40% | 57% |"), ("README.md", "57% recall@10")],
    "47%": [("eval/results.md", "| hybrid (native COMBINE) | 20% | 40% | 47% |")],
    "30": [("eval/results.md", "30 AI-written questions")],
}

# V2 (video/segments-v2.json): the same rule, plus the numbers of the new shots.
PLAN_V2 = timing.load_plan("v2")
VERIFIED_V2 = dict(VERIFIED, **{
    "48,591": VERIFIED["48,591"] + [("README.md", "48,591/48,591;\n  `axiomtrace verify --store` re-checks it"),
                                    ("README.md", "ax-* sets: 48,591/48,591 theorems identical")],
    "1,886": [("README.md", "checked **1,886 such"), ("eval/claims-audit.md", "| **claims extracted** (one per axiom) | **1,886** |")],
    "1,740": [("README.md", "1,716 of the 1,740 it could audit agree"), ("eval/claims-audit.md", "| **audited** | **1,740** |")],
    "1,716": [("README.md", "1,716 of the 1,740 it could audit agree"), ("eval/claims-audit.md", "**1,716** (98.6%)")],
    "24": [("README.md", "**24 disagree**"), ("eval/claims-audit.md", "inconsistent | **24**")],
})
EXPLORER_URL = "yfdcbigb.github.io/axiom-trace-relate/explorer/"


def shown_texts(plan=None):
    for s in (plan or PLAN)["segments"]:
        yield s["id"], s["subtitle"]
        for text, _role in s.get("lines", []):
            yield s["id"], text


def numbers(text):
    """Number tokens of a shown text; tokens with letters (labels such as zorn2, ax-ac2,
    recall@10, set.mm) are skipped, except the commit id."""
    out = []
    for tok in text.split():
        tok = tok.strip(".,;:()'\"")
        if tok == "e8e6354":
            out.append(tok)
        elif any(ch.isdigit() for ch in tok) and not any(ch.isalpha() for ch in tok):
            out.append(tok)
    return out


class TimingRule(unittest.TestCase):
    def test_reading_hold_formula(self):
        self.assertEqual(timing.reading_hold("one two three four five"), round(5 / 2.5 + 0.6, 3))
        self.assertEqual(timing.reading_hold("ok"), timing.MIN_HOLD)
        self.assertEqual(timing.reading_hold(""), timing.MIN_HOLD)
        text = " ".join(["w"] * 20)
        self.assertAlmostEqual(timing.reading_hold(text), 20 / timing.WPS + timing.READ_PAD)

    def test_card_length(self):
        self.assertEqual(timing.card_length("short"), timing.CARD_MIN + timing.CARD_FADE)
        long = " ".join(["w"] * 25)
        self.assertAlmostEqual(timing.card_length(long), timing.reading_hold(long) + timing.CARD_FADE)

    def test_shortened(self):
        self.assertAlmostEqual(timing.shortened(8.0, 8.0), 8.0 / timing.SPEED)
        self.assertAlmostEqual(timing.shortened(10.0, 4.0), 6.0 + 4.0 / timing.SPEED)

    def test_hold_targets(self):
        seg = {"commands": [{}, {}], "subtitle": "a b c d e f g h i j"}
        self.assertEqual(timing.hold_targets(seg), [timing.BETWEEN_HOLD, timing.reading_hold(seg["subtitle"])])

    def test_plan_total_within_two_minutes(self):
        _, total = timing.estimate(PLAN)
        self.assertLessEqual(total, timing.TARGET_MAX)
        self.assertGreaterEqual(total, timing.TARGET_MIN)
        self.assertLess(timing.TARGET_MAX + 4, timing.HARD_MAX)   # margin for slower live runs

    def test_capture_holds_cover_reading_time(self):
        for s in PLAN["segments"]:
            if s.get("kind") == "card":
                continue
            for c, tgt in zip(s["commands"], timing.hold_targets(s)):
                self.assertGreaterEqual(c["hold"], tgt + 0.5, f"{s['id']}: capture hold < reading hold + margin")


class Plan(unittest.TestCase):
    def test_every_segment_has_subtitle_and_estimate(self):
        ids = [s["id"] for s in PLAN["segments"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual((ids[0], ids[-1]), ("title", "end"))
        for s in PLAN["segments"]:
            self.assertTrue(s.get("subtitle"), s["id"])
            if s.get("kind") != "card":
                self.assertIn(s["id"], timing.EST_EXEC)
                self.assertEqual(len(timing.EST_EXEC[s["id"]]), len(s["commands"]))

    def test_required_shots(self):
        typed = [c["type"] for s in PLAN["segments"] for c in s.get("commands", [])]
        self.assertIn("axiomtrace axioms zorn", typed)
        self.assertTrue(any(t.startswith("axiomtrace impact ax-ac2") for t in typed))
        self.assertIn("axiomtrace constraint-demo", typed)
        self.assertTrue(any("mcp_viewer.py --live" in t for t in typed))
        self.assertFalse(any("--in-graph" in t for t in typed), "the 45 s full in-graph verify is not shown")
        img = [s["image"] for s in PLAN["segments"] if s.get("image")]
        self.assertEqual(img, ["docs/img/zorn-ax-ac2-chain.png"])
        self.assertTrue((REPO / img[0]).exists())

    def test_commands_match_demo_commands(self):
        demo = (REPO / "docs" / "demo-commands.txt").read_text(encoding="utf-8")
        for s in PLAN["segments"]:
            for c in s.get("commands", []):
                self.assertIn(c["type"], demo, f"{s['id']}: not in docs/demo-commands.txt")

    def test_no_audio_left(self):
        self.assertFalse((VIDEO / "make_voice.py").exists())
        self.assertFalse((VIDEO / "voiceover.json").exists())
        req = (VIDEO / "requirements.txt").read_text(encoding="utf-8").lower().splitlines()
        self.assertFalse([l for l in req if l.strip() and not l.startswith("#")], "video venv needs no packages")
        for f in ("assemble.py", "record_all.ps1"):
            src = (VIDEO / f).read_text(encoding="utf-8")
            for word in ("make_voice", "voice_timing", "mix_audio", "-c:a", "Revoice", "amix"):
                self.assertNotIn(word, src, f"{f} still mentions {word}")


class Numbers(unittest.TestCase):
    def test_every_number_is_verified(self):
        for sid, text in shown_texts():
            for tok in numbers(text):
                self.assertIn(tok, VERIFIED, f"{sid}: number '{tok}' in '{text}' has no source")

    def test_sources_contain_the_numbers(self):
        cache = {}
        for tok, refs in VERIFIED.items():
            for f, needle in refs:
                txt = cache.setdefault(f, (REPO / f).read_text(encoding="utf-8"))
                self.assertIn(needle, txt, f"{tok}: '{needle}' not found in {f}")


class Subtitles(unittest.TestCase):
    def test_cue_shape(self):
        for sid, text in ((s["id"], s["subtitle"]) for s in PLAN["segments"]):
            cues = make_srt.split_cues(text)
            self.assertTrue(cues, sid)
            for lines in cues:
                self.assertLessEqual(len(lines), make_srt.MAX_LINES, sid)
                for line in lines:
                    self.assertLessEqual(len(line), make_srt.MAX_CHARS, f"{sid}: {line!r}")
            self.assertEqual(" ".join(" ".join(c) for c in cues).split(), text.split(), sid)

    def test_no_break_inside_claude_code(self):
        for s in PLAN["segments"]:
            for lines in make_srt.split_cues(s["subtitle"]):
                for line in lines:
                    self.assertFalse(line.endswith("Claude"), line)

    def test_each_cue_gets_its_reading_time(self):
        rows, _ = timing.estimate(PLAN)
        by_id = {s["id"]: s for s in PLAN["segments"]}
        t = 0.0
        for r in rows:
            cues = make_srt.segment_cues(by_id[r["id"]]["subtitle"], t, t + r["total"])
            for c in cues:
                n = len(" ".join(c["lines"]).split())
                self.assertGreaterEqual(c["end"] - c["start"] + 0.05, n / timing.WPS, (r["id"], c))
            self.assertGreaterEqual(cues[0]["start"], t)
            self.assertLessEqual(cues[-1]["end"], t + r["total"])
            t += r["total"]

    def test_style_and_band(self):
        self.assertTrue(34 <= make_srt.FONT_PX <= 40)
        self.assertLess(assemble.BOX_Y + assemble.BOX_H, make_srt.BAND_TOP, "footage would reach the subtitle band")

    def test_formats(self):
        self.assertEqual(make_srt.fmt_srt(61.5), "00:01:01,500")
        self.assertEqual(make_srt.fmt_ass(61.5), "0:01:01.50")


class Fit(unittest.TestCase):
    SEG = {"start": 0.0, "end": 30.0, "commands": [
        {"type_start": 0.5, "type_end": 2.0, "exec_start": 2.6, "exec_end": 10.6,
         "speedable": [[2.6, 10.6]], "hold_end": 20.6}]}

    def test_hold_trimmed_and_waits_sped_up(self):
        plan, freeze, length, _ = assemble.fit(assemble.pieces(self.SEG), [5.0])
        self.assertEqual(freeze, 0.0)
        self.assertAlmostEqual(length, 2.6 + 8.0 / timing.SPEED + 5.0, places=3)

    def test_short_hold_becomes_freeze(self):
        plan, freeze, length, _ = assemble.fit(assemble.pieces(self.SEG), [13.0])
        self.assertAlmostEqual(freeze, 3.0, places=3)
        self.assertAlmostEqual(length, 2.6 + 8.0 / timing.SPEED + 13.0, places=3)

    def test_zoom_never_cuts_content(self):
        sc, crop_h = assemble.zoom_geometry(1680, 1232, 400, 44)
        self.assertGreaterEqual(crop_h, 400)
        self.assertLessEqual(1680 * sc, assemble.BOX_W + 1)
        sc, crop_h = assemble.zoom_geometry(1680, 1232, 1232, 44)
        self.assertEqual(crop_h, 1232)
        self.assertLessEqual(1232 * sc, assemble.BOX_H + 1)


class Runner(unittest.TestCase):
    def test_video_scripts_resolve_to_this_checkout(self):
        argv = term_runner.to_argv("python video/mcp_viewer.py --live")
        self.assertEqual(Path(argv[1]), VIDEO / "mcp_viewer.py")
        self.assertEqual(argv[2:], ["--live"])

    def test_cards_are_not_run(self):
        src = (VIDEO / "term_runner.py").read_text(encoding="utf-8")
        self.assertIn('seg.get("kind") != "card"', src)


class PlanV2(unittest.TestCase):
    """video/segments-v2.json (docs/video-script-v2.md): same rules as V1, new shots, V1 untouched."""
    TYPED = [c["type"] for s in PLAN_V2["segments"] for c in s.get("commands", [])]

    def test_plan_names_and_defaults(self):
        self.assertEqual(timing.plan_path(None), VIDEO / "segments.json")
        self.assertEqual(timing.plan_path("v1"), VIDEO / "segments.json")
        self.assertEqual(timing.plan_path("v2"), VIDEO / "segments-v2.json")
        for name in ("v1", "v2"):
            self.assertEqual(term_runner.plan_file(name), timing.plan_path(name))
        self.assertEqual(term_runner.parse([]).plan, str(VIDEO / "segments.json"))       # runner default = V1
        self.assertEqual(timing.OUTPUT_NAMES["v1"], "axiom-trace-demo.mp4")             # V1 output name unchanged
        ps = (VIDEO / "record_all.ps1").read_text(encoding="utf-8")
        self.assertIn('[ValidateSet("v1", "v2")] [string]$Plan = "v1"', ps)
        self.assertIn('"v1" = "segments.json"; "v2" = "segments-v2.json"', ps)
        self.assertIn('"v1" = "axiom-trace-demo.mp4"; "v2" = "axiom-trace-demo-v2.mp4"', ps)
        self.assertIn("--plan '$PlanFile'", ps)
        self.assertIn("--plan $Plan --output (Join-Path $Out $OutName)", ps)
        src = (VIDEO / "assemble.py").read_text(encoding="utf-8")
        self.assertIn('ap.add_argument("--plan", default="v1"', src)

    def test_total_within_limits(self):
        _, total = timing.estimate(PLAN_V2)
        self.assertLessEqual(total, 116.0)                  # aim: <= 1:56 planned
        self.assertLessEqual(total, timing.TARGET_MAX)      # assemble.py speeds waits up above this
        self.assertGreaterEqual(total, timing.TARGET_MIN)

    def test_segments_and_estimates(self):
        ids = [s["id"] for s in PLAN_V2["segments"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual((ids[0], ids[-1]), ("title", "end"))
        for s in PLAN_V2["segments"]:
            self.assertTrue(s.get("subtitle"), s["id"])
            if s.get("kind") == "card":
                self.assertTrue(s.get("lines") or s.get("image"), s["id"])
                for _text, role in s.get("lines", []):
                    self.assertIn(role, assemble.CARD_STYLE, s["id"])
            else:
                self.assertIn(s["id"], timing.EST_EXEC)
                self.assertEqual(len(timing.EST_EXEC[s["id"]]), len(s["commands"]))
                for c, tgt in zip(s["commands"], timing.hold_targets(s)):
                    self.assertGreaterEqual(c["hold"], tgt + 0.5, f"{s['id']}: capture hold < reading hold + margin")

    def test_shots(self):
        for keep in ("axiomtrace axioms zorn", "axiomtrace why zorn ax-ac2", "axiomtrace constraint-demo",
                     "python video/mcp_viewer.py --live", "axiomtrace verify --store", "axiomtrace audit-claims --limit 2"):
            self.assertIn(keep, self.TYPED)
        self.assertTrue(any(t.startswith("relate --read-only --database data/axiomtrace") for t in self.TYPED))
        self.assertTrue(any(t.startswith("axiomtrace search \"Zorn's lemma") for t in self.TYPED))
        self.assertTrue(any(t.startswith("axiomtrace impact ax-ac2") for t in self.TYPED))
        self.assertFalse(any("--stratified" in t or "--in-graph" in t for t in self.TYPED), "V2 needs no build/")
        img = [s["image"] for s in PLAN_V2["segments"] if s.get("image")]
        self.assertEqual(img, ["docs/img/explorer-zorn-vs-zorng.png", "docs/img/explorer-impact-ax-ac2.png"])
        for i in img:
            self.assertTrue((REPO / i).exists(), i)

    def test_v1_untouched(self):
        typed = [c["type"] for s in PLAN["segments"] for c in s.get("commands", [])]
        self.assertIn("axiomtrace verify --stratified --no-checks --skip-graph", typed)   # what the uploaded V1 shows
        self.assertEqual([s["id"] for s in PLAN["segments"]],
                         ["title", "store", "search", "why", "chain", "closure", "impact", "mcp", "filter", "verify", "end"])
        self.assertEqual(round(timing.estimate(PLAN)[1], 1), 113.2)

    def test_end_card(self):
        end = " | ".join(t for t, _ in PLAN_V2["segments"][-1]["lines"])
        for needle in ("github.com/yfdcbigb/axiom-trace-relate", EXPLORER_URL, "No API key needed",
                       "recall@10 57%", "hybrid 47%", "(30 questions, trend only)"):
            self.assertIn(needle, end)
        self.assertIn("https://" + EXPLORER_URL, (REPO / "README.md").read_text(encoding="utf-8"))

    def test_honest_audit_subtitle(self):
        sub = next(s["subtitle"] for s in PLAN_V2["segments"] if s["id"] == "audit")
        self.assertIn("AI-classified", sub)
        self.assertIn("not human-reviewed", sub)

    def test_demo_commands_v2_in_order(self):
        lines = [l.strip() for l in (REPO / "docs" / "demo-commands-v2.txt").read_text(encoding="utf-8").splitlines()]
        live = [l for l in lines if l and not l.startswith("#")]
        self.assertEqual(live, PLAN_V2["warmup"] + self.TYPED)

    def test_video_script_v2_matches_plan(self):
        doc = (REPO / "docs" / "video-script-v2.md").read_text(encoding="utf-8")
        for s in PLAN_V2["segments"]:
            self.assertIn(s["subtitle"], doc, s["id"])
            for c in s.get("commands", []):
                self.assertIn(c["type"], doc, s["id"])
        _, total = timing.estimate(PLAN_V2)
        m, sec = divmod(total, 60)
        self.assertIn(f"{total:.1f} s ({int(m)}:{sec:04.1f})", doc)
        self.assertIn("record_all.ps1 -Plan v2 -Assemble", doc)

    def test_every_number_is_verified(self):
        for sid, text in shown_texts(PLAN_V2):
            for tok in numbers(text):
                self.assertIn(tok, VERIFIED_V2, f"v2 {sid}: number '{tok}' in '{text}' has no source")

    def test_sources_contain_the_numbers(self):
        cache = {}
        for tok, refs in VERIFIED_V2.items():
            for f, needle in refs:
                txt = cache.setdefault(f, (REPO / f).read_text(encoding="utf-8"))
                self.assertIn(needle, txt, f"{tok}: '{needle}' not found in {f}")

    def test_cues(self):
        rows, _ = timing.estimate(PLAN_V2)
        by_id = {s["id"]: s for s in PLAN_V2["segments"]}
        t = 0.0
        for r in rows:
            text = by_id[r["id"]]["subtitle"]
            cues = make_srt.split_cues(text)
            for lines in cues:
                self.assertLessEqual(len(lines), make_srt.MAX_LINES, r["id"])
                for line in lines:
                    self.assertLessEqual(len(line), make_srt.MAX_CHARS, f"{r['id']}: {line!r}")
                    self.assertFalse(line.endswith("Claude"), line)
            self.assertEqual(" ".join(" ".join(c) for c in cues).split(), text.split(), r["id"])
            for c in make_srt.segment_cues(text, t, t + r["total"]):
                self.assertGreaterEqual(c["end"] - c["start"] + 0.05, len(" ".join(c["lines"]).split()) / timing.WPS,
                                        (r["id"], c))
            t += r["total"]

    def test_runner_dry_v2(self):
        """--dry --no-exec: types nothing real, runs nothing, never starts Claude Code."""
        r = subprocess.run([sys.executable, str(VIDEO / "term_runner.py"), "--dry", "--no-exec", "--plan", "v2",
                            "--skip-warmup", "--hold", "0"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = json.loads(r.stdout.split("--- timing log ---", 1)[1])
        self.assertEqual([s["id"] for s in log["segments"]],
                         [s["id"] for s in PLAN_V2["segments"] if s.get("kind") != "card"])


class CaptureEnd(unittest.TestCase):
    """Fix 2, capture side: ffmpeg stops before the console window may close."""
    def test_capture_stops_ffmpeg_before_the_window_may_close(self):
        ps = (VIDEO / "record_all.ps1").read_text(encoding="utf-8")
        i_q = ps.index('$ffProc.StandardInput.Write("q")')
        i_wait = ps.index("$ffProc.WaitForExit(20000)")
        i_stop = ps.index('Write-Utf8NoBom "$Cap\\ffmpeg.stopped"')
        self.assertLess(i_q, i_wait)
        self.assertLess(i_wait, i_stop)
        self.assertIn("--stop-file '$Cap\\ffmpeg.stopped'", ps)
        self.assertIn("while (-not (Test-Path '$Cap\\ffmpeg.stopped')", ps)   # launcher waits too
        src = (VIDEO / "term_runner.py").read_text(encoding="utf-8")
        main = src[src.index("    def main(self):"):]
        self.assertLess(main.index('"runner.done"'), main.index("self.wait_stop()"))
        self.assertLess(main.index("sync[\"end\"] = self.marker(MARKER_END)"), main.index('"runner.done"'))

    def test_runner_logs_both_markers(self):
        r = subprocess.run([sys.executable, str(VIDEO / "term_runner.py"), "--dry", "--no-exec",
                            "--single", "axiomtrace stats", "--hold", "0"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = json.loads(r.stdout.split("--- timing log ---", 1)[1])
        self.assertIn("start", log["sync"])
        self.assertGreaterEqual(log["sync"]["end"], log["end"])
        self.assertEqual(tuple(log["sync"]["start_rgb"]), sync.MARKER_START)
        self.assertEqual(tuple(log["sync"]["end_rgb"]), sync.MARKER_END)
        self.assertEqual((term_runner.MARKER_START, term_runner.MARKER_END), (sync.MARKER_START, sync.MARKER_END))


class FontFit(unittest.TestCase):
    """Fix 3: 120 x 44 cells on 2560x1440 at 125 % (DPI 120)."""
    USABLE = 1390 - 47      # work area height - caption - 2 * (frame + padded border), queried on this PC

    def test_dryrun_reproduced(self):
        # 28 px at DPI 120 -> 36 px rows (measured) -> 37 rows fit (GetLargestConsoleWindowSize said 37)
        self.assertEqual(term_runner.cell_estimate(28, 120), (16, 36))
        self.assertEqual(self.USABLE // 36, 37)

    def test_auto_font_px_for_this_screen(self):
        self.assertEqual(term_runner.auto_font_px(self.USABLE, 44, 120), 24)
        self.assertEqual(term_runner.auto_font_px(self.USABLE, 44, 120, extra=1), 23)   # if rows are 1 px taller
        self.assertLessEqual(44 * 30, self.USABLE)                                     # 24 px with 30 px rows fits
        self.assertGreater(44 * term_runner.cell_estimate(24, 120)[1], self.USABLE)    # ... 31 px rows would not
        self.assertLessEqual(44 * term_runner.cell_estimate(23, 120)[1], self.USABLE)  # 23 px fits either way
        for px in (24, 23):
            self.assertLessEqual(120 * term_runner.cell_estimate(px, 120)[0], 2560, "120 columns must fit")
        self.assertEqual(term_runner.auto_font_px(1400, 44, 96), 28)                   # 100 %: unchanged

    def test_runner_steps_down_and_ps_uses_its_final_px(self):
        src = (VIDEO / "term_runner.py").read_text(encoding="utf-8")
        self.assertIn("px -= 1", src)
        ps = (VIDEO / "record_all.ps1").read_text(encoding="utf-8")
        self.assertIn("--print-auto-font-px $usableH $Rows $dpi", ps)
        self.assertIn("$FontPx = [int]$font.requested.font_px", ps)
        self.assertIn("[int]$FontPx = 0,", ps)


if __name__ == "__main__":
    unittest.main()
