"""Small shared helpers for LLM message handling (text + token accounting)."""

from __future__ import annotations

from langchain_core.messages import AIMessage


def text_of(content) -> str:
    """Normalize message content (str or Anthropic content blocks) to plain text."""
    if isinstance(content, list):
        return " ".join(
            b.get("text", "") for b in content if isinstance(b, dict)
        ).strip()
    return content or ""


def sum_tokens(messages) -> tuple[int, int]:
    """Aggregate (input, output) tokens across every AIMessage in `messages`."""
    in_tok = out_tok = 0
    for m in messages:
        um = getattr(m, "usage_metadata", None)
        if isinstance(m, AIMessage) and um:
            in_tok += um.get("input_tokens", 0)
            out_tok += um.get("output_tokens", 0)
    return in_tok, out_tok
