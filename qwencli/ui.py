"""Full-screen alternate-buffer Terminal UI styled after Claude Code v2.1.x."""

from __future__ import annotations

import os
import re
import shutil
import sys
import threading
from pathlib import Path
from typing import Callable

from . import __app_name__, __version__

# Truecolor ANSI palette matching the Claude Code screenshot
RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
UNDERLINE = "\x1b[4m"

FG_PURPLE = "\x1b[38;2;155;109;255m"    # primary Qwen purple accent (#9B6DFF)
FG_LAVENDER = "\x1b[38;2;190;158;255m"  # soft purple accent (#BE9EFF)
FG_CORAL = FG_PURPLE                    # backwards-compat alias -> purple
FG_WHITE = "\x1b[38;2;242;242;242m"    # primary text
FG_GRAY = "\x1b[38;2;140;140;140m"     # secondary text
FG_RULE = "\x1b[38;2;92;92;92m"        # horizontal divider
FG_AMBER = FG_LAVENDER                  # secondary mode accent -> lavender purple
FG_CYAN = "\x1b[38;2;86;194;214m"      # request mode indicator
FG_GREEN = "\x1b[38;2;110;201;123m"    # connected / success indicator
FG_RED = "\x1b[38;2;235;95;110m"       # offline / error indicator
FG_SELECT = "\x1b[38;2;175;140;255m"   # active slash-command highlight (#AF8CFF)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

MODE_STYLE = {
    "turbo": (FG_PURPLE, "turbo mode on"),
    "request": (FG_CYAN, "request mode on"),
    "strict": (FG_LAVENDER, "strict mode on"),
}

# Compact 3-line pixel-art mascot inspired by the Claude Code terminal header
MASCOT_LINES = (
    " ▐▛███▜▌ ",
    "▝▜█████▛▘",
    "  ▘▘ ▝▝  ",
)

# Pulsing starburst spinner (pure text glyphs — avoids Windows green emoji for U+2733)
SPINNER_FRAMES = ("·", "·", "✢", "✶", "∗", "✻", "✽", "✽", "✻", "∗", "✶", "✢")

# Shimmer palette: Qwen purple base -> bright lavender-white highlight
SHIMMER_BASE_RGB = (147, 96, 255)       # #9360FF
SHIMMER_PEAK_RGB = (244, 235, 255)      # #F4EBFF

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


def set_terminal_title(title: str) -> str:
    """Set the terminal window/tab title (Win32 SetConsoleTitleW + ANSI OSC 0).

    Returns the previous title on Windows if available so it can be restored on exit.
    """
    prev = ""
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            buf = ctypes.create_unicode_buffer(512)
            if kernel32.GetConsoleTitleW(buf, 512):
                prev = buf.value
            kernel32.SetConsoleTitleW(title)
        except Exception:
            pass
    if sys.stdout.isatty():
        sys.stdout.write(f"\x1b]0;{title}\x07")
        sys.stdout.flush()
    return prev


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
        handle = kernel32.GetStdHandle(-11)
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


def term_height(default: int = 24) -> int:
    info = _win_console_info()
    if info is not None:
        return max(10, info[1])
    try:
        return max(10, shutil.get_terminal_size((80, default)).lines)
    except OSError:
        return default


def safe_width(default: int = 80) -> int:
    """Return term_width() - 1 so full-width lines never trigger column-W autowrap."""
    return max(20, term_width(default) - 1)


_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*([^\*\n]+)\*\*")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")

_CODE_KEYWORDS = {
    "def", "class", "return", "if", "elif", "else", "for", "while", "try", "except",
    "finally", "with", "as", "import", "from", "raise", "yield", "async", "await",
    "True", "False", "None", "and", "or", "not", "in", "is", "lambda", "pass", "break",
    "continue", "function", "const", "let", "var", "new", "switch", "case", "default",
    "typeof", "export", "public", "private", "static", "void", "int", "string", "bool",
}

