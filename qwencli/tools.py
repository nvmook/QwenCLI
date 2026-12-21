"""Local tool implementations and OpenAI function-calling schemas."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

SKIP_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "bin",
    "obj",
    "dist",
    "build",
    ".next",
}

READ_ONLY_TOOLS = {"read_file", "list_directory", "search_content"}
WRITE_TOOLS = {"write_file", "edit_file", "delete_file", "run_command"}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Execute a shell command in the current workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The command line string to execute.",
                    }
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a text file (supports optional line range).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to read."},
                    "start_line": {
                        "type": "integer",
                        "description": "1-based start line (optional).",
                    },
                    "end_line": {
                        "type": "integer",
                        "description": "1-based inclusive end line (optional).",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a text file with the given content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Target file path."},
                    "content": {"type": "string", "description": "Full file contents."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace an exact text snippet inside an existing file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to modify."},
                    "old_content": {
                        "type": "string",
                        "description": "Exact existing text to replace.",
                    },
                    "new_content": {
                        "type": "string",
                        "description": "Replacement text.",
                    },
                },
                "required": ["path", "old_content", "new_content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file or directory inside the workspace (pass '*' or '.' to delete all files in the git repo while keeping .git).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path of the file/folder to delete, or '*' to clear all repo files except .git.",
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_content",
            "description": "Search for a keyword or phrase across files in a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keyword to search for."},
                    "directory": {
                        "type": "string",
                        "description": "Root directory (defaults to current directory).",
                    },
                    "extensions": {
                        "type": "string",
                        "description": "Comma-separated extensions filter, e.g. '.py,.cs,.js'.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files and folders inside a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory path (defaults to current directory).",
                    }
                },
            },
        },
    },
]


def _resolve(path_str: str | None) -> Path:
    base = Path.cwd()
    if not path_str:
        return base
    p = Path(path_str)
    return p if p.is_absolute() else (base / p).resolve()


def _read_text_auto(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "gbk", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def tool_run_command(command: str, timeout: int = 60) -> str:
    if not command or not command.strip():
        return "Error: empty command."
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=str(Path.cwd()),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        parts: list[str] = []
        if completed.stdout:
            parts.append(completed.stdout.rstrip())
        if completed.stderr:
            parts.append(f"[stderr]\n{completed.stderr.rstrip()}")
        parts.append(f"[exit code: {completed.returncode}]")
        return "\n".join(parts)
    except subprocess.TimeoutExpired:
        return f"Error: command timed out after {timeout}s."
    except OSError as exc:
        return f"Error executing command: {exc}"


def tool_read_file(
    path: str,
    start_line: int | None = None,
    end_line: int | None = None,
    max_bytes: int = 120_000,
) -> str:
    target = _resolve(path)
    if not target.is_file():
        return f"Error: file not found: {target}"
    try:
        text = _read_text_auto(target)
    except OSError as exc:
        return f"Error reading file: {exc}"

    lines = text.splitlines()
    start = max(1, int(start_line)) if start_line else 1
    end = min(len(lines), int(end_line)) if end_line else len(lines)
    if start > len(lines) and lines:
        return f"Error: start_line {start} exceeds file length ({len(lines)} lines)."

    selected = [f"{i:>4} | {lines[i - 1]}" for i in range(start, end + 1)]
    output = "\n".join(selected)
    if len(output.encode("utf-8")) > max_bytes:
        truncated = output.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")
        return truncated + "\n... [truncated]"
    return output or "(empty file)"


def tool_write_file(path: str, content: str) -> str:
    target = _resolve(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"OK: wrote {len(content)} chars to {target}"
    except OSError as exc:
        return f"Error writing file: {exc}"


def tool_delete_file(path: str) -> str:
    import shutil

    raw = (path or "").strip()
    if not raw:
        return "Error: empty path."
    base = Path.cwd().resolve()

    # Wildcard / root clear ("*", ".", "./*"): safely delete all non-.git items inside a git repo
    if raw in ("*", ".", "./*", ".\\*"):
        if base == Path.home().resolve():
            return "Error: refusing to clear user home directory."
        if not (base / ".git").is_dir():
            return "Error: refusing to bulk-clear a directory without .git; delete specific files instead."
        if (base / "qwencli" / "__init__.py").is_file():
            return "Error: refusing to bulk-clear QwenCLI's own installation directory."
        removed: list[str] = []
        for entry in sorted(base.iterdir()):
            if entry.name == ".git":
                continue
            try:
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
                removed.append(entry.name)
            except OSError as exc:
                return f"Error deleting {entry.name}: {exc}"
        if not removed:
            return "OK: repository is already empty (kept .git)."
        return f"OK: deleted {len(removed)} item(s) in repository (kept .git): {', '.join(removed)}"

    target = _resolve(raw).resolve()

    if target.name == ".git" or ".git" in target.parts:
        return "Error: refusing to delete .git repository metadata."
    try:
        target.relative_to(base)
    except ValueError:
        return f"Error: refusing to delete path outside current workspace ({base}): {target}"

    if not target.exists():
        return f"Error: path not found: {target}"
    try:
        if target.is_dir():
            shutil.rmtree(target)
            return f"OK: deleted directory {target}"
        target.unlink()
        return f"OK: deleted file {target}"
    except OSError as exc:
        return f"Error deleting {target}: {exc}"


def tool_edit_file(path: str, old_content: str, new_content: str) -> str:
    target = _resolve(path)
    if not target.is_file():
        return f"Error: file not found: {target}"
    try:
        original = _read_text_auto(target)
    except OSError as exc:
        return f"Error reading file: {exc}"

    count = original.count(old_content)
    if count == 0:
        return f"Error: old_content not found in {target}"
    updated = original.replace(old_content, new_content)
    try:
        target.write_text(updated, encoding="utf-8")
    except OSError as exc:
        return f"Error saving file: {exc}"
    return f"OK: replaced {count} occurrence(s) in {target}"


def tool_search_content(
    query: str,
    directory: str | None = None,
    extensions: str | None = None,
    max_matches: int = 100,
) -> str:
    if not query:
        return "Error: empty search query."
    root = _resolve(directory)
    if not root.is_dir():
        return f"Error: directory not found: {root}"

    ext_filter: set[str] | None = None
    if extensions:
        ext_filter = {
            e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}"
            for e in extensions.split(",")
            if e.strip()
        }

    q_lower = query.lower()
    matches: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if ext_filter and fpath.suffix.lower() not in ext_filter:
                continue
            try:
                if fpath.stat().st_size > 2_000_000:
                    continue
                content = _read_text_auto(fpath)
            except OSError:
                continue
            for idx, line in enumerate(content.splitlines(), start=1):
                if q_lower in line.lower():
                    rel = fpath.relative_to(root)
                    matches.append(f"{rel}:{idx}: {line.strip()[:160]}")
                    if len(matches) >= max_matches:
                        matches.append("... [match limit reached]")
                        return "\n".join(matches)

    return "\n".join(matches) if matches else f"No matches found for '{query}'."


def tool_list_directory(path: str | None = None) -> str:
    target = _resolve(path)
    if not target.is_dir():
        return f"Error: directory not found: {target}"
    try:
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError as exc:
        return f"Error listing directory: {exc}"

    lines = []
    for entry in entries[:200]:
        suffix = "/" if entry.is_dir() else ""
        lines.append(f"{entry.name}{suffix}")
    if len(entries) > 200:
        lines.append(f"... ({len(entries) - 200} more entries)")
    return "\n".join(lines) if lines else "(empty directory)"


def execute_tool(name: str, arguments: dict[str, Any], max_file_bytes: int = 120_000) -> str:
    """Dispatch a tool call by name."""
    if name == "run_command":
        return tool_run_command(str(arguments.get("command", "")))
    if name == "read_file":
        return tool_read_file(
            path=str(arguments.get("path", "")),
            start_line=arguments.get("start_line"),
            end_line=arguments.get("end_line"),
            max_bytes=max_file_bytes,
        )
    if name == "write_file":
        return tool_write_file(
            path=str(arguments.get("path", "")),
            content=str(arguments.get("content", "")),
        )
    if name == "edit_file":
        return tool_edit_file(
            path=str(arguments.get("path", "")),
            old_content=str(arguments.get("old_content", "")),
            new_content=str(arguments.get("new_content", "")),
        )
    if name == "delete_file":
        return tool_delete_file(path=str(arguments.get("path", "")))
    if name == "search_content":
        return tool_search_content(
            query=str(arguments.get("query", "")),
            directory=arguments.get("directory"),
            extensions=arguments.get("extensions"),
        )
    if name == "list_directory":
        return tool_list_directory(arguments.get("path"))
    return f"Error: unknown tool '{name}'."
