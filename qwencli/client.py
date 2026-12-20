"""OpenAI-compatible local LLM client (Ollama, LM Studio, vLLM, llama.cpp)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import Config


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""


@dataclass
class ChatResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    error: str | None = None


class LocalLLMClient:
    """Minimal stdlib HTTP client for OpenAI-compatible local Qwen servers."""

    def __init__(self, config: Config) -> None:
        self.config = config

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def check_connection(self, timeout: float = 1.5) -> tuple[bool, list[str]]:
        """Probe the local server's /v1/models endpoint."""
        req = urllib.request.Request(
            self.config.models_url,
            headers=self._headers(),
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            models: list[str] = []
            if isinstance(data, dict) and isinstance(data.get("data"), list):
                for item in data["data"]:
                    if isinstance(item, dict) and item.get("id"):
                        models.append(str(item["id"]))
            return True, models
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return False, []

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> ChatResponse:
        """Send a streaming chat completion request and collect text + tool calls."""
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.config.endpoint,
            data=body,
            headers=self._headers(),
            method="POST",
        )

        content_parts: list[str] = []
        tc_acc: dict[int, dict[str, str]] = {}

        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}

                    text_piece = delta.get("content")
                    if text_piece:
                        content_parts.append(text_piece)
                        if on_token is not None:
                            on_token(text_piece)

                    for tc_delta in delta.get("tool_calls") or []:
                        idx = int(tc_delta.get("index", 0))
                        entry = tc_acc.setdefault(
                            idx, {"id": f"call_{idx}", "name": "", "arguments": ""}
                        )
                        if tc_delta.get("id"):
                            entry["id"] = str(tc_delta["id"])
                        fn = tc_delta.get("function") or {}
                        if fn.get("name"):
                            entry["name"] += str(fn["name"])
                        if fn.get("arguments"):
                            entry["arguments"] += str(fn["arguments"])
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            return ChatResponse(error=f"HTTP {exc.code}: {err_body or exc.reason}")
        except urllib.error.URLError as exc:
            return ChatResponse(
                error=f"Cannot connect to {self.config.endpoint} ({exc.reason})."
            )
        except (TimeoutError, OSError) as exc:
            return ChatResponse(error=f"Request failed: {exc}")

        tool_calls: list[ToolCall] = []
        for idx in sorted(tc_acc):
            entry = tc_acc[idx]
            raw_args = entry["arguments"].strip()
            parsed: dict[str, Any] = {}
            if raw_args:
                try:
                    loaded = json.loads(raw_args)
                    if isinstance(loaded, dict):
                        parsed = loaded
                except json.JSONDecodeError:
                    parsed = {}
            tool_calls.append(
                ToolCall(
                    id=entry["id"],
                    name=entry["name"],
                    arguments=parsed,
                    raw_arguments=raw_args,
                )
            )

        return ChatResponse(content="".join(content_parts), tool_calls=tool_calls)