_TOKEN_SYNTAX_RE = re.compile(
    r"(?P<comment>#.*$|//.*$)"
    r"|(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
    r"|(?P<tag></?[a-zA-Z][a-zA-Z0-9:-]*|/?>)"
    r"|(?P<word>\b[a-zA-Z_][a-zA-Z0-9_]*\b)"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
)


def _highlight_code_line(line: str) -> str:
    """Apply lightweight, readable Truecolor syntax highlighting to one code line."""
    if not line:
        return ""

    def _repl(m: re.Match[str]) -> str:
        if m.group("comment") is not None:
            return f"{FG_GRAY}{m.group('comment')}{RESET}{FG_WHITE}"
        if m.group("string") is not None:
            return f"{FG_GREEN}{m.group('string')}{RESET}{FG_WHITE}"
        if m.group("tag") is not None:
            return f"{FG_PURPLE}{m.group('tag')}{RESET}{FG_WHITE}"
        if m.group("word") is not None:
            w = m.group("word")
            if w in _CODE_KEYWORDS:
                return f"{FG_LAVENDER}{w}{RESET}{FG_WHITE}"
            return w
        if m.group("number") is not None:
            return f"{FG_CYAN}{m.group('number')}{RESET}{FG_WHITE}"
        return m.group(0)

    return f"{FG_WHITE}{_TOKEN_SYNTAX_RE.sub(_repl, line)}{RESET}"


def _format_inline_markdown(line: str) -> str:
    """Render headings, **bold**, and `inline code` without raw markdown wrappers."""
    stripped = line.lstrip()
    hm = _HEADING_RE.match(stripped)
    if hm:
        title = hm.group(2).strip()
        title = _INLINE_CODE_RE.sub(f"{FG_LAVENDER}\\1{RESET}{BOLD}{FG_LAVENDER}", title)
        return f"{BOLD}{FG_LAVENDER}{title}{RESET}"

    out = f"{FG_WHITE}{line}{RESET}"
    out = _BOLD_RE.sub(f"{BOLD}{FG_WHITE}\\1{RESET}{FG_WHITE}", out)
    out = _INLINE_CODE_RE.sub(f"{FG_LAVENDER}\\1{RESET}{FG_WHITE}", out)
    return out


def format_markdown_block(
    text: str,
    in_progress: bool = False,
    bullet_prefix: str = f"{FG_CORAL}●{RESET} ",
) -> list[str]:
    """Convert Markdown text (including ```lang ... ``` code blocks) into styled TUI lines."""
    if not text:
        return [bullet_prefix.rstrip()] if in_progress else []

    raw_lines = text.split("\n")
    out: list[str] = []
    in_code = False
    code_lang = ""
    emitted_first = False

    def _push_prose(formatted: str) -> None:
        nonlocal emitted_first
        if not emitted_first:
            out.append(f"{bullet_prefix}{formatted}")
            emitted_first = True
        else:
            out.append(f"  {formatted}")

    for idx, rline in enumerate(raw_lines):
        is_last = idx == len(raw_lines) - 1
        trimmed = rline.strip()

        if not in_code:
            # While streaming, hide an unfinished opening fence like "`" or "``" or "```py" until newline
            if in_progress and is_last and trimmed.startswith("`") and (
                trimmed in ("`", "``") or trimmed.startswith("```")
            ):
                if not emitted_first:
                    out.append(bullet_prefix.rstrip())
                continue

            if trimmed.startswith("```"):
                code_lang = trimmed[3:].strip() or "code"
                header = f"{FG_RULE}╭─{RESET} {FG_LAVENDER}{code_lang}{RESET}"
                _push_prose(header)
                in_code = True
                continue

            if not trimmed and not emitted_first:
                continue

            _push_prose(_format_inline_markdown(rline) if trimmed else "")
        else:
            # Inside a fenced code block
            if in_progress and is_last and trimmed in ("`", "``", "```"):
                continue

            if trimmed.startswith("```"):
                out.append(f"  {FG_RULE}╰{'─' * 20}{RESET}")
                in_code = False
                code_lang = ""
                continue

            out.append(f"  {FG_RULE}│{RESET} {_highlight_code_line(rline)}")

    if in_code and not in_progress:
        out.append(f"  {FG_RULE}╰{'─' * 20}{RESET}")

    return out


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def wrap_ansi_line(line: str, max_width: int) -> list[str]:
    """Wrap a single line containing ANSI color codes to at most `max_width` visible chars."""
    if max_width < 10:
        max_width = 10
    if not line:
        return [""]

    out: list[str] = []
    cur: list[str] = []
    active_codes: list[str] = []
    vis_col = 0
    pos = 0
    n = len(line)

    while pos < n:
        match = ANSI_RE.match(line, pos)
        if match:
            code = match.group(0)
            cur.append(code)
            if code == RESET:
                active_codes.clear()
            else:
                active_codes.append(code)
            pos = match.end()
            continue

        ch = line[pos]
        pos += 1
        if ch == "\r":
            continue
        if vis_col >= max_width:
            if active_codes:
                cur.append(RESET)
            out.append("".join(cur))
            cur = list(active_codes)
            vis_col = 0
        cur.append(ch)
        vis_col += 1

    out.append("".join(cur))
    return out


