"""Capa 2 — working memory of Findings (RF5) + reproducibility dump.

The Finding store is ephemeral per diagnosis: it holds the structured claims each
specialist derived from the System KG during this run — NOT a vector/knowledge store
(constitution §3.7). It is dumped to JSONL per run so we can show which agent contributed
what (a figure for the TFG) without re-injecting it as retrieval.
"""

from __future__ import annotations

import json
from pathlib import Path


def dump_findings_jsonl(path: str | Path, run_id: str, scenario_id: str | None,
                        findings: list[dict]) -> Path:
    """Append one JSONL line per finding: which agent claimed what, with how many edges."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for step, fnd in enumerate(findings):
            rec = {
                "run_id": run_id,
                "scenario_id": scenario_id,
                "step": step,
                "agent": fnd.get("agent"),
                "claim": fnd.get("claim"),
                "n_edges_cited": len(fnd.get("edges_cited", [])),
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path
