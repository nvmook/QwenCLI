"""Unit tests for QwenCLI (Hugging Face direct mode)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from qwencli.agent import QwenAgent, _language_rule, requires_write_action, should_include_tools
from qwencli.config import Config, load_config
from qwencli.github import (
    build_fallback_commit_message,
    clean_generated_commit_message,
    commit_and_push_as_author,
    extract_repo_name,
    format_author,
    normalize_repo_url,
    parse_numstat,
)
from qwencli.hf_backend import (
    DEFAULT_HF_MODEL,
    FALLBACK_QWEN_MODELS,
    hf_dependencies_available,
    is_hf_repo_cached,
    is_local_path_model,
    is_localhost_url,
    is_valid_qwen_hf_repo,
    list_cached_qwen_models,
    list_incomplete_qwen_models,
    normalize_chat_endpoint,
    parse_tool_calls,
)
from qwencli.installer import (
    GpuInfo,
    build_install_commands,
    parse_nvidia_smi_output,
)
from qwencli.tools import (
    TOOL_SCHEMAS,
    execute_tool,
    tool_delete_file,
    tool_edit_file,
    tool_list_directory,
    tool_read_file,
    tool_search_content,
    tool_write_file,
)
from qwencli.ui import (
    ANSI_RE,
    ChatScreen,
    FG_CORAL,
    FG_GREEN,
    FG_PURPLE,
    FG_RED,
    RESET,
    SHIMMER_BASE_RGB,
    SPINNER_FRAMES,
    THINKING_VERBS,
    ThinkingSpinner,
    _classify_win_key,
    classify_task_activity,
    clip_visible_lines,
    filter_commands,
    format_ai_push_message,
    format_markdown_block,
    render_command_menu,
    render_header,
    render_shimmer_text,
    render_status_bar,
    rule_line,
    safe_width,
    term_width,
    wrap_ansi_line,
)


def _strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


class TestConfig(unittest.TestCase):
    def test_defaults_use_official_hf_qwen(self) -> None:
        cfg = Config()
        self.assertTrue(cfg.model.startswith("Qwen/"))
        self.assertEqual(cfg.model, DEFAULT_HF_MODEL)
        self.assertEqual(cfg.device, "auto")

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            cfg = Config(
                model="Qwen/Qwen2.5-Coder-7B-Instruct",
                device="cuda",
                mode="request",
                git_author_name="QwenCLI",
                config_path=str(path),
                auto_persist=True,
            )
            agent = QwenAgent(cfg)
            agent.handle_command("/mode turbo")
            agent._remember_repo("https://github.com/nvmook/testeqwen")
            loaded = load_config(path)
            self.assertEqual(loaded.model, "Qwen/Qwen2.5-Coder-7B-Instruct")
            self.assertEqual(loaded.device, "cuda")
            self.assertEqual(loaded.mode, "turbo")
            self.assertEqual(loaded.github_repo, "https://github.com/nvmook/testeqwen")
            self.assertIn("https://github.com/nvmook/testeqwen", loaded.saved_repos)

    def test_restore_saved_workspace_on_startup(self) -> None:
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                neutral = Path(tmp) / "neutral"
                saved_ws = Path(tmp) / "testeqwen"
                neutral.mkdir()
                (saved_ws / ".git").mkdir(parents=True)
                os.chdir(neutral)

                agent = QwenAgent(
                    Config(
                        github_repo="nvmook/testeqwen",
                        last_workspace=str(saved_ws),
                    )
                )
                restored = agent.restore_saved_workspace()
                self.assertTrue(restored)
                self.assertEqual(Path.cwd().resolve(), saved_ws.resolve())
            finally:
                os.chdir(old_cwd)

    def test_env_override(self) -> None:
        old = os.environ.get("QWENCLI_MODEL")
        try:
            os.environ["QWENCLI_MODEL"] = "Qwen/Qwen3-4B"
            cfg = load_config()
            self.assertEqual(cfg.model, "Qwen/Qwen3-4B")
        finally:
            if old is None:
                os.environ.pop("QWENCLI_MODEL", None)
            else:
                os.environ["QWENCLI_MODEL"] = old


class TestHuggingFaceBackend(unittest.TestCase):
    def test_any_qwen_repo_validation_and_fallback(self) -> None:
        self.assertGreaterEqual(len(FALLBACK_QWEN_MODELS), 4)
        for item in FALLBACK_QWEN_MODELS:
            self.assertTrue(is_valid_qwen_hf_repo(item["id"]))

        # Community / third-party repos containing 'qwen' are accepted
        self.assertTrue(is_valid_qwen_hf_repo("deepseek-ai/DeepSeek-R1-Distill-Qwen-7B"))
        self.assertTrue(is_valid_qwen_hf_repo("unsloth/Qwen2.5-Coder-3B-Instruct"))
        self.assertTrue(is_valid_qwen_hf_repo("nvmook/my-qwen-finetune"))
        # Non-qwen repos are rejected
        self.assertFalse(is_valid_qwen_hf_repo("meta-llama/Llama-3-8B"))
        self.assertFalse(is_valid_qwen_hf_repo("just-a-word"))

    def test_parse_tool_calls(self) -> None:
        # 1) <tool_call> tag
        raw = (
            "Checking files...\n"
            '<tool_call>{"name": "list_directory", "arguments": {"path": "."}}</tool_call>'
        )
        cleaned, calls = parse_tool_calls(raw)
        self.assertEqual(cleaned, "Checking files...")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].name, "list_directory")
        self.assertEqual(calls[0].arguments, {"path": "."})

        # 2) Fenced ```json ... ``` block (common on 1.5B/3B Qwen models)
        fenced = (
            '```json\n'
            '{\n  "name": "write_file",\n  "arguments": {\n    "path": "test.md",\n    "content": "h"\n  }\n}\n'
            '```'
        )
        cleaned2, calls2 = parse_tool_calls(fenced)
        self.assertEqual(cleaned2, "")
        self.assertEqual(len(calls2), 1)
        self.assertEqual(calls2[0].name, "write_file")
        self.assertEqual(calls2[0].arguments, {"path": "test.md", "content": "h"})

        # 3) Bare JSON object with nested braces inside content
        bare = '{"name": "write_file", "arguments": {"path": "cfg.json", "content": "{\\"k\\": 1}"}}'
        cleaned3, calls3 = parse_tool_calls(bare)
        self.assertEqual(cleaned3, "")
        self.assertEqual(len(calls3), 1)
        self.assertEqual(calls3[0].arguments["content"], '{"k": 1}')

    def test_local_path_and_localhost_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(is_local_path_model(tmp))
        self.assertFalse(is_local_path_model("Qwen/Qwen2.5-Coder-3B-Instruct"))
        self.assertTrue(is_localhost_url("http://localhost:11434"))
        self.assertEqual(
            normalize_chat_endpoint("http://localhost:11434"),
            "http://localhost:11434/v1/chat/completions",
        )
        self.assertEqual(
            normalize_chat_endpoint("http://127.0.0.1:1234/v1"),
            "http://127.0.0.1:1234/v1/chat/completions",
        )

    def test_incomplete_vs_complete_hf_cache_detection(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1) Interrupted download: has .incomplete blob and no weights
            inc_repo = root / "models--Qwen--Qwen3-8B"
            (inc_repo / "blobs").mkdir(parents=True)
            (inc_repo / "blobs" / "abc.incomplete").write_bytes(b"part")
            (inc_repo / "snapshots" / "s1").mkdir(parents=True)
            (inc_repo / "snapshots" / "s1" / "config.json").write_text("{}")

            # 2) Complete sharded community Qwen download (non-Qwen org!)
            ok_repo = root / "models--deepseek-ai--DeepSeek-R1-Distill-Qwen-7B"
            snap = ok_repo / "snapshots" / "s2"
            snap.mkdir(parents=True)
            (snap / "config.json").write_text("{}")
            (snap / "model.safetensors.index.json").write_text(
                json.dumps(
                    {
                        "weight_map": {
                            "layer.0": "model-00001-of-00002.safetensors",
                            "layer.1": "model-00002-of-00002.safetensors",
                        }
                    }
                )
            )
            (snap / "model-00001-of-00002.safetensors").write_bytes(b"w1")
            (snap / "model-00002-of-00002.safetensors").write_bytes(b"w2")

            self.assertFalse(is_hf_repo_cached("Qwen/Qwen3-8B", tmp))
            self.assertTrue(
                is_hf_repo_cached("deepseek-ai/DeepSeek-R1-Distill-Qwen-7B", tmp)
            )
            self.assertEqual(
                list_cached_qwen_models(tmp),
                ["deepseek-ai/DeepSeek-R1-Distill-Qwen-7B"],
            )
            self.assertEqual(
                list_incomplete_qwen_models(tmp),
                ["Qwen/Qwen3-8B"],
            )


class TestTools(unittest.TestCase):
    def test_schema_count(self) -> None:
        names = {t["function"]["name"] for t in TOOL_SCHEMAS}
        self.assertEqual(
            names,
            {
                "run_command",
                "read_file",
                "write_file",
                "edit_file",
                "delete_file",
                "search_content",
                "list_directory",
            },
        )

    def test_write_read_edit_search_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fpath = Path(tmp) / "sample.py"
            res = tool_write_file(str(fpath), "def hello():\n    return 'hi'\n")
            self.assertTrue(res.startswith("OK:"))

            content = tool_read_file(str(fpath))
            self.assertIn("def hello():", content)

            edited = tool_edit_file(str(fpath), "'hi'", "'hello'")
            self.assertIn("replaced 1", edited)

            found = tool_search_content("hello", directory=tmp, extensions=".py")
            self.assertIn("sample.py", found)

            listing = tool_list_directory(tmp)
            self.assertIn("sample.py", listing)

    def test_unknown_tool(self) -> None:
        self.assertIn("unknown tool", execute_tool("nope", {}))

    def test_delete_file_and_git_protection(self) -> None:
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                # Without .git, wildcard bulk-clear is refused
                (Path(tmp) / "old.txt").write_text("bye", encoding="utf-8")
                self.assertIn("without .git", tool_delete_file("."))

                # With .git, wildcard/dot clears all repo files while keeping .git intact
                (Path(tmp) / ".git").mkdir()
                (Path(tmp) / "extra.html").write_text("<p>hi</p>", encoding="utf-8")
                self.assertIn("refusing to delete .git", tool_delete_file(".git"))
                res_all = tool_delete_file(".")
                self.assertTrue(res_all.startswith("OK:"))
                self.assertFalse((Path(tmp) / "old.txt").exists())
                self.assertFalse((Path(tmp) / "extra.html").exists())
                self.assertTrue((Path(tmp) / ".git").is_dir())
            finally:
                os.chdir(old_cwd)
        self.assertTrue(
            requires_write_action(
                "проанализировать код из репозитория удалить все файлы и написать калькулятор на html+javascript"
            )
        )
        self.assertIn("РУССКОМ", _language_rule("удали все файлы"))
        self.assertEqual(_language_rule("delete all files"), "")


class TestUI(unittest.TestCase):
    def test_header_contains_expected_info(self) -> None:
        plain = _strip_ansi(
            render_header(model="Qwen/Qwen2.5-Coder-3B-Instruct", cwd="C:\\work")
        )
        self.assertIn("QwenCLI", plain)
        self.assertIn("Qwen/Qwen2.5-Coder-3B-Instruct", plain)
        self.assertIn("Hugging Face Direct", plain)
        self.assertIn("C:\\work", plain)
        self.assertIn("/changelog", plain)
        self.assertIn("/help", plain)

    def test_status_bar_offline_and_ready(self) -> None:
        offline = _strip_ansi(
            render_status_bar("strict", False, "Not downloaded · run /model", width=80)
        )
        self.assertIn("strict mode on", offline)
        self.assertIn("shift+tab to cycle", offline)
        self.assertIn("Not downloaded · run /model", offline)

        online = _strip_ansi(render_status_bar("turbo", True, "HF cuda", width=80))
        self.assertIn("turbo mode on", online)
        self.assertIn("HF cuda", online)

    def test_spinner_frames_and_shimmer_gradient(self) -> None:
        # Ensure U+2733 (green emoji on Windows) is NOT used and palette is purple
        self.assertNotIn("✳", SPINNER_FRAMES)
        self.assertEqual(FG_CORAL, FG_PURPLE)
        self.assertGreater(SHIMMER_BASE_RGB[2], SHIMMER_BASE_RGB[0])  # blue > red => purple!
        for ch in ("·", "✢", "✶", "∗", "✻", "✽"):
            self.assertIn(ch, SPINNER_FRAMES)
        self.assertGreaterEqual(len(THINKING_VERBS), 20)

        self.assertFalse(should_include_tools("привет"))
        self.assertTrue(should_include_tools("прочитай main.py"))

        frame0 = render_shimmer_text("Thinking…", phase=0.0)
        frame5 = render_shimmer_text("Thinking…", phase=5.0)
        self.assertEqual(_strip_ansi(frame0), "Thinking…")
        self.assertNotEqual(frame0, frame5)
        self.assertIn("\x1b[38;2;", frame0)

        spinner = ThinkingSpinner(verb="Combobulating", enabled=False)
        rendered = _strip_ansi(spinner.render_frame(tick=10, elapsed=3.2))
        self.assertIn("Combobulating…", rendered)
        self.assertIn("(3s)", rendered)
        self.assertEqual(_strip_ansi(spinner.render_summary(25.1)), "✻ Thought for 25s")

        self.assertEqual(classify_task_activity("привет"), "")
        self.assertEqual(classify_task_activity("почини баг в main.py"), "Debugging")
        busy = _strip_ansi(
            ThinkingSpinner(verb="Baking", activity="Debugging", enabled=False).render_frame(2)
        )
        self.assertIn("Baking · Debugging…", busy)

    def test_rule_line_width(self) -> None:
        self.assertEqual(len(_strip_ansi(rule_line(50))), 50)
        self.assertLess(safe_width(80), term_width(80))

    def test_fast_hf_deps_check_does_not_import_torch(self) -> None:
        import sys

        had_torch = "torch" in sys.modules
        ok, missing = hf_dependencies_available()
        self.assertIsInstance(ok, bool)
        self.assertIsInstance(missing, list)
        if not had_torch:
            self.assertNotIn("torch", sys.modules)

    def test_wrap_and_clip_hide_overflow_without_scrolling(self) -> None:
        colored = f"{FG_CORAL}abcdefghijklmno{RESET}"
        chunks = wrap_ansi_line(colored, 10)
        self.assertEqual([_strip_ansi(c) for c in chunks], ["abcdefghij", "klmno"])

        many = [f"msg {i}" for i in range(20)]
        visible = clip_visible_lines(many, max_width=40, max_rows=5)
        self.assertEqual(visible, ["msg 15", "msg 16", "msg 17", "msg 18", "msg 19"])

    def test_chat_screen_streaming_and_transient(self) -> None:
        scr = ChatScreen()
        scr.append("> привет")
        scr.set_transient("* Baking...")
        self.assertEqual(scr.transient_line, "* Baking...")
        scr.set_transient("")
        scr.start_stream("● ")
        scr.append_stream("Привет")
        scr.append_stream("!\nЧем помочь?")
        scr.finish_stream()
        plain_lines = [_strip_ansi(l) for l in scr.lines]
        self.assertIn("● Привет!", plain_lines)
        self.assertIn("  Чем помочь?", plain_lines)
        self.assertIsNone(scr.streaming_line)

    def test_markdown_code_blocks_and_inline_wrappers(self) -> None:
        md = (
            "Вот **готовый** файл `calc.py`:\n"
            "```python\n"
            "def add(a, b):\n"
            "    return a + b  # sum\n"
            "```\n"
            "Готово!"
        )
        rendered = format_markdown_block(md, in_progress=False, bullet_prefix="● ")
        plain = "\n".join(_strip_ansi(line) for line in rendered)
        # Raw ``` wrappers and `backticks` / **asterisks** must NOT appear in rendered output!
        self.assertNotIn("```", plain)
        self.assertNotIn("**", plain)
        self.assertNotIn("`calc.py`", plain)
        self.assertIn("Вот готовый файл calc.py:", plain)
        self.assertIn("╭─ python", plain)
        self.assertIn("│ def add(a, b):", plain)
        self.assertIn("╰────────────────────", plain)
        self.assertIn("Готово!", plain)

    def test_win_key_classifier_shift_tab_vs_tab(self) -> None:
        # VK_TAB (0x09) + SHIFT_PRESSED (0x0010) => shift_tab
        self.assertEqual(_classify_win_key(0x09, 0x0010, "\t"), ("shift_tab", ""))
        # VK_TAB (0x09) without Shift => tab
        self.assertEqual(_classify_win_key(0x09, 0x0000, "\t"), ("tab", ""))
        # Arrow keys & Cyrillic input
        self.assertEqual(_classify_win_key(0x26, 0, ""), ("up", ""))
        self.assertEqual(_classify_win_key(0x28, 0, ""), ("down", ""))
        self.assertEqual(_classify_win_key(0x41, 0, "п"), ("char", "п"))

    def test_command_picker_filter_and_render(self) -> None:
        cmds = [
            ("/changelog", "View release notes"),
            ("/clear", "Clear context"),
            ("/mode", "Switch mode"),
            ("/model", "Select and download model"),
        ]
        filtered = filter_commands("/m", cmds)
        self.assertEqual([c for c, _ in filtered], ["/mode", "/model"])
        self.assertEqual(filter_commands("hello", cmds), [])
        self.assertEqual(filter_commands("/model qwen", cmds), [])

        menu_lines = render_command_menu(cmds, selected_idx=1, max_visible=2, width=60)
        plain = [_strip_ansi(line) for line in menu_lines]
        self.assertTrue(plain[1].startswith("> /clear"))
        self.assertIn("↓ 2 more", plain[-1])


class TestAgentCommands(unittest.TestCase):
    def test_mode_cycle_and_commands(self) -> None:
        agent = QwenAgent(Config(mode="strict"))
        self.assertEqual(agent.cycle_mode(), "request")
        self.assertEqual(agent.cycle_mode(), "turbo")
        self.assertEqual(agent.cycle_mode(), "strict")
        self.assertTrue(agent.handle_command("/mode turbo"))
        self.assertEqual(agent.config.mode, "turbo")
        self.assertFalse(agent.handle_command("/exit"))

    def test_turbo_auto_pushes_while_strict_does_not(self) -> None:
        import subprocess

        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                bare = Path(tmp) / "remote.git"
                work = Path(tmp) / "work"
                work.mkdir()
                subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
                subprocess.run(["git", "init"], cwd=work, check=True, capture_output=True)
                subprocess.run(
                    ["git", "remote", "add", "origin", str(bare)],
                    cwd=work,
                    check=True,
                    capture_output=True,
                )
                os.chdir(work)
                (work / "a.txt").write_text("1", encoding="utf-8")

                # strict mode: never auto-pushes after work
                strict_agent = QwenAgent(Config(mode="strict"))
                strict_agent._maybe_post_turn_push()
                res_strict = subprocess.run(
                    ["git", "rev-parse", "--verify", "HEAD"],
                    cwd=work,
                    capture_output=True,
                )
                self.assertNotEqual(res_strict.returncode, 0)

                # turbo mode: AI invents commit message (never copies raw user prompt!) and pushes
                turbo_agent = QwenAgent(Config(mode="turbo"))
                turbo_agent._generate_commit_message = lambda: "Add initial a.txt configuration file"  # type: ignore[method-assign]
                turbo_agent._maybe_post_turn_push()
                res_turbo = subprocess.run(
                    ["git", "log", "-n", "1", "--pretty=format:%an:%s"],
                    cwd=bare,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    res_turbo.stdout.strip(),
                    "QwenCLI:Add initial a.txt configuration file",
                )
            finally:
                os.chdir(old_cwd)


class TestGitHub(unittest.TestCase):
    def test_normalize_repo_url(self) -> None:
        self.assertEqual(
            normalize_repo_url("nvmook/QwenCLI"),
            "https://github.com/nvmook/QwenCLI.git",
        )
        self.assertEqual(
            normalize_repo_url("https://github.com/nvmook/testeqwen"),
            "https://github.com/nvmook/testeqwen.git",
        )
        self.assertEqual(extract_repo_name("https://github.com/nvmook/testeqwen"), "testeqwen")

    def test_format_author_defaults_to_qwencli(self) -> None:
        self.assertEqual(
            format_author(), "QwenCLI <qwencli@users.noreply.github.com>"
        )

    def test_ai_commit_message_sanitizer_and_fallback(self) -> None:
        raw = "<think>Let me inspect the diff...</think>\n```text\nCommit message: \"Add user authentication middleware\"\n```"
        self.assertEqual(
            clean_generated_commit_message(raw),
            "Add user authentication middleware",
        )
        self.assertEqual(
            clean_generated_commit_message("", fallback="Add test.md"),
            "Add test.md",
        )
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            import subprocess

            subprocess.run(["git", "init"], cwd=work, check=True, capture_output=True)
            (work / "test.md").write_text("hello", encoding="utf-8")
            self.assertEqual(build_fallback_commit_message(work), "Add test.md")

    def test_commit_works_without_global_git_identity(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "remote.git"
            work = Path(tmp) / "work"
            work.mkdir()
            subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
            subprocess.run(["git", "init"], cwd=work, check=True, capture_output=True)
            subprocess.run(
                ["git", "remote", "add", "origin", str(bare)],
                cwd=work,
                check=True,
                capture_output=True,
            )
            (work / "test.md").write_text("Test.\nLine 2\n", encoding="utf-8")
            ok, msg, stats = commit_and_push_as_author(
                "add test.md",
                author_name="QwenCLI",
                author_email="123+qwencli[bot]@users.noreply.github.com",
                cwd=work,
            )
            self.assertTrue(ok, msg)
            self.assertEqual(stats.files_changed, 1)
            self.assertEqual(stats.insertions, 2)
            self.assertEqual(stats.deletions, 0)

            push_ui = format_ai_push_message(
                stats.files_changed, stats.insertions, stats.deletions, "создай файл"
            )
            self.assertIn(FG_GREEN + "+2", push_ui)
            self.assertIn(FG_RED + "-0", push_ui)
            self.assertEqual(
                _strip_ansi(push_ui),
                "● Запушил изменения 1 file changed +2 -0",
            )
            parsed = parse_numstat("84\t5\tindex.html\n0\t12\told.py\n")
            self.assertEqual((parsed.files_changed, parsed.insertions, parsed.deletions), (2, 84, 17))
            log = subprocess.run(
                ["git", "log", "-n", "1", "--pretty=format:%an <%ae> | %cn <%ce>"],
                cwd=work,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            self.assertEqual(
                log,
                "QwenCLI <123+qwencli[bot]@users.noreply.github.com> | QwenCLI <123+qwencli[bot]@users.noreply.github.com>",
            )


class TestInstaller(unittest.TestCase):
    def test_parse_nvidia_smi_output(self) -> None:
        gpu = parse_nvidia_smi_output("NVIDIA GeForce RTX 4060, 560.94, 8188 MiB\n")
        self.assertTrue(gpu.has_nvidia)
        self.assertEqual(gpu.name, "NVIDIA GeForce RTX 4060")
        self.assertEqual(gpu.driver_version, "560.94")
        self.assertEqual(gpu.vram_mb, 8188)
        self.assertIn("RTX 4060", gpu.summary)

        empty = parse_nvidia_smi_output("")
        self.assertFalse(empty.has_nvidia)
        self.assertIn("CPU mode", empty.summary)

    def test_build_install_commands_cuda_vs_cpu(self) -> None:
        cuda_cmds = build_install_commands(GpuInfo(has_nvidia=True, name="RTX 5050"))
        self.assertTrue(any("cu128" in " ".join(c) for c in cuda_cmds))
        self.assertTrue(any("transformers" in " ".join(c) for c in cuda_cmds))

        cpu_cmds = build_install_commands(GpuInfo(has_nvidia=False))
        self.assertFalse(any("cu128" in " ".join(c) for c in cpu_cmds))
        self.assertTrue(any("transformers" in " ".join(c) for c in cpu_cmds))


if __name__ == "__main__":
    unittest.main()
