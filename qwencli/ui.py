"""Terminal UI styled after Claude Code v2.1.x."""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable

from . import __app_name__, __version__

# Truecolor ANSI palette matching the Claude Code screenshot
RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
UNDERLINE = "\x1b[4m"

FG_CORAL = "\x1b[38;2;217;119;87m"     # mascot accent (#D97757)
FG_WHITE = "\x1b[38;2;242;242;242m"    # primary text
FG_GRAY = "\x1b[38;2;140;140;140m"     # secondary text
FG_RULE = "\x1b[38;2;92;92;92m"        # horizontal divider
FG_AMBER = "\x1b[38;2;235;175;65m"     # auto mode indicator
FG_CYAN = "\x1b[38;2;86;194;214m"      # ask mode indicator
FG_GREEN = "\x1b[38;2;110;201;123m"    # plan mode / connected indicator
FG_RED = "\x1b[38;2;235;95;110m"       # offline / error indicator

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

MODE_STYLE = {
    "auto": (FG_AMBER, "auto mode on"),
    "ask": (FG_CYAN, "ask mode on"),
    "plan": (FG_GREEN, "plan mode on"),
}

# Compact 3-line pixel-art mascot inspired by the Claude Code terminal header
MASCOT_LINES = (
    " ▐▛███▜▌ ",
    "▝▜█████▛▘",
    "  ▘▘ ▝▝  ",
)

# Exact Claude Code pulsing starburst spinner (ping-pong with brief holds)
SPINNER_FRAMES = ("·", "·", "✢", "✳", "∗", "✻", "✽", "✽", "✻", "∗", "✳", "✢")

# Shimmer palette: terracotta/orange base -> warm near-white highlight
SHIMMER_BASE_RGB = (217, 119, 87)       # #D97757
SHIMMER_PEAK_RGB = (255, 238, 226)      # #FFEEE2

# Classic Claude Code-style playful thinking verbs
THINKING_VERBS = (
    "Accomplishing",
    "Actualizing",
    "Architecting",
    "Baking",
    "Brewing",
    "Calculating",
    "Cerebrating",
    "Churning",
    "Coalescing",
    "Cogitating",
    "Combobulating",
    "Composing",
    "Computing",
    "Concocting",
    "Considering",
    "Contemplating",
    "Cooking",
    "Crafting",
    "Crunching",
    "Deliberating",
    "Determining",
    "Discombobulating",
    "Finagling",
    "Flibbertigibbeting",
    "Forging",
    "Generating",
    "Hatching",
    "Hullaballooing",
    "Ideating",
    "Inferring",
    "Manifesting",
    "Marinating",
    "Mulling",
    "Musing",
    "Noodling",
    "Overthinking",
    "Percolating",
    "Pondering",
    "Processing",
    "Reticulating",
    "Ruminating",
    "Sautéing",
    "Simmering",
    "Spelunking",
    "Stewing",
    "Synthesizing",
    "Thinking",
    "Transmuting",
    "Vibing",
    "Working",
)


