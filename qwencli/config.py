"""Persistent configuration loader (~/.qwencli/settings.json + appsettings.json + env vars)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .hf_backend import DEFAULT_HF_MODEL

DEFAULT_MODE = "strict"
DEFAULT_DEVICE = "auto"
DEFAULT_MAX_NEW_TOKENS = 3072
DEFAULT_TEMPERATURE = 0.2
DEFAULT_GIT_AUTHOR_NAME = "QwenCLI"
DEFAULT_GIT_AUTHOR_EMAIL = "qwencli@users.noreply.github.com"

VALID_MODES = ("strict", "request", "turbo")
_LEGACY_MODE_MAP = {
    "auto": "strict",
    "ask": "request",
    "plan": "strict",
}
CONFIG_FILENAME = "appsettings.json"


def default_user_settings_path() -> Path:
    """Global per-user settings file so settings persist across sessions and repositories."""
    return Path.home() / ".qwencli" / "settings.json"


@dataclass
class Config:
    """Runtime configuration for QwenCLI."""

    model: str = DEFAULT_HF_MODEL
    device: str = DEFAULT_DEVICE
    cache_dir: str = ""
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS
    temperature: float = DEFAULT_TEMPERATURE
    mode: str = DEFAULT_MODE
    max_file_bytes: int = 120_000
    max_tool_iterations: int = 12
    github_repo: str = ""
    last_workspace: str = ""
    saved_repos: list[str] = field(default_factory=list)
    git_author_name: str = DEFAULT_GIT_AUTHOR_NAME
    git_author_email: str = DEFAULT_GIT_AUTHOR_EMAIL
    config_path: str = ""
    auto_persist: bool = False

    def save(self, path: str | Path | None = None) -> Path:
        """Persist current configuration across sessions (defaults to ~/.qwencli/settings.json)."""
        target = Path(path or self.config_path or default_user_settings_path())
        target.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "Model": self.model,
            "Device": self.device,
            "CacheDir": self.cache_dir,
            "MaxNewTokens": self.max_new_tokens,
            "Temperature": self.temperature,
            "Mode": self.mode,
            "GitHubRepo": self.github_repo,
            "LastWorkspace": self.last_workspace,
            "SavedRepos": self.saved_repos,
            "GitAuthorName": self.git_author_name,
            "GitAuthorEmail": self.git_author_email,
        }
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        self.config_path = str(target.resolve())
        return target

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _apply_dict(cfg: Config, raw: dict[str, Any]) -> None:
    cfg.model = str(raw.get("Model") or raw.get("model") or cfg.model)
    cfg.device = str(raw.get("Device") or raw.get("device") or cfg.device)
    cfg.cache_dir = str(raw.get("CacheDir") or raw.get("cache_dir") or cfg.cache_dir)
    max_tok = raw.get("MaxNewTokens") or raw.get("max_new_tokens")
    if isinstance(max_tok, (int, float)) and max_tok > 0:
        cfg.max_new_tokens = int(max_tok)
    temp = raw.get("Temperature") if "Temperature" in raw else raw.get("temperature")
    if isinstance(temp, (int, float)) and temp >= 0:
        cfg.temperature = float(temp)
    mode = str(raw.get("Mode") or raw.get("mode") or cfg.mode).lower()
    mode = _LEGACY_MODE_MAP.get(mode, mode)
    if mode in VALID_MODES:
        cfg.mode = mode
    cfg.github_repo = str(
        raw.get("GitHubRepo") if "GitHubRepo" in raw else raw.get("github_repo", cfg.github_repo)
    )
    cfg.last_workspace = str(
        raw.get("LastWorkspace") if "LastWorkspace" in raw else raw.get("last_workspace", cfg.last_workspace)
    )
    saved_raw = raw.get("SavedRepos") if "SavedRepos" in raw else raw.get("saved_repos")
    if isinstance(saved_raw, list):
        cfg.saved_repos = [str(x).strip() for x in saved_raw if str(x).strip()]
    elif cfg.github_repo and cfg.github_repo not in cfg.saved_repos:
        cfg.saved_repos = [cfg.github_repo]
    cfg.git_author_name = str(
        raw.get("GitAuthorName") or raw.get("git_author_name") or cfg.git_author_name
    )
    cfg.git_author_email = str(
        raw.get("GitAuthorEmail") or raw.get("git_author_email") or cfg.git_author_email
    )


def load_config(path: str | Path | None = None) -> Config:
    """Load persistent user settings, optional local appsettings.json, and env overrides."""
    cfg = Config()
    user_settings = default_user_settings_path()

    if path is not None:
        explicit = Path(path)
        if explicit.is_file():
            try:
                raw = json.loads(explicit.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    _apply_dict(cfg, raw)
            except (OSError, json.JSONDecodeError):
                pass
        cfg.config_path = str(explicit.resolve())
    else:
        # 1) Load global persistent settings (~/.qwencli/settings.json)
        if user_settings.is_file():
            try:
                raw = json.loads(user_settings.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    _apply_dict(cfg, raw)
            except (OSError, json.JSONDecodeError):
                pass

        # 2) Layer optional local appsettings.json if present
        for candidate in (
            Path(__file__).resolve().parent.parent / CONFIG_FILENAME,
            Path.cwd() / CONFIG_FILENAME,
        ):
            if candidate.is_file():
                try:
                    raw = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        _apply_dict(cfg, raw)
                except (OSError, json.JSONDecodeError):
                    pass

        # Always save interactive session changes to ~/.qwencli/settings.json
        # so target git repositories are never polluted with appsettings.json
        cfg.config_path = str(user_settings.resolve())

    if env_model := os.getenv("QWENCLI_MODEL"):
        cfg.model = env_model
    if env_device := os.getenv("QWENCLI_DEVICE"):
        cfg.device = env_device
    if env_cache := os.getenv("QWENCLI_CACHE_DIR"):
        cfg.cache_dir = env_cache
    if env_mode := os.getenv("QWENCLI_MODE"):
        mapped = _LEGACY_MODE_MAP.get(env_mode.lower(), env_mode.lower())
        if mapped in VALID_MODES:
            cfg.mode = mapped
    if env_repo := os.getenv("QWENCLI_GITHUB_REPO"):
        cfg.github_repo = env_repo
    if env_author_name := os.getenv("QWENCLI_GIT_AUTHOR_NAME"):
        cfg.git_author_name = env_author_name
    if env_author_email := os.getenv("QWENCLI_GIT_AUTHOR_EMAIL"):
        cfg.git_author_email = env_author_email

    cfg.auto_persist = True
    return cfg
