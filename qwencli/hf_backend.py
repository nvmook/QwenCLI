"""Unified model backend: any Qwen model from Hugging Face, local disk folder, or localhost."""

from __future__ import annotations

import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# Silence noisy Windows symlink warnings, multi-bar HF logs, and Hub Triton kernels globally
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ["USE_HUB_KERNELS"] = "false"

DEFAULT_HF_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"

# Offline fallback suggestions (any Hugging Face repo containing 'qwen' is supported)
FALLBACK_QWEN_MODELS: tuple[dict[str, str], ...] = (
    {
        "id": "Qwen/Qwen3-0.6B",
        "desc": "Ultra-fast ~1.2 GB",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-1.5B-Instruct",
        "desc": "Coder ~3 GB",
    },
    {
        "id": "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B",
        "desc": "Reasoning distill ~3 GB",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-3B-Instruct",
        "desc": "Coder ~6 GB",
    },
    {
        "id": "Qwen/Qwen3-4B-Instruct-2507",
        "desc": "Instruct ~8 GB",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "desc": "Coder ~14 GB",
    },
    {
        "id": "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
        "desc": "Reasoning distill ~14 GB",
    },
    {
        "id": "Qwen/Qwen3-8B",
        "desc": "General ~16 GB",
    },
)

TOOL_CALL_TAG_RE = re.compile(r"<tool_call>\s*([\s\S]*?)\s*</tool_call>")
FENCED_BLOCK_RE = re.compile(r"```(?:json|tool_call|tool)?\s*([\s\S]*?)\s*```", re.IGNORECASE)

KNOWN_TOOL_NAMES = {
    "run_command",
    "read_file",
    "write_file",
    "edit_file",
    "delete_file",
    "search_content",
    "list_directory",
}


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


def is_valid_qwen_hf_repo(repo_id: str) -> bool:
    """Return True if `repo_id` is a valid Hugging Face `owner/name` containing 'qwen'."""
    clean = repo_id.strip().strip("/")
    if "/" not in clean or " " in clean:
        return False
    parts = clean.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return False
    return "qwen" in clean.lower()


