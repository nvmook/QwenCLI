"""Main agent loop, slash commands, and tool dispatch (Hugging Face direct mode)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .config import Config, VALID_MODES, load_config
from .github import (
    build_fallback_commit_message,
    clean_generated_commit_message,
    commit_and_push_as_author,
    connect_github_repo,
    current_remote,
    format_author,
    get_git_changes_summary,
    has_unpushed_worktree_changes,
    is_git_repo,
    launch_github_bot_creator,
    normalize_repo_url,
    resolve_github_identity,
)
from .hf_backend import (
    HuggingFaceQwenBackend,
    hf_dependencies_available,
    is_local_path_model,
    is_localhost_url,
    is_valid_qwen_hf_repo,
    list_cached_qwen_models,
    list_incomplete_qwen_models,
    search_hf_qwen_models,
)
from .installer import detect_nvidia_gpu, install_dependencies
from .tools import READ_ONLY_TOOLS, TOOL_SCHEMAS, WRITE_TOOLS, execute_tool
from .ui import (
    BOLD,
    FG_CORAL,
    FG_WHITE,
    RESET,
    SCREEN,
    ThinkingSpinner,
    classify_task_activity,
    enable_ansi,
    print_ai_push,
    print_banner,
    print_error,
    print_info,
    print_success,
    print_tool_call,
    print_tool_result,
    read_prompt_box,
)

SYSTEM_PROMPT = (
    "You are QwenCLI, an autonomous local AI coding agent operating directly on the user's "
    "repository filesystem in the style of Claude Code.\n"
    "CRITICAL RULES:\n"
    "1. NEVER dump code in chat telling the user 'you can save this file yourself'. "
    "You MUST execute changes directly on disk using tools (`list_directory`, `read_file`, "
    "`delete_file`, `write_file`, `edit_file`, `search_content`, `run_command`).\n"
    "2. To delete all files in the repository, call `delete_file` with `path: \"*\"` (it safely keeps `.git`).\n"
    "3. Strictly use the exact programming language and file extensions requested by the user "
    "(e.g., Python -> `.py`, HTML/JS -> `.html`/`.js`, C# -> `.cs`).\n"
    "4. Always write your final response in the EXACT same human language as the user's message!"
)

CHANGELOG_TEXT = f"""\
QwenCLI v{__version__} (by nvmook)
  • Full-screen alternate-buffer TUI (no PowerShell header, no scrolling)
  • Download & run ANY model containing 'qwen' from Hugging Face + local disk / localhost
  • Shift+Tab mode cycling: turbo (auto-push) / request (ask permission) / strict (only /push)
  • Streaming generation with purple starburst spinner & shimmer
  • Native <tool_call> parsing (6 built-in tools)
  • GitHub integration: /github, /bot, and /push (commits as QwenCLI)"""

SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/bot", "Create QwenCLI GitHub bot profile (with Qwen avatar) in 1 click"),
    ("/changelog", "View release notes"),
    ("/clear", "Start a new session with empty context"),
    ("/device", "Show or set inference device (auto/cpu/cuda/mps)"),
    ("/exit", "Exit QwenCLI"),
    ("/github", "Connect current folder to a GitHub repository"),
    ("/help", "Show help and available commands"),
    ("/mode", "Switch mode: turbo (auto-push) / request (ask) / strict (/push only)"),
    ("/model", "Search, select, and download any Qwen model from Hugging Face"),
    ("/push", "Commit all changes as QwenCLI and push to GitHub"),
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


_ACTION_VERBS = (
    "create", "write", "edit", "modify", "update", "delete", "remove", "replace",
    "rewrite", "fix", "build", "make", "implement", "refactor",
    "создай", "создать", "напиши", "написать", "сделай", "сделать", "измени",
    "изменить", "обнови", "обновить", "удали", "удалить", "очисти", "очистить",
    "исправь", "исправить", "почини", "починить", "реализуй", "реализовать",
    "перепиши", "переписать", "добавь", "добавить",
)


def requires_write_action(prompt: str) -> bool:
    """Return True if the user prompt explicitly asks to create, edit, or delete files/code."""
    low = prompt.strip().lower()
    return any(v in low for v in _ACTION_VERBS)


def _language_rule(user_text: str) -> str:
    """Return an explicit language lock matching the user's prompt language."""
    if any("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in user_text):
        return (
            "\n\nЯЗЫК ОТВЕТА: Пользователь пишет на РУССКОМ языке. "
            "Отвечай СТРОГО на русском языке (НЕ переходи на английский!)."
        )
    return ""


def _workspace_snapshot_note() -> str:
    """Build a short live snapshot of the current directory so the model sees actual files."""
    cwd = Path.cwd().resolve()
    try:
        entries = sorted(
            [
                f"{p.name}/" if p.is_dir() else p.name
                for p in cwd.iterdir()
                if p.name != ".git"
            ]
        )
    except OSError:
        entries = []
    shown = ", ".join(entries[:30]) if entries else "(empty repository)"
    return f"\n\nCurrent workspace directory: {cwd}\nFiles currently in root: {shown}"


def _summarize_args(name: str, args: dict[str, Any]) -> str:
    if name == "run_command":
        return str(args.get("command", ""))[:80]
    if name in ("read_file", "write_file", "edit_file", "delete_file", "list_directory"):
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
        if SCREEN.active:
            SCREEN.update_state(
                model=self.config.model,
                cwd=str(Path.cwd()),
                mode=self.config.mode,
                connected=self.ready,
                status_label=self.status_label,
            )

    def _persist_if_enabled(self) -> None:
        if self.config.auto_persist:
            try:
                self.config.save()
            except OSError:
                pass

    def _remember_repo(self, repo_spec: str) -> None:
        clean = repo_spec.strip()
        if not clean:
            return
        self.config.github_repo = clean
        self.config.last_workspace = str(Path.cwd().resolve())
        norm = normalize_repo_url(clean).lower()
        deduped = [
            r for r in self.config.saved_repos if normalize_repo_url(r).lower() != norm
        ]
        self.config.saved_repos = [clean, *deduped][:15]
        self._persist_if_enabled()

    def restore_saved_workspace(self) -> bool:
        """Auto-switch into the last saved GitHub workspace when launched from ~ or non-git dir."""
        cwd = Path.cwd().resolve()
        is_neutral_dir = (
            cwd == Path.home().resolve()
            or (cwd / "qwencli" / "__init__.py").is_file()
            or not is_git_repo(cwd)
        )
        if not is_neutral_dir:
            return False

        if self.config.last_workspace:
            ws = Path(self.config.last_workspace)
            if (ws / ".git").is_dir():
                try:
                    os.chdir(ws)
                    return True
                except OSError:
                    pass

        if self.config.github_repo:
            ok, _ = connect_github_repo(self.config.github_repo)
            if ok:
                self.config.last_workspace = str(Path.cwd().resolve())
                self._persist_if_enabled()
                return True

        return False

    def cycle_mode(self) -> str:
        idx = VALID_MODES.index(self.config.mode) if self.config.mode in VALID_MODES else 0
        self.config.mode = VALID_MODES[(idx + 1) % len(VALID_MODES)]
        self._persist_if_enabled()
        return self.config.mode

    def _prompt_subinput(self, prefix: str) -> str:
        """Ask a short inline question using the SAME single bottom input box."""
        if SCREEN.active and sys.stdin.isatty():
            try:
                ans = read_prompt_box(
                    mode=self.config.mode,
                    connected=self.ready,
                    endpoint_label=self.status_label,
                    on_cycle_mode=self.cycle_mode,
                    history=None,
                    commands=None,
                    pin_bottom=self.has_chatted,
                    input_prefix=prefix,
                    allow_empty=True,
                )
            except KeyboardInterrupt:
                return ""
            return (ans or "").strip()
        try:
            return input(prefix).strip()
        except (EOFError, KeyboardInterrupt):
            return ""

    def _run_external_setup(self, auto_yes: bool = False) -> tuple[bool, str]:
        """Temporarily leave alternate screen during pip install so pip renders cleanly."""
        was_active = SCREEN.active
        if was_active:
            SCREEN.leave()
        try:
            ok, msg = install_dependencies(auto_yes=auto_yes)
        finally:
            if was_active:
                SCREEN.enter(
                    model=self.config.model,
                    cwd=str(Path.cwd()),
                    mode=self.config.mode,
                    connected=self.ready,
                    status_label=self.status_label,
                )
                SCREEN.pin_bottom = self.has_chatted
                SCREEN.render()
        return ok, msg

    def handle_command(self, line: str) -> bool:
        """Handle a slash command. Return False to exit the REPL."""
        parts = line.strip().split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in ("/exit", "/quit", "exit"):
            print_info("Bye.")
            return False

        if cmd == "/help":
            print_info(HELP_TEXT)
            return True

        if cmd == "/changelog":
            print_info(CHANGELOG_TEXT)
            return True

        if cmd == "/clear":
            self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            self.has_chatted = False
            print_banner(model=self.config.model, cwd=str(Path.cwd()))
            return True

        if cmd == "/mode":
            if arg.lower() in VALID_MODES:
                self.config.mode = arg.lower()
                self._persist_if_enabled()
                self.refresh_status()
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
                self._persist_if_enabled()
                self.refresh_status()
                print_success(f"Device set to: {self.config.device}")
            else:
                print_info(
                    f"Current device: {self.config.device} (valid: auto, cpu, cuda, mps)"
                )
            return True

        if cmd == "/model":
            cached = set(list_cached_qwen_models(self.config.cache_dir))
            incomplete = set(list_incomplete_qwen_models(self.config.cache_dir))

            def _build_menu_items(query: str = "") -> list[dict[str, str]]:
                items: list[dict[str, str]] = []
                seen: set[str] = set()
                if not query:
                    for mid in sorted(cached | incomplete):
                        items.append({"id": mid, "desc": "local HF cache"})
                        seen.add(mid)
                for item in search_hf_qwen_models(query=query, limit=10):
                    if item["id"] not in seen:
                        items.append(item)
                        seen.add(item["id"])
                return items

            def _print_items(items: list[dict[str, str]], title: str) -> None:
                print_info(title)
                for i, item in enumerate(items, start=1):
                    mid = item["id"]
                    mark = "*" if mid == self.config.model else " "
                    if mid in cached:
                        tag = " [cached]"
                    elif mid in incomplete:
                        tag = " [incomplete — select to resume]"
                    else:
                        tag = ""
                    print_info(f"  {mark} {i}. {mid}{tag} — {item['desc']}")

            def _select_and_download(target: str) -> None:
                target = target.strip()
                if is_localhost_url(target):
                    self.config.model = target
                    self.backend.model_id = target
                    self.backend.unload()
                    self._persist_if_enabled()
                    self.refresh_status()
                    print_success(f"Connected to localhost server: {target}")
                    return
                if is_local_path_model(target):
                    self.config.model = target
                    self.backend.model_id = target
                    self.backend.unload()
                    self._persist_if_enabled()
                    self.refresh_status()
                    print_success(f"Model set to local folder: {target}")
                    return
                if not is_valid_qwen_hf_repo(target):
                    print_error(
                        f"'{target}' must be a Hugging Face repo containing 'qwen' (e.g. author/my-qwen-model), a local folder, or http://localhost:..."
                    )
                    return

                self.config.model = target
                self.backend.model_id = target
                self.backend.unload()
                self._persist_if_enabled()
                self.refresh_status()
                if target in cached:
                    print_success(f"Model set to: {target} [cached]")
                    return
                deps_ok, _ = hf_dependencies_available()
                if not deps_ok:
                    print_info("Hugging Face dependencies are not installed yet.")
                    ok_inst, inst_msg = self._run_external_setup(auto_yes=False)
                    if not ok_inst:
                        print_error(inst_msg)
                        return
                    print_success(inst_msg)
                action = "Resuming download of" if target in incomplete else "Downloading"
                print_info(f"{action} {target}...")
                progress_cb = SCREEN.set_transient if SCREEN.active else None
                ok, msg = self.backend.download_model(target, on_progress=progress_cb)
                self.refresh_status()
                if ok:
                    print_success(msg)
                else:
                    print_error(msg)

            def _resolve_choice(choice: str, current_items: list[dict[str, str]]) -> None:
                choice = choice.strip()
                if not choice:
                    return
                if choice.isdigit():
                    idx = int(choice) - 1
                    if 0 <= idx < len(current_items):
                        _select_and_download(current_items[idx]["id"])
                    else:
                        print_error(f"Invalid model number: {choice} (1–{len(current_items)})")
                    return
                if is_localhost_url(choice) or is_local_path_model(choice) or "/" in choice:
                    _select_and_download(choice)
                    return
                # Treat free-text without '/' as a live Hugging Face search for '*qwen*' models
                found = _build_menu_items(query=choice)
                if not found:
                    print_error(f"No Hugging Face Qwen models found for '{choice}'.")
                    return
                _print_items(found, f"Hugging Face Qwen search results for '{choice}':")
                if sys.stdin.isatty():
                    pick = self._prompt_subinput("pick # or author/repo > ")
                    if pick:
                        if pick.isdigit():
                            idx = int(pick) - 1
                            if 0 <= idx < len(found):
                                _select_and_download(found[idx]["id"])
                            else:
                                print_error(f"Invalid model number: {pick}")
                        else:
                            _select_and_download(pick)

            if arg:
                items = _build_menu_items() if arg.isdigit() else []
                _resolve_choice(arg, items)
                return True

            print_info(f"Active model: {self.config.model} ({self.status_label})")
            items = _build_menu_items()
            _print_items(items, "Hugging Face Qwen models (any 'author/*qwen*' repo supported):")
            print_info(
                "Enter number, any HF 'author/*qwen*' repo, search query (e.g. 'r1 7b', 'unsloth'), folder path, or localhost URL."
            )
            if sys.stdin.isatty():
                choice = self._prompt_subinput("model #/repo/search/path/url > ")
                _resolve_choice(choice, items)
            else:
                print_info("Use /model <author/*qwen* | search | path | http://localhost:PORT>.")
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
            ok, msg = self._run_external_setup(
                auto_yes=(arg.lower() in ("-y", "--yes", "yes"))
            )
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

        if cmd == "/bot":
            ok, msg = launch_github_bot_creator(arg or "QwenCLI")
            if ok:
                print_success(msg)
            else:
                print_error(msg)
            return True

        if cmd == "/github":
            res_name, res_email = resolve_github_identity(
                self.config.git_author_name, self.config.git_author_email
            )

            def _connect_target(target: str) -> None:
                target = target.strip()
                if not target:
                    return
                if target.lower() in ("off", "none", "disconnect"):
                    self.config.github_repo = ""
                    self.config.last_workspace = ""
                    self._persist_if_enabled()
                    print_success("Auto-restore disabled (saved repositories kept in list).")
                    return
                if target.isdigit():
                    idx = int(target) - 1
                    if 0 <= idx < len(self.config.saved_repos):
                        target = self.config.saved_repos[idx]
                    else:
                        print_error(f"Invalid repository number: {target}")
                        return
                ok, msg = connect_github_repo(target)
                if ok:
                    self._remember_repo(target)
                    self.refresh_status()
                    print_success(msg)
                    print_info(f"Commit author: {format_author(res_name, res_email)}")
                else:
                    print_error(msg)

            if arg:
                _connect_target(arg)
                return True

            remote = current_remote()
            if remote:
                print_info(f"Connected GitHub remote: {remote} ({Path.cwd()})")
            else:
                print_info("No GitHub remote active in current folder.")
            print_info(f"Commit author: {format_author(res_name, res_email)}")

            if self.config.saved_repos:
                print_info("Saved repositories:")
                active_norm = normalize_repo_url(remote).lower() if remote else ""
                for idx, repo_item in enumerate(self.config.saved_repos, start=1):
                    mark = "*" if normalize_repo_url(repo_item).lower() == active_norm else " "
                    print_info(f"  {mark} {idx}. {repo_item}")
                if sys.stdin.isatty():
                    choice = self._prompt_subinput("github # / owner/repo / url / off > ")
                    if choice:
                        _connect_target(choice)
            else:
                print_info("Usage: /github <owner/repo or https://github.com/...>")
            return True

        if cmd == "/push":
            commit_msg = arg or self._generate_commit_message()
            ok, msg, stats = commit_and_push_as_author(
                message=commit_msg,
                author_name=self.config.git_author_name,
                author_email=self.config.git_author_email,
            )
            if ok:
                last_user = self.history[-1] if self.history else arg
                print_ai_push(
                    stats.files_changed,
                    stats.insertions,
                    stats.deletions,
                    user_text=last_user,
                )
            else:
                print_error(msg)
            return True

        print_error(f"Unknown command: {cmd} (try /help)")
        return True

    def _confirm_tool(self, name: str, summary: str) -> bool:
        if self.config.mode in ("turbo", "strict"):
            return True
        if self.config.mode == "request" and name in WRITE_TOOLS:
            print_info(f"  Allow {name} ({summary})?")
            ans = self._prompt_subinput("allow [y/N] > ").lower()
            return ans in ("y", "yes", "д", "да")
        return True

    def _active_tools(self) -> list[dict[str, Any]]:
        return TOOL_SCHEMAS

    def _generate_commit_message(self) -> str:
        """Let the AI invent a concise commit message from the actual git diff (never user's raw prompt)."""
        fallback = build_fallback_commit_message()
        if not (self.backend.is_loaded or is_localhost_url(self.config.model)):
            return fallback

        diff_summary = get_git_changes_summary()
        if not diff_summary:
            return fallback

        commit_prompt = [
            {
                "role": "system",
                "content": (
                    "You write concise, single-line Git commit messages in English "
                    "(imperative mood, max 72 characters, no quotes, no markdown, no explanation)."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Write a 1-line Git commit message describing these repository changes:\n\n"
                    f"{diff_summary}\n\nCommit message:"
                ),
            },
        ]

        prev_max = self.backend.max_new_tokens
        spinner = ThinkingSpinner(activity="Writing commit message")
        spinner.start()
        try:
            self.backend.max_new_tokens = min(prev_max, 96)
            resp = self.backend.generate_stream(messages=commit_prompt, tools=None)
        finally:
            self.backend.max_new_tokens = prev_max
            spinner.stop(print_summary=False)

        if resp.error or not resp.content.strip():
            return fallback
        return clean_generated_commit_message(resp.content, fallback=fallback)

    def _maybe_post_turn_push(self, user_text: str = "") -> None:
        """Handle GitHub push after task completion according to turbo/request/strict mode."""
        if self.config.mode == "strict":
            return
        if not has_unpushed_worktree_changes():
            return

        if self.config.mode == "request":
            print_info("  Uncommitted changes detected. Push to GitHub as QwenCLI?")
            ans = self._prompt_subinput("push [y/N] > ").lower()
            if ans not in ("y", "yes", "д", "да"):
                print_info("  Push skipped (run /push anytime).")
                return

        commit_msg = self._generate_commit_message()
        ok, msg, stats = commit_and_push_as_author(
            message=commit_msg,
            author_name=self.config.git_author_name,
            author_email=self.config.git_author_email,
        )
        if ok:
            print_ai_push(
                stats.files_changed,
                stats.insertions,
                stats.deletions,
                user_text=user_text,
            )
        else:
            print_error(msg)

    def ask_llm(self, user_input: str) -> None:
        self.has_chatted = True
        lang_lock = _language_rule(user_input)
        # Refresh system message with current live workspace file list + user language lock
        if self.messages and self.messages[0].get("role") == "system":
            self.messages[0]["content"] = (
                SYSTEM_PROMPT + _workspace_snapshot_note() + lang_lock
            )
        self.messages.append({"role": "user", "content": user_input})
        base_activity = classify_task_activity(user_input)
        include_tools = should_include_tools(user_input) or requires_write_action(user_input)
        needs_write = requires_write_action(user_input)
        nudged_for_write = False
        shown_load_note = False
        wrote_or_ran_tool = False

        for iteration in range(self.config.max_tool_iterations):
            iter_screen_mark = len(SCREEN.lines) if SCREEN.active else 0
            started_stream = False
            suppress_raw_tool = False
            lead_buf = ""
            activity = base_activity if iteration == 0 else "Processing tool output"
            spinner = ThinkingSpinner(activity=activity)
            spinner.start()

            def _looks_like_tool_start(s: str) -> bool:
                st = s.lstrip()
                return st.startswith(("<tool_call", "```json", "```tool", '{"name"', "{\n"))

            def _on_token(token: str) -> None:
                nonlocal started_stream, shown_load_note, suppress_raw_tool, lead_buf
                if suppress_raw_tool:
                    return
                if not started_stream:
                    lead_buf += token
                    st = lead_buf.lstrip()
                    # Wait briefly on leading chars so pure tool-call JSON never flashes on screen
                    if len(st) < 12 and any(
                        p.startswith(st) for p in ("<tool_call", "```json", "```tool", '{"name"', "{\n")
                    ):
                        return
                    if _looks_like_tool_start(st):
                        suppress_raw_tool = True
                        return
                    spinner.stop(print_summary=True)
                    if not shown_load_note and self.backend.last_load_note:
                        print_info(f"  ! {self.backend.last_load_note}")
                        shown_load_note = True
                    if SCREEN.active:
                        SCREEN.start_stream(f"{FG_CORAL}●{RESET} ")
                        SCREEN.append_stream(lead_buf)
                    else:
                        sys.stdout.write(f"{FG_CORAL}●{RESET} {lead_buf}")
                        sys.stdout.flush()
                    started_stream = True
                    return

                if SCREEN.active:
                    SCREEN.append_stream(token)
                else:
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
                    spinner.stop(print_summary=(not bool( getattr(locals().get("response"), "error", True) )))

            if started_stream:
                if SCREEN.active:
                    SCREEN.finish_stream(
                        cleaned_text=response.content if response.tool_calls else None
                    )
                else:
                    sys.stdout.write("\n")
                    sys.stdout.flush()
            elif not response.error and response.content:
                # Edge case: short response buffered in lead_buf (<12 chars) or prose + suppressed tool block
                if SCREEN.active:
                    SCREEN.start_stream(f"{FG_CORAL}●{RESET} ")
                    SCREEN.append_stream(response.content)
                    SCREEN.finish_stream()
                else:
                    print(f"{FG_CORAL}●{RESET} {response.content}")

            if response.error:
                self.refresh_status()
                print_error(response.error)
                print_info("Tip: run /model to search and download any Qwen model from Hugging Face.")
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
                # Self-correction: if the user asked to create/modify/delete files, no write tool
                # has been called yet, and the model dumped code/text instead of calling tools,
                # nudge it once to actually execute ALL filesystem changes!
                if needs_write and not wrote_or_ran_tool and not nudged_for_write:
                    nudged_for_write = True
                    if SCREEN.active and iter_screen_mark <= len(SCREEN.lines):
                        with SCREEN._lock:
                            del SCREEN.lines[iter_screen_mark:]
                            SCREEN.render()
                    self.messages.append(
                        {
                            "role": "user",
                            "content": (
                                "You printed code in chat instead of saving files on disk! "
                                "Call `write_file` / `edit_file` / `delete_file` right now for EVERY file "
                                "that needs to be created or updated (e.g. HTML, CSS, JS, Python) so all "
                                "files actually exist in the repository."
                            ),
                        }
                    )
                    continue

                if wrote_or_ran_tool:
                    self._maybe_post_turn_push(user_input)
                return

            for tc in response.tool_calls:
                summary = _summarize_args(tc.name, tc.arguments)
                print_tool_call(tc.name, summary)
                if not self._confirm_tool(tc.name, summary):
                    result = f"Skipped by user in {self.config.mode} mode."
                    print_tool_result(result, is_error=True)
                else:
                    if tc.name in WRITE_TOOLS:
                        wrote_or_ran_tool = True
                    result = execute_tool(
                        tc.name,
                        tc.arguments,
                        max_file_bytes=self.config.max_file_bytes,
                    )
                    is_err = result.startswith("Error:")
                    print_tool_result(result, is_error=is_err)

                if lang_lock:
                    tool_output = f"{result}\n[Ответь пользователю на русском языке]"
                else:
                    tool_output = result
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": tool_output,
                    }
                )

        print_info("[reached max tool iterations]")

    def run(self) -> int:
        enable_ansi()
        self.restore_saved_workspace()
        self.refresh_status()

        # Check missing deps BEFORE entering alternate screen so pip install renders normally
        if sys.stdin.isatty():
            deps_ok, missing = hf_dependencies_available()
            if not deps_ok:
                from .installer import prompt_yes_no

                print(f"Missing HF packages ({', '.join(missing)}).")
                if prompt_yes_no("Auto-detect NVIDIA GPU & install now?", default=True):
                    ok, msg = install_dependencies(auto_yes=True)
                    print(msg)
                    self.refresh_status()

        SCREEN.enter(
            model=self.config.model,
            cwd=str(Path.cwd()),
            mode=self.config.mode,
            connected=self.ready,
            status_label=self.status_label,
        )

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
                    )
                except KeyboardInterrupt:
                    print_info("(Ctrl+C pressed — type /exit to quit)")
                    continue

                if user_input is None:
                    return 0

                stripped = user_input.strip()
                if not stripped:
                    continue

                cmd_head = stripped.lower().split()[0]
                if cmd_head in ("/exit", "/quit", "exit"):
                    return 0

                if cmd_head == "/clear":
                    self.handle_command(stripped)
                    continue

                # From the very first message onward, pin the ONE input box to the bottom!
                if not self.has_chatted:
                    self.has_chatted = True
                    SCREEN.pin_bottom = True

                SCREEN.append(f"{BOLD}{FG_WHITE}> {RESET}{stripped}")

                if stripped.startswith("/"):
                    if not self.handle_command(stripped):
                        return 0
                    SCREEN.append("")
                    continue

                self.ask_llm(stripped)
        finally:
            SCREEN.leave()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="qwencli",
        description="QwenCLI — Local AI Agent with direct Hugging Face Qwen (by nvmook)",
    )
    parser.add_argument("--config", help="Path to appsettings.json")
    parser.add_argument("--model", help="Any Hugging Face Qwen repo id (e.g. author/my-qwen-model), folder, or URL")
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
    parser.add_argument(
        "--create-bot",
        action="store_true",
        help="Open 1-click GitHub App creator for the QwenCLI commit profile",
    )
    parser.add_argument("--version", action="version", version=f"QwenCLI v{__version__}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.create_bot:
        ok, msg = launch_github_bot_creator("QwenCLI")
        print(msg)
        return 0 if ok else 1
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
