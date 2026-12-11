<#
.SYNOPSIS
  One command for the full demo-video capture of Axiom Trace (genuine terminal footage).

.DESCRIPTION
  1. Preflight: store, repo venv, video venv, ffmpeg, relate, claude present; screen
     unlocked (no LogonUI process, console session Active); DPI scaling reported.
  2. Cosmetic head start through HKCU:\Console\<title> and the powershell.exe path key
     (colors, QuickEdit off; no CodePage value, see below), opens ONE new window with that
     title running video\term_runner.py, which itself sets code page 65001, the font
     (SetCurrentConsoleFontEx: Consolas, fallback Lucida Console, -FontPx) and Cols x Rows,
     and reports the read-back in font.json (the capture aborts unless ok = accepted face
     and height within +-2 px, see -AllowAnyFont), warms up (not recorded), signals ready.
  3. Only then moves the window (topmost, size untouched), recomputes the capture rect from
     the actual window (GetWindowRect, DWM extended frame bounds, client rect; physical px),
     starts ffmpeg gdigrab on the client rectangle (30 fps, libx264 crf 18, yuv420p, no mouse cursor),
     computes the capture start epoch from ffmpeg's progress output and writes the go file
     (an estimate only; the runner's sync markers give the real video timeline, video\sync.py).
  4. term_runner.py draws the start sync marker, types and runs every segment of
     video\segments.json live, including the real Claude Code MCP session
     (video\mcp_viewer.py --live), draws the end marker, writes timing.json and runner.done,
     and keeps its window open until this script has stopped ffmpeg.
  5. Cleanup (always, in finally): ffmpeg stopped with 'q' on stdin (its exact PID is
     killed only as a last resort) BEFORE the console window may close: only after ffmpeg
     has exited is ffmpeg.stopped written, which releases the runner and the launcher;
     runner PID stopped only if it hangs, both console registry keys restored exactly
     (created keys removed), .mcp.json removed if this run created it.

  Font size: -FontPx 0 (default) = auto: the largest size whose -Rows fit into the work
  area height (term_runner.py auto_font_px); the runner steps down 1 px at a time (to
  -MinFontPx) until conhost confirms that Cols x Rows fit.
  6. -Assemble: assemble.py (subtitles only, no audio; timing rule in video\timing.py).

  -Repo: the checkout whose .venv, data\axiomtrace and build\ the commands use (default: this
  checkout if it has .venv, else D:\makefun\relate2026\axiom-trace-relate, so the capture
  also works from the video-subs worktree). The commands run with that checkout as working
  directory; the video scripts and docs come from this checkout.

.PARAMETER DryRun10s
  Styled window, types and runs `axiomtrace stats`, captures ~10 s, extracts one PNG
  frame, cleans up. No Claude session, no assembly.

.PARAMETER Plan
  v1 (default): video\segments.json, the recorded/uploaded video (docs/video-script.md),
  needs build\ for `verify --stratified`, output axiom-trace-demo.mp4.
  v2: video\segments-v2.json (docs/video-script-v2.md): explorer image cards, audit-claims,
  `verify --store` (no build\ needed), capture dir capture_v2_<stamp>, output
  axiom-trace-demo-v2.mp4. Preflight also checks that the -Repo .venv has the current
  axiomtrace package installed (audit-claims) and that the explorer images exist.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -Assemble
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -Plan v2 -Assemble
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File video\record_all.ps1 -DryRun10s
#>
param(
    [switch]$DryRun10s,
    [switch]$Assemble,
    [string]$Repo = "",
    [string]$Out = "D:\makefun\relate2026\video",
    [int]$Cols = 120,
    # 44 rows: the longest shot (axiomtrace axioms zorn, ~43 rows) keeps its first lines on screen;
    # assemble.py zooms shorter outputs back up (auto-zoom)
    [int]$Rows = 44,
    # 0 = auto (fit -Rows into the usable screen height); the runner may still step down to -MinFontPx
    [int]$FontPx = 0,
    [int]$MinFontPx = 16,
    [int]$PosX = 40,
    [int]$PosY = 40,
    [int]$MaxCaptureSeconds = 360,
    # rect: capture the window's client rectangle (physical pixels, DPI-aware). If the
    # dry-run PNG is shifted/cropped, try -RectScale (1/scale, e.g. 0.8 at 125 %) or -CaptureMode title.
    [ValidateSet("rect", "title")] [string]$CaptureMode = "rect",
    [double]$RectScale = 1.0,
    # by default the capture aborts (before ffmpeg starts) unless the runner reports Consolas/Lucida Console
    [switch]$AllowAnyFont,
    # v1 = video\segments.json (default, the uploaded video); v2 = video\segments-v2.json
    [ValidateSet("v1", "v2")] [string]$Plan = "v1"
)

$ErrorActionPreference = "Stop"
$Code = Split-Path -Parent $PSScriptRoot
if (-not $Repo) {
    if (Test-Path (Join-Path $Code ".venv\Scripts\axiomtrace.exe")) { $Repo = $Code }
    else { $Repo = "D:\makefun\relate2026\axiom-trace-relate" }
}
$Repo = (Resolve-Path $Repo).Path
$VideoDir = $PSScriptRoot
$PlanFile = Join-Path $VideoDir (@{ "v1" = "segments.json"; "v2" = "segments-v2.json" }[$Plan])
$OutName = @{ "v1" = "axiom-trace-demo.mp4"; "v2" = "axiom-trace-demo-v2.mp4" }[$Plan]
$VPy = Join-Path $Out ".venv\Scripts\python.exe"
$Title = "AxiomTrace Demo"
# conhost reads its settings from HKCU:\Console\<key>. The window is launched with
# `cmd /c start "<Title>" powershell.exe ...`, which passes <Title> in STARTUPINFO.lpTitle, so the
# key is the title ('\' -> '_'). If no title reached conhost it would use the exe path key
# (system root replaced by %SystemRoot%, '\' -> '_'). Both are styled for the run and restored exactly.
$RegKeys = @(
    ("HKCU:\Console\" + ($Title -replace '\\', '_')),
    "HKCU:\Console\%SystemRoot%_System32_WindowsPowerShell_v1.0_powershell.exe"
)
$FaceName = if (Test-Path (Join-Path $env:SystemRoot "Fonts\consola.ttf")) { "Consolas" } else { "Lucida Console" }
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
if ($DryRun10s) { $Cap = Join-Path $Out "dryrun_$Stamp" }
elseif ($Plan -eq "v1") { $Cap = Join-Path $Out "capture_$Stamp" }
else { $Cap = Join-Path $Out "capture_${Plan}_$Stamp" }

function Write-Step($msg) { Write-Host ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $msg) }
function Stop-Abort($msg) { Write-Host "ABORT: $msg" -ForegroundColor Red; exit 2 }
function Get-Epoch { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0 }
function Write-Utf8NoBom($path, $text) { [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false)) }

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class AxtWin {
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern uint GetDpiForSystem();
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindow(string cls, string title);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr h, int attr, out RECT r, int size);
    [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);
    [DllImport("user32.dll")] public static extern bool SystemParametersInfo(uint action, uint param, ref RECT r, uint ini);
    [DllImport("kernel32.dll")] public static extern uint WTSGetActiveConsoleSessionId();
}
"@

