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
FG_SELECT = "\x1b[38;2;154;168;255m"   # active slash-command highlight (#9AA8FF)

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

# Claude Code-style pulsing starburst spinner (pure text glyphs — avoids Windows green emoji for U+2733)
SPINNER_FRAMES = ("·", "·", "✢", "✶", "∗", "✻", "✽", "✽", "✻", "∗", "✶", "✢")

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


def _win_console_info() -> tuple[int, int, int] | None:
    """Return (visible_cols, visible_rows, cursor_row_1based) via Win32 CSBI."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

        class SMALL_RECT(ctypes.Structure):
            _fields_ = [
                ("Left", wintypes.SHORT),
                ("Top", wintypes.SHORT),
                ("Right", wintypes.SHORT),
                ("Bottom", wintypes.SHORT),
            ]

        class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
            _fields_ = [
                ("dwSize", COORD),
                ("dwCursorPosition", COORD),
                ("wAttributes", wintypes.WORD),
                ("srWindow", SMALL_RECT),
                ("dwMaximumWindowSize", COORD),
            ]

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        csbi = CONSOLE_SCREEN_BUFFER_INFO()
        if kernel32.GetConsoleScreenBufferInfo(handle, ctypes.byref(csbi)):
            cols = int(csbi.srWindow.Right - csbi.srWindow.Left + 1)
            rows = int(csbi.srWindow.Bottom - csbi.srWindow.Top + 1)
            cur_row = int(csbi.dwCursorPosition.Y - csbi.srWindow.Top + 1)
            if cols >= 20 and rows >= 8:
                return cols, rows, max(1, min(rows, cur_row))
    except Exception:
        pass
    return None


def term_width(default: int = 80) -> int:
    info = _win_console_info()
    if info is not None:
        return max(40, info[0])
    try:
        return max(40, shutil.get_terminal_size((default, 24)).columns)
    except OSError:
        return default


def safe_width(default: int = 80) -> int:
    """Return term_width() - 1 so full-width lines never trigger column-W autowrap."""
    return max(20, term_width(default) - 1)


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def clear_screen() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\x1b[r\x1b[2J\x1b[H")
        sys.stdout.flush()


def rule_line(width: int | None = None) -> str:
    w = width if width is not None else safe_width()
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
    w = width if width is not None else safe_width()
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


_COMPLEX_TASK_PATTERNS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("debug", "bug", "error", "fix", "crash", "traceback", "ошибк", "баг", "исправ", "почин"), "Debugging"),
    (("refactor", "clean", "optimize", "rewrite", "рефактор", "оптимиз", "улучш"), "Refactoring"),
    (("search", "find", "grep", "where", "найди", "поиск", "где"), "Searching workspace"),
    (("test", "pytest", "unittest", "тест", "проверь"), "Running checks"),
    (("create", "write", "build", "implement", "add", "создай", "напиши", "добав", "реализ"), "Writing code"),
    (("analyze", "explain", "review", "read", "проанализ", "объясн", "разбер", "прочитай"), "Analyzing"),
    (("git", "commit", "push", "github", "коммит", "пуш"), "Updating repository"),
)


def classify_task_activity(prompt: str) -> str:
    """Return a short activity hint only for complex/coding tasks, else empty string."""
    lowered = prompt.strip().lower()
    if len(lowered) < 18 and not any(
        kw in lowered for kws, _ in _COMPLEX_TASK_PATTERNS for kw in kws
    ):
        return ""
    for keywords, label in _COMPLEX_TASK_PATTERNS:
        if any(kw in lowered for kw in keywords):
            return label
    if len(lowered) >= 90:
        return "Reasoning"
    return ""


class ThinkingSpinner:
    """Animated Claude Code-style starburst spinner with moving orange shimmer."""

    def __init__(
        self,
        verb: str | None = None,
        activity: str = "",
        enabled: bool | None = None,
    ) -> None:
        self.verb = verb or pick_thinking_verb()
        self.activity = activity.strip()
        self.enabled = sys.stdout.isatty() if enabled is None else enabled
        self._stop_event = None
        self._thread = None
        self._start_time = 0.0
        self._stopped = False

    def render_frame(self, tick: int, elapsed: float = 0.0) -> str:
        """Render a single spinner frame (also convenient for unit tests)."""
        star_idx = (tick // 2) % len(SPINNER_FRAMES)
        star = SPINNER_FRAMES[star_idx]
        if self.activity:
            label = f"{self.verb} · {self.activity}…"
        else:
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


def filter_commands(
    text: str,
    commands: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Filter slash commands matching the typed prefix (case-insensitive)."""
    stripped = text.strip()
    if not stripped.startswith("/") or " " in stripped:
        return []
    prefix = stripped.lower()
    return [(cmd, desc) for cmd, desc in commands if cmd.lower().startswith(prefix)]


