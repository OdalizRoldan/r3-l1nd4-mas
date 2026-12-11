"""Prompts of the single-agent graph (RDS-053), shared by every knowledge backend.

One system prompt template. The only part that changes with the knowledge backend is the
knowledge block (contract §11, FR1): a sentence that tool access exists (``kg``, ``rag``),
the serialised KG (``kg_text``) or a sentence that no structural knowledge is given
(``none``). The tool schemas come from ``agent_v2.knowledge.interface.TOOL_SPECS`` for both
tool backends. No prompt names a system, a backend, or a service; tests enforce it (RDS-043).

The case message carries what contract §3 gives every arm: the candidate list with each
entity's kind, time 0 (the injection time), the SLI entity and the L0 evidence (evidence
items, onsets, availability and the evidence-only pre-ranking).
"""
from __future__ import annotations

import json

from agent_v2.scoring.closed_set import MAX_RANK

SYSTEM_TEMPLATE = """You are a site reliability engineer doing root-cause analysis of one incident in a microservice system.

A fault was injected into exactly one application service at time 0. Your task is to rank the candidate services by how likely each is to be the root cause.

Evidence. The case input lists the candidate services, the other entities (for example data stores), the user-facing entry service, and the evidence computed for the window around time 0: anomalous metric series, log templates, trace edge statistics, anomaly onset times (seconds relative to time 0) and a ranking computed from that evidence alone. Use the evidence tools to read the details of any entity.

{knowledge_block}

Validation. Call verify_hypothesis on your leading hypothesis before answering. It checks the hypothesis against the observed topology and the onset times. Your answer is recorded as confirmed only if your rank-1 service is CONFIRMED; if it is not, you will be told why and may revise. The check can fail to confirm any candidate (for example INCONCLUSIVE when the observed topology is incomplete): do not keep checking every candidate in that case; give your best ranking, which is then recorded as unconfirmed. Use "abstain" only if you cannot rank the candidates at all.

Answer. When you are done, reply with one JSON object and nothing else: no code fence, no text before or after it. It must have exactly these keys:
- "case_id": the case id given in the case input;
- "status": "incident", "no_incident" or "abstain";
- "ranking": up to {max_rank} objects {{"service": <candidate name>, "score": <number in [0, 1]>}}, most likely first; only candidate service names, each at most once;
- "rejected": objects {{"service": <name>, "reason": <short text>, "evidence_ids": [<ids>]}} for hypotheses you ruled out;
- "claimed_edges": [caller, callee] pairs your explanation relies on;
- "affected_services": services you consider affected by the fault;
- "evidence_ids": ids of the evidence items that support your ranking;
- "validation": "not_run" (the system sets the final value).
Use canonical names exactly as written in the case input."""

KNOWLEDGE_TOOLS = ("Structural knowledge. You can query structural knowledge about the system "
                   "with the knowledge tools (dependencies, dependents, paths, data stores, "
                   "service descriptions). Their answers describe how the system is built; "
                   "the evidence describes what happened in this incident.")
KNOWLEDGE_TEXT = ("Structural knowledge. The structural knowledge about the system is given "
                  "below. It describes how the system is built; the evidence describes what "
                  "happened in this incident.\n\n{context}")
KNOWLEDGE_NONE = ("Structural knowledge. No structural knowledge about the system is given "
                  "beyond the case input and the evidence.")

BUDGET_NOTE = ("Budget: the step budget for this case is nearly used up. Do not call more "
               "tools. Reply now with the final JSON object.")
NOT_CONFIRMED_NOTE = ("Your rank-1 service {service!r} was not confirmed by the consistency "
                      "check: {status}, {reason}. Unexplained anomalous services: "
                      "{unexplained}. Revise your analysis and reply with a new final JSON "
                      "object.")


def knowledge_block(backend: str, context: str = "") -> str:
    if backend in ("kg", "rag"):
        return KNOWLEDGE_TOOLS
    if backend == "kg_text":
        return KNOWLEDGE_TEXT.format(context=context)
    if backend == "none":
        return KNOWLEDGE_NONE
    raise ValueError(f"unknown backend {backend!r}")


def system_prompt(backend: str, context: str = "", with_l3: bool = True) -> str:
    text = SYSTEM_TEMPLATE.format(knowledge_block=knowledge_block(backend, context),
                                  max_rank=MAX_RANK)
    if not with_l3:
        # A7 (no L3): the validation paragraph is removed, nothing else changes.
        start = text.index("Validation.")
        text = text[:start] + text[text.index("Answer."):]
    return text


def _item(e: dict) -> dict:
    keep = ("id", "entity", "modality", "max_abs_z", "direction", "appeared", "new",
            "template", "count_normal", "count_anomalous", "p99_ratio", "t")
    return {k: e[k] for k in keep if k in e}


def case_message(cache: dict) -> str:
    """The case input every arm receives (contract §3), as JSON text."""
    entities = [{"name": n, "kind": v["kind"], "candidate": n in cache["candidates"],
                 "onset": v["onset"]} for n, v in sorted(cache["entities"].items())]
    missing = [c for c in cache["candidates"] if c not in cache["entities"]]
    entities += [{"name": c, "kind": "service", "candidate": True, "onset": None}
                 for c in sorted(missing)]
    body = {
        "case_id": cache["case_id"],
        "time_0": "fault injection time; all times are seconds relative to it",
        "window_s": {"normal": cache["window"]["w_n"], "anomalous": cache["window"]["w_a"]},
        "candidates": sorted(cache["candidates"]),
        "entry_service": cache["sli"],
        "entities": entities,
        "availability": cache["availability"],
        "anomalous_entities": cache["anomalous_entities"],
        "evidence": [_item(e) for e in cache["evidence"]],
        "evidence_only_ranking": [{"service": r["service"], "score": r["score"],
                                   "onset": r["onset"]} for r in cache["prerank"]],
    }
    return "Case input:\n" + json.dumps(body, ensure_ascii=False, indent=1)