def clip_visible_lines(lines: list[str], max_width: int, max_rows: int) -> list[str]:
    """Wrap all lines to `max_width` and return ONLY the last `max_rows` rows (hiding older ones)."""
    if max_rows <= 0:
        return []
    wrapped: list[str] = []
    for raw in lines:
        for sub in raw.split("\n"):
            wrapped.extend(wrap_ansi_line(sub, max_width))
    if len(wrapped) <= max_rows:
        return wrapped
    return wrapped[-max_rows:]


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
        f"  {BOLD}{FG_WHITE}Updated:{RESET} {FG_WHITE}7 tools, HF Qwen search, turbo/request/strict modes{RESET}",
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
    """Color each character with a moving purple -> near-white shimmer gradient."""
    import math

    out: list[str] = []
    for idx, ch in enumerate(text):
        dist = abs(idx - phase)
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
    w = width if width is not None else safe_width()
    idx = max(0, min(selected_idx, len(matches) - 1))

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


class ChatScreen:
    """Full-screen alternate-buffer (`\\x1b[?1049h`) non-scrolling TUI canvas.

    - Opens in an empty alternate screen (no PowerShell header, no scrollback, no scrollbar).
    - Welcome stage (`pin_bottom=False`): banner at top, single input box right below it.
    - Chat stage (`pin_bottom=True`): single input box pinned at bottom (`H-3..H`),
      messages render strictly above it (`1..H-4`), and older lines that don't fit
      are hidden automatically instead of scrolling the window.
    """

    def __init__(self) -> None:
        self.active = False
        self.pin_bottom = False
        self.model = ""
        self.cwd = ""
        self.mode = "strict"
        self.connected = False
        self.status_label = ""
        self.input_prefix = "> "
        self.input_text = ""
        self.menu_lines: list[str] = []
        self.lines: list[str] = []
        self.streaming_line: str | None = None
        self._stream_raw: str | None = None
        self._stream_prefix: str = f"{FG_CORAL}●{RESET} "
        self._stream_start_idx: int | None = None
        self.transient_line: str = ""  # active spinner or single download progress bar
        self._saved_title: str = ""
        self._lock = threading.RLock()

    def enter(self, model: str, cwd: str, mode: str, connected: bool, status_label: str) -> None:
        with self._lock:
            self.model = model
            self.cwd = cwd
            self.mode = mode
            self.connected = connected
            self.status_label = status_label
            self.pin_bottom = False
            self.lines = render_header(model=model, cwd=cwd).split("\n")
            self.streaming_line = None
            self._stream_raw = None
            self.transient_line = ""
            self.menu_lines = []
            self.input_text = ""
            if sys.stdout.isatty() and not self.active:
                self._saved_title = set_terminal_title(__app_name__)
                # Switch to empty alternate screen buffer (zero scrollback!)
                sys.stdout.write("\x1b[?1049h\x1b[2J\x1b[H")
                sys.stdout.flush()
                self.active = True
            else:
                set_terminal_title(__app_name__)
            self.render()

    def leave(self) -> None:
        with self._lock:
            if self.active and sys.stdout.isatty():
                sys.stdout.write("\x1b[?25h\x1b[?1049l")
                sys.stdout.flush()
                if self._saved_title:
                    set_terminal_title(self._saved_title)
            self.active = False

    def clear_input(self) -> None:
        """Immediately clear the prompt input box and repaint."""
        with self._lock:
            self.input_text = ""
            self.menu_lines = []
            self.input_prefix = "> "
            self.render()

    def reset_welcome(self, model: str, cwd: str) -> None:
        with self._lock:
            self.model = model
            self.cwd = cwd
            self.pin_bottom = False
            self.lines = render_header(model=model, cwd=cwd).split("\n")
            self.streaming_line = None
            self._stream_raw = None
            self.transient_line = ""
            self.menu_lines = []
            self.input_text = ""
            self.render()

    def update_state(
        self,
        *,
        model: str | None = None,
        cwd: str | None = None,
        mode: str | None = None,
        connected: bool | None = None,
        status_label: str | None = None,
    ) -> None:
        with self._lock:
            if model is not None:
                self.model = model
            if cwd is not None:
                self.cwd = cwd
            if (model is not None or cwd is not None) and len(self.lines) >= 3:
                new_hdr = render_header(model=self.model, cwd=self.cwd).split("\n")
                self.lines[: len(new_hdr)] = new_hdr
            if mode is not None:
                self.mode = mode
            if connected is not None:
                self.connected = connected
            if status_label is not None:
                self.status_label = status_label
            self.render()

    def append(self, text: str) -> None:
        with self._lock:
            for sub in text.split("\n"):
                self.lines.append(sub)
            # Cap history buffer so memory stays tiny over huge sessions
            if len(self.lines) > 1000:
                self.lines = self.lines[-800:]
            self.render()

    def start_stream(self, prefix: str = f"{FG_CORAL}●{RESET} ") -> None:
        with self._lock:
            self._stream_start_idx = len(self.lines)
            self._stream_prefix = prefix
            self._stream_raw = ""
            self.streaming_line = prefix
            self.render()

    def append_stream(self, token: str) -> None:
        with self._lock:
            if self._stream_raw is None:
                self._stream_start_idx = len(self.lines)
                self._stream_prefix = f"{FG_CORAL}●{RESET} "
                self._stream_raw = ""
            self._stream_raw += token
            self.streaming_line = self._stream_raw
            self.render()

    def finish_stream(self, cleaned_text: str | None = None) -> None:
        with self._lock:
            raw_to_commit = self._stream_raw if cleaned_text is None else cleaned_text
            if self._stream_start_idx is not None:
                del self.lines[self._stream_start_idx :]
            self._stream_raw = None
            self.streaming_line = None
            self._stream_start_idx = None

            if raw_to_commit and raw_to_commit.strip():
                rendered = format_markdown_block(
                    raw_to_commit.strip(),
                    in_progress=False,
                    bullet_prefix=self._stream_prefix,
                )
                self.lines.extend(rendered)
                self.lines.append("")
            self.render()

    def set_transient(self, text: str) -> None:
        with self._lock:
            self.transient_line = text
            self.render()

    def render(self) -> None:
        with self._lock:
            if not self.active or not sys.stdout.isatty():
                return

            w = safe_width()
            h = term_height()
            out: list[str] = ["\x1b[?25l"]  # hide cursor during atomic frame paint

            visible_input = self.input_text
            max_in = max(5, w - len(self.input_prefix) - 1)
            if len(visible_input) > max_in:
                visible_input = visible_input[-max_in:]
            cursor_col = len(self.input_prefix) + len(visible_input) + 1

            if not self.pin_bottom:
                # Welcome stage: header at top, single input box directly underneath
                hdr_rows = clip_visible_lines(self.lines, w, max(1, h - 5))
                row = 1
                for hline in hdr_rows:
                    out.append(f"\x1b[{row};1H\x1b[2K{hline}")
                    row += 1

                out.append(f"\x1b[{row};1H\x1b[2K{rule_line(w)}")
                prompt_row = row + 1
                out.append(
                    f"\x1b[{prompt_row};1H\x1b[2K{BOLD}{FG_WHITE}{self.input_prefix}{RESET}{visible_input}"
                )
                bot_rule_row = row + 2
                out.append(f"\x1b[{bot_rule_row};1H\x1b[2K{rule_line(w)}")

                below = (
                    self.menu_lines
                    if self.menu_lines
                    else [render_status_bar(self.mode, self.connected, self.status_label, w)]
                )
                cur = bot_rule_row + 1
                for bline in below:
                    if cur > h:
                        break
                    out.append(f"\x1b[{cur};1H\x1b[2K{bline}")
                    cur += 1
                while cur <= h:
                    out.append(f"\x1b[{cur};1H\x1b[2K")
                    cur += 1

                out.append(f"\x1b[{prompt_row};{cursor_col}H\x1b[?25h")
                sys.stdout.write("".join(out))
                sys.stdout.flush()
                return

            # Chat stage: ONE input box pinned at bottom; older messages hidden above!
            below = (
                self.menu_lines
                if self.menu_lines
                else [render_status_bar(self.mode, self.connected, self.status_label, w)]
            )
            max_below = max(1, min(len(below), h - 6))
            below = below[:max_below]
            dock_height = 3 + len(below)  # top_rule + input_row + bot_rule + below_rows
            chat_capacity = max(1, h - dock_height)

            all_chat = list(self.lines)
            if self._stream_raw is not None:
                all_chat.extend(
                    format_markdown_block(
                        self._stream_raw,
                        in_progress=True,
                        bullet_prefix=self._stream_prefix,
                    )
                )
            elif self.streaming_line is not None:
                all_chat.append(self.streaming_line)
            if self.transient_line:
                all_chat.append(self.transient_line)

            visible_chat = clip_visible_lines(all_chat, w, chat_capacity)

            for r in range(1, chat_capacity + 1):
                idx = r - 1
                content = visible_chat[idx] if idx < len(visible_chat) else ""
                out.append(f"\x1b[{r};1H\x1b[2K{content}")

            top_rule_row = chat_capacity + 1
            prompt_row = chat_capacity + 2
            bot_rule_row = chat_capacity + 3

            out.append(f"\x1b[{top_rule_row};1H\x1b[2K{rule_line(w)}")
            out.append(
                f"\x1b[{prompt_row};1H\x1b[2K{BOLD}{FG_WHITE}{self.input_prefix}{RESET}{visible_input}"
            )
            out.append(f"\x1b[{bot_rule_row};1H\x1b[2K{rule_line(w)}")
            for offset, bline in enumerate(below):
                r = bot_rule_row + 1 + offset
                if r <= h:
                    out.append(f"\x1b[{r};1H\x1b[2K{bline}")

            out.append(f"\x1b[{prompt_row};{cursor_col}H\x1b[?25h")
            sys.stdout.write("".join(out))
            sys.stdout.flush()