def render_command_menu(
    matches: list[tuple[str, str]],
    selected_idx: int = 0,
    max_visible: int = 10,
    width: int | None = None,
) -> list[str]:
    """Render the Claude Code-style slash command picker rows."""
    if not matches:
        return []
    w = width or term_width()
    idx = max(0, min(selected_idx, len(matches) - 1))

    # Scroll window keeping selected_idx visible
    if idx >= max_visible:
        start = idx - max_visible + 1
    else:
        start = 0
    visible = matches[start : start + max_visible]
    hidden_below = len(matches) - (start + len(visible))

    col_width = max(len(c) for c, _ in matches) + 4
    col_width = max(col_width, 16)
    desc_max = max(10, w - col_width - 5)

    lines: list[str] = []
    for offset, (cmd, desc) in enumerate(visible):
        actual_idx = start + offset
        short_desc = desc[:desc_max]
        padded_cmd = cmd.ljust(col_width)
        if actual_idx == idx:
            lines.append(f"{FG_SELECT}> {padded_cmd}{short_desc}{RESET}")
        else:
            lines.append(f"  {FG_GRAY}{padded_cmd}{short_desc}{RESET}")

    if hidden_below > 0:
        lines.append(f"  {FG_GRAY}↓ {hidden_below} more{RESET}")

    return lines


def term_height(default: int = 24) -> int:
    info = _win_console_info()
    if info is not None:
        return max(10, info[1])
    try:
        return max(10, shutil.get_terminal_size((80, default)).lines)
    except OSError:
        return default


_ACTIVE_SCROLL_BOTTOM = 0


def _ensure_scroll_region(chat_bottom: int) -> None:
    """Set DECSTBM scroll region only when changed (since DECSTBM moves cursor to 1,1)."""
    global _ACTIVE_SCROLL_BOTTOM
    if _ACTIVE_SCROLL_BOTTOM != chat_bottom:
        sys.stdout.write(f"\x1b[1;{chat_bottom}r")
        _ACTIVE_SCROLL_BOTTOM = chat_bottom


def _draw_bottom_dock(
    text: str,
    mode: str,
    connected: bool,
    status_label: str,
    menu_lines: list[str] | None = None,
    place_cursor: bool = True,
) -> int:
    """Draw the ONE persistent prompt box anchored at the bottom of the terminal."""
    w = safe_width()
    h = term_height()
    dock_rows = 4
    chat_bottom = max(4, h - dock_rows)
    top_row = chat_bottom + 1

    _ensure_scroll_region(chat_bottom)
    out: list[str] = [
        f"\x1b[{top_row};1H\x1b[2K{rule_line(w)}",
        f"\x1b[{top_row + 1};1H\x1b[2K{BOLD}{FG_WHITE}> {RESET}{text}",
        f"\x1b[{top_row + 2};1H\x1b[2K{rule_line(w)}",
        f"\x1b[{top_row + 3};1H\x1b[2K{render_status_bar(mode, connected, status_label, w)}",
    ]

    if menu_lines:
        start_row = max(1, chat_bottom - len(menu_lines) + 1)
        for i, mline in enumerate(menu_lines[:chat_bottom]):
            out.append(f"\x1b[{start_row + i};1H\x1b[2K{mline}")

    if place_cursor:
        out.append(f"\x1b[{top_row + 1};{3 + len(text)}H")
    sys.stdout.write("".join(out))
    sys.stdout.flush()
    return chat_bottom


