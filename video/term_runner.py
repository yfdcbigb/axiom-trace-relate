"""Scripted terminal for the demo video.

Runs inside the dedicated console window that video/record_all.ps1 opens. For every
segment of video/segments.json it clears the screen, shows a short prompt, "types" each
command at a readable speed, then really executes it (cwd = repository root) with the
output streaming straight into this console, and holds for the reading time. Nothing is
mocked: the output on screen is the live output of the command.

Timing: all events are logged as seconds relative to the capture start (the epoch that
record_all.ps1 writes into the --go-file once ffmpeg is producing frames). That epoch is
only an estimate (it lagged ~2.45 s in the 2026-12-06 dry run), so the runner also draws
two full-screen sync markers whose log times go to timing.json["sync"]: a magenta flash
right after the go signal and a cyan screen after the last shot. video/sync.py finds them
in raw.mkv and assemble.py cuts on the corrected video timeline.

End of capture: after the cyan end marker the runner writes runner.done and keeps the
window open (cyan) until record_all.ps1 has stopped ffmpeg and written --stop-file, so the
console never closes while ffmpeg is still grabbing the screen.

  python video/term_runner.py --out DIR --go-file FILE            # capture mode
  python video/term_runner.py --dry [--no-exec] [--mcp-replay LOG]  # test: stdout, no delays
  python video/term_runner.py --single "axiomtrace stats" --out DIR --go-file FILE  # 10 s dry run

--dry never starts a Claude Code session: the MCP segment is skipped, or replayed from an
existing stream-json log with --mcp-replay (passed to mcp_viewer.py as --replay ... --test).
"""
import argparse
import ctypes
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# CODE = this checkout (video/, docs/); REPO = the checkout whose
# .venv, data/ and build/ the commands use: $AXT_REPO (set by record_all.ps1 -Repo), else CODE.
CODE = HERE.parent
REPO = Path(os.environ.get("AXT_REPO") or CODE).resolve()
PROMPT = "PS axiom-trace> "
GREEN, DIM, RESET, BOLD = "\x1b[38;5;114m", "\x1b[38;5;245m", "\x1b[0m", "\x1b[1m"
CLEAR = "\x1b[2J\x1b[3J\x1b[H"
HIDE_CURSOR, SHOW_CURSOR = "\x1b[?25l", "\x1b[?25h"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
MARKER_START = (255, 0, 255)   # = video/sync.py
MARKER_END = (0, 255, 255)


def enable_vt():
    """Enable ANSI escape processing on this console (Windows 10 conhost)."""
    if os.name != "nt":
        return
    k32 = ctypes.windll.kernel32
    for std in (-11, -12):
        h = k32.GetStdHandle(std)
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(h, ctypes.byref(mode)):
            k32.SetConsoleMode(h, mode.value | 0x0004 | 0x0001)  # VT processing | processed output


class COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),
                ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]


class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD), ("wAttributes", ctypes.c_ushort),
                ("srWindow", SMALL_RECT), ("dwMaximumWindowSize", COORD)]


class CONSOLE_FONT_INFOEX(ctypes.Structure):
    # DWORD cbSize; DWORD nFont; COORD dwFontSize; UINT FontFamily; UINT FontWeight;
    # WCHAR FaceName[LF_FACESIZE=32]  -> 4+4+4+4+4+64 = 84 bytes
    _fields_ = [("cbSize", ctypes.c_ulong), ("nFont", ctypes.c_ulong), ("dwFontSize", COORD),
                ("FontFamily", ctypes.c_uint), ("FontWeight", ctypes.c_uint),
                ("FaceName", ctypes.c_wchar * 32)]


ACCEPTED_FACES = ("Consolas", "Lucida Console")
FONT_TOLERANCE_PX = 2
FF_MODERN_TRUETYPE = 54  # FF_MODERN (0x30) | TMPF_TRUETYPE (0x04) | TMPF_VECTOR (0x02)
MIN_FONT_PX = 16


def auto_font_px(usable_h, rows, dpi, max_px=28, min_px=MIN_FONT_PX, extra=0):
    """Largest console font height (logical px, as SetCurrentConsoleFontEx takes it) whose
    rows fit into usable_h physical px, assuming a cell height of round(px * dpi/96) + extra.
    This is the starting size only: the 2026-12-06 dry run measured 36 physical px per row
    for 28 px at DPI 120 (round(35) + 1), so the real cell may be 1 px taller than the
    estimate; setup_console() then steps down 1 px at a time until conhost's read-back
    (GetLargestConsoleWindowSize) confirms that the rows fit."""
    scale = dpi / 96.0
    for px in range(max_px, min_px - 1, -1):
        if rows * (round(px * scale) + extra) <= usable_h:
            return px
    return min_px


