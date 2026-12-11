# Demo-video pipeline

Scripts that record and assemble the ~1:53 demo video (`docs/video-script.md`) from
**genuine terminal footage**: the commands of `docs/demo-commands.txt` run live against
the Relate store, plus a real headless Claude Code session calling the real MCP tools.
**Subtitles only:** no voiceover, no TTS, no music; the mp4 has no audio stream.
Everything generated goes to `D:\makefun\relate2026\video\` (outside the repository;
`.gitignore` also catches a misdirected `--out`).

| File | Role |
|---|---|
| `record_all.ps1` | the one command: preflight, styled console window, ffmpeg capture, cleanup, optional assembly |
| `segments.json` | the whole plan in order: terminal shots (commands typed exactly as on screen, capture holds), cards, one subtitle per segment |
| `timing.py` | **the timing rule** (constants + functions; `python video/timing.py` prints the per-segment estimate) |
| `term_runner.py` | scripted terminal inside the capture window: font fit, sync markers, types, runs live, logs timing |
| `sync.py` | maps `timing.json` onto the real timestamps of `raw.mkv` (sync markers; fallback: first visible change) |
| `mcp_viewer.py` | MCP shot: temporary `.mcp.json`, real `claude -p ... --output-format stream-json`, live rendering |
| `make_srt.py` | subtitle cues (≤ 2 lines × 40 chars), ASS style, `.srt` |
| `assemble.py` | cuts the footage to the timing rule, cards, auto-zoom, burned subtitles → mp4 (no audio) |
| `make_synthetic.py` | TEST ONLY: synthetic capture + fake timing for testing `assemble.py` |
| `web_check.py` | live check of the Metamath page vs the store (not in the current cut; kept) |
| `tests/test_video.py` | unit tests: timing rule, cue shape, fit/zoom, every on-screen number traced to its source, capture stop order, font fit |
| `tests/test_sync.py` | unit tests: video timeline mapping, marker/change detection, strict end trim |
| `requirements.txt` | nothing to install: standard library only (ffmpeg/ffprobe on PATH) |

## Timing rule (`timing.py`)

```
terminal shot = lead 0.4 s + typing (45 chars/s) + pause 0.6 s
              + command runtime, waits played at 4x (blank screen while the store opens,
                Claude Code thinking; output streaming is never sped up)
              + 1.0 s between two commands of one segment
              + reading_hold(subtitle) after the last command
