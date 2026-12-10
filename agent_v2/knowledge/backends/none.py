"""``none`` backend: no knowledge tools and no context (arm A6)."""
from __future__ import annotations

from agent_v2.knowledge.interface import KnowledgeBackend


class NoneBackend(KnowledgeBackend):
    name = "none"
