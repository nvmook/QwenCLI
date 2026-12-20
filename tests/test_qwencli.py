"""Unit tests for QwenCLI."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from qwencli.agent import QwenAgent
from qwencli.config import Config, load_config
from qwencli.github import format_author, normalize_repo_url
from qwencli.tools import (
    TOOL_SCHEMAS,
    execute_tool,
    tool_edit_file,
    tool_list_directory,
    tool_read_file,
    tool_search_content,
    tool_write_file,
)
from qwencli.ui import (
    ANSI_RE,
    render_header,
    render_status_bar,
    rule_line,
)


def _strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


class TestConfig(unittest.TestCase):
    def test_defaults_and_urls(self) -> None:
        cfg = Config()
        self.assertEqual(cfg.base_url, "http://localhost:11434")
        self.assertEqual(cfg.models_url, "http://localhost:11434/v1/models")

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "appsettings.json"
            cfg = Config(
                endpoint="http://127.0.0.1:1234/v1/chat/completions",
                model="qwen2.5-coder:7b",
                mode="ask",
            )
            cfg.save(path)
            loaded = load_config(path)
            self.assertEqual(loaded.endpoint, cfg.endpoint)
            self.assertEqual(loaded.model, cfg.model)
            self.assertEqual(loaded.mode, "ask")

    def test_env_override(self) -> None:
        old = os.environ.get("QWENCLI_MODEL")
        try:
            os.environ["QWENCLI_MODEL"] = "qwen3:8b"
            cfg = load_config()
            self.assertEqual(cfg.model, "qwen3:8b")
        finally:
            if old is None:
                os.environ.pop("QWENCLI_MODEL", None)
            else:
                os.environ["QWENCLI_MODEL"] = old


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


class TestUI(unittest.TestCase):
    def test_header_contains_expected_info(self) -> None:
        plain = _strip_ansi(render_header(model="qwen2.5-coder:latest", cwd="C:\\work"))
        self.assertIn("QwenCLI", plain)
        self.assertIn("qwen2.5-coder:latest", plain)
        self.assertIn("C:\\work", plain)
        self.assertIn("/changelog", plain)
        self.assertIn("/help", plain)

    def test_status_bar_offline_and_connected(self) -> None:
        offline = _strip_ansi(render_status_bar("auto", False, "localhost:11434", width=80))
        self.assertIn("auto mode on", offline)
        self.assertIn("shift+tab to cycle", offline)
        self.assertIn("Offline · run /model", offline)

        online = _strip_ansi(render_status_bar("plan", True, "localhost:11434", width=80))
        self.assertIn("plan mode on", online)
        self.assertIn("Connected · localhost:11434", online)

    def test_rule_line_width(self) -> None:
        self.assertEqual(len(_strip_ansi(rule_line(50))), 50)


class TestAgentCommands(unittest.TestCase):
    def test_mode_cycle_and_commands(self) -> None:
        agent = QwenAgent(Config(mode="auto"))
        self.assertEqual(agent.cycle_mode(), "ask")
        self.assertEqual(agent.cycle_mode(), "plan")
        self.assertEqual(agent.cycle_mode(), "auto")
        self.assertTrue(agent.handle_command("/mode plan"))
        self.assertEqual(agent.config.mode, "plan")
        self.assertFalse(agent.handle_command("/exit"))


class TestGitHub(unittest.TestCase):
    def test_normalize_repo_url(self) -> None:
        self.assertEqual(
            normalize_repo_url("nvmook/QwenCLI"),
            "https://github.com/nvmook/QwenCLI.git",
        )
        self.assertEqual(
            normalize_repo_url("https://github.com/nvmook/QwenCLI.git"),
            "https://github.com/nvmook/QwenCLI.git",
        )

    def test_format_author_defaults_to_claude(self) -> None:
        self.assertEqual(format_author(), "Claude <noreply@anthropic.com>")


if __name__ == "__main__":
    unittest.main()
