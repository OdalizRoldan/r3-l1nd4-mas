"""Multi-provider chat model factory.

`create_llm_from_config(cfg)` builds the right LangChain chat model from the
config produced by `load_llm_config()`. Provider SDKs are imported lazily so
only the active provider's package needs to be installed.
"""

import os


def create_llm_from_config(cfg: dict):
    """Return a LangChain chat model for the resolved provider. Traceable via LangSmith."""
    provider    = cfg["provider"]
    model       = cfg["resolved_model"]
    temperature = cfg.get("temperature", 0.0)
    max_tokens  = cfg.get("max_tokens", 1024)
    api_key     = cfg.get("resolved_api_key")
    tags        = ["rag-baseline", f"provider:{provider}", f"model:{model}"]

    # Optional resilience knobs. Absent from cfg -> SDK defaults, so the baseline (whose
    # cfg never sets these) stays byte-identical; only callers that opt in (the MAS and its
    # eval runner) get a bounded per-request timeout + retry cap, so a network blip can't
    # hang a long run for minutes.
    resilience: dict = {}
    if cfg.get("request_timeout") is not None:
        resilience["timeout"] = cfg["request_timeout"]
    if cfg.get("max_retries") is not None:
        resilience["max_retries"] = cfg["max_retries"]

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model=model, temperature=temperature, max_tokens=max_tokens,
            api_key=api_key, tags=tags, **resilience,
        )

    if provider == "deepseek":
        from langchain_openai import ChatOpenAI
        block = cfg.get("deepseek", {}) or {}
        return ChatOpenAI(
            model=model, temperature=temperature, max_tokens=max_tokens, api_key=api_key,
            base_url=block.get("base_url") or "https://api.deepseek.com", tags=tags,
            **resilience,
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        block = cfg.get("openai", {}) or {}
        return ChatOpenAI(
            model=model, temperature=temperature, max_tokens=max_tokens, api_key=api_key,
            base_url=block.get("base_url"), tags=tags, **resilience,
        )

    if provider == "local":
        from langchain_openai import ChatOpenAI
        block = cfg.get("local", {}) or {}
        base_url = block.get("base_url")
        if not base_url:
            raise ValueError("llm.local.base_url missing in config/llm.yaml")
        return ChatOpenAI(
            model=model, temperature=temperature, max_tokens=max_tokens, api_key=api_key,
            base_url=base_url, tags=tags, **resilience,
        )

    if provider == "bedrock":
        # Misma interfaz LangChain que el resto: el grafo LangGraph, las tools y el conteo
        # de tokens (usage_metadata) no cambian. Credenciales: cadena estandar de AWS
        # (perfil/SSO/variables), nunca en el repo.
        from botocore.config import Config
        from langchain_aws import ChatBedrockConverse
        block = cfg.get("bedrock", {}) or {}
        boto_cfg = Config(
            read_timeout=cfg.get("request_timeout") or 120,
            retries={"max_attempts": (cfg.get("max_retries") or 2) + 1, "mode": "adaptive"},
        )
        return ChatBedrockConverse(
            model=model, temperature=temperature, max_tokens=max_tokens,
            region_name=cfg.get("resolved_region") or block.get("region") or "us-east-1",
            credentials_profile_name=os.getenv("AWS_PROFILE") or block.get("profile"),
            config=boto_cfg, tags=tags,
        )

    if provider == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(
            model=model, temperature=temperature, max_tokens=max_tokens,
            api_key=api_key, tags=tags,
        )

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            model=model, temperature=temperature, max_output_tokens=max_tokens,
            google_api_key=api_key, tags=tags,
        )

    if provider == "ollama":
        from langchain_ollama import ChatOllama
        block = cfg.get("ollama", {}) or {}
        return ChatOllama(
            model=model, temperature=temperature,
            base_url=block.get("host", "http://localhost:11434"),
            num_predict=block.get("num_predict", max_tokens),
        )

    raise ValueError(f"Unsupported provider: {provider}")