def cell_estimate(px, dpi, ratio=16 / 36):
    """(cell width, cell height) in physical px; ratio from the dry run (Consolas 28 px at
    DPI 120: client 1920x1332 for 120x37 cells = 16x36)."""
    h = round(px * dpi / 96.0) + 1
    return int(round(h * ratio)), h


def _k32():
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetStdHandle.restype = wintypes.HANDLE
    k32.GetStdHandle.argtypes = [wintypes.DWORD]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.SetConsoleOutputCP.argtypes = [wintypes.UINT]
    k32.SetConsoleCP.argtypes = [wintypes.UINT]
    k32.SetCurrentConsoleFontEx.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(CONSOLE_FONT_INFOEX)]
    k32.GetCurrentConsoleFontEx.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(CONSOLE_FONT_INFOEX)]
    k32.GetConsoleScreenBufferInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(CONSOLE_SCREEN_BUFFER_INFO)]
    k32.SetConsoleScreenBufferSize.argtypes = [wintypes.HANDLE, COORD]
    k32.SetConsoleWindowInfo.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(SMALL_RECT)]
    k32.GetLargestConsoleWindowSize.argtypes = [wintypes.HANDLE]
    k32.GetLargestConsoleWindowSize.restype = COORD
    return k32


def _console_out_handle(k32):
    """(handle, must_close): STD_OUTPUT if it is a console, else CONOUT$ (GENERIC_READ|GENERIC_WRITE)."""
    from ctypes import wintypes
    h = k32.GetStdHandle(-11 & 0xFFFFFFFF)
    mode = wintypes.DWORD()
    if h and h != wintypes.HANDLE(-1).value and k32.GetConsoleMode(h, ctypes.byref(mode)):
        return h, False
    h = k32.CreateFileW("CONOUT$", 0xC0000000, 0x3, None, 3, 0, None)  # FILE_SHARE_READ|WRITE, OPEN_EXISTING
    if not h or h == wintypes.HANDLE(-1).value:
        return None, False
    return h, True


def _read_font(k32, h):
    f = CONSOLE_FONT_INFOEX()
    f.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
    if not k32.GetCurrentConsoleFontEx(h, False, ctypes.byref(f)):
        return None
    return {"face_name": f.FaceName, "width": f.dwFontSize.X, "height": f.dwFontSize.Y,
            "weight": f.FontWeight, "family": f.FontFamily}


def font_ok(face, height, font_px):
    """The only meaning of "ok": accepted TrueType face AND height within +-2 px of the request."""
    return face in ACCEPTED_FACES and abs(int(height or 0) - int(font_px)) <= FONT_TOLERANCE_PX


def _set_size(k32, h, cols, rows):
    """Buffer = window = cols x rows (no scrollbars). Shrink the window first so the buffer
    may shrink, then set the buffer, then grow the window to the final rectangle."""
    big = k32.GetLargestConsoleWindowSize(h)
    notes = {"largest_window": [big.X, big.Y]}
    if big.X and big.Y and (cols > big.X or rows > big.Y):
        notes["size_error"] = f"{cols}x{rows} exceeds largest window {big.X}x{big.Y} for this font/screen"
        cols, rows = min(cols, big.X), min(rows, big.Y)
    tiny = SMALL_RECT(0, 0, 0, 0)
    k32.SetConsoleWindowInfo(h, True, ctypes.byref(tiny))
    if not k32.SetConsoleScreenBufferSize(h, COORD(cols, rows)):
        notes["buffer_error"] = f"SetConsoleScreenBufferSize failed ({ctypes.get_last_error()})"
    rect = SMALL_RECT(0, 0, cols - 1, rows - 1)
    if not k32.SetConsoleWindowInfo(h, True, ctypes.byref(rect)):
        notes["window_error"] = f"SetConsoleWindowInfo failed ({ctypes.get_last_error()})"
    return notes