def enable_ansi() -> bool:
    """Enable ANSI/VT100 escape sequences on Windows consoles."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
            return True
    except Exception:
        pass
    return False


def term_width(default: int = 80) -> int:
    try:
        return max(40, shutil.get_terminal_size((default, 24)).columns)
    except OSError:
        return default


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def clear_screen() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()


def rule_line(width: int | None = None) -> str:
    w = width or term_width()
    return f"{FG_RULE}{'─' * w}{RESET}"


def render_header(
    model: str,
    cwd: str | None = None,
    version: str = __version__,
    app_name: str = __app_name__,
) -> str:
    """Render the top banner matching the Claude Code screenshot."""
    work_dir = cwd or str(Path.cwd())
    info_lines = [
        f"{BOLD}{FG_WHITE}{app_name}{RESET} {FG_GRAY}v{version}{RESET}",
        f"{FG_GRAY}{model} · Hugging Face Direct{RESET}",
        f"{FG_GRAY}{work_dir}{RESET}",
    ]
    rows: list[str] = []
    for mascot_row, info_row in zip(MASCOT_LINES, info_lines):
        rows.append(f"{FG_CORAL}{mascot_row}{RESET}  {info_row}")

    summary = [
        "",
        f"  {BOLD}{FG_WHITE}Updated:{RESET} {FG_WHITE}6 tools, direct HF Qwen, auto/ask/plan modes{RESET}",
        f"  {UNDERLINE}{FG_GRAY}/changelog{RESET}{FG_GRAY} for details · {RESET}{UNDERLINE}{FG_GRAY}/help{RESET}{FG_GRAY} for commands{RESET}",
        "",
    ]
    return "\n".join(rows + summary)


def render_status_bar(
    mode: str,
    connected: bool,
    status_label: str,
    width: int | None = None,
) -> str:
    """Render the bottom status line with mode on the left and status on the right."""
    w = width or term_width()
    color, label = MODE_STYLE.get(mode, (FG_AMBER, f"{mode} mode on"))
    left = f" {color}▸▸ {label}{RESET} {FG_GRAY}(shift+tab to cycle){RESET}"

    if connected:
        right = f"{FG_GREEN}{status_label}{RESET} "
    else:
        right = f"{FG_RED}{status_label}{RESET} "

    gap = w - visible_len(left) - visible_len(right)
    if gap < 2:
        return left
    return f"{left}{' ' * gap}{right}"


def render_shimmer_text(
    text: str,
    phase: float,
    base_rgb: tuple[int, int, int] = SHIMMER_BASE_RGB,
    peak_rgb: tuple[int, int, int] = SHIMMER_PEAK_RGB,
    wave_width: float = 3.2,
) -> str:
    """Color each character with a moving orange -> near-white shimmer gradient."""
    import math

    out: list[str] = []
    for idx, ch in enumerate(text):
        dist = abs(idx - phase)
        # Smooth Gaussian highlight sweeping across the phrase
        intensity = math.exp(-(dist * dist) / (2.0 * wave_width * wave_width))
        r = int(base_rgb[0] + (peak_rgb[0] - base_rgb[0]) * intensity)
        g = int(base_rgb[1] + (peak_rgb[1] - base_rgb[1]) * intensity)
        b = int(base_rgb[2] + (peak_rgb[2] - base_rgb[2]) * intensity)
        out.append(f"\x1b[38;2;{r};{g};{b}m{ch}")
    out.append(RESET)
    return "".join(out)


def pick_thinking_verb(rng: object | None = None) -> str:
    import random

    chooser = rng if rng is not None else random
    return chooser.choice(THINKING_VERBS)  # type: ignore[attr-defined]


class ThinkingSpinner:
    """Animated Claude Code-style starburst spinner with moving orange shimmer."""

    def __init__(self, verb: str | None = None, enabled: bool | None = None) -> None:
        self.verb = verb or pick_thinking_verb()
        self.enabled = sys.stdout.isatty() if enabled is None else enabled
        self._stop_event = None
        self._thread = None
        self._start_time = 0.0
        self._stopped = False

    def render_frame(self, tick: int, elapsed: float = 0.0) -> str:
        """Render a single spinner frame (also convenient for unit tests)."""
        star_idx = (tick // 2) % len(SPINNER_FRAMES)
        star = SPINNER_FRAMES[star_idx]
        label = f"{self.verb}…"
        span = len(label) + 6
        phase = (tick * 0.45) % span - 3.0
        shimmer = render_shimmer_text(label, phase)
        timer = f" {FG_GRAY}({int(elapsed)}s){RESET}" if elapsed >= 1.0 else ""
        return f"{FG_CORAL}{star}{RESET} {shimmer}{timer}"

    def start(self) -> None:
        import threading
        import time

        if self._thread is not None:
            return
        self._start_time = time.monotonic()
        self._stopped = False
        if not self.enabled:
            return
        self._stop_event = threading.Event()

        def _loop() -> None:
            tick = 0
            while self._stop_event is not None and not self._stop_event.is_set():
                elapsed = time.monotonic() - self._start_time
                frame = self.render_frame(tick, elapsed)
                sys.stdout.write(f"\r\x1b[2K{frame}")
                sys.stdout.flush()
                tick += 1
                self._stop_event.wait(0.055)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self, print_summary: bool = False) -> float:
        import time

        if self._stopped:
            return 0.0
        self._stopped = True
        elapsed = time.monotonic() - self._start_time if self._start_time else 0.0
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
        if self.enabled:
            sys.stdout.write("\r\x1b[2K")
            if print_summary:
                secs = max(1, int(round(elapsed)))
                sys.stdout.write(
                    f"{FG_CORAL}✻{RESET} {FG_GRAY}{self.verb} for {secs}s{RESET}\n"
                )
            sys.stdout.flush()
        return elapsed


def print_banner(model: str, cwd: str | None = None) -> None:
    print(render_header(model=model, cwd=cwd))


def print_tool_call(name: str, summary: str) -> None:
    print(f"  {FG_CORAL}●{RESET} {BOLD}{FG_WHITE}{name}{RESET} {FG_GRAY}{summary}{RESET}")


def print_tool_result(preview: str, is_error: bool = False) -> None:
    color = FG_RED if is_error else FG_GRAY
    first_lines = preview.splitlines()[:4]
    for line in first_lines:
        print(f"    {FG_RULE}⎿{RESET}  {color}{line[:140]}{RESET}")
    if len(preview.splitlines()) > 4:
        extra = len(preview.splitlines()) - 4
        print(f"       {FG_GRAY}… +{extra} more line(s){RESET}")


def print_error(message: str) -> None:
    print(f"{FG_RED}✗ {message}{RESET}")


def print_info(message: str) -> None:
    print(f"{FG_GRAY}{message}{RESET}")


def print_success(message: str) -> None:
    print(f"{FG_GREEN}✓ {message}{RESET}")


def read_prompt_box(
    mode: str,
    connected: bool,
    endpoint_label: str,
    on_cycle_mode: Callable[[], str],
    history: list[str] | None = None,
) -> str | None:
    """Draw the Claude Code-style prompt box and read one user line.

    Returns None on EOF / Ctrl+D. Supports Shift+Tab to cycle mode on Windows TTY.
    """
    w = term_width()
    print(rule_line(w))

    # Non-interactive fallback (pipes / redirected stdin / non-Windows simple mode)
    if not sys.stdin.isatty() or os.name != "nt":
        sys.stdout.write(f"{BOLD}{FG_WHITE}> {RESET}")
        sys.stdout.flush()
        print("\n" + rule_line(w))
        print(render_status_bar(mode, connected, endpoint_label, w))
        try:
            return input()
        except (EOFError, KeyboardInterrupt):
            return None

    import msvcrt

    buf: list[str] = []
    hist = history if history is not None else []
    hist_idx = len(hist)
    current_mode = mode

    # Print prompt line, bottom rule, and status bar (cursor sits on prompt line)
    sys.stdout.write(f"{BOLD}{FG_WHITE}> {RESET}\n")
    sys.stdout.write(rule_line(w) + "\n")
    sys.stdout.write(render_status_bar(current_mode, connected, endpoint_label, w))
    # Move cursor back up 2 lines to right after "> "
    sys.stdout.write("\x1b[2A\r\x1b[2C")
    sys.stdout.flush()

    def _redraw_line() -> None:
        text = "".join(buf)
        sys.stdout.write(f"\r\x1b[2K{BOLD}{FG_WHITE}> {RESET}{text}")
        sys.stdout.flush()

    def _redraw_status() -> None:
        bar = render_status_bar(current_mode, connected, endpoint_label, term_width())
        text = "".join(buf)
        # Save pos, move down 2 lines, redraw status, move back up 2 lines & restore col
        sys.stdout.write(f"\x1b[2B\r\x1b[2K{bar}\x1b[2A\r\x1b[{2 + len(text)}C")
        sys.stdout.flush()

    while True:
        ch = msvcrt.getwch()

        # Ctrl+C
        if ch == "\x03":
            sys.stdout.write("\x1b[2B\n")
            sys.stdout.flush()
            raise KeyboardInterrupt

        # Ctrl+D
        if ch == "\x04":
            sys.stdout.write("\x1b[2B\n")
            sys.stdout.flush()
            return None

        # Enter
        if ch in ("\r", "\n"):
            sys.stdout.write("\x1b[2B\n")
            sys.stdout.flush()
            result = "".join(buf)
            if result.strip() and (not hist or hist[-1] != result):
                hist.append(result)
            return result

        # Backspace
        if ch == "\x08":
            if buf:
                buf.pop()
                _redraw_line()
            continue

        # Shift+Tab (ESC [ Z)
        if ch == "\x1b":
            # Read potential escape sequence without blocking forever
            seq = ""
            while msvcrt.kbhit():
                seq += msvcrt.getwch()
            if seq == "[Z":
                current_mode = on_cycle_mode()
                _redraw_status()
            continue

        # Special keys prefix (arrows, Shift+Tab on some Windows terminals)
        if ch in ("\x00", "\xe0"):
            key = msvcrt.getwch()
            if key == "H":  # Up arrow
                if hist and hist_idx > 0:
                    hist_idx -= 1
                    buf = list(hist[hist_idx])
                    _redraw_line()
            elif key == "P":  # Down arrow
                if hist_idx < len(hist) - 1:
                    hist_idx += 1
                    buf = list(hist[hist_idx])
                else:
                    hist_idx = len(hist)
                    buf = []
                _redraw_line()
            elif key == "\x0f":  # Shift+Tab scancode 0x0F
                current_mode = on_cycle_mode()
                _redraw_status()
            continue

        # Regular printable character
        if ch.isprintable():
            buf.append(ch)
            sys.stdout.write(ch)
            sys.stdout.flush()
