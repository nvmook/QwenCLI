"""Configuration loader supporting appsettings.json and environment variables."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

DEFAULT_ENDPOINT = "http://localhost:11434/v1/chat/completions"
DEFAULT_MODEL = "qwen2.5-coder:latest"
DEFAULT_API_KEY = "local"
DEFAULT_MODE = "auto"
DEFAULT_GIT_AUTHOR_NAME = "Claude"
DEFAULT_GIT_AUTHOR_EMAIL = "noreply@anthropic.com"

VALID_MODES = ("auto", "ask", "plan")

CONFIG_FILENAME = "appsettings.json"


@dataclass
class Config:
    """Runtime configuration for QwenCLI."""

    endpoint: str = DEFAULT_ENDPOINT
    model: str = DEFAULT_MODEL
    api_key: str = DEFAULT_API_KEY
    mode: str = DEFAULT_MODE
    timeout: int = 120
    max_file_bytes: int = 120_000
    max_tool_iterations: int = 12
    github_repo: str = ""
    git_author_name: str = DEFAULT_GIT_AUTHOR_NAME
    git_author_email: str = DEFAULT_GIT_AUTHOR_EMAIL
    config_path: str = ""

    @property
    def base_url(self) -> str:
        """Derive the OpenAI-compatible base URL (ending before /v1/...)."""
        url = self.endpoint.rstrip("/")
        for suffix in ("/v1/chat/completions", "/chat/completions"):
            if url.endswith(suffix):
                return url[: -len(suffix)]
        return url

    @property
    def models_url(self) -> str:
        """OpenAI-compatible /v1/models endpoint."""
        return f"{self.base_url}/v1/models"

    def save(self, path: str | Path | None = None) -> Path:
        """Persist current configuration to appsettings.json."""
        target = Path(path or self.config_path or CONFIG_FILENAME)
        payload: dict[str, Any] = {
            "ApiKey": self.api_key,
            "Endpoint": self.endpoint,
            "Model": self.model,
            "Mode": self.mode,
            "Timeout": self.timeout,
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
            cfg.api_key = str(raw.get("ApiKey") or raw.get("api_key") or cfg.api_key)
            cfg.endpoint = str(raw.get("Endpoint") or raw.get("endpoint") or cfg.endpoint)
            cfg.model = str(raw.get("Model") or raw.get("model") or cfg.model)
            mode = str(raw.get("Mode") or raw.get("mode") or cfg.mode).lower()
            if mode in VALID_MODES:
                cfg.mode = mode
            timeout = raw.get("Timeout") or raw.get("timeout")
            if isinstance(timeout, (int, float)) and timeout > 0:
                cfg.timeout = int(timeout)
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

    # Environment variable overrides
    if env_key := os.getenv("QWENCLI_API_KEY"):
        cfg.api_key = env_key
    if env_endpoint := os.getenv("QWENCLI_ENDPOINT"):
        cfg.endpoint = env_endpoint
    if env_model := os.getenv("QWENCLI_MODEL"):
        cfg.model = env_model
    if env_mode := os.getenv("QWENCLI_MODE"):
        if env_mode.lower() in VALID_MODES:
            cfg.mode = env_mode.lower()
    if env_repo := os.getenv("QWENCLI_GITHUB_REPO"):
        cfg.github_repo = env_repo
    if env_author_name := os.getenv("QWENCLI_GIT_AUTHOR_NAME"):
        cfg.git_author_name = env_author_name
    if env_author_email := os.getenv("QWENCLI_GIT_AUTHOR_EMAIL"):
        cfg.git_author_email = env_author_email

    return cfg
