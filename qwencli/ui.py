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

    When `pin_bottom=True` (after the first message), anchors the prompt box
    neatly at the bottom of the terminal instead of recreating boxes mid-screen.
    """
    w = term_width()
    if pin_bottom and sys.stdout.isatty() and os.name == "nt":
        rows = term_height()
        # Reserve 4 rows at bottom: top rule, prompt line, bottom rule, status bar
        top_row = max(1, rows - 3)
        sys.stdout.write(f"\x1b[{top_row};1H\x1b[2K{rule_line(w)}\n")
        sys.stdout.flush()
    else:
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
    cmd_list = commands or []
    hist_idx = len(hist)
    current_mode = mode
    menu_idx = 0
    rendered_menu_lines = 0

    def _current_matches() -> list[tuple[str, str]]:
        return filter_commands("".join(buf), cmd_list)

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

        # Clear previously rendered area below the prompt line
        prev_total = rendered_menu_lines + 1  # bottom rule + menu/status
        # Move to start of line directly below prompt (the bottom rule)
        out: list[str] = ["\x1b[1B\r"]
        new_lines = [rule_line(term_width())]
        if menu_lines:
            new_lines.extend(menu_lines)
        else:
            new_lines.append(render_status_bar(current_mode, connected, endpoint_label, term_width()))

        for line in new_lines:
            out.append(f"\x1b[2K{line}\n")

        # Erase any leftover lines from a taller previous menu
        extra = prev_total - len(new_lines)
        for _ in range(max(0, extra)):
            out.append("\x1b[2K\n")

        total_down = len(new_lines) + max(0, extra)
        rendered_menu_lines = len(new_lines)
        # Move cursor back up to the prompt line right after "> <text>"
        out.append(f"\x1b[{total_down + 1}A\r\x1b[{2 + len(text)}C")
        sys.stdout.write("".join(out))
        sys.stdout.flush()

    def _clear_below_and_finish() -> None:
        nonlocal rendered_menu_lines
        out: list[str] = ["\x1b[1B\r"]
        # Keep the bottom rule, clear menu/status below it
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

    # Initial draw: prompt line + bottom rule + status bar
    sys.stdout.write(f"{BOLD}{FG_WHITE}> {RESET}")
    sys.stdout.flush()
    _write_below(show_menu=False)

    while True:
        ch = msvcrt.getwch()

        # Ctrl+C
        if ch == "\x03":
            _clear_below_and_finish()
            raise KeyboardInterrupt

        # Ctrl+D
        if ch == "\x04":
            _clear_below_and_finish()
            return None

        # Enter
        if ch in ("\r", "\n"):
            matches = _current_matches()
            if matches and "".join(buf).strip() != matches[menu_idx][0]:
                # Accept highlighted command immediately when user pressed Enter in picker
                chosen = matches[menu_idx][0]
                buf = list(chosen)
                sys.stdout.write(f"\r\x1b[2K{BOLD}{FG_WHITE}> {RESET}{chosen}")
                sys.stdout.flush()
            _clear_below_and_finish()
            result = "".join(buf)
            if result.strip() and (not hist or hist[-1] != result):
                hist.append(result)
            return result

        # Tab: autocomplete highlighted slash command
        if ch == "\t":
            matches = _current_matches()
            if matches:
                chosen = matches[menu_idx][0]
                buf = list(chosen + " ")
                _redraw_prompt_and_below()
            continue

        # Backspace
        if ch == "\x08":
            if buf:
                buf.pop()
                menu_idx = 0
                _redraw_prompt_and_below()
            continue

        # Escape / Shift+Tab (ESC [ Z)
        if ch == "\x1b":
            seq = ""
            while msvcrt.kbhit():
                seq += msvcrt.getwch()
            if seq == "[Z":
                current_mode = on_cycle_mode()
                _write_below(show_menu=True)
            elif not seq and _current_matches():
                # Plain Esc dismisses the menu by showing status bar
                _write_below(show_menu=False)
            continue

        # Special keys prefix (arrows, Shift+Tab on some Windows terminals)
        if ch in ("\x00", "\xe0"):
            key = msvcrt.getwch()
            matches = _current_matches()
            if key == "H":  # Up arrow
                if matches:
                    menu_idx = (menu_idx - 1) % len(matches)
                    _write_below(show_menu=True)
                elif hist and hist_idx > 0:
                    hist_idx -= 1
                    buf = list(hist[hist_idx])
                    _redraw_prompt_and_below()
            elif key == "P":  # Down arrow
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
            elif key == "\x0f":  # Shift+Tab scancode 0x0F
                current_mode = on_cycle_mode()
                _write_below(show_menu=True)
            continue

        # Regular printable character
        if ch.isprintable():
            buf.append(ch)
            menu_idx = 0
            sys.stdout.write(ch)
            sys.stdout.flush()
            if "".join(buf).startswith("/"):
                _write_below(show_menu=True)
            elif rendered_menu_lines > 2:
                _write_below(show_menu=False)
