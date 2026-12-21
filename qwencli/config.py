"""Configuration loader for direct Hugging Face Qwen models."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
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


@dataclass
class Config:
    """Runtime configuration for QwenCLI (Hugging Face direct mode)."""

    model: str = DEFAULT_HF_MODEL
    device: str = DEFAULT_DEVICE
    cache_dir: str = ""
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS
    temperature: float = DEFAULT_TEMPERATURE
    mode: str = DEFAULT_MODE
    max_file_bytes: int = 120_000
    max_tool_iterations: int = 12
    github_repo: str = ""
    git_author_name: str = DEFAULT_GIT_AUTHOR_NAME
    git_author_email: str = DEFAULT_GIT_AUTHOR_EMAIL
    config_path: str = ""

    def save(self, path: str | Path | None = None) -> Path:
        """Persist current configuration to appsettings.json."""
        target = Path(path or self.config_path or CONFIG_FILENAME)
        payload: dict[str, Any] = {
            "Model": self.model,
            "Device": self.device,
            "CacheDir": self.cache_dir,
            "MaxNewTokens": self.max_new_tokens,
            "Temperature": self.temperature,
            "Mode": self.mode,
            "GitHubRepo": self.github_repo,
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


def _find_config_file(explicit_path: str | Path | None = None) -> Path | None:
    if explicit_path:
        p = Path(explicit_path)
        return p if p.is_file() else None

    candidates = [
        Path.cwd() / CONFIG_FILENAME,
        Path(__file__).resolve().parent.parent / CONFIG_FILENAME,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def load_config(path: str | Path | None = None) -> Config:
    """Load config from appsettings.json, overridden by QWENCLI_* env vars."""
    cfg = Config()
    cfg_file = _find_config_file(path)
    if cfg_file is not None:
        try:
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        if isinstance(raw, dict):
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
            cfg.github_repo = str(raw.get("GitHubRepo") or raw.get("github_repo") or cfg.github_repo)
            cfg.git_author_name = str(
                raw.get("GitAuthorName") or raw.get("git_author_name") or cfg.git_author_name
            )
            cfg.git_author_email = str(
                raw.get("GitAuthorEmail") or raw.get("git_author_email") or cfg.git_author_email
            )
        cfg.config_path = str(cfg_file.resolve())
    else:
        cfg.config_path = str((Path.cwd() / CONFIG_FILENAME).resolve())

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

    return cfg