def setup_console(font_px, cols, rows, faces=ACCEPTED_FACES, attempts=3, min_px=None):
    """setup_console_once at font_px; if the requested rows do not fit on this screen at that
    size (size_error), retry 1 px smaller down to min_px. The px finally used is
    info["requested"]["font_px"] (font_ok compares against it) and info["font_px_steps"]."""
    min_px = font_px if min_px is None else min_px
    steps = []
    px = font_px
    while True:
        info = setup_console_once(px, cols, rows, faces, attempts)
        steps.append({"font_px": px, "cols": info["cols"], "rows": info["rows"],
                      "largest_window": info.get("largest_window"), "ok": info["ok"]})
        if info.get("size_ok") or "size_error" not in info or px <= min_px or not info["ok"]:
            break
        px -= 1
    info["font_px_steps"] = steps
    return info


def setup_console_once(font_px, cols, rows, faces=ACCEPTED_FACES, attempts=3):
    """Configure this console from the inside, independent of HKCU:\\Console:
    code page 65001 FIRST (on a CJK system a code-page change can make conhost swap the font),
    then SetCurrentConsoleFontEx (retried), then buffer/window = cols x rows, then read back.
    Returns the dict written to font.json; "ok" = accepted face and height within +-2 px."""
    info = {"requested": {"faces": list(faces), "font_px": font_px, "cols": cols, "rows": rows},
            "face_name": None, "width": 0, "height": 0, "weight": 0, "family": 0,
            "output_cp": None, "input_cp": None, "cols": 0, "rows": 0, "buffer": [0, 0],
            "attempts": [], "ok": False, "size_ok": False}
    if os.name != "nt":
        info["error"] = "not Windows"
        return info
    k32 = _k32()
    k32.SetConsoleOutputCP(65001)
    k32.SetConsoleCP(65001)
    info["output_cp"], info["input_cp"] = k32.GetConsoleOutputCP(), k32.GetConsoleCP()
    h, close = _console_out_handle(k32)
    if not h:
        info["error"] = f"no console output handle (GetLastError {ctypes.get_last_error()})"
        return info
    try:
        done = False
        for n in range(attempts):
            for face in faces:
                f = CONSOLE_FONT_INFOEX()
                f.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
                f.nFont = 0
                f.dwFontSize = COORD(0, font_px)
                f.FontFamily = FF_MODERN_TRUETYPE
                f.FontWeight = 400
                f.FaceName = face
                set_ok = bool(k32.SetCurrentConsoleFontEx(h, False, ctypes.byref(f)))
                err = 0 if set_ok else ctypes.get_last_error()
                got = _read_font(k32, h) or {}
                info["attempts"].append({"try": n + 1, "face": face, "set_ok": set_ok, "error": err,
                                         "got": got.get("face_name"), "height": got.get("height")})
                if font_ok(got.get("face_name"), got.get("height"), font_px):
                    done = True
                    break
            if done:
                break
            time.sleep(0.1)
        info.update(_set_size(k32, h, cols, rows))
        time.sleep(0.05)
        got = _read_font(k32, h)
        if got is None:
            info["error"] = f"GetCurrentConsoleFontEx failed (GetLastError {ctypes.get_last_error()})"
        else:
            info.update(got)
        sbi = CONSOLE_SCREEN_BUFFER_INFO()
        if k32.GetConsoleScreenBufferInfo(h, ctypes.byref(sbi)):
            info["buffer"] = [sbi.dwSize.X, sbi.dwSize.Y]
            info["cols"] = sbi.srWindow.Right - sbi.srWindow.Left + 1
            info["rows"] = sbi.srWindow.Bottom - sbi.srWindow.Top + 1
        info["ok"] = font_ok(info["face_name"], info["height"], font_px)
        info["size_ok"] = info["cols"] == cols and info["rows"] == rows
    finally:
        if close:
            k32.CloseHandle(h)
    return info


def write_json_atomic(path, data):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def set_title(title):
    if os.name == "nt" and title:
        ctypes.windll.kernel32.SetConsoleTitleW(title)


def console_columns(default=120):
    try:
        return os.get_terminal_size().columns
    except OSError:
        return default


def resolve_relate():
    found = shutil.which("relate")
    if found:
        return found
    cand = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "relate" / "relate.exe"
    if cand.exists():
        return str(cand)
    raise SystemExit("relate CLI not found (PATH or %LOCALAPPDATA%\\Programs\\relate\\relate.exe)")


def resolve_axiomtrace():
    for cand in (REPO / ".venv" / "Scripts" / "axiomtrace.exe", REPO / ".venv" / "bin" / "axiomtrace"):
        if cand.exists():
            return [str(cand)]
    return [sys.executable, "-m", "axiomtrace"]