def _format_downloads(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M dl"
    if count >= 1_000:
        return f"{count / 1_000:.1f}k dl"
    return f"{count} dl"


def search_hf_qwen_models(query: str = "", limit: int = 10, timeout: float = 4.0) -> list[dict[str, str]]:
    """Search Hugging Face Hub live for ANY model with 'qwen' in its name."""
    q = query.strip()
    search_term = q if "qwen" in q.lower() else f"qwen {q}".strip()
    params = urllib.parse.urlencode(
        {
            "search": search_term,
            "pipeline_tag": "text-generation",
            "sort": "downloads",
            "direction": "-1",
            "limit": str(max(25, limit * 3)),
        }
    )
    url = f"https://huggingface.co/api/models?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "QwenCLI/1.5"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        if not q:
            return list(FALLBACK_QWEN_MODELS[:limit])
        q_low = q.lower()
        return [m for m in FALLBACK_QWEN_MODELS if q_low in m["id"].lower()][:limit]

    results: list[dict[str, str]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            low = mid.lower()
            if not is_valid_qwen_hf_repo(mid):
                continue
            # Skip raw GGUF / Apple-only MLX repos in default suggestions so transformers can load them directly
            if low.endswith(("-gguf", "_gguf", "-mlx", "_mlx")) or "gguf" in low.split("/")[-1]:
                continue
            dl = int(item.get("downloads") or 0)
            results.append({"id": mid, "desc": _format_downloads(dl)})
            if len(results) >= limit:
                break

    if not results and not q:
        return list(FALLBACK_QWEN_MODELS[:limit])
    return results


def is_local_path_model(model_id: str) -> bool:
    """Return True if model_id points to an existing local directory on disk."""
    if not model_id:
        return False
    p = Path(model_id).expanduser()
    return p.is_dir()


def is_localhost_url(model_id: str) -> bool:
    """Return True if model_id is an HTTP(S) endpoint URL (e.g. localhost server)."""
    return model_id.strip().startswith(("http://", "https://"))


def normalize_chat_endpoint(url: str) -> str:
    """Normalize a localhost base URL into /v1/chat/completions."""
    clean = url.strip().rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    if clean.endswith("/v1"):
        return f"{clean}/chat/completions"
    return f"{clean}/v1/chat/completions"


def hf_dependencies_available() -> tuple[bool, list[str]]:
    """Fast (<5ms) check for torch, transformers, and huggingface_hub without importing them."""
    import importlib.util

    missing: list[str] = []
    for pkg in ("torch", "transformers", "huggingface_hub"):
        try:
            if importlib.util.find_spec(pkg) is None:
                missing.append(pkg)
        except (ImportError, ValueError):
            missing.append(pkg)
    return (len(missing) == 0), missing


def hf_cache_dir(custom_dir: str = "") -> Path:
    if custom_dir:
        return Path(custom_dir).expanduser().resolve()
    return Path.home() / ".cache" / "huggingface" / "hub"


def _is_snapshot_complete(snap_dir: Path) -> bool:
    """Verify a Hugging Face snapshot folder actually has config + all weight shards."""
    if not (snap_dir / "config.json").is_file():
        return False

    for index_name in ("model.safetensors.index.json", "pytorch_model.bin.index.json"):
        idx_file = snap_dir / index_name
        if idx_file.is_file():
            try:
                data = json.loads(idx_file.read_text(encoding="utf-8"))
                weight_map = data.get("weight_map")
                if not isinstance(weight_map, dict) or not weight_map:
                    return False
                shards = {str(v) for v in weight_map.values() if v}
                return bool(shards) and all((snap_dir / s).is_file() for s in shards)
            except (OSError, json.JSONDecodeError):
                return False

    has_weights = any(snap_dir.glob("*.safetensors")) or any(snap_dir.glob("*.bin"))
    return has_weights


def _repo_cache_state(repo_dir: Path) -> str:
    """Return 'complete', 'incomplete', or 'missing' for a `models--Org--Name` directory."""
    if not repo_dir.is_dir():
        return "missing"

    blobs_dir = repo_dir / "blobs"
    if blobs_dir.is_dir() and any(blobs_dir.glob("*.incomplete")):
        return "incomplete"

    snaps_dir = repo_dir / "snapshots"
    if snaps_dir.is_dir():
        for snap in snaps_dir.iterdir():
            if snap.is_dir() and _is_snapshot_complete(snap):
                return "complete"

    return "incomplete"


def is_hf_repo_cached(repo_id: str, custom_cache_dir: str = "") -> bool:
    """Return True ONLY if all weight files of `repo_id` are completely downloaded."""
    repo_dir = hf_cache_dir(custom_cache_dir) / f"models--{repo_id.replace('/', '--')}"
    return _repo_cache_state(repo_dir) == "complete"


def list_cached_qwen_models(custom_cache_dir: str = "") -> list[str]:
    """List ALL completely downloaded Hugging Face models containing 'qwen' in local cache."""
    cache = hf_cache_dir(custom_cache_dir)
    if not cache.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(cache.iterdir()):
        if entry.is_dir() and entry.name.startswith("models--") and "qwen" in entry.name.lower():
            parts = entry.name.split("--", 2)
            if len(parts) == 3 and _repo_cache_state(entry) == "complete":
                found.append(f"{parts[1]}/{parts[2]}")
    return found


def list_incomplete_qwen_models(custom_cache_dir: str = "") -> list[str]:
    """List ALL Hugging Face models containing 'qwen' whose download is incomplete."""
    cache = hf_cache_dir(custom_cache_dir)
    if not cache.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(cache.iterdir()):
        if entry.is_dir() and entry.name.startswith("models--") and "qwen" in entry.name.lower():
            parts = entry.name.split("--", 2)
            if len(parts) == 3 and _repo_cache_state(entry) == "incomplete":
                found.append(f"{parts[1]}/{parts[2]}")
    return found


def _extract_call_from_obj(payload: Any, idx: int) -> ToolCall | None:
    if not isinstance(payload, dict):
        return None
    name = payload.get("name") or payload.get("tool") or payload.get("function")
    if not isinstance(name, str) or not name.strip():
        return None
    name = name.strip()
    has_args_key = any(k in payload for k in ("arguments", "parameters", "args"))
    if name not in KNOWN_TOOL_NAMES and not has_args_key:
        return None

    args = (
        payload.get("arguments")
        if "arguments" in payload
        else payload.get("parameters", payload.get("args", {}))
    )
    if isinstance(args, str):
        try:
            loaded = json.loads(args)
            args = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            args = {}
    if not isinstance(args, dict):
        args = {}

    return ToolCall(
        id=f"call_{idx}",
        name=name,
        arguments=args,
        raw_arguments=json.dumps(args, ensure_ascii=False),
    )


def parse_tool_calls(text: str) -> tuple[str, list[ToolCall]]:
    """Extract tool calls from `<tool_call>`, fenced ```json``` blocks, or raw JSON objects."""
    tool_calls: list[ToolCall] = []

    def _try_parse_json_payload(raw_json: str) -> list[ToolCall]:
        raw_json = raw_json.strip()
        if not raw_json:
            return []
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError:
            return []
        items = payload if isinstance(payload, list) else [payload]
        extracted: list[ToolCall] = []
        for item in items:
            tc = _extract_call_from_obj(item, len(tool_calls) + len(extracted))
            if tc is None:
                return []
            extracted.append(tc)
        return extracted

    # 1. Explicit <tool_call>...</tool_call> tags
    def _replace_tag(match: re.Match[str]) -> str:
        calls = _try_parse_json_payload(match.group(1))
        if not calls:
            return match.group(0)
        tool_calls.extend(calls)
        return ""

    cleaned = TOOL_CALL_TAG_RE.sub(_replace_tag, text)

    # 2. Fenced ```json { "name": "write_file", "arguments": ... } ``` blocks
    def _replace_fence(match: re.Match[str]) -> str:
        calls = _try_parse_json_payload(match.group(1))
        if not calls:
            return match.group(0)
        tool_calls.extend(calls)
        return ""

    cleaned = FENCED_BLOCK_RE.sub(_replace_fence, cleaned)

    # 3. Bare JSON objects (e.g. when skip_special_tokens strips <tool_call> tags)
    decoder = json.JSONDecoder()
    pos = 0
    pieces: list[str] = []
    while pos < len(cleaned):
        brace = cleaned.find("{", pos)
        if brace == -1:
            pieces.append(cleaned[pos:])
            break
        pieces.append(cleaned[pos:brace])
        try:
            obj, end_idx = decoder.raw_decode(cleaned, brace)
        except json.JSONDecodeError:
            pieces.append("{")
            pos = brace + 1
            continue
        tc = _extract_call_from_obj(obj, len(tool_calls))
        if tc is not None and tc.name in KNOWN_TOOL_NAMES:
            tool_calls.append(tc)
            pos = end_idx
        else:
            pieces.append(cleaned[brace:end_idx])
            pos = end_idx

    return "".join(pieces).strip(), tool_calls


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


def _format_size(num_bytes: int) -> str:
    if num_bytes >= 1_000_000_000:
        return f"{num_bytes / 1_000_000_000:.2f} GB"
    if num_bytes >= 1_000_000:
        return f"{num_bytes / 1_000_000:.1f} MB"
    return f"{num_bytes / 1_000:.0f} KB"


def _render_single_bar(done: int, total: int, width: int = 34) -> str:
    if total > 0:
        frac = min(1.0, max(0.0, done / total))
        filled = int(round(frac * width))
        bar = "█" * filled + "░" * (width - filled)
        pct = int(round(frac * 100))
        return f"\x1b[38;2;155;109;255m{bar}\x1b[0m {pct:3d}%  {_format_size(done)} / {_format_size(total)}"
    bar = "░" * width
    return f"\x1b[38;2;155;109;255m{bar}\x1b[0m  {_format_size(done)}"


def _check_cuda_compat(torch_mod: Any) -> tuple[bool, str]:
    """Check if the installed PyTorch supports the local NVIDIA GPU compute capability."""
    if not torch_mod.cuda.is_available():
        return False, "cpu"
    try:
        major, minor = torch_mod.cuda.get_device_capability(0)
        cap = f"sm_{major}{minor}"
        arch_list = getattr(torch_mod.cuda, "get_arch_list", lambda: [])()
        if arch_list and cap not in arch_list:
            gpu_name = torch_mod.cuda.get_device_name(0)
            return False, f"{gpu_name} ({cap}) not supported by this PyTorch — falling back to CPU (run /setup for cu128)"
        return True, "cuda"
    except Exception:
        return True, "cuda"


def _prepare_native_hf_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prepare messages for Qwen's native `apply_chat_template(..., tools=...)` Jinja template."""
    prepared: list[dict[str, Any]] = []
    for msg in messages:
        role = str(msg.get("role", "user"))
        content = str(msg.get("content") or "")
        if role == "assistant" and msg.get("tool_calls"):
            norm_calls: list[dict[str, Any]] = []
            for tc in msg["tool_calls"]:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments", {})
                if isinstance(raw_args, str):
                    try:
                        parsed = json.loads(raw_args)
                        args_obj = parsed if isinstance(parsed, dict) else {}
                    except json.JSONDecodeError:
                        args_obj = {}
                elif isinstance(raw_args, dict):
                    args_obj = raw_args
                else:
                    args_obj = {}
                norm_calls.append(
                    {
                        "id": tc.get("id", "call_0"),
                        "type": "function",
                        "function": {
                            "name": str(fn.get("name", "")),
                            "arguments": args_obj,
                        },
                    }
                )
            prepared.append(
                {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": norm_calls,
                }
            )
        elif role == "tool":
            prepared.append(
                {
                    "role": "tool",
                    "name": str(msg.get("name", "tool")),
                    "content": content,
                }
            )
        else:
            prepared.append({"role": role, "content": content})
    return prepared


class HuggingFaceQwenBackend:
    """Runs official HF Qwen models, local disk model folders, or localhost endpoints."""

    def __init__(
        self,
        model_id: str = DEFAULT_HF_MODEL,
        cache_dir: str = "",
        device: str = "auto",
        max_new_tokens: int = 3072,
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
        self.last_load_note: str = ""

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._loaded_model_id == self.model_id

    @property
    def runtime_device(self) -> str:
        return self._runtime_device or self.device

    def status(self) -> tuple[bool, str]:
        """Return (ready, short_label) for the terminal status bar."""
        if is_localhost_url(self.model_id):
            return True, "Localhost API"
        if is_local_path_model(self.model_id):
            return (True, f"Local {self.runtime_device}") if self.is_loaded else (True, "Local disk")
        if self.is_loaded:
            return True, f"HF {self.runtime_device}"
        if is_hf_repo_cached(self.model_id, self.cache_dir):
            return True, "HF cached"
        incomplete = list_incomplete_qwen_models(self.cache_dir)
        if self.model_id in incomplete:
            return False, "Download incomplete · run /model"
        ok, _ = hf_dependencies_available()
        if not ok:
            return False, "HF deps missing · run /model"
        return False, "Not downloaded · run /model"

    def unload(self) -> None:
        self._model = None
        self._tokenizer = None
        self._loaded_model_id = ""
        self._runtime_device = ""

    def download_model(
        self,
        model_id: str | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> tuple[bool, str]:
        """Download any Hugging Face repo containing 'qwen' with a single clean progress bar."""
        import sys
        import time

        target = (model_id or self.model_id).strip()
        if is_local_path_model(target):
            return True, f"Using local model folder: {target}"
        if is_localhost_url(target):
            return True, f"Using localhost endpoint: {normalize_chat_endpoint(target)}"
        if not is_valid_qwen_hf_repo(target):
            return (
                False,
                f"Invalid Qwen repo '{target}'. Enter any Hugging Face 'author/model' with 'qwen' in its name.",
            )

        ok, missing = hf_dependencies_available()
        if not ok:
            return (
                False,
                "Missing packages: "
                + ", ".join(missing)
                + ". Run /setup to install automatically.",
            )

        # Suppress all HF symlink warnings, token warnings, and multi-line tqdm bars
        os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
        os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

        from huggingface_hub import HfApi, snapshot_download

        total_bytes = 0
        try:
            info = HfApi().model_info(target, files_metadata=True)
            total_bytes = sum(
                int(getattr(s, "size", 0) or 0) for s in (info.siblings or [])
            )
        except Exception:
            total_bytes = 0

        cache_root = hf_cache_dir(self.cache_dir)
        repo_folder = cache_root / f"models--{target.replace('/', '--')}"

        def _dir_size(path: Path) -> int:
            if not path.exists():
                return 0
            total = 0
            for root, _, files in os.walk(path):
                for fname in files:
                    try:
                        total += os.path.getsize(os.path.join(root, fname))
                    except OSError:
                        pass
            return total

        done_event = threading.Event()
        result_holder: dict[str, Any] = {"path": "", "error": ""}

        def _downloader() -> None:
            kwargs: dict[str, Any] = {"repo_id": target}
            if self.cache_dir:
                kwargs["cache_dir"] = self.cache_dir
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    result_holder["path"] = snapshot_download(**kwargs)
            except Exception as exc:
                result_holder["error"] = str(exc)
            finally:
                done_event.set()

        thread = threading.Thread(target=_downloader, daemon=True)
        thread.start()

        try:
            while not done_event.is_set():
                current = _dir_size(repo_folder)
                bar = _render_single_bar(current, total_bytes)
                if on_progress is not None:
                    on_progress(f"  {bar}")
                else:
                    sys.stdout.write(f"\r\x1b[2K  {bar}")
                    sys.stdout.flush()
                time.sleep(0.25)
        except KeyboardInterrupt:
            if on_progress is not None:
                on_progress("")
            else:
                sys.stdout.write("\r\x1b[2K\n")
                sys.stdout.flush()
            return False, f"Download interrupted for {target}. Run /model again to resume."

        thread.join()

        if result_holder["error"] or not is_hf_repo_cached(target, self.cache_dir):
            if on_progress is not None:
                on_progress("")
            else:
                sys.stdout.write("\r\x1b[2K")
                sys.stdout.flush()
            err_detail = result_holder["error"] or "snapshot incomplete"
            return False, f"Download incomplete ({err_detail}). Run /model to resume."

        final_bytes = total_bytes or _dir_size(repo_folder)
        final_bar = f"  {_render_single_bar(final_bytes, final_bytes)}"
        if on_progress is not None:
            on_progress("")
        else:
            sys.stdout.write(f"\r\x1b[2K{final_bar}\n")
            sys.stdout.flush()
        return True, f"Ready: {target}"

    def load(self) -> tuple[bool, str]:
        """Load tokenizer and model weights cleanly (no triton/warning crashes on Windows)."""
        if is_localhost_url(self.model_id):
            return True, f"Using localhost endpoint: {normalize_chat_endpoint(self.model_id)}"

        if self.is_loaded:
            return True, f"Model already loaded: {self.model_id} ({self._runtime_device})"

        if not is_local_path_model(self.model_id) and not is_hf_repo_cached(
            self.model_id, self.cache_dir
        ):
            incomplete = self.model_id in list_incomplete_qwen_models(self.cache_dir)
            if incomplete:
                return (
                    False,
                    f"Model {self.model_id} download was interrupted (incomplete). "
                    "Run /model to resume downloading or pick a cached model.",
                )
            return (
                False,
                f"Model {self.model_id} is not downloaded yet. Run /model to download it first.",
            )

        ok, missing = hf_dependencies_available()
        if not ok:
            return (
                False,
                "Missing packages: "
                + ", ".join(missing)
                + ". Run /setup to install automatically.",
            )

        os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
        os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
        os.environ["TRANSFORMERS_VERBOSITY"] = "error"
        os.environ["USE_HUB_KERNELS"] = "false"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
            from transformers.utils import logging as hf_logging

            hf_logging.set_verbosity_error()
            if hasattr(hf_logging, "disable_progress_bar"):
                hf_logging.disable_progress_bar()

            target_device = "cpu"
            dtype = torch.float32
            note = ""

            if self.device == "auto":
                cuda_ok, cuda_info = _check_cuda_compat(torch)
                if cuda_ok:
                    target_device = "cuda"
                    dtype = (
                        torch.bfloat16
                        if torch.cuda.is_bf16_supported()
                        else torch.float16
                    )
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                    target_device = "mps"
                    dtype = torch.float16
                else:
                    target_device = "cpu"
                    dtype = torch.float32
                    if cuda_info != "cpu":
                        note = f" ({cuda_info})"
            else:
                target_device = self.device
                dtype = torch.float16 if target_device != "cpu" else torch.float32

            cache_kwargs: dict[str, Any] = {}
            if self.cache_dir and not is_local_path_model(self.model_id):
                cache_kwargs["cache_dir"] = self.cache_dir

            try:
                self._tokenizer = AutoTokenizer.from_pretrained(
                    self.model_id,
                    local_files_only=True,
                    **cache_kwargs,
                )
                model_kwargs: dict[str, Any] = {
                    "dtype": dtype,
                    "low_cpu_mem_usage": True,
                    "use_safetensors": True,
                    "attn_implementation": "sdpa",
                    "local_files_only": True,
                    **cache_kwargs,
                }
                if target_device == "cuda":
                    # Place directly on cuda:0 (uses fast Windows WDDM paging if VRAM is slightly tight)
                    # instead of accelerate's device_map="auto" which can offload layers to SSD disk
                    # and slow generation down 100x.
                    model_kwargs["device_map"] = {"": 0}

                try:
                    self._model = AutoModelForCausalLM.from_pretrained(
                        self.model_id,
                        **model_kwargs,
                    )
                except TypeError:
                    # Compatibility fallback for older transformers versions
                    model_kwargs.pop("dtype", None)
                    model_kwargs["torch_dtype"] = dtype
                    self._model = AutoModelForCausalLM.from_pretrained(
                        self.model_id,
                        **model_kwargs,
                    )
                except RuntimeError as oom_exc:
                    if target_device == "cuda" and "out of memory" in str(oom_exc).lower():
                        torch.cuda.empty_cache()
                        free_b, _ = torch.cuda.mem_get_info(0)
                        gpu_mib = max(1024, int(free_b // (1024 * 1024)) - 350)
                        model_kwargs["device_map"] = "auto"
                        model_kwargs["max_memory"] = {0: f"{gpu_mib}MiB", "cpu": "16GiB"}
                        self._model = AutoModelForCausalLM.from_pretrained(
                            self.model_id,
                            **model_kwargs,
                        )
                    else:
                        raise
                except Exception as exc:
                    # Fallback if a model ships .bin weights, rejects sdpa, or hits triton
                    low = str(exc).lower()
                    if any(k in low for k in ("safetensors", "triton", "sdpa", "attn")):
                        model_kwargs.pop("use_safetensors", None)
                        model_kwargs["attn_implementation"] = "eager"
                        self._model = AutoModelForCausalLM.from_pretrained(
                            self.model_id,
                            **model_kwargs,
                        )
                    else:
                        raise

                if target_device != "cuda" and "device_map" not in model_kwargs:
                    self._model = self._model.to(target_device)
                self._model.eval()
                self._loaded_model_id = self.model_id
                self._runtime_device = target_device
                self.last_load_note = note.strip()
                return True, f"Loaded {self.model_id} on {target_device}{note}"
            except Exception as exc:
                self.unload()
                return False, f"Failed to load {self.model_id}: {exc}"

    def _generate_localhost(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> GenerationResponse:
        """Stream from a user-provided localhost OpenAI-compatible server."""
        endpoint = normalize_chat_endpoint(self.model_id)
        payload: dict[str, Any] = {
            "messages": messages,
            "stream": True,
            "temperature": self.temperature,
            "max_tokens": self.max_new_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        chunks: list[str] = []
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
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
                    piece = (choices[0].get("delta") or {}).get("content")
                    if piece:
                        chunks.append(piece)
                        if on_token is not None:
                            on_token(piece)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return GenerationResponse(error=f"Localhost request failed ({endpoint}): {exc}")

        cleaned, tool_calls = parse_tool_calls("".join(chunks))
        return GenerationResponse(content=cleaned, tool_calls=tool_calls)

    def generate_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> GenerationResponse:
        """Generate a streamed reply locally or via user-configured localhost URL."""
        if is_localhost_url(self.model_id):
            return self._generate_localhost(messages, tools=tools, on_token=on_token)

        if not self.is_loaded:
            ok, msg = self.load()
            if not ok:
                return GenerationResponse(error=msg)

        import torch
        from transformers import TextIteratorStreamer

        prompt = ""
        if tools:
            try:
                native_msgs = _prepare_native_hf_messages(messages)
                prompt = self._tokenizer.apply_chat_template(
                    native_msgs,
                    tools=tools,
                    tokenize=False,
                    add_generation_prompt=True,
                )
            except Exception:
                prompt = ""

        if not prompt:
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
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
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
