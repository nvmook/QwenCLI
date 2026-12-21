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
    try:
        return max(10, shutil.get_terminal_size((80, default)).lines)
    except OSError:
        return default


def _draw_bottom_dock(
    text: str,
    mode: str,
    connected: bool,
    status_label: str,
    menu_lines: list[str] | None = None,
) -> int:
    """Draw the ONE persistent prompt box anchored at the bottom of the terminal.

    Uses DECSTBM scroll region (rows 1..H-4) so chat messages NEVER appear below
    the input box. Returns the total height of the dock area.
    """
    w = term_width()
    h = term_height()
    dock_rows = 4
    chat_bottom = max(2, h - dock_rows)
    top_row = chat_bottom + 1

    # Save cursor, set scroll region to chat area above the dock
    out: list[str] = [f"\x1b[1;{chat_bottom}r"]
    out.append(f"\x1b[{top_row};1H\x1b[2K{rule_line(w)}")
    out.append(f"\x1b[{top_row + 1};1H\x1b[2K{BOLD}{FG_WHITE}> {RESET}{text}")
    out.append(f"\x1b[{top_row + 2};1H\x1b[2K{rule_line(w)}")
    out.append(
        f"\x1b[{top_row + 3};1H\x1b[2K{render_status_bar(mode, connected, status_label, w)}"
    )

    if menu_lines:
        # Render slash-command popup just above the top rule inside the chat region
        start_row = max(1, chat_bottom - len(menu_lines) + 1)
        for i, mline in enumerate(menu_lines[:chat_bottom]):
            out.append(f"\x1b[{start_row + i};1H\x1b[2K{mline}")

    # Place cursor right after "> <text>" on the single bottom input line
    out.append(f"\x1b[{top_row + 1};{3 + len(text)}H")
    sys.stdout.write("".join(out))
    sys.stdout.flush()
    return top_row


def reset_scroll_region() -> None:
    """Restore full-screen terminal scroll region on exit."""
    if sys.stdout.isatty():
        sys.stdout.write("\x1b[r")
        sys.stdout.flush()


def move_to_chat_bottom() -> None:
    """Move cursor to the last row of the scrollable chat region above the input dock."""
    if sys.stdout.isatty():
        h = term_height()
        chat_bottom = max(2, h - 4)
        sys.stdout.write(f"\x1b[1;{chat_bottom}r\x1b[{chat_bottom};1H\n")
        sys.stdout.flush()


