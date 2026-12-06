# Demo-video pipeline

Scripts that record and assemble the ~1:45 demo video (`docs/video-script.md`) from
**genuine terminal footage**: the commands of `docs/demo-commands.txt` run live against
`data/axiomtrace`, plus a real headless Claude Code session calling the real MCP tools.
Everything generated goes to `D:\makefun\relate2026\video\` (outside the repository;
`.gitignore` also catches a misdirected `--out`).

| File | Role |
|---|---|
| `record_all.ps1` | the one command: preflight, styled console window, ffmpeg capture, cleanup, optional assembly |
| `segments.json` | segment plan: commands (typed exactly as on screen), reading holds, caption |
| `term_runner.py` | scripted terminal inside the capture window: types, runs live, logs timing |
| `mcp_viewer.py` | MCP shot: temporary `.mcp.json`, real `claude -p ... --output-format stream-json`, live rendering |
| `web_check.py` | live check of `https://us.metamath.org/mpeuni/zorn.html` ("This proof depends on axioms:") vs the store |
| `voiceover.json` | narration per segment (subtitle text + spoken form), voice and rate |
| `make_voice.py` | edge-tts (free, no key) → one mp3 per segment + word boundaries + `voice_timing.json` |
| `make_srt.py` | subtitles (≤ 2 lines × 42 chars) timed from the word boundaries |
| `assemble.py` | cuts and fits the footage to the narration, cards, audio mix, burned subtitles → mp4 |
| `make_synthetic.py` | TEST ONLY: synthetic test-pattern capture + fake timing for testing `assemble.py` |
| `requirements.txt` | pinned Python deps of the video venv |

## Setup (once)

```powershell
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m venv D:\makefun\relate2026\video\.venv
D:\makefun\relate2026\video\.venv\Scripts\python.exe -m pip install -r video\requirements.txt
```

Also needed: the repo venv (`.venv\Scripts\axiomtrace.exe`, `axiomtrace-mcp.exe`), the
relate CLI, ffmpeg (full build: gdigrab, drawtext, libass) on PATH, Claude Code logged in,
`build/` from `scripts/build_all` (for `verify --stratified`).

## Run

From the repository root:

```powershell
# 10-second check of window style and capture rectangle (no Claude session, no assembly)
powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -DryRun10s
#   -> D:\makefun\relate2026\video\dryrun_<stamp>\dryrun_frame.png

# full capture + assembly
powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -Assemble
#   -> D:\makefun\relate2026\video\capture_<stamp>\raw.mkv, timing.json, mcp_live.jsonl, web_check.json
#   -> D:\makefun\relate2026\video\axiom-trace-demo.mp4 (+ .srt, .report.json)
```

**The PC must stay unlocked and untouched for about 4 minutes** (measured: warm-up
~12 s before the capture starts, then ~2.5 min of capture: the seven terminal commands
take 4–7 s each, typing at ~30 chars/s, reading holds, and the Claude Code run 20–40 s;
the capture aborts after 7 minutes). The capture window is set topmost at a fixed
position; anything that covers it (notifications, a locked screen) ends up in the
footage. Preflight aborts if the screen is locked (`LogonUI` running) or if the session
is not the active console session.

Re-run only the assembly (e.g. after editing the narration):

```powershell
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\make_voice.py      # only if voiceover.json changed
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\make_srt.py
D:\makefun\relate2026\video\.venv\Scripts\python.exe video\assemble.py --capture D:\makefun\relate2026\video\capture_<stamp>
```

Options: `record_all.ps1 -FontPx 28 -Cols 120 -Rows 33 -PosX 40 -PosY 40`;
`-CaptureMode title` or `-RectScale 0.8` if the dry-run PNG is shifted or cropped (see
DPI below); `-Revoice` regenerates the narration. `make_voice.py --voice en-US-GuyNeural
--rate +5%`. `assemble.py --min-hold 1.2 --lead 0.4 --tail 0.6`.

## How genuineness is ensured

- Every terminal shot is a real process started by `term_runner.py` from the repository
  root; its output goes straight into the captured console. The typed text is the
  command from `docs/demo-commands.txt`; only the entry point is resolved
  (`axiomtrace` → `.venv\Scripts\axiomtrace.exe`, `relate` → the installed CLI,
  `python` → the video venv).
- The MCP shot is a live `claude -p "<prompt of docs/claude-code-session.md>"
  --allowedTools <the 8 axiomtrace tools> --output-format stream-json --verbose` with
  both servers of `docs/mcp-hosts.md` in a temporary project `.mcp.json` (removed in a
  `finally` block, checked by the viewer and again by `record_all.ps1`). The raw stream
  is saved as `mcp_live.jsonl` next to the capture. `mcp_viewer.py --replay` exists for
  tests and refuses to run without `--test`; `term_runner.py` only passes it in `--dry`
  mode, and `assemble.py` warns if the MCP events are not from a live run.
- The web check fetches the Metamath page at capture time; if the site is unreachable it
  says so on screen. `assemble.py` warns if its result differs from the narration
  (22 axioms including `ax-ac2`).
- Editing is limited to cutting: waits while a command runs are sped up at most 2.5×,
  reading holds are trimmed to ≥ 1.2 s, short shots are extended with a freeze of the
  last frame. Typing and output are never altered. Per-segment factors are written to
  `axiom-trace-demo.report.json`.
- Narration numbers are the measured ones (README, `validation/report.md`,
  `eval/results.md`); the cards use the same numbers.

## Timing and fitting

`term_runner.py` logs, relative to the capture start, each segment's start/end and per
command the typing, execution and hold intervals (`timing.json`). The capture start is
the epoch of ffmpeg's first frame, computed by `record_all.ps1` from ffmpeg's
`-progress` output (`out_time_us`) before the go signal. For the MCP shot the viewer
logs the intervals in which it was waiting for Claude Code (≥ 0.8 s gaps in the stream);
only those count as speedable.

## Risks / notes

- **DPI:** this PC runs 2560×1440 physical at 125 % (DPI 120). `record_all.ps1` is
  DPI-aware and passes physical client-area coordinates to gdigrab. Check the dry-run PNG;
  if the rectangle is off, use `-RectScale 0.8` or `-CaptureMode title`.
- Console font size: conhost may scale `FontSize` with the DPI; the script aborts if the
  window does not fit on screen (lower `-FontPx` or `-Rows`).
- gdigrab grabs the screen area, so the window is made topmost for the capture.
- edge-tts needs internet (Microsoft's read-aloud service); the voice files are cached in
  `D:\makefun\relate2026\video\voice\` and reused unless `-Revoice`.
- The Claude Code answer differs between runs; the narration only names what the prompt
  asks for (why_axiom chain, Cypher shortest path, validation status).