def reset_scroll_region() -> None:
    """Restore full-screen terminal scroll region on exit or /clear."""
    global _ACTIVE_SCROLL_BOTTOM
    _ACTIVE_SCROLL_BOTTOM = 0
    if sys.stdout.isatty():
        sys.stdout.write("\x1b[r")
        sys.stdout.flush()


def enter_chat_dock(
    mode: str,
    connected: bool,
    status_label: str,
    start_row: int = 8,
) -> None:
    """Erase the welcome prompt box under the banner, pin the dock to bottom, and put cursor at start_row."""
    if not sys.stdout.isatty():
        return
    # Wipe old welcome box below the 7-line header
    sys.stdout.write(f"\x1b[{start_row};1H\x1b[J")
    chat_bottom = _draw_bottom_dock(
        text="",
        mode=mode,
        connected=connected,
        status_label=status_label,
        menu_lines=None,
        place_cursor=False,
    )
    target = max(1, min(chat_bottom, start_row))
    sys.stdout.write(f"\x1b[{target};1H")
    sys.stdout.flush()


def read_prompt_box(
    mode: str,
    connected: bool,
    endpoint_label: str,
    on_cycle_mode: Callable[[], str],
    history: list[str] | None = None,
    commands: list[tuple[str, str]] | None = None,
    pin_bottom: bool = False,
    banner_renderer: Callable[[], str] | None = None,
) -> str | None:
    """Draw the Claude Code-style prompt box and read one user line.

    - Welcome mode (`pin_bottom=False`): uses exact absolute viewport rows right below
      the 7-line banner (rows 8..11) — never loses the input line or wraps.
    - Chat mode (`pin_bottom=True`): uses a single persistent bottom dock (`H-3..H`)
      with a DECSTBM scroll region (`1..H-4`) so messages stay strictly above it.
    """
    w = safe_width()

    # Non-interactive fallback (pipes / redirected stdin / non-Windows simple mode)
    if not sys.stdin.isatty() or os.name != "nt":
        print(rule_line(w))
        sys.stdout.write(f"{BOLD}{FG_WHITE}> {RESET}")
        sys.stdout.flush()
        print("\n" + rule_line(w))
        print(render_status_bar(mode, connected, endpoint_label, w))
        try:
            return input()
        except (EOFError, KeyboardInterrupt):
            return None

    import msvcrt
    import time

    buf: list[str] = []
    hist = history if history is not None else []
    cmd_list = commands or []
    hist_idx = len(hist)
    current_mode = mode
    menu_idx = 0
    rendered_menu_lines = 0
    last_size = (term_width(), term_height())

    def _current_matches() -> list[tuple[str, str]]:
        return filter_commands("".join(buf), cmd_list)

    if pin_bottom:
        info = _win_console_info()
        chat_bottom_init = max(4, term_height() - 4)
        saved_chat_row = min(chat_bottom_init, info[2]) if info else chat_bottom_init

        def _refresh_dock(show_menu: bool = True) -> None:
            nonlocal menu_idx, rendered_menu_lines, saved_chat_row
            text = "".join(buf)
            chat_bottom = max(4, term_height() - 4)
            matches = _current_matches() if show_menu else []
            if matches:
                menu_idx = max(0, min(menu_idx, len(matches) - 1))
                m_lines = render_command_menu(
                    matches, menu_idx, max_visible=8, width=safe_width()
                )
                # Scroll chat text up if the popup would overlap existing chat lines
                popup_top = max(1, chat_bottom - len(m_lines) + 1)
                if saved_chat_row >= popup_top:
                    overlap = saved_chat_row - popup_top + 1
                    _ensure_scroll_region(chat_bottom)
                    sys.stdout.write(f"\x1b[{chat_bottom};1H" + ("\n" * overlap))
                    saved_chat_row = max(1, saved_chat_row - overlap)
            else:
                menu_idx = 0
                m_lines = []

            if rendered_menu_lines > len(m_lines):
                clear_start = max(1, chat_bottom - rendered_menu_lines + 1)
                clear_end = max(1, chat_bottom - len(m_lines))
                clr = [f"\x1b[{r};1H\x1b[2K" for r in range(clear_start, clear_end + 1)]
                sys.stdout.write("".join(clr))
            rendered_menu_lines = len(m_lines)
            _draw_bottom_dock(text, current_mode, connected, endpoint_label, m_lines)

        def _clear_and_commit() -> None:
            nonlocal rendered_menu_lines
            chat_bottom = max(4, term_height() - 4)
            if rendered_menu_lines > 0:
                clear_start = max(1, chat_bottom - rendered_menu_lines + 1)
                clr = [f"\x1b[{r};1H\x1b[2K" for r in range(clear_start, chat_bottom + 1)]
                sys.stdout.write("".join(clr))
                rendered_menu_lines = 0
            _draw_bottom_dock(
                "",
                current_mode,
                connected,
                endpoint_label,
                menu_lines=None,
                place_cursor=False,
            )
            target = max(1, min(chat_bottom, saved_chat_row))
            sys.stdout.write(f"\x1b[{target};1H\n")
            sys.stdout.flush()

        _refresh_dock(show_menu=False)

        while True:
            if not msvcrt.kbhit():
                now_size = (term_width(), term_height())
                if now_size != last_size:
                    last_size = now_size
                    saved_chat_row = min(saved_chat_row, max(4, now_size[1] - 4))
                    _refresh_dock(show_menu=bool(_current_matches()))
                time.sleep(0.05)
                continue

            ch = msvcrt.getwch()

            if ch == "\x03":
                _clear_and_commit()
                raise KeyboardInterrupt

            if ch == "\x04":
                _clear_and_commit()
                return None

            if ch in ("\r", "\n"):
                matches = _current_matches()
                if matches and "".join(buf).strip() != matches[menu_idx][0]:
                    buf = list(matches[menu_idx][0])
                result = "".join(buf)
                _clear_and_commit()
                if result.strip() and (not hist or hist[-1] != result):
                    hist.append(result)
                return result

            if ch == "\t":
                matches = _current_matches()
                if matches:
                    buf = list(matches[menu_idx][0] + " ")
                    _refresh_dock(show_menu=True)
                continue

            if ch == "\x08":
                if buf:
                    buf.pop()
                    menu_idx = 0
                    _refresh_dock(show_menu=True)
                continue

            if ch == "\x1b":
                seq = ""
                while msvcrt.kbhit():
                    seq += msvcrt.getwch()
                if seq == "[Z":
                    current_mode = on_cycle_mode()
                    _refresh_dock(show_menu=bool(_current_matches()))
                elif not seq and _current_matches():
                    _refresh_dock(show_menu=False)
                continue

            if ch in ("\x00", "\xe0"):
                key = msvcrt.getwch()
                matches = _current_matches()
                if key == "H":
                    if matches:
                        menu_idx = (menu_idx - 1) % len(matches)
                        _refresh_dock(show_menu=True)
                    elif hist and hist_idx > 0:
                        hist_idx -= 1
                        buf = list(hist[hist_idx])
                        _refresh_dock(show_menu=True)
                elif key == "P":
                    if matches:
                        menu_idx = (menu_idx + 1) % len(matches)
                        _refresh_dock(show_menu=True)
                    elif hist_idx < len(hist) - 1:
                        hist_idx += 1
                        buf = list(hist[hist_idx])
                        _refresh_dock(show_menu=True)
                    else:
                        hist_idx = len(hist)
                        buf = []
                        _refresh_dock(show_menu=True)
                elif key == "\x0f":
                    current_mode = on_cycle_mode()
                    _refresh_dock(show_menu=bool(_current_matches()))
                continue

            if ch.isprintable():
                buf.append(ch)
                menu_idx = 0
                _refresh_dock(show_menu="".join(buf).startswith("/"))

    # Welcome screen prompt: deterministically positioned at absolute rows right below header
    info = _win_console_info()
    top_row = info[2] if info else 8

    def _draw_welcome_box(show_menu: bool = True, full_repaint: bool = False) -> None:
        nonlocal menu_idx, top_row
        cur_w = safe_width()
        text = "".join(buf)
        out: list[str] = []
        if full_repaint and banner_renderer is not None:
            out.append(f"\x1b[r\x1b[2J\x1b[H{banner_renderer()}\n")
            top_row = 8

        matches = _current_matches() if show_menu else []
        if matches:
            menu_idx = max(0, min(menu_idx, len(matches) - 1))
            below_lines = render_command_menu(matches, menu_idx, width=cur_w)
        else:
            menu_idx = 0
            below_lines = [render_status_bar(current_mode, connected, endpoint_label, cur_w)]

        out.append(f"\x1b[{top_row};1H\x1b[2K{rule_line(cur_w)}")
        out.append(f"\x1b[{top_row + 1};1H\x1b[2K{BOLD}{FG_WHITE}> {RESET}{text}")
        out.append(f"\x1b[{top_row + 2};1H\x1b[2K{rule_line(cur_w)}")
        for offset, bline in enumerate(below_lines):
            out.append(f"\x1b[{top_row + 3 + offset};1H\x1b[2K{bline}")
        # Clear anything below the status/menu
        out.append(f"\x1b[{top_row + 3 + len(below_lines)};1H\x1b[J")
        # Place cursor right after "> <text>"
        out.append(f"\x1b[{top_row + 1};{3 + len(text)}H")
        sys.stdout.write("".join(out))
        sys.stdout.flush()

    _draw_welcome_box(show_menu=False)

    while True:
        if not msvcrt.kbhit():
            now_size = (term_width(), term_height())
            if now_size != last_size:
                last_size = now_size
                _draw_welcome_box(
                    show_menu=bool(_current_matches()),
                    full_repaint=(banner_renderer is not None),
                )
            time.sleep(0.05)
            continue

        ch = msvcrt.getwch()

        if ch == "\x03":
            sys.stdout.write(f"\x1b[{top_row + 4};1H\n")
            sys.stdout.flush()
            raise KeyboardInterrupt

        if ch == "\x04":
            sys.stdout.write(f"\x1b[{top_row + 4};1H\n")
            sys.stdout.flush()
            return None

        if ch in ("\r", "\n"):
            matches = _current_matches()
            if matches and "".join(buf).strip() != matches[menu_idx][0]:
                buf = list(matches[menu_idx][0])
            result = "".join(buf)
            if result.strip() and (not hist or hist[-1] != result):
                hist.append(result)
            # If empty, stay cleanly on the welcome box without advancing lines
            if not result.strip():
                _draw_welcome_box(show_menu=False)
                continue
            return result

        if ch == "\t":
            matches = _current_matches()
            if matches:
                buf = list(matches[menu_idx][0] + " ")
                _draw_welcome_box(show_menu=True)
            continue

        if ch == "\x08":
            if buf:
                buf.pop()
                menu_idx = 0
                _draw_welcome_box(show_menu=True)
            continue

        if ch == "\x1b":
            seq = ""
            while msvcrt.kbhit():
                seq += msvcrt.getwch()
            if seq == "[Z":
                current_mode = on_cycle_mode()
                _draw_welcome_box(show_menu=bool(_current_matches()))
            elif not seq and _current_matches():
                _draw_welcome_box(show_menu=False)
            continue

        if ch in ("\x00", "\xe0"):
            key = msvcrt.getwch()
            matches = _current_matches()
            if key == "H":
                if matches:
                    menu_idx = (menu_idx - 1) % len(matches)
                    _draw_welcome_box(show_menu=True)
                elif hist and hist_idx > 0:
                    hist_idx -= 1
                    buf = list(hist[hist_idx])
                    _draw_welcome_box(show_menu=True)
            elif key == "P":
                if matches:
                    menu_idx = (menu_idx + 1) % len(matches)
                    _draw_welcome_box(show_menu=True)
                elif hist_idx < len(hist) - 1:
                    hist_idx += 1
                    buf = list(hist[hist_idx])
                    _draw_welcome_box(show_menu=True)
                else:
                    hist_idx = len(hist)
                    buf = []
                    _draw_welcome_box(show_menu=True)
            elif key == "\x0f":
                current_mode = on_cycle_mode()
                _draw_welcome_box(show_menu=bool(_current_matches()))
            continue

        if ch.isprintable():
            buf.append(ch)
            menu_idx = 0
            _draw_welcome_box(show_menu="".join(buf).startswith("/"))