def read_prompt_box(
    mode: str,
    connected: bool,
    endpoint_label: str,
    on_cycle_mode: Callable[[], str],
    history: list[str] | None = None,
    commands: list[tuple[str, str]] | None = None,
    pin_bottom: bool = False,
) -> str | None:
    """Draw the Claude Code-style prompt box and read one user line.

    - Supports live terminal resize (rules expand/shrink to full width automatically).
    - When `pin_bottom=True` (after the first message), uses a single persistent
      bottom-anchored dock with a DECSTBM scroll region so messages stay strictly
      above the input bar.
    """
    w = term_width()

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
        def _refresh_dock(show_menu: bool = True) -> None:
            nonlocal menu_idx, rendered_menu_lines
            text = "".join(buf)
            matches = _current_matches() if show_menu else []
            if matches:
                menu_idx = max(0, min(menu_idx, len(matches) - 1))
                m_lines = render_command_menu(matches, menu_idx, max_visible=8, width=term_width())
            else:
                menu_idx = 0
                m_lines = []
            # Erase old popup rows if it shrank or closed
            if rendered_menu_lines > len(m_lines):
                chat_bottom = max(2, term_height() - 4)
                clear_start = max(1, chat_bottom - rendered_menu_lines + 1)
                clear_end = max(1, chat_bottom - len(m_lines))
                clr = [f"\x1b[{r};1H\x1b[2K" for r in range(clear_start, clear_end + 1)]
                sys.stdout.write("".join(clr))
            rendered_menu_lines = len(m_lines)
            _draw_bottom_dock(text, current_mode, connected, endpoint_label, m_lines)

        def _clear_and_commit() -> None:
            nonlocal rendered_menu_lines
            chat_bottom = max(2, term_height() - 4)
            if rendered_menu_lines > 0:
                clear_start = max(1, chat_bottom - rendered_menu_lines + 1)
                clr = [f"\x1b[{r};1H\x1b[2K" for r in range(clear_start, chat_bottom + 1)]
                sys.stdout.write("".join(clr))
                rendered_menu_lines = 0
            # Keep the dock empty right below while the message prints above
            _draw_bottom_dock("", current_mode, connected, endpoint_label, None)
            move_to_chat_bottom()

        _refresh_dock(show_menu=False)

        while True:
            if not msvcrt.kbhit():
                now_size = (term_width(), term_height())
                if now_size != last_size:
                    last_size = now_size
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

    # Initial welcome screen prompt (top rule directly under header, live resize supported)
    print(rule_line(w))

    def _write_below(show_menu: bool = True) -> None:
        nonlocal rendered_menu_lines, menu_idx
        text = "".join(buf)
        matches = _current_matches() if show_menu else []
        if matches:
            menu_idx = max(0, min(menu_idx, len(matches) - 1))
            menu_lines = render_command_menu(matches, menu_idx, width=term_width())
        else:
            menu_idx = 0
            menu_lines = []

        prev_total = rendered_menu_lines + 1
        out: list[str] = ["\x1b[1B\r"]
        new_lines = [rule_line(term_width())]
        if menu_lines:
            new_lines.extend(menu_lines)
        else:
            new_lines.append(render_status_bar(current_mode, connected, endpoint_label, term_width()))

        for line in new_lines:
            out.append(f"\x1b[2K{line}\n")

        extra = prev_total - len(new_lines)
        for _ in range(max(0, extra)):
            out.append("\x1b[2K\n")

        total_down = len(new_lines) + max(0, extra)
        rendered_menu_lines = len(new_lines)
        out.append(f"\x1b[{total_down + 1}A\r\x1b[{2 + len(text)}C")
        sys.stdout.write("".join(out))
        sys.stdout.flush()

    def _redraw_initial_top_and_prompt() -> None:
        text = "".join(buf)
        # Redraw top rule (1 line above), prompt line, and below area
        sys.stdout.write(f"\x1b[1A\r\x1b[2K{rule_line(term_width())}\x1b[1B\r\x1b[2K{BOLD}{FG_WHITE}> {RESET}{text}")
        sys.stdout.flush()
        _write_below(show_menu=bool(_current_matches()))

    def _clear_below_and_finish() -> None:
        nonlocal rendered_menu_lines
        out: list[str] = ["\x1b[1B\r"]
        out.append(f"\x1b[2K{rule_line(term_width())}\n")
        for _ in range(max(0, rendered_menu_lines - 1)):
            out.append("\x1b[2K\n")
        if rendered_menu_lines > 1:
            out.append(f"\x1b[{rendered_menu_lines - 1}A")
        rendered_menu_lines = 0
        sys.stdout.write("".join(out))
        sys.stdout.flush()

    def _redraw_prompt_and_below() -> None:
        text = "".join(buf)
        sys.stdout.write(f"\r\x1b[2K{BOLD}{FG_WHITE}> {RESET}{text}")
        sys.stdout.flush()
        _write_below(show_menu=True)

    sys.stdout.write(f"{BOLD}{FG_WHITE}> {RESET}")
    sys.stdout.flush()
    _write_below(show_menu=False)

    while True:
        if not msvcrt.kbhit():
            now_size = (term_width(), term_height())
            if now_size != last_size:
                last_size = now_size
                _redraw_initial_top_and_prompt()
            time.sleep(0.05)
            continue

        ch = msvcrt.getwch()

        if ch == "\x03":
            _clear_below_and_finish()
            raise KeyboardInterrupt

        if ch == "\x04":
            _clear_below_and_finish()
            return None

        if ch in ("\r", "\n"):
            matches = _current_matches()
            if matches and "".join(buf).strip() != matches[menu_idx][0]:
                chosen = matches[menu_idx][0]
                buf = list(chosen)
                sys.stdout.write(f"\r\x1b[2K{BOLD}{FG_WHITE}> {RESET}{chosen}")
                sys.stdout.flush()
            _clear_below_and_finish()
            result = "".join(buf)
            if result.strip() and (not hist or hist[-1] != result):
                hist.append(result)
            return result

        if ch == "\t":
            matches = _current_matches()
            if matches:
                chosen = matches[menu_idx][0]
                buf = list(chosen + " ")
                _redraw_prompt_and_below()
            continue

        if ch == "\x08":
            if buf:
                buf.pop()
                menu_idx = 0
                _redraw_prompt_and_below()
            continue

        if ch == "\x1b":
            seq = ""
            while msvcrt.kbhit():
                seq += msvcrt.getwch()
            if seq == "[Z":
                current_mode = on_cycle_mode()
                _write_below(show_menu=True)
            elif not seq and _current_matches():
                _write_below(show_menu=False)
            continue

        if ch in ("\x00", "\xe0"):
            key = msvcrt.getwch()
            matches = _current_matches()
            if key == "H":
                if matches:
                    menu_idx = (menu_idx - 1) % len(matches)
                    _write_below(show_menu=True)
                elif hist and hist_idx > 0:
                    hist_idx -= 1
                    buf = list(hist[hist_idx])
                    _redraw_prompt_and_below()
            elif key == "P":
                if matches:
                    menu_idx = (menu_idx + 1) % len(matches)
                    _write_below(show_menu=True)
                elif hist_idx < len(hist) - 1:
                    hist_idx += 1
                    buf = list(hist[hist_idx])
                    _redraw_prompt_and_below()
                else:
                    hist_idx = len(hist)
                    buf = []
                    _redraw_prompt_and_below()
            elif key == "\x0f":
                current_mode = on_cycle_mode()
                _write_below(show_menu=True)
            continue

        if ch.isprintable():
            buf.append(ch)
            menu_idx = 0
            sys.stdout.write(ch)
            sys.stdout.flush()
            if "".join(buf).startswith("/"):
                _write_below(show_menu=True)
            elif rendered_menu_lines > 2:
                _write_below(show_menu=False)
