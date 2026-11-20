"""Multi-provider LLM config loader + LangSmith tracing setup.

Split (igual que el patrón de sentinel):
  - config/llm.yaml  -> provider + modelo + opciones (versionable, sin secretos)
  - .env             -> secretos (API keys, LangSmith)

`load_llm_config()` lee el YAML, valida el provider, resuelve la API key desde
el env y devuelve un cfg listo para `create_llm_from_config()` (en llm.py).
"""

import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT       = Path(__file__).parent.parent.parent
ENV_FILE   = ROOT / ".env"
CONFIG_DIR = ROOT / "config"
LLM_CONFIG = CONFIG_DIR / "llm.yaml"

# Retrieval / embeddings (no dependen del provider del LLM)
DEFAULT_TOP_K       = 5
DEFAULT_EMBED_MODEL = "nomic-embed-text"

SUPPORTED_PROVIDERS = {"anthropic", "deepseek", "openai", "gemini", "groq", "ollama", "local",
                       "bedrock"}

_DEFAULT_KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "deepseek":  "DEEPSEEK_API_KEY",
    "openai":    "OPENAI_API_KEY",
    "gemini":    "GOOGLE_API_KEY",
    "groq":      "GROQ_API_KEY",
}


def _setup_tracing(verbose: bool) -> bool:
    """Configure LangSmith from .env. Returns whether tracing is active."""
    tracing = os.getenv("LANGCHAIN_TRACING_V2", "").lower() == "true"
    key     = os.getenv("LANGCHAIN_API_KEY")
    project = os.getenv("LANGCHAIN_PROJECT", "r3l1nd4-project")

    if tracing and not key:
        print("[WARN] LANGCHAIN_TRACING_V2=true but LANGCHAIN_API_KEY missing — disabling tracing",
              file=sys.stderr)
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        tracing = False

    if verbose:
        print(f"[CONFIG] LangSmith tracing: {'ON' if tracing else 'OFF'} (project={project})",
              file=sys.stderr)
    return tracing


def load_llm_config(
    provider_override: str | None = None,
    model_override: str | None = None,
    config_path: str | Path | None = None,
    verbose: bool = True,
) -> dict:
    """Load config/llm.yaml, resolve the active provider's API key, and set up tracing.

    Optional overrides let the CLI pick a provider/model without editing the YAML.
    Fails fast (exit 1) on missing config or missing API key.
    """
    load_dotenv(ENV_FILE)

    path = Path(config_path) if config_path else LLM_CONFIG
    if not path.exists():
        print(f"[FAIL] LLM config not found: {path}", file=sys.stderr)
        sys.exit(1)

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if "llm" not in raw:
        print("[FAIL] config must have a top-level 'llm' key", file=sys.stderr)
        sys.exit(1)

    cfg = raw["llm"]
    provider = provider_override or cfg.get("provider")
    if provider not in SUPPORTED_PROVIDERS:
        print(f"[FAIL] llm.provider must be one of: {', '.join(sorted(SUPPORTED_PROVIDERS))}",
              file=sys.stderr)
        sys.exit(1)
    cfg["provider"] = provider

    block = cfg.get(provider, {}) or {}
    cfg["resolved_model"] = model_override or block.get("model") or cfg.get("model")
    if not cfg["resolved_model"]:
        print(f"[FAIL] no model defined for provider '{provider}' in {path}", file=sys.stderr)
        sys.exit(1)

    # Resolve API key (Ollama is local, needs none; "local" acepta key opcional;
    # Bedrock autentica con la cadena de credenciales de AWS, nunca con una key en .env)
    if provider == "ollama":
        cfg["resolved_api_key"] = "EMPTY"
    elif provider == "bedrock":
        cfg["resolved_api_key"] = None
        cfg["resolved_region"] = (os.getenv("AWS_REGION") or block.get("region")
                                  or "us-east-1")
    elif provider == "local":
        # Servidores OpenAI-compatible locales (vLLM) suelen aceptar cualquier key;
        # si LOCAL_API_KEY (o el api_key_env del bloque) no esta en .env, se usa "EMPTY".
        env_name = block.get("api_key_env")
        cfg["resolved_api_key"] = (os.getenv(env_name) if env_name else None) or "EMPTY"
    else:
        env_name = block.get("api_key_env") or _DEFAULT_KEY_ENV.get(provider)
        api_key  = os.getenv(env_name) if env_name else None
        if not api_key:
            print(f"[FAIL] {env_name} not set (add it to {ENV_FILE}) for provider '{provider}'",
                  file=sys.stderr)
            sys.exit(1)
        cfg["resolved_api_key"] = api_key

    cfg["tracing"] = _setup_tracing(verbose)
    if verbose:
        print(f"[CONFIG] provider={provider}  model={cfg['resolved_model']}  "
              f"temp={cfg.get('temperature', 0.0)}  max_tokens={cfg.get('max_tokens', 1024)}",
              file=sys.stderr)
    return cfg