card          = max(4.0 s, reading_hold(subtitle)) + 0.4 s fade
reading_hold  = max(1.5 s, words / 2.5 words per second + 0.6 s)
```

Total target 100–115 s, hard limit 120 s (rules: ≤ 2 minutes). If a live run is slower
than planned (mostly the Claude Code shot), `assemble.py` raises the wait speed in 0.5
steps up to 8x until the total is ≤ 115 s and says so; above 120 s it reports an ERROR
and exits 1. Each subtitle is shown for its whole segment; a segment's cues share the time
by word count, so every cue gets at least words / 2.5 s.

Planned timeline (`python video/timing.py`, runtimes from the dry runs and README):

| Segment | Start | Words | Typing | Run (shortened) | Hold | Total |
|---|---|---|---|---|---|---|
| title (card) | 0:00.0 | 13 | – | – | 6.2 | 6.2 |
| store `relate ... COUNT` | 0:06.2 | 15 | 4.7 | 1.3 | 6.6 | 12.7 |
| search | 0:18.9 | 13 | 3.4 | 1.6 | 5.8 | 10.8 |
| why `zorn ax-ac2` | 0:29.6 | 17 | 1.6 | 1.2 | 7.4 | 10.2 |
| chain (image card) | 0:39.8 | 7 | – | – | 4.4 | 4.4 |
| closure `axioms zorn` | 0:44.2 | 16 | 1.5 | 1.8 | 7.0 | 10.3 |
| impact `impact ax-ac2` | 0:54.5 | 10 | 2.1 | 1.8 | 4.6 | 8.5 |
| mcp (Claude Code) | 1:03.0 | 18 | 1.8 | 11.9 | 7.8 | 21.5 |
| filter `constraint-demo` | 1:24.5 | 17 | 1.6 | 1.9 | 7.4 | 10.9 |
| verify `--stratified` | 1:35.5 | 17 | 2.3 | 1.0 | 7.4 | 10.7 |
| end (card) | 1:46.2 | 15 | – | – | 7.0 | 7.0 |
| **total** | | | | | | **113.2 s (1:53)** |

### V2 plan (prepared, not recorded)

Everything above describes V1, the recorded and uploaded video, which stays the default of
every script. A second plan, `segments-v2.json` (`docs/video-script-v2.md`,
`docs/demo-commands-v2.txt`; planned 112.8 s), replaces the chain card by two graph-explorer
image cards, `verify --stratified` by `verify --store` (no `build/` needed) and adds
`audit-claims`. Select it with `record_all.ps1 -Plan v2`, `assemble.py --plan v2`,
`timing.py --plan v2` (`term_runner.py --plan v2`); it writes `capture_v2_<stamp>\` and
`axiom-trace-demo-v2.mp4`. Its preflight also aborts if the `-Repo` `.venv` has a stale
`axiomtrace` install (the entry points import the installed package, not the source tree).

## Subtitle style

Burned in with libass from an ASS file whose PlayRes is 1920×1080, so sizes are real
pixels of the output: **Segoe UI Semibold 40 px, white on a 75 % opaque black box**
(BorderStyle 3, 9 px padding), bottom centre, at most 2 lines × 40 characters.
**Placement: a reserved bottom band.** The terminal footage is scaled into the box
y = 10…911 and the subtitles live below it (highest possible subtitle pixel y = 937), so a
subtitle never covers the command being typed (top of the terminal) or any output. The
same cues are written as `axiom-trace-demo.srt` next to the mp4 (upload it as a caption
track too).

**Auto-zoom:** the console is 120 × 44 cells (Consolas, size fitted to the screen, see
"Console size" below) so that the longest shot
(`axiomtrace axioms zorn`, ~43 rows) keeps its first lines (`in-graph: 22 axioms ... (match)`)
on screen. For each segment `assemble.py` measures the used height of the terminal on the
segment's last frame (ffmpeg `cropdetect`) and scales the footage so that height fills the
box (width-limited at 1.14x), top-left anchored; nothing of the output is cut.
`--no-autozoom` shows every segment at the full-terminal scale.

## Setup (once)

```powershell
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m venv D:\makefun\relate2026\video\.venv
```

No packages are needed. Also needed: a checkout with `.venv\Scripts\axiomtrace.exe` and
`axiomtrace-mcp.exe`, `data\axiomtrace` and `build\` (for `verify --stratified`) — by
default `D:\makefun\relate2026\axiom-trace-relate` when this checkout has no `.venv`
(override with `-Repo`); the relate CLI; ffmpeg (full build: gdigrab, drawtext, libass) on
PATH; Claude Code logged in.

## Capture (the owner runs this; the PC must be left alone)

From the repository root (`D:\makefun\relate2026\axiom-trace-relate`):

```powershell
powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -Assemble
#   -> D:\makefun\relate2026\video\capture_<stamp>\raw.mkv, timing.json, mcp_live.jsonl, font.json, capture.json
#   -> D:\makefun\relate2026\video\axiom-trace-demo.mp4 (+ .srt, .report.json)
```

**Leave the PC unlocked and untouched for about 5 minutes**: preflight + warm-up
~15–20 s, then ~2.5–3 min of capture (8 terminal shots of 4–8 s each typed at 45 chars/s
with reading holds, the Claude Code run 20–40 s; the capture aborts after 6 minutes). The
console says "recording - do not touch the PC until it says done"; after "runner done;
stopping ffmpeg" the screen is free again and the assembly (~1 min, no screen needed)
finishes on its own. The capture window is topmost at a fixed position; anything that
covers it (notifications, a locked screen, another window) ends up in the footage; the
mouse cursor is not captured, but do not click or type. Turn notifications off (Focus
Assist on). Preflight aborts
if the screen is locked or the session is not the active console session. During the MCP
shot a temporary `.mcp.json` exists in the `-Repo` checkout (removed in a `finally`
block and checked again by the script).

Optional 10-second check of window style and capture rectangle first (a window pops up
topmost for ~25 s, starting with a short magenta flash and ending on a cyan screen (the
sync markers); no Claude session, no assembly):

```powershell
powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -DryRun10s
#   -> D:\makefun\relate2026\video\dryrun_<stamp>\dryrun_frame.png
```

Options: `-Repo <checkout>`, `-FontPx 0 -MinFontPx 16 -Cols 120 -Rows 44 -PosX 40 -PosY 40`
(`-FontPx 0` = auto, see "Console size");
`-CaptureMode title` or `-RectScale 0.8` if the dry-run PNG is shifted or cropped (see
DPI below).

## Assembly only (re-run after editing subtitles or timing)

Subtitle text and capture holds live in `segments.json`, the rule in `timing.py`;
re-assembling needs no new capture as long as the commands are unchanged:

```powershell
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\timing.py                      # planned durations
D:\makefun\relate2026\video\.venv\Scripts\python.exe -m unittest discover -s video\tests   # rule, cues, numbers
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\assemble.py --capture D:\makefun\relate2026\video\capture_<stamp>
#   [--output FILE] [--no-autozoom] [--keep-work]
```

Synthetic end-to-end test (no capture; output under `D:\makefun\relate2026\video\test\`):

```powershell
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\make_synthetic.py
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\assemble.py --capture D:\makefun\relate2026\video\test\capture_synth --output D:\makefun\relate2026\video\test\subs-test.mp4
```

## How genuineness is ensured

- Every terminal shot is a real process started by `term_runner.py` in the `-Repo`
  checkout; its output goes straight into the captured console. The typed text is the
  command from `docs/demo-commands.txt` (a unit test checks this); only the entry point is
  resolved (`axiomtrace` → `<repo>\.venv\Scripts\axiomtrace.exe`, `relate` → the installed
  CLI, `python video/...` → the video venv and this checkout's script).
- The MCP shot is a live `claude -p "<prompt of docs/claude-code-session.md>"
  --allowedTools <the 8 axiomtrace tools> --output-format stream-json --verbose` with both
  servers of `docs/mcp-hosts.md` in a temporary project `.mcp.json` (removed in a `finally`
  block, checked by the viewer and again by `record_all.ps1`). The raw stream is saved as
  `mcp_live.jsonl`. `mcp_viewer.py --replay` refuses to run without `--test`, and
  `assemble.py` warns if the MCP events are not from a live run.
- Editing is cutting only: waits while a command runs are played faster (4x, at most 8x),
  reading holds are trimmed to the rule, a hold recorded too short becomes a freeze of the
  last frame, the terminal is scaled (auto-zoom). Typing and output are never altered.
  Per-segment numbers go to `axiom-trace-demo.report.json`; non-zero exit codes are warned.
- Every number in a subtitle or on a card is listed in `tests/test_video.py` with the
  exact text it must match in `README.md`, `eval/results.md` or `validation/report.md`;
  a new unlisted number fails the test.
- Cards are drawn by `assemble.py` (ffmpeg drawtext); the chain card is
  `docs/img/zorn-ax-ac2-chain.png`, rendered from the store by `scripts/render_chain_png.py`.
  No third-party footage, images or music.

## Timing log

`term_runner.py` logs, relative to the capture start, each segment's start/end and per
command the typing, execution and hold intervals (`timing.json`). The capture start is
estimated by `record_all.ps1` from ffmpeg's `-progress` output before the go signal; the
2026-12-06 dry run showed that this estimate lags: every event appeared **~2.45 s later in
`raw.mkv`** than `timing.json` said. Therefore `assemble.py` does not cut on the logged times
directly:

- **Sync markers.** Right after the go signal the runner fills the whole console with
  magenta for 0.6 s; after the last shot it fills it with cyan and keeps it so until
  ffmpeg has been stopped. Both log times are in `timing.json["sync"]`.
- **Corrected timeline.** `sync.py` decodes `raw.mkv` at 64×36 (every frame, real pts),
  finds the first magenta frame and the start of the final cyan run, and maps
  `video_t = offset + scale × log_t` (offset only if the two markers imply a drift above
  2 %). Captures without markers (the old dry runs) fall back to the first visible change
  of the blank console (the prompt) vs the first `type_start` (with a warning).
  `python video/sync.py --capture <dir>` prints the mapping offline.
- **Strict end.** Cuts end at the last scripted hold on the corrected timeline;
  `assemble.py` aborts if any cut would use a frame after the start of the end marker
  (or the mapped end, without markers) and reads the raw input only up to that point.
  `axiom-trace-demo.report.json` records `timeline`, `content_end` and `last_source_t`.

Offline check on the 2026-12-06 dry run (no markers yet): fallback offset 2.46 s; the
mapped `exec_start`, output and window-close times match the visible changes in `raw.mkv`
within 0.06 s. The marker path is tested with the synthetic capture (simulated 2.45 s lag:
offset found 2.467 s, no marker frame in the output) and a small h264 round-trip test.
**Neither has been verified by a new screen recording yet.**

## End of the capture (no desktop in the footage)

In the 2026-12-06 dry run the console closed ~1.3 s before ffmpeg stopped, so the end of
`raw.mkv` showed the private desktop behind it. Now: the runner writes `runner.done` and
keeps its window open (cyan end marker); `record_all.ps1` waits ~1 s, stops ffmpeg with `q`,
waits for it to exit and only then writes `ffmpeg.stopped`, which lets the runner (and the
launcher, which waits for the same file even if the runner crashed) close the window.
Assembly additionally never uses a frame after the end marker (above).

## Console size

`-FontPx 0` (default) computes the font from the usable screen height: work area (screen
minus taskbar) minus caption and frame, physical pixels; `term_runner.py auto_font_px`
picks the largest size whose `-Rows` fit, assuming a row of round(px × DPI/96) physical px.
Inside the window the runner then steps the size down 1 px at a time (to `-MinFontPx`)
until conhost's `GetLargestConsoleWindowSize` confirms 120 × 44; `font.json` lists the
steps and `record_all.ps1` checks the font against the final size. Consolas stays a
TrueType font at every integer size (ClearType, crisp).

This PC, computed (no window opened): 2560×1440, DPI 120, work area height 1390 px,
caption + frame 47 px → 1343 px usable. The dry run measured 36 physical px per row at
28 px (only 37 rows fit). Start size **24 px** (rows of 30 px → 44 × 30 = 1320 px, about
1680 × 1320 px for 120 × 44); if conhost makes the rows 31 px (as the +1 px at 28 px
suggests), 44 × 31 = 1364 px does not fit and the runner uses **23 px** (rows 30 px,
about 1560 × 1320 px). 120 columns fit either way. To be confirmed by the next dry run. For the MCP shot the viewer logs the intervals in which it was
waiting for Claude Code (≥ 0.8 s gaps in the stream); only those count as waits.

## Risks / notes

- **Not yet run for real** with this plan: the 44-row window, the auto-zoom on real
  terminal frames and the `-Repo` split were tested only with the unit tests, a
  `term_runner.py --dry --no-exec` run and the synthetic assembly.
- **DPI:** this PC runs 2560×1440 physical at 125 % (DPI 120). `record_all.ps1` is
  DPI-aware and passes physical client-area coordinates to gdigrab; it aborts if the window
  client area (120 × 44 cells, ~1560–1680 × 1320 px here) is not fully on screen.
- The three fixes from the 2026-12-06 dry run (timeline, end of capture, console size)
  are tested offline only; the next `-DryRun10s` must confirm them on screen.
- gdigrab grabs the screen area, so the window is made topmost for the capture.
- The Claude Code answer differs between runs; the subtitle only names what the prompt asks
  for (the same chain, with evidence).
- `-Repo` defaults to the main checkout, which another session may be changing; the store
  and `build/` must be in their committed state at capture time.