SCREEN = ChatScreen()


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
        self._stop_event: threading.Event | None = None
        self._thread: threading.Thread | None = None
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
                if SCREEN.active:
                    SCREEN.set_transient(frame)
                else:
                    sys.stdout.write(f"\r\x1b[2K{frame}")
                    sys.stdout.flush()
                tick += 1
                self._stop_event.wait(0.055)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def render_summary(self, elapsed: float) -> str:
        secs = max(1, int(round(elapsed)))
        return f"{FG_CORAL}✻{RESET} {FG_GRAY}Thought for {secs}s{RESET}"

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
            summary_line = self.render_summary(elapsed)
            if SCREEN.active:
                SCREEN.set_transient("")
                if print_summary:
                    SCREEN.append(summary_line)
            else:
                sys.stdout.write("\r\x1b[2K")
                if print_summary:
                    sys.stdout.write(summary_line + "\n")
                sys.stdout.flush()
        return elapsed


def clear_screen() -> None:
    if SCREEN.active:
        SCREEN.render()
    elif sys.stdout.isatty():
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()


def reset_scroll_region() -> None:
    SCREEN.leave()


def print_banner(model: str, cwd: str | None = None) -> None:
    if SCREEN.active:
        SCREEN.reset_welcome(model=model, cwd=cwd or str(Path.cwd()))
    else:
        print(render_header(model=model, cwd=cwd))