def to_argv(typed):
    """Typed command line -> argv actually executed (same program, resolved entry point)."""
    argv = shlex.split(typed, comments=True, posix=True)
    head = argv[0]
    if head == "axiomtrace":
        return resolve_axiomtrace() + argv[1:]
    if head == "relate":
        return [resolve_relate()] + argv[1:]
    if head == "python":
        rest = argv[1:]
        if rest and rest[0].replace("\\", "/").startswith("video/"):
            rest[0] = str(HERE / rest[0].replace("\\", "/")[len("video/"):])   # this checkout's scripts
        return [sys.executable] + rest
    return argv


class Runner:
    def __init__(self, args):
        self.a = args
        self.dry = args.dry
        self.cols = console_columns(args.cols)
        self.rng = random.Random(20261206)
        self.t0 = None
        self.log = {"cols": self.cols, "segments": [], "warmup": []}

    # -- output helpers -------------------------------------------------------
    def w(self, text):
        if self.dry:
            text = ANSI.sub("", text)
        sys.stdout.write(text)
        sys.stdout.flush()

    def sleep(self, s):
        if not self.dry and s > 0:
            time.sleep(s)

    def now(self):
        return round(time.time() - self.t0, 3) if self.t0 is not None else round(time.time(), 3)

    def type_text(self, text):
        if self.dry:
            self.w(text)
            return
        cps = self.a.cps
        for ch in text:
            self.w(ch)
            d = 1.0 / cps * self.rng.uniform(0.6, 1.45)
            if ch == " ":
                d *= 1.25
            elif ch in "\"'-:":
                d *= 1.15
            time.sleep(d)

    # -- running --------------------------------------------------------------
    def env(self):
        e = dict(os.environ)
        e.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "FORCE_COLOR": "1",
                  "COLUMNS": str(self.cols), "TERM": "xterm-256color",
                  "AXIOMTRACE_HOME": str(REPO)})
        if self.a.out:
            e["AXT_CAPTURE_DIR"] = str(Path(self.a.out).resolve())
        return e

    def execute(self, argv):
        if self.a.no_exec:
            self.w(f"{DIM}[--no-exec] {argv}{RESET}\n")
            return 0
        return subprocess.call(argv, cwd=REPO, env=self.env())

    def warmup(self, commands):
        for typed in commands:
            t = time.time()
            rc = subprocess.call(to_argv(typed), cwd=REPO, env=self.env(),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) \
                if not self.a.no_exec else 0
            self.log["warmup"].append({"command": typed, "exit_code": rc,
                                       "seconds": round(time.time() - t, 2)})

    def mcp_argv(self, argv):
        out = Path(self.a.out) if self.a.out else None
        if self.dry:
            if not self.a.mcp_replay:
                return None
            argv = [a for a in argv if a != "--live"] + ["--replay", self.a.mcp_replay, "--test"]
        if out:
            argv += ["--out", str(out), "--events", str(out / "mcp_events.json")]
        if self.dry:
            argv += ["--fast"]
        return argv

    def run_command(self, seg, cmd):
        typed = cmd["type"]
        argv = to_argv(typed)
        if seg.get("kind") == "mcp":
            argv = self.mcp_argv(argv)
            if argv is None:
                self.w(f"{DIM}[--dry] MCP segment skipped (no --mcp-replay; never starts claude in dry mode){RESET}\n")
                return {"type": typed, "skipped": True}
        rec = {"type": typed, "argv": argv}
        self.w(f"{GREEN}{PROMPT}{RESET}{SHOW_CURSOR}")
        rec["type_start"] = self.now()
        self.type_text(typed)
        rec["type_end"] = self.now()
        self.sleep(self.a.pause_before_exec)
        self.w("\n" + HIDE_CURSOR)
        rec["exec_start"] = self.now()
        t = time.time()
        rec["exit_code"] = self.execute(argv)
        rec["exec_end"] = self.now()
        rec["exec_seconds"] = round(time.time() - t, 2)
        if seg.get("kind") == "mcp" and self.a.out:
            ev = Path(self.a.out) / "mcp_events.json"
            if ev.exists():
                data = json.loads(ev.read_text(encoding="utf-8"))
                # viewer logs epochs; convert to capture-relative seconds
                rec["speedable"] = [[round(a - (self.t0 or 0), 3), round(b - (self.t0 or 0), 3)]
                                    for a, b in data.get("waits", [])]
                rec["mcp"] = {k: v for k, v in data.items() if k != "waits"}
        else:
            rec["speedable"] = [[rec["exec_start"], rec["exec_end"]]]
        self.sleep(cmd.get("hold", self.a.hold))
        rec["hold_end"] = self.now()
        return rec

    def run_segment(self, seg):
        self.w(CLEAR)
        srec = {"id": seg["id"], "start": self.now(), "commands": []}
        self.sleep(self.a.lead)
        for i, cmd in enumerate(seg["commands"]):
            if i:
                self.w("\n")
            srec["commands"].append(self.run_command(seg, cmd))
        if seg.get("caption"):
            self.w(f"\n{BOLD}{seg['caption']}{RESET}\n")
            self.sleep(self.a.caption_hold)
        srec["end"] = self.now()
        self.log["segments"].append(srec)
        if self.dry:
            self.w(f"\n{DIM}[segment {seg['id']} done]{RESET}\n")

    def marker(self, rgb):
        """Fill the whole console with one colour (24-bit SGR background + erase + spaces);
        returns the log time right after the flush (conhost paints within a frame)."""
        if self.dry:
            self.w(f"[sync marker {rgb}]\n")
            return self.now()
        try:
            size = os.get_terminal_size()
            cols, rows = size.columns, size.lines
        except OSError:
            cols, rows = self.cols, self.a.rows
        bg = "\x1b[48;2;%d;%d;%dm" % rgb
        # cols - 1 per row: never write the last cell, so the buffer cannot scroll
        body = "".join(f"\x1b[{r};1H" + " " * (cols - 1) for r in range(1, rows + 1))
        self.w(HIDE_CURSOR + bg + "\x1b[2J" + body + "\x1b[H")
        return self.now()

    def unmarker(self):
        self.w(RESET + CLEAR)

    def wait_stop(self):
        """Keep the window (end marker) open until record_all.ps1 says ffmpeg has exited."""
        if self.dry or not self.a.stop_file:
            return
        stop = Path(self.a.stop_file)
        deadline = time.time() + self.a.stop_timeout
        while not stop.exists() and time.time() < deadline:
            time.sleep(0.1)

    def wait_go(self):
        if self.dry or not self.a.go_file:
            self.t0 = time.time()
            self.log["capture_start_epoch"] = self.t0
            return
        go = Path(self.a.go_file)
        deadline = time.time() + self.a.go_timeout
        while not go.exists():
            if time.time() > deadline:
                raise SystemExit("no go signal from record_all.ps1")
            time.sleep(0.05)
        time.sleep(0.05)
        data = json.loads(go.read_text(encoding="utf-8-sig"))
        self.t0 = float(data["capture_start_epoch"])
        self.log["capture_start_epoch"] = self.t0

    def main(self):
        plan = json.loads(plan_file(self.a.plan).read_text(encoding="utf-8"))
        if self.a.single:
            plan = {"warmup": [], "segments": [{"id": "single", "commands": [
                {"type": self.a.single, "hold": self.a.hold}]}]}
        if self.a.only:
            keep = set(self.a.only.split(","))
            plan["segments"] = [s for s in plan["segments"] if s["id"] in keep]
        if self.a.out:
            Path(self.a.out).mkdir(parents=True, exist_ok=True)
            (Path(self.a.out) / "runner.pid").write_text(str(os.getpid()), encoding="ascii")
        if not self.dry:
            # before anything is printed: code page, font, buffer/window size (no registry needed)
            font = setup_console(self.a.font_px, self.a.cols, self.a.rows, min_px=self.a.min_font_px)
            enable_vt()
            set_title(self.a.title)
            self.cols = console_columns(self.a.cols)
            self.log["cols"] = self.cols
            self.log["font"] = {k: font.get(k) for k in ("face_name", "height", "cols", "rows", "ok")}
            if self.a.out:
                # self-check read by record_all.ps1 before it moves the window / starts ffmpeg
                write_json_atomic(Path(self.a.out) / "font.json", font)
        self.w(CLEAR + HIDE_CURSOR)
        if not self.a.skip_warmup:
            self.w(f"{DIM}warming up (not recorded) ...{RESET}")
            self.warmup(plan.get("warmup", []))
            self.w(CLEAR)
        if self.a.out:
            (Path(self.a.out) / "runner.ready").write_text("ready", encoding="ascii")
        self.wait_go()
        sync = {"start_rgb": list(MARKER_START), "end_rgb": list(MARKER_END)}
        if not self.a.no_sync:
            sync["start"] = self.marker(MARKER_START)
            self.sleep(self.a.marker_hold)
            self.unmarker()
        self.sleep(self.a.lead)
        for seg in plan["segments"]:
            if seg.get("kind") != "card":      # cards are drawn by assemble.py
                self.run_segment(seg)
        self.log["end"] = self.now()
        if not self.a.no_sync:
            # stays on screen until ffmpeg is stopped: nothing private follows the last shot
            sync["end"] = self.marker(MARKER_END)
        self.log["sync"] = sync
        text = json.dumps(self.log, indent=1)
        if self.a.out:
            (Path(self.a.out) / "timing.json").write_text(text, encoding="utf-8")
            (Path(self.a.out) / "runner.done").write_text("done", encoding="ascii")
        if self.dry:
            print("\n--- timing log ---\n" + text)
        self.wait_stop()
        self.w(RESET + SHOW_CURSOR)


