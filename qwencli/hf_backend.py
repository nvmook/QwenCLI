"""Direct Hugging Face backend for official Qwen models (no Ollama required)."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

DEFAULT_HF_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"

# Curated catalog of official Qwen repositories on Hugging Face
OFFICIAL_QWEN_MODELS: tuple[dict[str, str], ...] = (
    {
        "id": "Qwen/Qwen2.5-Coder-1.5B-Instruct",
        "desc": "Lightest coder model (~3 GB VRAM/RAM)",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-3B-Instruct",
        "desc": "Balanced coder model for laptops (~6 GB)",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "desc": "Strong coder model (~14 GB)",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-14B-Instruct",
        "desc": "High-accuracy coder model (~28 GB)",
    },
    {
        "id": "Qwen/Qwen2.5-3B-Instruct",
        "desc": "General-purpose Qwen 2.5 (~6 GB)",
    },
    {
        "id": "Qwen/Qwen2.5-7B-Instruct",
        "desc": "General-purpose Qwen 2.5 (~14 GB)",
    },
    {
        "id": "Qwen/Qwen3-4B",
        "desc": "Official Qwen 3 4B (~8 GB)",
    },
    {
        "id": "Qwen/Qwen3-8B",
        "desc": "Official Qwen 3 8B (~16 GB)",
    },
)

TOOL_CALL_TAG_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""


@dataclass
class GenerationResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    error: str | None = None


def hf_dependencies_available() -> tuple[bool, list[str]]:
    """Check whether torch, transformers, and huggingface_hub are installed."""
    missing: list[str] = []
    for pkg in ("torch", "transformers", "huggingface_hub"):
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    return (len(missing) == 0), missing


def hf_cache_dir(custom_dir: str = "") -> Path:
    if custom_dir:
        return Path(custom_dir).expanduser().resolve()
    return Path.home() / ".cache" / "huggingface" / "hub"


def list_cached_qwen_models(custom_cache_dir: str = "") -> list[str]:
    """List Qwen models already downloaded into the local Hugging Face cache."""
    cache = hf_cache_dir(custom_cache_dir)
    if not cache.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(cache.iterdir()):
        if entry.is_dir() and entry.name.startswith("models--Qwen--"):
            # models--Qwen--Qwen2.5-Coder-3B-Instruct -> Qwen/Qwen2.5-Coder-3B-Instruct
            parts = entry.name.split("--", 2)
            if len(parts) == 3:
                found.append(f"{parts[1]}/{parts[2]}")
    return found


def parse_tool_calls(text: str) -> tuple[str, list[ToolCall]]:
    """Extract `<tool_call>{...}</tool_call>` blocks produced by Qwen Instruct models."""
    tool_calls: list[ToolCall] = []

    def _replace(match: re.Match[str]) -> str:
        raw_json = match.group(1).strip()
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError:
            return match.group(0)
        if not isinstance(payload, dict) or not payload.get("name"):
            return match.group(0)
        args = payload.get("arguments") or {}
        if isinstance(args, str):
            try:
                loaded = json.loads(args)
                args = loaded if isinstance(loaded, dict) else {}
            except json.JSONDecodeError:
                args = {}
        if not isinstance(args, dict):
            args = {}
        idx = len(tool_calls)
        tool_calls.append(
            ToolCall(
                id=f"call_{idx}",
                name=str(payload["name"]),
                arguments=args,
                raw_arguments=json.dumps(args, ensure_ascii=False),
            )
        )
        return ""

    cleaned = TOOL_CALL_TAG_RE.sub(_replace, text).strip()
    return cleaned, tool_calls


def format_tools_prompt(tools: list[dict[str, Any]] | None) -> str:
    """Build a concise tool-calling instruction block for Qwen chat templates."""
    if not tools:
        return ""
    compact = [t.get("function", t) for t in tools]
    schemas = json.dumps(compact, ensure_ascii=False, indent=2)
    return (
        "\n\n# Tools\n"
        "You may call one or more functions to assist with the user query.\n"
        "When calling a tool, emit ONLY JSON inside <tool_call></tool_call> tags:\n"
        '<tool_call>{"name": "tool_name", "arguments": {"arg": "value"}}</tool_call>\n\n'
        f"Available tools:\n{schemas}"
    )


def _normalize_messages(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Flatten OpenAI-style messages into standard role/content pairs for HF chat template."""
    tool_block = format_tools_prompt(tools)
    normalized: list[dict[str, str]] = []
    for idx, msg in enumerate(messages):
        role = str(msg.get("role", "user"))
        content = str(msg.get("content") or "")
        if idx == 0 and role == "system" and tool_block:
            content = content + tool_block
        if role == "tool":
            tool_name = msg.get("name", "tool")
            normalized.append(
                {
                    "role": "user",
                    "content": f"<tool_response name=\"{tool_name}\">\n{content}\n</tool_response>",
                }
            )
        elif role == "assistant" and msg.get("tool_calls"):
            calls_text = "\n".join(
                f'<tool_call>{{"name": "{tc["function"]["name"]}", "arguments": {tc["function"]["arguments"]}}}</tool_call>'
                for tc in msg["tool_calls"]
            )
            combined = f"{content}\n{calls_text}".strip()
            normalized.append({"role": "assistant", "content": combined})
        else:
            normalized.append({"role": role, "content": content})
    return normalized


