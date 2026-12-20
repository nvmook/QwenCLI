"""GitHub repository connection and git commit/push helpers."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Tuple

DEFAULT_COMMIT_AUTHOR_NAME = "Claude"
DEFAULT_COMMIT_AUTHOR_EMAIL = "noreply@anthropic.com"


def _run_git(args: list[str], cwd: Path | None = None, timeout: int = 30) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd or Path.cwd()),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        out = (proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip()
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        return 1, f"git {' '.join(args)} timed out after {timeout}s."
    except OSError as exc:
        return 1, f"git error: {exc}"


def normalize_repo_url(repo: str) -> str:
    """Convert 'owner/repo' shorthand or URL into an HTTPS git URL."""
    value = repo.strip()
    if value.startswith(("https://", "http://", "git@")):
        return value
    if "/" in value:
        slug = value.removesuffix(".git").strip("/")
        return f"https://github.com/{slug}.git"
    return value


def is_git_repo(cwd: Path | None = None) -> bool:
    code, _ = _run_git(["rev-parse", "--is-inside-work-tree"], cwd=cwd)
    return code == 0


def current_remote(cwd: Path | None = None) -> str:
    code, out = _run_git(["remote", "get-url", "origin"], cwd=cwd)
    return out if code == 0 else ""


def connect_github_repo(repo: str, cwd: Path | None = None) -> Tuple[bool, str]:
    """Initialize git (if needed) and connect `origin` to the given GitHub repo."""
    work = cwd or Path.cwd()
    url = normalize_repo_url(repo)
    if not url:
        return False, "Empty repository URL or owner/repo."

    if not is_git_repo(work):
        code, out = _run_git(["init"], cwd=work)
        if code != 0:
            return False, f"Failed to run git init: {out}"

    existing = current_remote(work)
    if existing:
        code, out = _run_git(["remote", "set-url", "origin", url], cwd=work)
    else:
        code, out = _run_git(["remote", "add", "origin", url], cwd=work)

    if code != 0:
        return False, f"Failed to configure remote 'origin': {out}"

    return True, f"Connected origin -> {url}"


def format_author(
    name: str = DEFAULT_COMMIT_AUTHOR_NAME,
    email: str = DEFAULT_COMMIT_AUTHOR_EMAIL,
) -> str:
    return f"{name} <{email}>"


def commit_and_push_as_author(
    message: str,
    author_name: str = DEFAULT_COMMIT_AUTHOR_NAME,
    author_email: str = DEFAULT_COMMIT_AUTHOR_EMAIL,
    remote: str = "origin",
    branch: str = "HEAD",
    cwd: Path | None = None,
) -> Tuple[bool, str]:
    """Stage all changes, commit with the configured author, and push to GitHub."""
    work = cwd or Path.cwd()
    if not is_git_repo(work):
        return False, "Current directory is not a git repository. Use /github <owner/repo> first."

    code, out = _run_git(["add", "-A"], cwd=work)
    if code != 0:
        return False, f"git add failed: {out}"

    status_code, status_out = _run_git(["status", "--porcelain"], cwd=work)
    if status_code == 0 and not status_out.strip():
        return False, "No changes to commit."

    author = format_author(author_name, author_email)
    commit_msg = message.strip() or "Update via QwenCLI"
    code, out = _run_git(
        ["commit", f"--author={author}", "-m", commit_msg],
        cwd=work,
    )
    if code != 0:
        return False, f"git commit failed: {out}"

    push_code, push_out = _run_git(["push", remote, branch], cwd=work, timeout=60)
    if push_code != 0:
        hint = ""
        if shutil.which("gh"):
            hint = " (check `gh auth status`)"
        return False, f"Committed as {author}, but push failed: {push_out}{hint}"

    return True, f"Committed as {author} and pushed to {remote}/{branch}.\n{out}"
