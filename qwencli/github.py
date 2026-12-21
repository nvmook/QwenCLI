"""GitHub repository connection and git commit/push helpers."""

from __future__ import annotations

import html
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Tuple

DEFAULT_COMMIT_AUTHOR_NAME = "QwenCLI"
DEFAULT_COMMIT_AUTHOR_EMAIL = "qwencli@users.noreply.github.com"

_RESOLVED_IDENTITY_CACHE: dict[str, tuple[str, str]] = {}


def _run_git(args: list[str], cwd: Path | None = None, timeout: int = 60) -> Tuple[int, str]:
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
    """Convert 'owner/repo' shorthand or URL into an HTTPS git URL ending with .git."""
    value = repo.strip().rstrip("/")
    if not value:
        return ""
    if value.startswith(("https://", "http://")):
        return value if value.endswith(".git") else f"{value}.git"
    if value.startswith("git@"):
        return value
    if "/" in value:
        slug = value.removesuffix(".git").strip("/")
        return f"https://github.com/{slug}.git"
    return value


def extract_repo_name(repo: str) -> str:
    """Extract the repository folder name from a URL or 'owner/repo'."""
    clean = repo.strip().rstrip("/").removesuffix(".git")
    if "/" in clean:
        return clean.split("/")[-1].strip()
    if ":" in clean:
        return clean.split(":")[-1].strip()
    return clean


def is_git_repo(cwd: Path | None = None) -> bool:
    code, _ = _run_git(["rev-parse", "--is-inside-work-tree"], cwd=cwd)
    return code == 0


def current_remote(cwd: Path | None = None) -> str:
    code, out = _run_git(["remote", "get-url", "origin"], cwd=cwd)
    return out if code == 0 else ""


def has_unpushed_worktree_changes(cwd: Path | None = None) -> bool:
    """Return True if cwd is a git repo with an 'origin' remote and uncommitted changes."""
    work = (cwd or Path.cwd()).resolve()
    if work == Path.home().resolve():
        return False
    if not is_git_repo(work) or not current_remote(work):
        return False
    code, out = _run_git(["status", "--porcelain"], cwd=work)
    return code == 0 and bool(out.strip())


def _urls_same_repo(a: str, b: str) -> bool:
    na = a.strip().rstrip("/").removesuffix(".git").lower()
    nb = b.strip().rstrip("/").removesuffix(".git").lower()
    return bool(na and nb and na == nb)


def connect_github_repo(
    repo: str,
    cwd: Path | None = None,
    chdir: bool = True,
) -> Tuple[bool, str]:
    """Safely clone or attach a GitHub repository and switch the active workspace to it.

    Never runs `git init` inside the user's home folder (`~`). If run from `~` or
    from a different repository, clones/opens `<base>/<repo_name>` and switches `cwd`.
    """
    work = (cwd or Path.cwd()).resolve()
    url = normalize_repo_url(repo)
    repo_name = extract_repo_name(repo)
    if not url or not repo_name:
        return False, "Empty repository URL or owner/repo."

    home = Path.home().resolve()
    in_git = is_git_repo(work)
    existing_remote = current_remote(work) if in_git else ""

    # Stay in current folder ONLY if it's a dedicated non-home folder matching this repo
    use_current = (
        work != home
        and (
            work.name.lower() == repo_name.lower()
            or (in_git and (not existing_remote or _urls_same_repo(existing_remote, url)))
        )
        # Do not hijack QwenCLI's own source directory for unrelated repos
        and not (
            (work / "qwencli" / "__init__.py").is_file()
            and repo_name.lower() != "qwencli"
        )
    )

    if use_current:
        if not in_git:
            code, out = _run_git(["init"], cwd=work)
            if code != 0:
                return False, f"Failed to run git init: {out}"
        if existing_remote:
            code, out = _run_git(["remote", "set-url", "origin", url], cwd=work)
        else:
            code, out = _run_git(["remote", "add", "origin", url], cwd=work)
        if code != 0:
            return False, f"Failed to configure remote 'origin': {out}"
        return True, f"Connected origin -> {url} (workspace: {work})"

    # Otherwise clone or reuse a dedicated subfolder for this repository
    base_dir = home if (work / "qwencli" / "__init__.py").is_file() else work
    target_dir = (base_dir / repo_name).resolve()

    if (target_dir / ".git").is_dir():
        code, out = _run_git(["remote", "set-url", "origin", url], cwd=target_dir)
        if code != 0:
            return False, f"Failed to update remote in {target_dir}: {out}"
        _run_git(["pull", "--ff-only"], cwd=target_dir)
    elif target_dir.exists() and any(target_dir.iterdir()):
        # Non-empty folder without .git: initialize inside that specific subfolder
        code, out = _run_git(["init"], cwd=target_dir)
        if code != 0:
            return False, f"Failed to init git in {target_dir}: {out}"
        _run_git(["remote", "add", "origin", url], cwd=target_dir)
    else:
        code, out = _run_git(["clone", url, str(target_dir)], cwd=base_dir, timeout=120)
        if code != 0:
            return False, f"git clone failed: {out}"

    if chdir:
        os.chdir(target_dir)

    return True, f"Connected {url} -> workspace switched to {target_dir}"


def format_author(
    name: str = DEFAULT_COMMIT_AUTHOR_NAME,
    email: str = DEFAULT_COMMIT_AUTHOR_EMAIL,
) -> str:
    return f"{name} <{email}>"


