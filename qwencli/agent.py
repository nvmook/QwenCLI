"""Main agent loop, slash commands, and tool dispatch (Hugging Face direct mode)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .config import Config, VALID_MODES, load_config
from .github import (
    commit_and_push_as_author,
    connect_github_repo,
    current_remote,
    format_author,
)
from .hf_backend import (
    OFFICIAL_QWEN_MODELS,
    HuggingFaceQwenBackend,
    hf_dependencies_available,
    is_local_path_model,
    is_localhost_url,
    list_cached_qwen_models,
)
from .installer import detect_nvidia_gpu, install_dependencies, prompt_yes_no
from .tools import READ_ONLY_TOOLS, TOOL_SCHEMAS, WRITE_TOOLS, execute_tool
from .ui import (
    BOLD,
    FG_CORAL,
    FG_WHITE,
    RESET,
    ThinkingSpinner,
    classify_task_activity,
    clear_screen,
    enable_ansi,
    enter_chat_dock,
    print_banner,
    print_error,
    print_info,
    print_success,
    print_tool_call,
    print_tool_result,
    read_prompt_box,
    render_header,
    reset_scroll_region,
)

SYSTEM_PROMPT = (
    "You are QwenCLI, a local AI coding and DevOps assistant running official Qwen models "
    "directly from Hugging Face in the style of Claude Code. "
    "You help the user inspect, write, edit, search files and run terminal commands inside their workspace. "
    "Respond concisely in the same language as the user. "
    "Use the provided tools when you need to inspect or modify the local repository."
)

CHANGELOG_TEXT = f"""\
QwenCLI v{__version__} (by nvmook)
  • Claude Code-inspired terminal UI with mascot, rules, and live status bar
  • Direct Hugging Face backend for official Qwen models (no Ollama required)
  • Shift+Tab mode cycling: auto / ask / plan
  • Streaming generation with Claude Code starburst spinner & orange shimmer
  • Native <tool_call> parsing (6 built-in tools)
  • GitHub integration: /github and /push (commits as Claude)
  • Slash commands: /help, /model, /device, /mode, /github, /push, /status, /clear, /save, /changelog, /exit"""

SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/changelog", "View release notes"),
    ("/clear", "Start a new session with empty context"),
    ("/device", "Show or set inference device (auto/cpu/cuda/mps)"),
    ("/exit", "Exit QwenCLI"),
    ("/github", "Connect current folder to a GitHub repository"),
    ("/help", "Show help and available commands"),
    ("/mode", "Switch permission mode (auto/ask/plan)"),
    ("/model", "Select and download official Hugging Face Qwen models"),
    ("/push", "Commit all changes as Claude and push to GitHub"),
    ("/save", "Save current settings to appsettings.json"),
    ("/setup", "Auto-detect NVIDIA GPU and install HF dependencies"),
    ("/status", "Check model cache, HF dependencies, and settings"),
]

HELP_TEXT = "Commands:\n" + "\n".join(
    f"  {cmd:<14} {desc}" for cmd, desc in SLASH_COMMANDS
)


_TOOL_KEYWORDS = (
    "file", "folder", "dir", "read", "write", "edit", "create", "delete", "run",
    "cmd", "command", "shell", "terminal", "git", "search", "find", "grep",
    "code", "script", "bug", "fix", "error", "test", "ls", "cat", "project",
    "repo", "файл", "папк", "директор", "прочитай", "создай", "напиши", "измен",
    "отредакт", "удал", "запусти", "команд", "терминал", "найди", "поиск", "код",
    "скрипт", "баг", "ошибк", "почин", "исправ", "тест", "проект", "репо", "гит",
)


def should_include_tools(prompt: str) -> bool:
    """Only inject JSON tool schemas when the prompt likely needs local tools."""
    low = prompt.strip().lower()
    if any(kw in low for kw in _TOOL_KEYWORDS):
        return True
    if any(sep in low for sep in ("/", "\\", ".py", ".js", ".ts", ".json", ".md", ".cs")):
        return True
    return len(low) >= 60


def _summarize_args(name: str, args: dict[str, Any]) -> str:
    if name == "run_command":
        return str(args.get("command", ""))[:80]
    if name in ("read_file", "write_file", "edit_file", "list_directory"):
        return str(args.get("path", "."))
    if name == "search_content":
        return repr(args.get("query", ""))
    return json.dumps(args, ensure_ascii=False)[:80]


class QwenAgent:
    """Interactive agent session backed directly by Hugging Face Qwen models."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.backend = HuggingFaceQwenBackend(
            model_id=config.model,
            cache_dir=config.cache_dir,
            device=config.device,
            max_new_tokens=config.max_new_tokens,
            temperature=config.temperature,
        )
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]
        self.history: list[str] = []
        self.ready = False
        self.status_label = "Not downloaded · run /model"
        self.has_chatted = False

    def refresh_status(self) -> None:
        self.ready, self.status_label = self.backend.status()

    def cycle_mode(self) -> str:
        idx = VALID_MODES.index(self.config.mode) if self.config.mode in VALID_MODES else 0
        self.config.mode = VALID_MODES[(idx + 1) % len(VALID_MODES)]
        return self.config.mode

    def handle_command(self, line: str) -> bool:
        """Handle a slash command. Return False to exit the REPL."""
        parts = line.strip().split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in ("/exit", "/quit", "exit"):
            print_info("Bye.")
            return False

        if cmd == "/help":
            print(HELP_TEXT)
            return True

        if cmd == "/changelog":
            print(CHANGELOG_TEXT)
            return True

        if cmd == "/clear":
            self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            self.has_chatted = False
            reset_scroll_region()
            clear_screen()
            print_banner(model=self.config.model, cwd=str(Path.cwd()))
            return True

        if cmd == "/mode":
            if arg.lower() in VALID_MODES:
                self.config.mode = arg.lower()
                print_success(f"Mode set to: {self.config.mode}")
            else:
                print_info(
                    f"Current mode: {self.config.mode} (valid: {', '.join(VALID_MODES)})"
                )
            return True

        if cmd == "/device":
            if arg.lower() in ("auto", "cpu", "cuda", "mps"):
                self.config.device = arg.lower()
                self.backend.device = arg.lower()
                self.backend.unload()
                self.refresh_status()
                print_success(f"Device set to: {self.config.device}")
            else:
                print_info(
                    f"Current device: {self.config.device} (valid: auto, cpu, cuda, mps)"
                )
            return True

        if cmd == "/model":
            cached = set(list_cached_qwen_models(self.config.cache_dir))

            def _select_and_download(target: str) -> None:
                self.config.model = target
                self.backend.model_id = target
                self.backend.unload()
                self.refresh_status()
                if is_localhost_url(target):
                    print_success(f"Connected to localhost server: {target}")
                    return
                if is_local_path_model(target):
                    print_success(f"Model set to local folder: {target}")
                    return
                if target in cached:
                    print_success(f"Model set to: {target} [cached]")
                    return
                deps_ok, _ = hf_dependencies_available()
                if not deps_ok:
                    print_info("Hugging Face dependencies are not installed yet.")
                    ok_inst, inst_msg = install_dependencies(auto_yes=False)
                    if not ok_inst:
                        print_error(inst_msg)
                        return
                    print_success(inst_msg)
                print_info(f"Downloading {target} from Hugging Face...")
                ok, msg = self.backend.download_model(target)
                self.refresh_status()
                if ok:
                    print_success(msg)
                else:
                    print_error(msg)

            if arg:
                if arg.isdigit():
                    idx = int(arg) - 1
                    if 0 <= idx < len(OFFICIAL_QWEN_MODELS):
                        _select_and_download(OFFICIAL_QWEN_MODELS[idx]["id"])
                    else:
                        print_error(f"Invalid model index: {arg} (1–{len(OFFICIAL_QWEN_MODELS)})")
                else:
                    _select_and_download(arg)
                return True

            print_info(f"Active model: {self.config.model} ({self.status_label})")
            print_info("Official Hugging Face Qwen models:")
            for i, item in enumerate(OFFICIAL_QWEN_MODELS, start=1):
                mid = item["id"]
                mark = "*" if mid == self.config.model else " "
                tag = " [cached]" if mid in cached else ""
                print(f"  {mark} {i}. {mid}{tag} — {item['desc']}")
            print_info(
                "Or enter a local folder path (C:\\models\\qwen) or localhost URL (http://localhost:11434)."
            )
            if sys.stdin.isatty():
                try:
                    choice = input(
                        "Select number, repo id, folder path, or URL (Enter to cancel): "
                    ).strip()
                except (EOFError, KeyboardInterrupt):
                    return True
                if choice:
                    if choice.isdigit():
                        idx = int(choice) - 1
                        if 0 <= idx < len(OFFICIAL_QWEN_MODELS):
                            _select_and_download(OFFICIAL_QWEN_MODELS[idx]["id"])
                        else:
                            print_error(f"Invalid model index: {choice}")
                    else:
                        _select_and_download(choice)
            else:
                print_info("Use /model <number | repo_id | path | http://localhost:PORT>.")
            return True

        if cmd == "/status":
            self.refresh_status()
            deps_ok, missing = hf_dependencies_available()
            cached = list_cached_qwen_models(self.config.cache_dir)
            gpu = detect_nvidia_gpu()
            print_info(
                f"Status: {self.status_label} | Model: {self.config.model} | "
                f"Device: {self.config.device} | Mode: {self.config.mode}"
            )
            print_info(f"GPU: {gpu.summary}")
            print_info(
                f"HF packages: {'installed' if deps_ok else 'missing (' + ', '.join(missing) + ')'} | "
                f"Cached Qwen models: {len(cached)}"
            )
            return True

        if cmd == "/setup":
            ok, msg = install_dependencies(auto_yes=(arg.lower() in ("-y", "--yes", "yes")))
            self.refresh_status()
            if ok:
                print_success(msg)
            else:
                print_error(msg)
            return True

        if cmd == "/save":
            saved = self.config.save()
            print_success(f"Configuration saved to {saved}")
            return True

        if cmd == "/github":
            if arg:
                ok, msg = connect_github_repo(arg)
                if ok:
                    self.config.github_repo = arg
                    print_success(msg)
                    print_info(
                        f"Commit author: {format_author(self.config.git_author_name, self.config.git_author_email)}"
                    )
                else:
                    print_error(msg)
            else:
                remote = current_remote()
                if remote:
                    print_info(f"Connected GitHub remote: {remote}")
                else:
                    print_info("No GitHub remote configured. Usage: /github <owner/repo>")
                print_info(
                    f"Commit author: {format_author(self.config.git_author_name, self.config.git_author_email)}"
                )
            return True

        if cmd == "/push":
            ok, msg = commit_and_push_as_author(
                message=arg or "Update via QwenCLI",
                author_name=self.config.git_author_name,
                author_email=self.config.git_author_email,
            )
            if ok:
                print_success(msg)
            else:
                print_error(msg)
            return True

        print_error(f"Unknown command: {cmd} (try /help)")
        return True

    def _confirm_tool(self, name: str, summary: str) -> bool:
        if self.config.mode == "auto":
            return True
        if self.config.mode == "plan" and name in WRITE_TOOLS:
            print_info(f"  [plan mode] skipped {name}: {summary}")
            return False
        if self.config.mode == "ask" and name in WRITE_TOOLS:
            try:
                ans = input(f"  Allow {name} ({summary})? [y/N]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return False
            return ans in ("y", "yes", "д", "да")
        return True

    def _active_tools(self) -> list[dict[str, Any]]:
        if self.config.mode == "plan":
            return [
                t
                for t in TOOL_SCHEMAS
                if t.get("function", {}).get("name") in READ_ONLY_TOOLS
            ]
        return TOOL_SCHEMAS

    def ask_llm(self, user_input: str) -> None:
        self.has_chatted = True
        self.messages.append({"role": "user", "content": user_input})
        base_activity = classify_task_activity(user_input)
        include_tools = should_include_tools(user_input)
        shown_load_note = False

        for iteration in range(self.config.max_tool_iterations):
            started_stream = False
            activity = base_activity if iteration == 0 else "Processing tool output"
            spinner = ThinkingSpinner(activity=activity)
            spinner.start()

            def _on_token(token: str) -> None:
                nonlocal started_stream, shown_load_note
                if not started_stream:
                    spinner.stop(print_summary=True)
                    if not shown_load_note and self.backend.last_load_note:
                        print_info(f"  ! {self.backend.last_load_note}")
                        shown_load_note = True
                    sys.stdout.write(f"{FG_CORAL}●{RESET} ")
                    started_stream = True
                sys.stdout.write(token)
                sys.stdout.flush()

            try:
                response = self.backend.generate_stream(
                    messages=self.messages,
                    tools=self._active_tools() if include_tools else None,
                    on_token=_on_token,
                )
            finally:
                if not started_stream:
                    spinner.stop(print_summary=False)

            if started_stream:
                sys.stdout.write("\n")
                sys.stdout.flush()

            if response.error:
                self.refresh_status()
                print_error(response.error)
                print_info("Tip: run /model to choose and download an official Qwen model.")
                return

            self.refresh_status()
            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": response.content or "",
            }
            if response.tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": tc.raw_arguments
                            or json.dumps(tc.arguments, ensure_ascii=False),
                        },
                    }
                    for tc in response.tool_calls
                ]
            self.messages.append(assistant_msg)

            if not response.tool_calls:
                print()
                return

            for tc in response.tool_calls:
                summary = _summarize_args(tc.name, tc.arguments)
                print_tool_call(tc.name, summary)
                if not self._confirm_tool(tc.name, summary):
                    result = f"Skipped by user or {self.config.mode} mode."
                    print_tool_result(result, is_error=True)
                else:
                    result = execute_tool(
                        tc.name,
                        tc.arguments,
                        max_file_bytes=self.config.max_file_bytes,
                    )
                    is_err = result.startswith("Error:")
                    print_tool_result(result, is_error=is_err)

                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": result,
                    }
                )

        print_info("[reached max tool iterations]")

    def run(self) -> int:
        enable_ansi()
        self.refresh_status()
        clear_screen()
        print_banner(model=self.config.model, cwd=str(Path.cwd()))

        if sys.stdin.isatty():
            deps_ok, missing = hf_dependencies_available()
            if not deps_ok:
                print_info(
                    f"Missing HF packages ({', '.join(missing)}). Auto-detect NVIDIA & install now?"
                )
                if prompt_yes_no("Run automatic setup", default=True):
                    ok, msg = install_dependencies(auto_yes=True)
                    if ok:
                        print_success(msg)
                    else:
                        print_error(msg)
                    self.refresh_status()

        try:
            while True:
                try:
                    user_input = read_prompt_box(
                        mode=self.config.mode,
                        connected=self.ready,
                        endpoint_label=self.status_label,
                        on_cycle_mode=self.cycle_mode,
                        history=self.history,
                        commands=SLASH_COMMANDS,
                        pin_bottom=self.has_chatted,
                        banner_renderer=lambda: render_header(
                            model=self.config.model, cwd=str(Path.cwd())
                        ),
                    )
                except KeyboardInterrupt:
                    print_info("\n(Ctrl+C pressed — type /exit to quit)")
                    continue

                if user_input is None:
                    print_info("\nBye.")
                    return 0

                stripped = user_input.strip()
                if not stripped:
                    continue

                is_clear = stripped.lower().split()[0] == "/clear"
                if not self.has_chatted and sys.stdout.isatty() and not is_clear:
                    self.has_chatted = True
                    enter_chat_dock(
                        mode=self.config.mode,
                        connected=self.ready,
                        status_label=self.status_label,
                        start_row=8,
                    )

                if self.has_chatted and sys.stdout.isatty() and not is_clear:
                    print(f"{BOLD}{FG_WHITE}> {RESET}{stripped}")

                if stripped.startswith("/") or stripped.lower() == "exit":
                    if not self.handle_command(stripped):
                        return 0
                    continue

                self.ask_llm(stripped)
        finally:
            reset_scroll_region()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="qwencli",
        description="QwenCLI — Local AI Agent with direct Hugging Face Qwen (by nvmook)",
    )
    parser.add_argument("--config", help="Path to appsettings.json")
    parser.add_argument("--model", help="Official Hugging Face Qwen repo id (e.g. Qwen/Qwen2.5-Coder-3B-Instruct)")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), help="Inference device")
    parser.add_argument("--mode", choices=VALID_MODES, help="Initial permission mode")
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Auto-detect NVIDIA GPU and install PyTorch + Hugging Face dependencies",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Skip confirmation prompt during --setup",
    )
    parser.add_argument("--version", action="version", version=f"QwenCLI v{__version__}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.setup:
        ok, msg = install_dependencies(auto_yes=args.yes)
        print(msg)
        return 0 if ok else 1
    cfg = load_config(args.config)
    if args.model:
        cfg.model = args.model
    if args.device:
        cfg.device = args.device
    if args.mode:
        cfg.mode = args.mode
    agent = QwenAgent(cfg)
    return agent.run()
