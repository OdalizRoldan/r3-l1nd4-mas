"""S5 curated source: hand-written edges, each with a mandatory justification.

File format (YAML):

    edges:
      - type: CALLS            # one of model.EDGE_TYPES
        src: Frontend
        dst: CartService
        method: EmptyCart      # CALLS / EXPOSES only
        justification: "why the automatic sources cannot resolve it"
        reference: "file:line, URL or document"
        author: "who curated it"

Entries without `justification`, `reference` or `author` are rejected
(rule R-CUR, spec 007 plan section 3).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from agent_v2.kg.model import EDGE_TYPES, Candidate, Evidence, ProfileError

REQUIRED = ("type", "src", "dst", "justification", "reference", "author")


def load(path: Path, node_names: set[str]) -> dict[str, Any]:
    if not path.exists():
        return {"candidates": [], "path": None}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for i, e in enumerate(raw.get("edges") or []):
        missing = [k for k in REQUIRED if not str(e.get(k, "")).strip()]
        if missing:
            raise ProfileError(f"curated edge #{i} missing {missing}")
        if e["type"] not in EDGE_TYPES:
            raise ProfileError(f"curated edge #{i}: unknown type {e['type']!r}")
        for end in ("src", "dst"):
            if e["type"] != "EXPOSES" or end == "src":
                if e[end] not in node_names:
                    raise ProfileError(f"curated edge #{i}: unknown node {e[end]!r}")
        out.append(Candidate(e["type"], e["src"], e["dst"], e.get("method"), Evidence(
            "S5", "curated", e["reference"], f"{e['justification']} (by {e['author']})")))
    return {"candidates": out, "path": path.as_posix()}
