"""One provider interface for every model of the grid (spec 007 FR10, plan §8, RDS-010).

``Provider.chat_model()`` returns the LangChain chat model the LangGraph agents bind tools to;
``Provider.chat()`` runs one call and returns text, tool calls and token usage in one shape
for every provider (the admission gate and the runner log that shape).

Two providers:

- ``anthropic``: ``langchain_anthropic.ChatAnthropic``; key ``ANTHROPIC_API_KEY``.
- ``openai_compat``: ``langchain_openai.ChatOpenAI`` against ``<VLLM_BASE_URL>/v1``. The
  endpoint is a LiteLLM proxy in front of vLLM behind an ngrok tunnel; the tunnel drops
  connections, so the client retries (connection errors and 5xx).

Prompt caching (Anthropic only, optional, OFF by default): ``prompt_caching: 5m`` (or ``1h``)
under a model in ``config/v2/models.yaml`` adds one top-level ``cache_control`` field to every
request of that model (Anthropic automatic caching: the API puts the breakpoint on the last
cacheable block and moves it forward as the ReAct conversation grows). It changes billing
and latency only: the messages, tools, system prompt and sampling parameters are the same.
With the key absent (or ``off``/``false``) the client is built exactly as before, so requests
are byte-identical. Any other provider with the key set is refused.

All models run at temperature 0. ``describe()`` records what can be queried about the served
model (``/v1/models`` entry; from ``/v1/model/info`` only the upstream model id and context
length, never the internal backend address). The endpoint URL itself is ephemeral and is
never recorded.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
import yaml

from agent_v2.providers.env import ROOT, env_value

MODELS_YAML = ROOT / "config/v2/models.yaml"
NGROK_HEADERS = {"ngrok-skip-browser-warning": "1"}
DEFAULT_MAX_TOKENS = 4096
MAX_RETRIES = 6
TIMEOUT_S = 300


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str
    model: str
    temperature: float = 0.0
    base_url_env: str | None = None
    enabled: bool = True
    candidate: bool = False
    max_tokens: int = DEFAULT_MAX_TOKENS
    prompt_caching: str | bool | None = None   # None/False/"off" | "5m" | "1h" (anthropic only)


CACHE_TTLS = ("5m", "1h")


def cache_ttl(spec: ModelSpec) -> str | None:
    """Normalised prompt-caching TTL of a model, or None when caching is off.

    YAML 1.1 reads a bare ``off`` as ``False``; both spellings mean off."""
    v = spec.prompt_caching
    if v is None or v is False or (isinstance(v, str) and v.lower() == "off"):
        return None
    if v not in CACHE_TTLS:
        raise ValueError(f"model {spec.name}: prompt_caching must be off, 5m or 1h, not {v!r}")
    if spec.provider != "anthropic":
        raise ValueError(f"model {spec.name}: prompt_caching is only supported for the "
                         f"anthropic provider, not {spec.provider!r}")
    return v


def cache_control(spec: ModelSpec) -> dict[str, str] | None:
    """Top-level ``cache_control`` request field for a model, or None when caching is off."""
    ttl = cache_ttl(spec)
    if ttl is None:
        return None
    return {"type": "ephemeral"} if ttl == "5m" else {"type": "ephemeral", "ttl": ttl}


def cache_usage(msg: Any) -> dict[str, int]:
    """Cache token counts of one reply, from LangChain's ``usage_metadata.input_token_details``.

    Returns ``cache_read_input_tokens`` and ``cache_creation_input_tokens`` when the provider
    reports them (Anthropic always does, 0 without caching); ``{}`` otherwise. LangChain splits
    Anthropic cache writes into ``ephemeral_5m_input_tokens``/``ephemeral_1h_input_tokens`` (and
    then sets ``cache_creation`` to 0), so the creation count is their sum when present. Both
    counts are already included in ``usage_metadata.input_tokens``."""
    um = getattr(msg, "usage_metadata", None) or {}
    det = um.get("input_token_details") or {}
    out: dict[str, int] = {}
    if "cache_read" in det:
        out["cache_read_input_tokens"] = int(det.get("cache_read") or 0)
    split = [det[k] for k in ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
             if det.get(k) is not None]
    if split or "cache_creation" in det:
        out["cache_creation_input_tokens"] = int(sum(split) or det.get("cache_creation") or 0)
    return out


def load_models(path: Path = MODELS_YAML) -> dict[str, ModelSpec]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["models"]
    out = {}
    for name, m in raw.items():
        unknown = set(m) - {"provider", "model", "temperature", "base_url_env", "enabled",
                            "candidate", "max_tokens", "prompt_caching"}
        if unknown:
            raise ValueError(f"model {name}: unknown keys {sorted(unknown)}")
        out[name] = ModelSpec(name=name, **m)
        cache_ttl(out[name])          # fail fast on a bad value or a non-anthropic provider
    return out


@dataclass
class ChatResult:
    text: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)   # [{name, args, id}]
    usage: dict[str, int] = field(default_factory=dict)   # input/output/total (+ cache) tokens
    finish_reason: str | None = None
    reasoning: str | None = None      # separate reasoning channel, when the server returns one


def to_openai_tool(spec: dict[str, Any]) -> dict[str, Any]:
    """Knowledge tool spec ({name, description, parameters}) -> OpenAI function tool."""
    return {"type": "function", "function": {"name": spec["name"],
                                             "description": spec["description"],
                                             "parameters": spec["parameters"]}}


def _messages(messages: list[Any]) -> list[Any]:
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    kinds = {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}
    out = []
    for m in messages:
        if isinstance(m, dict):
            out.append(kinds[m["role"]](content=m["content"]))
        else:
            out.append(m)
    return out


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):   # Anthropic content blocks
        return "".join(b.get("text", "") for b in content
                       if isinstance(b, dict) and b.get("type") == "text")
    return str(content)


class Provider:
    def __init__(self, spec: ModelSpec, chat_model: Any = None):
        if not spec.enabled:
            raise ValueError(f"model {spec.name} is disabled in models.yaml")
        if spec.provider not in ("anthropic", "openai_compat"):
            raise ValueError(f"model {spec.name}: provider {spec.provider!r} not implemented")
        cache_ttl(spec)
        self.spec = spec
        self._chat_model = chat_model

    # --- endpoint ------------------------------------------------------------------------
    def base_url(self) -> str:
        env = self.spec.base_url_env or "VLLM_BASE_URL"
        url = env_value(env)
        if not url:
            raise RuntimeError(f"{env} is not set (environment or .env)")
        url = url.rstrip("/")
        return url if url.endswith("/v1") else url + "/v1"

    # --- LangChain model -----------------------------------------------------------------
    def chat_model(self) -> Any:
        if self._chat_model is None:
            s = self.spec
            if s.provider == "anthropic":
                from langchain_anthropic import ChatAnthropic
                key = env_value("ANTHROPIC_API_KEY")
                if not key:
                    raise RuntimeError("ANTHROPIC_API_KEY is not set (environment or .env)")
                cc = cache_control(s)
                # Off: the constructor call is the pre-caching one, so requests are unchanged.
                extra = {"model_kwargs": {"cache_control": cc}} if cc else {}
                self._chat_model = ChatAnthropic(model=s.model, temperature=s.temperature,
                                                 max_tokens=s.max_tokens, api_key=key,
                                                 max_retries=MAX_RETRIES, timeout=TIMEOUT_S,
                                                 **extra)
            else:
                from langchain_openai import ChatOpenAI
                self._chat_model = ChatOpenAI(model=s.model, temperature=s.temperature,
                                              max_tokens=s.max_tokens, base_url=self.base_url(),
                                              api_key=env_value("VLLM_API_KEY") or "not-needed",
                                              default_headers=NGROK_HEADERS,
                                              max_retries=MAX_RETRIES, timeout=TIMEOUT_S)
        return self._chat_model

    def chat(self, messages: list[Any], tools: list[dict[str, Any]] | None = None,
             tool_choice: str | None = None) -> ChatResult:
        model = self.chat_model()
        if tools:
            kw = {"tool_choice": tool_choice} if tool_choice else {}
            model = model.bind_tools([to_openai_tool(t) for t in tools], **kw)
        msg = model.invoke(_messages(messages))
        um = getattr(msg, "usage_metadata", None) or {}
        meta = getattr(msg, "response_metadata", None) or {}
        extra = getattr(msg, "additional_kwargs", None) or {}
        return ChatResult(
            text=_text(msg.content),
            tool_calls=[{"name": c["name"], "args": c["args"], "id": c.get("id")}
                        for c in (getattr(msg, "tool_calls", None) or [])],
            usage={**{k: int(um[k]) for k in ("input_tokens", "output_tokens", "total_tokens")
                      if k in um}, **cache_usage(msg)},
            finish_reason=meta.get("finish_reason") or meta.get("stop_reason"),
            reasoning=extra.get("reasoning_content") or extra.get("reasoning"))

    # --- provenance ----------------------------------------------------------------------
    def describe(self) -> dict[str, Any]:
        s = self.spec
        out: dict[str, Any] = {"name": s.name, "provider": s.provider, "model": s.model,
                               "temperature": s.temperature, "max_tokens": s.max_tokens}
        if cache_ttl(s):                 # only when on: run.json is unchanged with caching off
            out["prompt_caching"] = {"ttl": cache_ttl(s), "mode": "automatic (top-level cache_control)"}
        if s.provider != "openai_compat":
            return out
        out.update({"base_url_env": s.base_url_env, "server": "LiteLLM proxy in front of vLLM",
                    "models_entry": None, "upstream_model": None,
                    "vllm_version": "unknown", "quantization": "unknown", "tool_parser": "unknown"})
        try:
            base = self.base_url()
            models = requests.get(f"{base}/models", headers=NGROK_HEADERS, timeout=30).json()
            out["models_entry"] = next((m for m in models.get("data", []) if m["id"] == s.model), None)
            info = requests.get(f"{base}/model/info", headers=NGROK_HEADERS, timeout=30).json()
            entry = next((m for m in info.get("data", []) if m.get("model_name") == s.model), None)
            if entry:
                up = (entry.get("litellm_params") or {}).get("model", "")
                up = up.split("/", 1)[1] if up.startswith("openai/") else up
                out["upstream_model"] = up
                out["max_input_tokens"] = (entry.get("model_info") or {}).get("max_input_tokens")
                q = next((p for p in up.replace("-", ".").split(".") if p.startswith(("w4a", "w8a", "fp8", "awq", "gptq"))), None)
                if q:
                    out["quantization"] = q
        except (requests.RequestException, RuntimeError, ValueError):
            pass
        return out


def make_provider(name: str, models: dict[str, ModelSpec] | None = None,
                  chat_model: Any = None) -> Provider:
    models = models or load_models()
    if name not in models:
        raise ValueError(f"unknown model {name!r}; expected one of {sorted(models)}")
    return Provider(models[name], chat_model=chat_model)