def resolve_github_identity(
    author_name: str = DEFAULT_COMMIT_AUTHOR_NAME,
    author_email: str = DEFAULT_COMMIT_AUTHOR_EMAIL,
    timeout: float = 2.0,
) -> tuple[str, str]:
    """Auto-resolve GitHub `<id>+<login>@users.noreply.github.com` for QwenCLI user/app if registered."""
    if author_email != DEFAULT_COMMIT_AUTHOR_EMAIL:
        return author_name, author_email

    cache_key = author_name.strip().lower()
    if cache_key in _RESOLVED_IDENTITY_CACHE:
        return _RESOLVED_IDENTITY_CACHE[cache_key]

    candidates = [f"{author_name.strip()}[bot]", author_name.strip()]
    for login in candidates:
        encoded = urllib.parse.quote(login, safe="")
        req = urllib.request.Request(
            f"https://api.github.com/users/{encoded}",
            headers={"User-Agent": "QwenCLI/1.5"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            uid = data.get("id")
            real_login = data.get("login")
            if uid and real_login:
                resolved = (str(real_login), f"{uid}+{real_login}@users.noreply.github.com")
                _RESOLVED_IDENTITY_CACHE[cache_key] = resolved
                return resolved
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            continue

    return author_name, author_email


def launch_github_bot_creator(app_name: str = "QwenCLI") -> tuple[bool, str]:
    """Open a 1-click local HTML page using GitHub's official App Manifest flow to create the QwenCLI profile."""
    manifest = json.dumps(
        {
            "name": app_name,
            "url": "https://github.com/nvmook/QwenCLI",
            "description": "QwenCLI — Local AI Coding Agent",
            "public": True,
            "default_permissions": {"contents": "write", "metadata": "read"},
        }
    )
    escaped_manifest = html.escape(manifest, quote=True)
    logo_hint = Path(__file__).resolve().parent.parent / "141221163.png"
    page = f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Create {html.escape(app_name)} GitHub Profile</title>
<style>
  body {{ background:#0d0d12; color:#f2f2f7; font-family:system-ui,sans-serif; display:flex; align-items:center; justify-content:center; height:100vh; margin:0; }}
  .card {{ background:#181624; border:1px solid #3a2d5c; border-radius:14px; padding:32px; max-width:480px; text-align:center; box-shadow:0 12px 40px rgba(0,0,0,.5); }}
  h2 {{ margin-top:0; color:#b894ff; }}
  p {{ color:#b0adc0; line-height:1.5; font-size:14px; }}
  code {{ background:#252038; padding:2px 6px; border-radius:5px; color:#e2d6ff; }}
  button {{ background:#9b6dff; color:#fff; border:none; border-radius:8px; padding:12px 24px; font-size:15px; font-weight:600; cursor:pointer; margin-top:12px; }}
  button:hover {{ background:#8452f5; }}
</style>
</head>
<body>
  <div class="card">
    <h2>Создание профиля {html.escape(app_name)} на GitHub</h2>
    <p>Нажми кнопку ниже — GitHub создаст официального бота <code>{html.escape(app_name.lower())}[bot]</code> для твоих коммитов.</p>
    <p>После создания загрузи на странице приложения аватарку Qwen:<br><code>{html.escape(str(logo_hint))}</code></p>
    <form action="https://github.com/settings/apps/new" method="post">
      <input type="hidden" name="manifest" value="{escaped_manifest}">
      <button type="submit">Создать профиль {html.escape(app_name)} в 1 клик</button>
    </form>
  </div>
</body>
</html>"""
    try:
        tmp = Path(tempfile.gettempdir()) / "qwencli_create_bot.html"
        tmp.write_text(page, encoding="utf-8")
        webbrowser.open(tmp.as_uri())
        return (
            True,
            f"Opened 1-click GitHub profile creator in browser. After creating, upload {logo_hint} as its avatar!",
        )
    except OSError as exc:
        return False, f"Failed to open browser helper: {exc}"


def commit_and_push_as_author(
    message: str,
    author_name: str = DEFAULT_COMMIT_AUTHOR_NAME,
    author_email: str = DEFAULT_COMMIT_AUTHOR_EMAIL,
    remote: str = "origin",
    branch: str = "HEAD",
    cwd: Path | None = None,
) -> Tuple[bool, str]:
    """Stage all changes, commit with the configured author, and push to GitHub."""
    work = (cwd or Path.cwd()).resolve()
    if work == Path.home().resolve():
        return False, "Refusing to run git add -A in home folder. Use /github <owner/repo> first."
    if not is_git_repo(work):
        return False, "Current directory is not a git repository. Use /github <owner/repo> first."

    code, out = _run_git(["add", "-A"], cwd=work)
    if code != 0:
        return False, f"git add failed: {out}"

    status_code, status_out = _run_git(["status", "--porcelain"], cwd=work)
    if status_code == 0 and not status_out.strip():
        return False, "No changes to commit."

    author_name, author_email = resolve_github_identity(author_name, author_email)
    author = format_author(author_name, author_email)
    commit_msg = message.strip() or "Update via QwenCLI"
    code, out = _run_git(
        [
            "-c",
            f"user.name={author_name}",
            "-c",
            f"user.email={author_email}",
            "commit",
            f"--author={author}",
            "-m",
            commit_msg,
        ],
        cwd=work,
    )
    if code != 0:
        return False, f"git commit failed: {out}"

    push_code, push_out = _run_git(["push", "-u", remote, branch], cwd=work, timeout=60)
    if push_code != 0:
        hint = ""
        if shutil.which("gh"):
            hint = " (check `gh auth status`)"
        return False, f"Committed as {author}, but push failed: {push_out}{hint}"

    return True, f"Committed as {author} and pushed to {remote}/{branch}."
