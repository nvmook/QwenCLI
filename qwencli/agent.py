"""Main agent loop, slash commands, and tool dispatch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import __version__
from .client import LocalLLMClient
from .config import Config, VALID_MODES, load_config
from .github import (
    commit_and_push_as_author,
    connect_github_repo,
    current_remote,
    format_author,
)
from .tools import READ_ONLY_TOOLS, TOOL_SCHEMAS, WRITE_TOOLS, execute_tool
from .ui import (
    BOLD,
    FG_CORAL,
    FG_GRAY,
    FG_WHITE,
    RESET,
    clear_screen,
    enable_ansi,
    print_banner,
    print_error,
    print_info,
    print_success,
    print_tool_call,
    print_tool_result,
    read_prompt_box,
)

SYSTEM_PROMPT = (
    "You are QwenCLI, a local AI coding and DevOps assistant running in the style of Claude Code. "
    "You help the user inspect, write, edit, search files and run terminal commands inside their workspace. "
    "Respond concisely in the same language as the user. "
    "Use the provided tools when you need to inspect or modify the local repository."
)

CHANGELOG_TEXT = f"""\
QwenCLI v{__version__} (by nvmook)
  • Claude Code-inspired terminal UI with mascot, rules, and live status bar
  • Shift+Tab mode cycling: auto / ask / plan
  • Local OpenAI-compatible Qwen client (Ollama, LM Studio, vLLM, llama.cpp)
  • Streaming responses and tool calling (6 built-in tools)
  • GitHub integration: /github and /push (commits as Claude)
  • Slash commands: /help, /model, /endpoint, /mode, /github, /push, /status, /clear, /changelog, /exit"""

HELP_TEXT = """\
Commands:
  /help                  Show this help message
  /model [name]          Show/set active Qwen model (lists server models if online)
  /endpoint [url]        Show/set local OpenAI-compatible chat completions URL
  /mode [auto|ask|plan]  Switch permission mode (or press Shift+Tab)
  /github [owner/repo]   Connect current folder to a GitHub repository
  /push [message]        Commit all changes as Claude and push to GitHub
  /status                Check local server connectivity and current settings
  /clear                 Clear conversation history and redraw screen
  /save                  Save current settings to appsettings.json
  /changelog             Show version notes
  /exit                  Quit QwenCLI"""


def _endpoint_label(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    return parsed.netloc or endpoint


def _summarize_args(name: str, args: dict[str, Any]) -> str:
    if name == "run_command":
        return str(args.get("command", ""))[:80]
    if name in ("read_file", "write_file", "edit_file", "list_directory"):
        return str(args.get("path", "."))
    if name == "search_content":
        return repr(args.get("query", ""))
    return json.dumps(args, ensure_ascii=False)[:80]


class QwenAgent:
    """Interactive agent session."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.client = LocalLLMClient(config)
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]
        self.history: list[str] = []
        self.connected = False
        self.available_models: list[str] = []

    def refresh_connection(self) -> None:
        self.connected, self.available_models = self.client.check_connection()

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

        if cmd == "/endpoint":
            if arg:
                self.config.endpoint = arg
                self.refresh_connection()
                status = "connected" if self.connected else "offline"
                print_success(f"Endpoint set to: {self.config.endpoint} ({status})")
            else:
                print_info(f"Endpoint: {self.config.endpoint}")
            return True

        if cmd == "/model":
            if arg:
                self.config.model = arg
                print_success(f"Model set to: {self.config.model}")
            else:
                self.refresh_connection()
                print_info(f"Active model: {self.config.model}")
                if self.available_models:
                    print_info("Available on server:")
                    for m in self.available_models:
                        marker = "*" if m == self.config.model else " "
                        print(f"  {marker} {m}")
                else:
                    print_error(
                        f"Server offline at {self.config.endpoint}. Start Ollama/LM Studio or run /endpoint <url>."
                    )
            return True

        if cmd == "/status":
            self.refresh_connection()
            state = "Connected" if self.connected else "Offline"
            print_info(
                f"Status: {state} | Model: {self.config.model} | "
                f"Endpoint: {self.config.endpoint} | Mode: {self.config.mode}"
            )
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
        self.messages.append({"role": "user", "content": user_input})

        for _ in range(self.config.max_tool_iterations):
            started_stream = False

            def _on_token(token: str) -> None:
                nonlocal started_stream
                if not started_stream:
                    sys.stdout.write(f"\n{FG_CORAL}●{RESET} ")
                    started_stream = True
                sys.stdout.write(token)
                sys.stdout.flush()

            response = self.client.chat_stream(
                messages=self.messages,
                tools=self._active_tools(),
                on_token=_on_token,
            )

            if started_stream:
                sys.stdout.write("\n")
                sys.stdout.flush()

            if response.error:
                self.connected = False
                print_error(response.error)
                print_info("Tip: start your local Qwen server (e.g. Ollama) or use /endpoint and /model.")
                return

            self.connected = True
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
        self.refresh_connection()
        clear_screen()
        print_banner(model=self.config.model, cwd=str(Path.cwd()))

        while True:
            try:
                user_input = read_prompt_box(
                    mode=self.config.mode,
                    connected=self.connected,
                    endpoint_label=_endpoint_label(self.config.endpoint),
                    on_cycle_mode=self.cycle_mode,
                    history=self.history,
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

            if stripped.startswith("/") or stripped.lower() == "exit":
                if not self.handle_command(stripped):
                    return 0
                continue

            self.ask_llm(stripped)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="qwencli",
        description="QwenCLI — Local AI Agent in the style of Claude Code (by nvmook)",
    )
    parser.add_argument("--config", help="Path to appsettings.json")
    parser.add_argument("--model", help="Override model name")
    parser.add_argument("--endpoint", help="Override OpenAI-compatible endpoint URL")
    parser.add_argument("--mode", choices=VALID_MODES, help="Initial permission mode")
    parser.add_argument("--version", action="version", version=f"QwenCLI v{__version__}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config(args.config)
    if args.model:
        cfg.model = args.model
    if args.endpoint:
        cfg.endpoint = args.endpoint
    if args.mode:
        cfg.mode = args.mode
    agent = QwenAgent(cfg)
    return agent.run()