def plan_file(plan):
    """'v1' -> video/segments.json (default), 'v2' -> video/segments-v2.json, else a path."""
    names = {"v1": "segments.json", "v2": "segments-v2.json"}     # = timing.PLANS
    return HERE / names[plan] if plan in names else Path(plan)


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", default=str(HERE / "segments.json"),
                    help="v1 | v2 | path (default: video/segments.json = v1)")
    ap.add_argument("--out", help="capture directory (timing.json, runner.done, mcp logs)")
    ap.add_argument("--go-file", help="wait for this file (JSON with capture_start_epoch)")
    ap.add_argument("--go-timeout", type=float, default=180)
    ap.add_argument("--stop-file", help="after runner.done keep the window open until this file exists "
                                        "(record_all.ps1 writes it once ffmpeg has exited)")
    ap.add_argument("--stop-timeout", type=float, default=90)
    ap.add_argument("--marker-hold", type=float, default=0.6, help="seconds the start sync marker is shown")
    ap.add_argument("--no-sync", action="store_true", help="no sync markers (tests only)")
    ap.add_argument("--title", default="AxiomTrace Demo")
    ap.add_argument("--cols", type=int, default=120)
    ap.add_argument("--rows", type=int, default=44)
    ap.add_argument("--font-px", type=int, default=24, help="console font height in px (Consolas, fallback Lucida Console)")
    ap.add_argument("--min-font-px", type=int, default=MIN_FONT_PX,
                    help="step the font down to this size if --rows do not fit on the screen")
    ap.add_argument("--print-auto-font-px", nargs=3, type=int, metavar=("USABLE_H", "ROWS", "DPI"),
                    help="print auto_font_px(USABLE_H, ROWS, DPI) and exit (used by record_all.ps1)")
    ap.add_argument("--cps", type=float, default=45.0, help="typing speed, chars/s (jittered)")
    ap.add_argument("--pause-before-exec", type=float, default=0.6)
    ap.add_argument("--hold", type=float, default=4.0, help="default hold after output")
    ap.add_argument("--lead", type=float, default=0.4, help="blank time at segment start")
    ap.add_argument("--caption-hold", type=float, default=3.0)
    ap.add_argument("--only", help="comma-separated segment ids")
    ap.add_argument("--single", help="run just this one command (dry-run capture)")
    ap.add_argument("--skip-warmup", action="store_true")
    ap.add_argument("--dry", action="store_true", help="test mode: plain stdout, no delays")
    ap.add_argument("--no-exec", action="store_true", help="with --dry: do not execute commands")
    ap.add_argument("--mcp-replay", help="with --dry: replay this stream-json log in the MCP segment")
    a = ap.parse_args(argv)
    if a.print_auto_font_px:
        print(auto_font_px(*a.print_auto_font_px))
        raise SystemExit(0)
    if a.no_exec and not a.dry:
        ap.error("--no-exec is only allowed with --dry (the capture path must run the real commands)")
    if a.mcp_replay and not a.dry:
        ap.error("--mcp-replay is only allowed with --dry (the capture path must use a live claude run)")
    return a


if __name__ == "__main__":
    args = parse()
    try:
        Runner(args).main()
    except BaseException:
        import traceback
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / "runner.err").write_text(traceback.format_exc(), encoding="utf-8")
        raise