class HuggingFaceQwenBackend:
    """Downloads and runs official Qwen models directly from Hugging Face."""

    def __init__(
        self,
        model_id: str = DEFAULT_HF_MODEL,
        cache_dir: str = "",
        device: str = "auto",
        max_new_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> None:
        self.model_id = model_id
        self.cache_dir = cache_dir
        self.device = device
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        self._tokenizer: Any = None
        self._model: Any = None
        self._loaded_model_id: str = ""
        self._runtime_device: str = ""

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._loaded_model_id == self.model_id

    @property
    def runtime_device(self) -> str:
        return self._runtime_device or self.device

    def status(self) -> tuple[bool, str]:
        """Return (ready, short_label) for the terminal status bar."""
        if self.is_loaded:
            return True, f"HF {self.runtime_device}"
        cached = list_cached_qwen_models(self.cache_dir)
        if self.model_id in cached:
            return True, "HF cached"
        ok, _ = hf_dependencies_available()
        if not ok:
            return False, "HF deps missing · run /download"
        return False, "Not downloaded · run /download"

    def unload(self) -> None:
        self._model = None
        self._tokenizer = None
        self._loaded_model_id = ""
        self._runtime_device = ""

    def download_model(self, model_id: str | None = None) -> tuple[bool, str]:
        """Download an official Qwen repo from Hugging Face Hub into local cache."""
        target = model_id or self.model_id
        ok, missing = hf_dependencies_available()
        if not ok:
            return (
                False,
                "Missing packages: "
                + ", ".join(missing)
                + ". Install with: pip install torch transformers huggingface_hub accelerate",
            )
        from huggingface_hub import snapshot_download

        kwargs: dict[str, Any] = {"repo_id": target}
        if self.cache_dir:
            kwargs["cache_dir"] = self.cache_dir
        try:
            local_path = snapshot_download(**kwargs)
            return True, f"Downloaded {target} -> {local_path}"
        except Exception as exc:
            return False, f"Hugging Face download failed for {target}: {exc}"

    def load(self) -> tuple[bool, str]:
        """Load tokenizer and model weights into memory from Hugging Face cache/hub."""
        if self.is_loaded:
            return True, f"Model already loaded: {self.model_id} ({self._runtime_device})"

        ok, missing = hf_dependencies_available()
        if not ok:
            return (
                False,
                "Missing packages: "
                + ", ".join(missing)
                + ". Install with: pip install torch transformers huggingface_hub accelerate",
            )

        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if self.device == "auto":
            if torch.cuda.is_available():
                target_device = "cuda"
                dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                target_device = "mps"
                dtype = torch.float16
            else:
                target_device = "cpu"
                dtype = torch.float32
        else:
            target_device = self.device
            dtype = torch.float16 if target_device != "cpu" else torch.float32

        cache_kwargs: dict[str, Any] = {}
        if self.cache_dir:
            cache_kwargs["cache_dir"] = self.cache_dir

        try:
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_id, **cache_kwargs)
            model_kwargs: dict[str, Any] = {"torch_dtype": dtype, **cache_kwargs}
            if target_device == "cuda":
                model_kwargs["device_map"] = "auto"
            self._model = AutoModelForCausalLM.from_pretrained(self.model_id, **model_kwargs)
            if target_device != "cuda":
                self._model = self._model.to(target_device)
            self._model.eval()
            self._loaded_model_id = self.model_id
            self._runtime_device = target_device
            return True, f"Loaded {self.model_id} on {target_device}"
        except Exception as exc:
            self.unload()
            return False, f"Failed to load {self.model_id}: {exc}"

    def generate_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> GenerationResponse:
        """Generate a streamed reply locally using transformers + TextIteratorStreamer."""
        if not self.is_loaded:
            ok, msg = self.load()
            if not ok:
                return GenerationResponse(error=msg)

        import torch
        from transformers import TextIteratorStreamer

        hf_messages = _normalize_messages(messages, tools=tools)
        prompt = self._tokenizer.apply_chat_template(
            hf_messages,
            tokenize=False,
            add_generation_prompt=True,
        )
        inputs = self._tokenizer([prompt], return_tensors="pt")
        inputs = {k: v.to(self._model.device) for k, v in inputs.items()}

        streamer = TextIteratorStreamer(
            self._tokenizer,
            skip_prompt=True,
            skip_special_tokens=True,
        )
        gen_kwargs: dict[str, Any] = {
            **inputs,
            "streamer": streamer,
            "max_new_tokens": self.max_new_tokens,
            "do_sample": self.temperature > 0,
        }
        if self.temperature > 0:
            gen_kwargs["temperature"] = self.temperature

        error_holder: list[str] = []

        def _worker() -> None:
            try:
                with torch.no_grad():
                    self._model.generate(**gen_kwargs)
            except Exception as exc:
                error_holder.append(str(exc))

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

        chunks: list[str] = []
        for token in streamer:
            if token:
                chunks.append(token)
                if on_token is not None:
                    on_token(token)
        thread.join()

        if error_holder:
            return GenerationResponse(error=f"Generation failed: {error_holder[0]}")

        full_text = "".join(chunks)
        cleaned, tool_calls = parse_tool_calls(full_text)
        return GenerationResponse(content=cleaned, tool_calls=tool_calls)