# ------------------------------------------------------------------ preflight
Write-Step "preflight"
[void][AxtWin]::SetProcessDPIAware()
$dpi = [AxtWin]::GetDpiForSystem()
$scale = $dpi / 96.0
$screenW = [AxtWin]::GetSystemMetrics(0); $screenH = [AxtWin]::GetSystemMetrics(1)
Write-Step ("screen {0}x{1} physical px, DPI {2} (scale {3:P0})" -f $screenW, $screenH, $dpi, $scale)
if ($scale -ne 1.0) {
    Write-Host "WARNING: display scaling is not 100%. Coordinates are taken DPI-aware (physical pixels), as gdigrab uses; check the dry-run PNG." -ForegroundColor Yellow
}
$need = @{
    "store"      = (Join-Path $Repo "data\axiomtrace");
    "repo venv"  = (Join-Path $Repo ".venv\Scripts\axiomtrace.exe");
    "mcp wrapper"= (Join-Path $Repo ".venv\Scripts\axiomtrace-mcp.exe");
    "video venv" = $VPy
}
$need["plan $Plan"] = $PlanFile
if (-not $DryRun10s -and $Plan -eq "v1") { $need["build (verify --stratified)"] = (Join-Path $Repo "build") }
if ($Plan -eq "v2") {
    $need["explorer image 1"] = (Join-Path $Code "docs\img\explorer-zorn-vs-zorng.png")
    $need["explorer image 2"] = (Join-Path $Code "docs\img\explorer-impact-ax-ac2.png")
}
foreach ($k in $need.Keys) { if (-not (Test-Path $need[$k])) { Stop-Abort "$k missing: $($need[$k])" } }
if ($Plan -eq "v2" -and -not $DryRun10s) {
    # axiomtrace.exe / axiomtrace-mcp.exe import the package installed in the -Repo .venv, not the
    # source tree: a stale install lacks audit-claims (and runs an older MCP server)
    $site = Join-Path $Repo ".venv\Lib\site-packages\axiomtrace"
    $stale = @(Get-ChildItem (Join-Path $Repo "axiomtrace\*.py") | Where-Object {
        $inst = Join-Path $site $_.Name
        -not (Test-Path $inst) -or (Get-FileHash $inst).Hash -ne (Get-FileHash $_.FullName).Hash } | ForEach-Object { $_.Name })
    if ($stale.Count -gt 0) {
        Stop-Abort ("the installed axiomtrace package in $Repo\.venv differs from the source ($($stale -join ', ')). " +
            "Reinstall it from a clean export (keeps build\ untouched), then re-run: " +
            "git archive HEAD pyproject.toml README.md LICENSE axiomtrace -o `$env:TEMP\axt.zip; " +
            "Expand-Archive `$env:TEMP\axt.zip `$env:TEMP\axt -Force; .venv\Scripts\python -m pip install --no-deps --force-reinstall `$env:TEMP\axt")
    }
}
Write-Step "plan $Plan ($PlanFile); commands run in $Repo (venv, store, build); video scripts from $VideoDir"
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Stop-Abort "ffmpeg not on PATH" }
$relate = Get-Command relate -ErrorAction SilentlyContinue
if (-not $relate -and -not (Test-Path "$env:LOCALAPPDATA\Programs\relate\relate.exe")) { Stop-Abort "relate CLI not found" }
if (-not $DryRun10s) {
    if (-not (Get-Command claude -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) { Stop-Abort "claude not found" }
}
if (Get-Process -Name LogonUI -ErrorAction SilentlyContinue) { Stop-Abort "the screen is locked (LogonUI is running). Unlock the PC and re-run." }
# (quser output is localized, so compare session ids instead of parsing "Active")
$mySession = (Get-Process -Id $PID).SessionId
$consoleSession = [AxtWin]::WTSGetActiveConsoleSessionId()
if ($mySession -eq 0) { Stop-Abort "running in session 0 (service); needs the interactive desktop" }
if ($mySession -ne $consoleSession) { Stop-Abort "this session ($mySession) is not the active console session ($consoleSession): disconnected or remote" }
# usable client height: work area (screen minus taskbar) minus caption and frame (physical px, DPI-aware)
$wa = New-Object AxtWin+RECT
if (-not [AxtWin]::SystemParametersInfo(0x30, 0, [ref]$wa, 0)) { $wa.Top = 0; $wa.Bottom = $screenH }   # SPI_GETWORKAREA
$chrome = [AxtWin]::GetSystemMetrics(4) + 2 * ([AxtWin]::GetSystemMetrics(33) + [AxtWin]::GetSystemMetrics(92))
$usableH = ($wa.Bottom - $wa.Top) - $chrome
$autoPx = [int](& $VPy (Join-Path $VideoDir "term_runner.py") --print-auto-font-px $usableH $Rows $dpi)
if ($FontPx -le 0) { $FontPx = $autoPx }
Write-Step ("work area height {0} px, caption+frame {1} px -> usable {2} px; font {3} px for {4} rows (auto estimate {5} px; the runner steps down if they do not fit)" -f `
    ($wa.Bottom - $wa.Top), $chrome, $usableH, $FontPx, $Rows, $autoPx)
$mcpBefore = Test-Path (Join-Path $Repo ".mcp.json")
if (Test-Path (Join-Path $Repo ".mcp.json.video-backup")) { Stop-Abort ".mcp.json.video-backup exists from an earlier run; restore it first" }

New-Item -ItemType Directory -Force -Path $Cap | Out-Null
Write-Step "capture directory $Cap"

# ------------------------------------------------------------------ console style
# The registry style is only a cosmetic head start (colors, initial size). The authoritative
# setup happens inside the window: term_runner.py sets code page 65001, then the font with
# SetCurrentConsoleFontEx, then buffer/window = Cols x Rows, and reports it in font.json.
# No "CodePage" value on purpose: dry run #2 showed that CodePage=65001 together with a
# TrueType FaceName makes conhost on a cp936 system reject the face (Consolas is not
# registered for that code page under HKLM\...\Console\TrueTypeFont) and fall back to the
# raster font 'Terminal'. Without it conhost starts with the CJK default (SimSun), which
# the runner then replaces at runtime.
$dw = [ordered]@{
    # FontFamily 0x36 = TMPF_TRUETYPE|FF_MODERN; FontSize = height in the high word, width 0
    "FontFamily" = 0x36; "FontSize" = ($FontPx -shl 16); "FontWeight" = 400;
    "WindowSize" = (($Rows -shl 16) -bor $Cols); "ScreenBufferSize" = (($Rows -shl 16) -bor $Cols);
    "QuickEdit" = 0; "InsertMode" = 0; "CursorSize" = 25; "ScreenColors" = 0x07; "PopupColors" = 0xF5;
    "ColorTable00" = 0x00161616; "ColorTable07" = 0x00D4D4D4; "ColorTable08" = 0x00767676;
    "HistoryNoDup" = 1; "ForceV2" = 1; "WindowAlpha" = 255
}
$styleNames = @($dw.Keys) + @("FaceName")
# backup: per key, whether it existed and the previous value/kind of every value we will write
$regBackup = @{}
foreach ($rk in $RegKeys) {
    $b = @{ existed = (Test-Path -LiteralPath $rk); values = @{} }
    if ($b.existed) {
        $item = Get-Item -LiteralPath $rk
        foreach ($n in $item.GetValueNames()) {
            if ($styleNames -contains $n) { $b.values[$n] = @($item.GetValue($n, $null, "DoNotExpandEnvironmentNames"), $item.GetValueKind($n)) }
        }
    }
    $regBackup[$rk] = $b
}
Write-Step ("console font: {0} {1}px (set by the runner at startup); registry style keys: {2}" -f $FaceName, $FontPx, ($RegKeys -join " | "))

$ffProc = $null
$runnerPid = $null
$exitCode = 0
try {
    foreach ($rk in $RegKeys) {
        if (-not (Test-Path -LiteralPath $rk)) { New-Item -Path $rk -Force | Out-Null }
        foreach ($k in $dw.Keys) { New-ItemProperty -LiteralPath $rk -Name $k -PropertyType DWord -Value $dw[$k] -Force | Out-Null }
        New-ItemProperty -LiteralPath $rk -Name "FaceName" -PropertyType String -Value $FaceName -Force | Out-Null
    }

    # ------------------------------------------------------------------ window
    $runnerArgs = "--out '$Cap' --go-file '$Cap\go.json' --stop-file '$Cap\ffmpeg.stopped' --title '$Title' --cols $Cols --rows $Rows --font-px $FontPx --min-font-px $MinFontPx --plan '$PlanFile'"
    if ($DryRun10s) { $runnerArgs += " --single 'axiomtrace stats' --hold 3 --skip-warmup" }
    $launcher = Join-Path $Cap "launch.ps1"
    # no chcp here: the runner sets code page 65001 itself, immediately before it sets the font.
    # After the runner the launcher waits for ffmpeg.stopped too (max 120 s), so even a crashed
    # runner cannot close the window while ffmpeg still grabs the screen.
    Write-Utf8NoBom $launcher ("Set-Location '$Repo'`r`n" +
        "`$env:PYTHONIOENCODING = 'utf-8'; `$env:PYTHONUTF8 = '1'; `$env:AXT_REPO = '$Repo'`r`n" +
        "& '$VPy' '$VideoDir\term_runner.py' $runnerArgs`r`n" +
        "`$d = (Get-Date).AddSeconds(120); while (-not (Test-Path '$Cap\ffmpeg.stopped') -and (Get-Date) -lt `$d) { Start-Sleep -Milliseconds 100 }`r`n")
    Write-Step "opening the styled console window"
    Start-Process -FilePath "cmd.exe" -WindowStyle Hidden -ArgumentList @(
        "/c", "start", "`"$Title`"", "powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$launcher`"")

    $deadline = (Get-Date).AddSeconds(20)
    while (-not (Test-Path "$Cap\runner.pid")) {
        if ((Get-Date) -gt $deadline) { throw "runner did not start (see $Cap\runner.err)" }
        Start-Sleep -Milliseconds 200
    }
    $runnerPid = [int](Get-Content "$Cap\runner.pid")
    # font self-check: the runner sets code page, font and size at startup and writes font.json
    # atomically (GetCurrentConsoleFontEx read-back). Checked as soon as it exists, so a wrong
    # font aborts before the warm-up, before the window is moved and before ffmpeg starts.
    $deadline = (Get-Date).AddSeconds(30)
    while (-not (Test-Path "$Cap\font.json")) {
        if (-not (Get-Process -Id $runnerPid -ErrorAction SilentlyContinue)) { throw "runner exited before writing font.json (see $Cap\runner.err)" }
        if ((Get-Date) -gt $deadline) { throw "runner wrote no font.json within 30 s (see $Cap\runner.err)" }
        Start-Sleep -Milliseconds 100
    }
    $font = Get-Content "$Cap\font.json" -Raw | ConvertFrom-Json
    # the runner may have stepped the font down so that the rows fit: its final request counts
    if ($font.requested -and $font.requested.font_px) { $FontPx = [int]$font.requested.font_px }
    if ($font.font_px_steps) {
        Write-Step ("font size steps: " + (($font.font_px_steps | ForEach-Object { "{0}px->{1}x{2}" -f $_.font_px, $_.cols, $_.rows }) -join ", "))
    }
    Write-Step ("console font reported: '{0}' {1}x{2} px (requested {3}), weight {4}, family 0x{5:X2}, code page {6}, window {7}x{8}, ok={9}" -f `
        $font.face_name, $font.width, $font.height, $FontPx, $font.weight, [int]$font.family, $font.output_cp, $font.cols, $font.rows, $font.ok)
    if ($font.ok -ne $true) {
        $why = "console font is '$($font.face_name)' $($font.height) px; required Consolas/Lucida Console at ${FontPx}+-2 px"
        if ($AllowAnyFont) {
            Write-Host "WARNING: $why - continuing (-AllowAnyFont)" -ForegroundColor Yellow
        } else {
            throw "ABORT: $why (capture not started; see $Cap\font.json; -AllowAnyFont to override)"
        }
    }
    if ($font.size_ok -ne $true) {
        Write-Host ("WARNING: console window is {0}x{1} cells, requested {2}x{3} ({4})" -f $font.cols, $font.rows, $Cols, $Rows, $font.size_error) -ForegroundColor Yellow
    }
    $deadline = (Get-Date).AddSeconds(90)
    while (-not (Test-Path "$Cap\runner.ready")) {
        if (-not (Get-Process -Id $runnerPid -ErrorAction SilentlyContinue)) { throw "runner exited during warm-up (see $Cap\runner.err)" }
        if ((Get-Date) -gt $deadline) { throw "warm-up did not finish within 90 s" }
        Start-Sleep -Milliseconds 200
    }
    $h = [IntPtr]::Zero
    $deadline = (Get-Date).AddSeconds(10)
    while ($h -eq [IntPtr]::Zero) {
        $h = [AxtWin]::FindWindow("ConsoleWindowClass", $Title)
        if ((Get-Date) -gt $deadline) { throw "console window '$Title' not found" }
        if ($h -eq [IntPtr]::Zero) { Start-Sleep -Milliseconds 200 }
    }
    # Only now (runner ready, final font and cell size applied) is the window placed. Its size
    # follows from font x cells, so it is only moved: HWND_TOPMOST = -1; SWP_NOSIZE 0x1 | SWP_SHOWWINDOW 0x40
    [void][AxtWin]::ShowWindow($h, 9)
    [void][AxtWin]::SetWindowPos($h, [IntPtr](-1), $PosX, $PosY, 0, 0, 0x41)
    [void][AxtWin]::SetForegroundWindow($h)
    Start-Sleep -Milliseconds 700
    # capture rect recomputed from the actual window (this process is DPI-aware -> physical px)
    $wr = New-Object AxtWin+RECT
    [void][AxtWin]::GetWindowRect($h, [ref]$wr)
    $fb = New-Object AxtWin+RECT
    # DWMWA_EXTENDED_FRAME_BOUNDS = 9: the visible frame without the invisible resize borders
    $hr = [AxtWin]::DwmGetWindowAttribute($h, 9, [ref]$fb, [Runtime.InteropServices.Marshal]::SizeOf([type][AxtWin+RECT]))
    if ($hr -ne 0) { $fb = $wr }
    $rc = New-Object AxtWin+RECT
    [void][AxtWin]::GetClientRect($h, [ref]$rc)
    $pt = New-Object AxtWin+POINT
    [void][AxtWin]::ClientToScreen($h, [ref]$pt)
    # client area in screen coordinates, clipped to the visible frame bounds
    $cx0 = [math]::Max($pt.X, $fb.Left); $cy0 = [math]::Max($pt.Y, $fb.Top)
    $cx1 = [math]::Min($pt.X + ($rc.Right - $rc.Left), $fb.Right); $cy1 = [math]::Min($pt.Y + ($rc.Bottom - $rc.Top), $fb.Bottom)
    $pt.X = $cx0; $pt.Y = $cy0
    $cw = ($cx1 - $cx0) - (($cx1 - $cx0) % 2)
    $ch = ($cy1 - $cy0) - (($cy1 - $cy0) % 2)
    Write-Step ("window rect ({0},{1})-({2},{3}), frame bounds ({4},{5})-({6},{7}), client {8}x{9} at ({10},{11})" -f `
        $wr.Left, $wr.Top, $wr.Right, $wr.Bottom, $fb.Left, $fb.Top, $fb.Right, $fb.Bottom, $cw, $ch, $pt.X, $pt.Y)
    if ($cw -lt 400 -or $ch -lt 300) { throw "client area too small: ${cw}x${ch}" }
    if (($pt.X + $cw) -gt $screenW -or ($pt.Y + $ch) -gt $screenH -or $pt.X -lt 0 -or $pt.Y -lt 0) {
        throw "window client area ($($pt.X),$($pt.Y) ${cw}x${ch}) is not fully on screen ${screenW}x${screenH}; lower -FontPx or -Rows"
    }
    $capInfo = @{ title = $Title; plan = $Plan; x = $pt.X; y = $pt.Y; width = $cw; height = $ch; dpi = $dpi; cols = $font.cols; rows = $font.rows; font_px = $FontPx;
                  font_face = $font.face_name; font_height = $font.height; font_ok = $font.ok; mode = $CaptureMode; rect_scale = $RectScale;
                  window_rect = @($wr.Left, $wr.Top, $wr.Right, $wr.Bottom); frame_bounds = @($fb.Left, $fb.Top, $fb.Right, $fb.Bottom) }
    Write-Utf8NoBom "$Cap\capture.json" ($capInfo | ConvertTo-Json)
    Write-Step ("capturing client area at ({0},{1}) {2}x{3}" -f $pt.X, $pt.Y, $cw, $ch)

    # ------------------------------------------------------------------ ffmpeg
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = (Get-Command ffmpeg).Source
    if ($CaptureMode -eq "title") {
        # gdigrab finds the window by title and grabs its client area (crop keeps the size even for x264)
        $grab = "-i title=`"$Title`""
        $post = "-vf crop=trunc(iw/2)*2:trunc(ih/2)*2"
    } else {
        $gx = [int][math]::Round($pt.X * $RectScale); $gy = [int][math]::Round($pt.Y * $RectScale)
        $gw = [int][math]::Round($cw * $RectScale); $gw -= $gw % 2
        $gh = [int][math]::Round($ch * $RectScale); $gh -= $gh % 2
        $grab = "-offset_x $gx -offset_y $gy -video_size ${gw}x${gh} -i desktop"
        $post = ""
    }
    $psi.Arguments = "-hide_banner -y -f gdigrab -framerate 30 -draw_mouse 0 $grab $post " +
                     "-c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p " +
                     "-progress ffprogress.txt -stats_period 0.25 raw.mkv"
    Write-Utf8NoBom "$Cap\ffmpeg_args.txt" $psi.Arguments
    $psi.WorkingDirectory = $Cap
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.CreateNoWindow = $true
    $psi.EnvironmentVariables["FFREPORT"] = "file=ffmpeg.log:level=32"
    $ffProc = [System.Diagnostics.Process]::Start($psi)
    Write-Step "ffmpeg PID $($ffProc.Id)"

    $start = $null
    $deadline = (Get-Date).AddSeconds(15)
    while ($null -eq $start) {
        if ($ffProc.HasExited) { throw "ffmpeg exited early (see $Cap\ffmpeg.log)" }
        if ((Get-Date) -gt $deadline) { throw "ffmpeg produced no frames within 15 s" }
        Start-Sleep -Milliseconds 50
        if (Test-Path "$Cap\ffprogress.txt") {
            $now = Get-Epoch
            $txt = Get-Content "$Cap\ffprogress.txt" -Raw -ErrorAction SilentlyContinue
            if ($txt) {
                $us = [regex]::Matches($txt, "out_time_us=(\d+)")
                $fr = [regex]::Matches($txt, "frame=(\d+)")
                if ($us.Count -gt 0 -and $fr.Count -gt 0 -and [int64]$fr[$fr.Count - 1].Groups[1].Value -gt 0) {
                    $start = $now - ([int64]$us[$us.Count - 1].Groups[1].Value / 1e6)
                }
            }
        }
    }
    Write-Utf8NoBom "$Cap\go.json" ("{""capture_start_epoch"": " + $start.ToString([Globalization.CultureInfo]::InvariantCulture) + "}")
    Write-Step "recording - do not touch the PC until it says done"

    $deadline = (Get-Date).AddSeconds($MaxCaptureSeconds)
    while (-not (Test-Path "$Cap\runner.done")) {
        if ($ffProc.HasExited) { throw "ffmpeg stopped during the capture (see $Cap\ffmpeg.log)" }
        if (-not (Get-Process -Id $runnerPid -ErrorAction SilentlyContinue)) { throw "runner exited without finishing (see $Cap\runner.err)" }
        if ((Get-Date) -gt $deadline) { throw "capture exceeded $MaxCaptureSeconds s" }
        Start-Sleep -Milliseconds 250
    }
    # the runner now shows the cyan end marker and waits; let ffmpeg grab it for ~1 s
    Start-Sleep -Milliseconds 1000
    Write-Step "runner done; stopping ffmpeg (the console stays open until ffmpeg has exited)"
}
catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 1
}
finally {
    if ($ffProc -and -not $ffProc.HasExited) {
        try { $ffProc.StandardInput.Write("q"); $ffProc.StandardInput.Flush() } catch {}
        if (-not $ffProc.WaitForExit(20000)) {
            Write-Host "ffmpeg did not stop on 'q'; killing its exact PID $($ffProc.Id)"
            $ffProc.Kill()
            [void]$ffProc.WaitForExit(5000)
        }
    }
    # only now (ffmpeg gone, nothing is grabbed any more) may the console window close
    if (Test-Path $Cap) {
        $stopInfo = "{""ffmpeg_exited_epoch"": " + (Get-Epoch).ToString([Globalization.CultureInfo]::InvariantCulture) + "}"
        Write-Utf8NoBom "$Cap\ffmpeg.stopped" $stopInfo
    }
    if ($runnerPid -and (Get-Process -Id $runnerPid -ErrorAction SilentlyContinue)) {
        if (Test-Path "$Cap\runner.done") {
            $rp = Get-Process -Id $runnerPid -ErrorAction SilentlyContinue
            if ($rp -and -not $rp.WaitForExit(10000)) { Write-Host "stopping runner PID $runnerPid"; Stop-Process -Id $runnerPid -Force }
        } else {
            Write-Host "stopping runner PID $runnerPid"
            Stop-Process -Id $runnerPid -Force
        }
    }
    # restore the console style keys: remove keys this run created; in pre-existing keys put
    # back the previous values and delete only the values this run added
    foreach ($rk in $RegKeys) {
        $b = $regBackup[$rk]
        try {
            if (-not $b.existed) {
                if (Test-Path -LiteralPath $rk) { Remove-Item -LiteralPath $rk -Recurse -Force }
                continue
            }
            if (-not (Test-Path -LiteralPath $rk)) { New-Item -Path $rk -Force | Out-Null }
            foreach ($n in $styleNames) {
                if ($b.values.ContainsKey($n)) {
                    New-ItemProperty -LiteralPath $rk -Name $n -Value $b.values[$n][0] -PropertyType $b.values[$n][1] -Force | Out-Null
                } else {
                    Remove-ItemProperty -LiteralPath $rk -Name $n -ErrorAction SilentlyContinue
                }
            }
        } catch {
            Write-Host "WARNING: could not restore $rk : $($_.Exception.Message)" -ForegroundColor Yellow; $exitCode = 1
        }
    }
    $mcp = Join-Path $Repo ".mcp.json"
    if (-not $mcpBefore -and (Test-Path $mcp)) { Remove-Item $mcp -Force; Write-Host "removed leftover .mcp.json" }
    if (-not $mcpBefore -and (Test-Path $mcp)) { Write-Host "WARNING: .mcp.json still present" -ForegroundColor Yellow; $exitCode = 1 }
    Write-Step "cleanup done (console registry keys restored, .mcp.json: $(if (Test-Path $mcp) { 'present (pre-existing)' } else { 'absent' }))"
}

if ($exitCode -ne 0) { exit $exitCode }
$raw = Join-Path $Cap "raw.mkv"
$dur = & ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 $raw
Write-Step ("raw capture {0} ({1:N1} s)" -f $raw, [double]$dur)

if ($DryRun10s) {
    & ffmpeg -v error -y -sseof -1.5 -i $raw -frames:v 1 (Join-Path $Cap "dryrun_frame.png")
    Write-Step "frame: $(Join-Path $Cap 'dryrun_frame.png')"
    exit 0
}

if ($Assemble) {
    & $VPy "$VideoDir\assemble.py" --capture $Cap --plan $Plan --output (Join-Path $Out $OutName)
    if ($LASTEXITCODE -ne 0) { exit 1 }
}
Write-Step "done"