def _emit(line: str) -> None:
    if SCREEN.active:
        SCREEN.append(line)
    else:
        print(line)


def print_tool_call(name: str, summary: str) -> None:
    _emit(f"  {FG_CORAL}●{RESET} {BOLD}{FG_WHITE}{name}{RESET} {FG_GRAY}{summary}{RESET}")


def print_tool_result(preview: str, is_error: bool = False) -> None:
    color = FG_RED if is_error else FG_GRAY
    all_lines = preview.splitlines()
    for line in all_lines[:4]:
        _emit(f"    {FG_RULE}⎿{RESET}  {color}{line[:140]}{RESET}")
    if len(all_lines) > 4:
        _emit(f"       {FG_GRAY}… +{len(all_lines) - 4} more line(s){RESET}")


def print_error(message: str) -> None:
    _emit(f"{FG_RED}✗ {message}{RESET}")


def print_info(message: str) -> None:
    _emit(f"{FG_GRAY}{message}{RESET}")


def print_success(message: str) -> None:
    _emit(f"{FG_GREEN}✓ {message}{RESET}")


def format_ai_push_message(
    files_changed: int,
    insertions: int,
    deletions: int,
    user_text: str = "",
) -> str:
    """Format an AI-voiced push summary: `● Запушил изменения · X files changed +N -Z`."""
    has_cyrillic = any("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in user_text)
    lead = "Запушил изменения" if (has_cyrillic or not user_text.strip()) else "Pushed changes"
    fword = "file" if files_changed == 1 else "files"
    return (
        f"{FG_CORAL}●{RESET} {FG_WHITE}{lead}{RESET} "
        f"{FG_GRAY}{files_changed} {fword} changed{RESET} "
        f"{FG_GREEN}+{insertions}{RESET} {FG_RED}-{deletions}{RESET}"
    )


def print_ai_push(
    files_changed: int,
    insertions: int,
    deletions: int,
    user_text: str = "",
) -> None:
    _emit(format_ai_push_message(files_changed, insertions, deletions, user_text))


def _classify_win_key(
    vk: int,
    ctrl_state: int,
    uchar: str,
    repeat: int = 1,
) -> tuple[str, str] | None:
    """Classify a Win32 KEY_EVENT_RECORD into a high-level prompt action."""
    shift_down = bool(ctrl_state & 0x0010)  # SHIFT_PRESSED
    if uchar == "\x03":
        return ("ctrl_c", "")
    if uchar == "\x04":
        return ("eof", "")
    if vk == 0x09:  # VK_TAB
        return ("shift_tab", "") if shift_down else ("tab", "")
    if vk == 0x0D or uchar in ("\r", "\n"):  # VK_RETURN
        return ("enter", "")
    if vk == 0x08 or uchar == "\x08":  # VK_BACK
        return ("backspace", "")
    if vk == 0x26:  # VK_UP
        return ("up", "")
    if vk == 0x28:  # VK_DOWN
        return ("down", "")
    if vk == 0x1B or uchar == "\x1b":  # VK_ESCAPE
        return ("esc", "")
    if uchar and uchar.isprintable():
        return ("char", uchar * max(1, repeat))
    return None


def _read_win_console_action(timeout_ms: int = 40) -> tuple[str, str] | None:
    """Read the next key or resize event directly from Win32 ReadConsoleInputW.

    Accurately detects Shift+Tab (`VK_TAB` + `SHIFT_PRESSED` OR VT `\\x1b[Z`),
    arrow keys (`VK_UP`/`VK_DOWN` OR VT `\\x1b[A`/`\\x1b[B`), Cyrillic text, and resize.
    """
    import ctypes
    from ctypes import wintypes

    class _UCHAR(ctypes.Union):
        _fields_ = [("UnicodeChar", wintypes.WCHAR), ("AsciiChar", wintypes.CHAR)]

    class KEY_EVENT_RECORD(ctypes.Structure):
        _fields_ = [
            ("bKeyDown", wintypes.BOOL),
            ("wRepeatCount", wintypes.WORD),
            ("wVirtualKeyCode", wintypes.WORD),
            ("wVirtualScanCode", wintypes.WORD),
            ("uChar", _UCHAR),
            ("dwControlKeyState", wintypes.DWORD),
        ]

    class _EVENT(ctypes.Union):
        _fields_ = [("KeyEvent", KEY_EVENT_RECORD), ("_pad", ctypes.c_byte * 16)]

    class INPUT_RECORD(ctypes.Structure):
        _fields_ = [("EventType", wintypes.WORD), ("Event", _EVENT)]

    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    h_in = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE

    wait_res = kernel32.WaitForSingleObject(h_in, timeout_ms)
    if wait_res != 0:  # WAIT_OBJECT_0 == 0
        return None

    rec = INPUT_RECORD()
    n_read = wintypes.DWORD(0)
    if not kernel32.ReadConsoleInputW(h_in, ctypes.byref(rec), 1, ctypes.byref(n_read)) or n_read.value == 0:
        return None

    if rec.EventType == 0x0004:  # WINDOW_BUFFER_SIZE_EVENT
        return ("resize", "")

    if rec.EventType != 0x0001:  # KEY_EVENT
        return None

    kev = rec.Event.KeyEvent
    if not kev.bKeyDown:
        return None

    action = _classify_win_key(
        vk=int(kev.wVirtualKeyCode),
        ctrl_state=int(kev.dwControlKeyState),
        uchar=kev.uChar.UnicodeChar or "",
        repeat=int(kev.wRepeatCount),
    )
    if action is None:
        return None

    # If Escape arrived, peek briefly (up to 12ms) in case Windows Terminal sent a VT sequence (\x1b[Z, \x1b[A, \x1b[B)
    if action[0] == "esc":
        seq = ""
        while len(seq) < 4 and kernel32.WaitForSingleObject(h_in, 12) == 0:
            peek_rec = INPUT_RECORD()
            n_peek = wintypes.DWORD(0)
            if not kernel32.PeekConsoleInputW(h_in, ctypes.byref(peek_rec), 1, ctypes.byref(n_peek)) or n_peek.value == 0:
                break
            if peek_rec.EventType != 0x0001:
                kernel32.ReadConsoleInputW(h_in, ctypes.byref(peek_rec), 1, ctypes.byref(n_peek))
                continue
            pkev = peek_rec.Event.KeyEvent
            kernel32.ReadConsoleInputW(h_in, ctypes.byref(peek_rec), 1, ctypes.byref(n_peek))
            if not pkev.bKeyDown:
                continue
            ch = pkev.uChar.UnicodeChar or ""
            if ch:
                seq += ch
                if seq in ("[Z", "[A", "[B", "[C", "[D"):
                    break
        if seq == "[Z":
            return ("shift_tab", "")
        if seq == "[A":
            return ("up", "")
        if seq == "[B":
            return ("down", "")
        return ("esc", "")

    return action


def read_prompt_box(
    mode: str,
    connected: bool,
    endpoint_label: str,
    on_cycle_mode: Callable[[], str],
    history: list[str] | None = None,
    commands: list[tuple[str, str]] | None = None,
    pin_bottom: bool = False,
    input_prefix: str = "> ",
    allow_empty: bool = False,
) -> str | None:
    """Read one line through the single persistent input box on `SCREEN`."""
    w = safe_width()

    if not sys.stdin.isatty() or os.name != "nt" or not SCREEN.active:
        if not SCREEN.active:
            print(rule_line(w))
            sys.stdout.write(f"{BOLD}{FG_WHITE}{input_prefix}{RESET}")
            sys.stdout.flush()
            print("\n" + rule_line(w))
            print(render_status_bar(mode, connected, endpoint_label, w))
        try:
            return input()
        except (EOFError, KeyboardInterrupt):
            return None

    buf: list[str] = []
    hist = history if history is not None else []
    cmd_list = commands or []
    hist_idx = len(hist)
    current_mode = mode
    menu_idx = 0
    menu_dismissed = False
    last_size = (term_width(), term_height())

    def _current_matches() -> list[tuple[str, str]]:
        if menu_dismissed:
            return []
        return filter_commands("".join(buf), cmd_list)

    def _sync_screen() -> None:
        nonlocal menu_idx
        text = "".join(buf)
        matches = _current_matches()
        if matches:
            menu_idx = max(0, min(menu_idx, len(matches) - 1))
            m_lines = render_command_menu(
                matches, menu_idx, max_visible=9, width=safe_width()
            )
        else:
            menu_idx = 0
            m_lines = []
        with SCREEN._lock:
            SCREEN.pin_bottom = pin_bottom
            SCREEN.mode = current_mode
            SCREEN.connected = connected
            SCREEN.status_label = endpoint_label
            SCREEN.input_prefix = input_prefix
            SCREEN.input_text = text
            SCREEN.menu_lines = m_lines
            SCREEN.render()

    _sync_screen()

    while True:
        now_size = (term_width(), term_height())
        if now_size != last_size:
            last_size = now_size
            _sync_screen()

        evt = _read_win_console_action(timeout_ms=40)
        if evt is None:
            continue

        kind, payload = evt

        if kind == "resize":
            last_size = (term_width(), term_height())
            _sync_screen()
            continue

        if kind == "ctrl_c":
            SCREEN.clear_input()
            raise KeyboardInterrupt

        if kind == "eof":
            SCREEN.clear_input()
            return None

        if kind == "enter":
            matches = _current_matches()
            if matches and "".join(buf).strip() != matches[menu_idx][0]:
                buf = list(matches[menu_idx][0])
            result = "".join(buf)
            if not result.strip() and not allow_empty:
                _sync_screen()
                continue
            if result.strip() and cmd_list and (not hist or hist[-1] != result):
                hist.append(result)
            buf.clear()
            SCREEN.clear_input()
            return result

        if kind == "shift_tab":
            current_mode = on_cycle_mode()
            _sync_screen()
            continue

        if kind == "tab":
            matches = _current_matches()
            if matches:
                buf = list(matches[menu_idx][0] + " ")
                menu_dismissed = False
                _sync_screen()
            continue

        if kind == "backspace":
            if buf:
                buf.pop()
                menu_idx = 0
                menu_dismissed = False
                _sync_screen()
            continue

        if kind == "esc":
            if _current_matches():
                menu_dismissed = True
                _sync_screen()
            continue

        if kind == "up":
            matches = _current_matches()
            if matches:
                menu_idx = (menu_idx - 1) % len(matches)
                _sync_screen()
            elif hist and hist_idx > 0:
                hist_idx -= 1
                buf = list(hist[hist_idx])
                _sync_screen()
            continue

        if kind == "down":
            matches = _current_matches()
            if matches:
                menu_idx = (menu_idx + 1) % len(matches)
                _sync_screen()
            elif hist_idx < len(hist) - 1:
                hist_idx += 1
                buf = list(hist[hist_idx])
                _sync_screen()
            else:
                hist_idx = len(hist)
                buf = []
                _sync_screen()
            continue

        if kind == "char":
            buf.extend(list(payload))
            menu_idx = 0
            menu_dismissed = False
            _sync_screen()
