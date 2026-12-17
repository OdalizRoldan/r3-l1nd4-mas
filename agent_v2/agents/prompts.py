"""Prompts of the single-agent graph (RDS-053), shared by every knowledge backend.

One system prompt template. The only part that changes with the knowledge backend is the
knowledge block (contract §11, FR1): a sentence that tool access exists (``kg``, ``rag``),
the serialised KG (``kg_text``) or a sentence that no structural knowledge is given
(``none``). The tool schemas come from ``agent_v2.knowledge.interface.TOOL_SPECS`` for both
tool backends. No prompt names a system, a backend, or a service; tests enforce it (RDS-043).

The case message is the reduced case input of option C (author's decision 2026-12-16,
spec 008 RCE-011 iteration 4), identical for every LLM arm: case id, time 0 (the injection
time), the windows, the candidate list, the SLI entity, every entity with its kind and
candidate flag, and which signals are available. It carries no evidence: the L0 evidence
items, the anomalous entities and the onsets are read through tools (single agent: its
evidence tools; hierarchical: the evidence agents; B2: its own tools). The evidence-only
pre-ranking is given to no LLM arm; it exists only as the deterministic arms A8/A8b.
"""
from __future__ import annotations

import json

from agent_v2.scoring.closed_set import MAX_RANK

SYSTEM_TEMPLATE = """You are a site reliability engineer doing root-cause analysis of one incident in a microservice system.

A fault was injected into exactly one application service at time 0. Your task is to rank the candidate services by how likely each is to be the root cause.

Evidence. The case input lists the candidate services, the other entities (for example data stores), the user-facing entry service and which kinds of evidence are available. It does not contain the evidence itself: anomalous metric series, log templates, trace edge statistics and anomaly onset times (seconds relative to time 0), computed for the window around time 0. Read the evidence with the evidence tools: get_evidence_summary lists the entities with an anomaly, their onsets and the evidence items; the other evidence tools give the details of one entity.

{knowledge_block}

Validation. Call verify_hypothesis on your leading hypothesis before answering. It checks the hypothesis against the observed topology and the onset times; it does not prove it. CONFIRMED means "consistent with the evidence": several candidates can be CONFIRMED in the same case, typically the true cause and the services that call it, because a fault propagates from a service to its callers. When more than one candidate is consistent, prefer the one whose own anomaly is not explained by an anomalous service it calls, and use the evidence (onsets, the kind of anomaly, error logs, trace latency and errors) to decide. REJECTED means the evidence contradicts the hypothesis: never put a REJECTED service at rank 1. INCONCLUSIVE means the check cannot decide (for example when the user-facing entry service shows no anomaly); it is not evidence against the hypothesis. Services without an anomaly are REJECTED by construction, so do not check them. Your answer is recorded as confirmed only if your rank-1 service is CONFIRMED; otherwise you may be told why and may revise, keeping your hypothesis if the evidence still supports it. Use "abstain" only if you cannot rank the candidates at all.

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
                      "{unexplained}. {advice} Reply with a final JSON object.")
ADVICE_REJECTED = ("The evidence contradicts this hypothesis: move it below a service that "
                   "the check does not reject.")
ADVICE_INCONCLUSIVE = ("This is not evidence against the hypothesis: keep it at rank 1 if the "
                       "evidence still supports it best; change the ranking only if another "
                       "candidate is better supported.")
ADVICE = {"REJECTED": ADVICE_REJECTED, "INCONCLUSIVE": ADVICE_INCONCLUSIVE}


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


CASE_INPUT_KEYS = ("case_id", "time_0", "window_s", "candidates", "entry_service",
                   "entities", "availability")


def case_message(cache: dict) -> str:
    """The reduced case input every LLM arm receives (option C, 2026-12-16), as JSON text.

    No evidence items, no anomalous-entity list, no onsets, no evidence-only ranking: the
    task stays well posed (the candidates, the entities and the entry service define it)
    and the evidence is reached only through each architecture's tools.
    """
    entities = [{"name": n, "kind": v["kind"], "candidate": n in cache["candidates"]}
                for n, v in sorted(cache["entities"].items())]
    missing = [c for c in cache["candidates"] if c not in cache["entities"]]
    entities += [{"name": c, "kind": "service", "candidate": True} for c in sorted(missing)]
    body = {
        "case_id": cache["case_id"],
        "time_0": "fault injection time; all times are seconds relative to it",
        "window_s": {"normal": cache["window"]["w_n"], "anomalous": cache["window"]["w_a"]},
        "candidates": sorted(cache["candidates"]),
        "entry_service": cache["sli"],
        "entities": entities,
        "availability": cache["availability"],
    }
    assert tuple(body) == CASE_INPUT_KEYS
    return "Case input:\n" + json.dumps(body, ensure_ascii=False, indent=1)


def evidence_summary(cache: dict) -> dict:
    """What the removed case-input fields carried, minus the pre-ranking: the entities with
    an L0 anomaly (kind, onset over all modalities) and every evidence item. Returned by the
    single agent's ``get_evidence_summary`` and by B2's ``get_l0_summary`` without an
    entity; never given to the hierarchical orchestrator (it mixes modalities)."""
    ents = cache["entities"]
    return {"anomalous_entities": [{"entity": n, "kind": ents[n]["kind"] if n in ents
                                    else "service",
                                    "onset": ents[n]["onset"] if n in ents else None}
                                   for n in cache["anomalous_entities"]],
            "evidence": [_item(e) for e in cache["evidence"]]}


# --- hierarchical graph (RDS-052) ------------------------------------------------------
# The orchestrator prompt is SYSTEM_TEMPLATE with this one sentence replaced, so it stays
# identical across knowledge backends modulo the knowledge block.
SINGLE_EVIDENCE_SENTENCE = ("Read the evidence with the evidence tools: get_evidence_summary "
                            "lists the entities with an anomaly, their onsets and the evidence "
                            "items; the other evidence tools give the details of one entity.")
DELEGATION_SENTENCE = ("Read the evidence by delegating to the evidence agents: {agents}. Each "
                       "one sees only its own kind of evidence for this case (which entities "
                       "are anomalous in it and from when) and answers your question in text, "
                       "citing evidence ids.")
AGENT_PHRASES = {"metrics": "ask_metrics_agent (metric series)",
                 "logs": "ask_logs_agent (log templates)",
                 "traces": "ask_traces_agent (trace call edges and the observed topology)"}
ASK_DESCRIPTIONS = {
    "metrics": "Ask the metrics evidence agent a question about the anomalous metric series "
               "of this case. It answers in text, citing evidence ids.",
    "logs": "Ask the logs evidence agent a question about the log templates of this case. "
            "It answers in text, citing evidence ids.",
    "traces": "Ask the traces evidence agent a question about the observed call edges, their "
              "latency and counts, and the observed topology of this case. It answers in "
              "text, citing evidence ids.",
}

EVIDENCE_AGENT_TEMPLATE = """You are an evidence analyst for the root-cause analysis of one incident in a microservice system. A fault was injected into one application service at time 0; all times are seconds relative to it.

You see only the {modality} evidence of this case: {what}. Use your tools to read the details of the entities the question is about. Do not guess about other kinds of evidence and do not name a root cause unless the {modality} evidence alone supports it.

Answer the question in a few short sentences or bullet points: which entities show what, when it starts relative to time 0, and the ids of the evidence items you rely on. Use canonical names exactly as written in the input."""
MODALITY_WHAT = {"metrics": "anomalous metric series per entity",
                 "logs": "log templates per entity with normal and anomalous counts",
                 "traces": "observed call edges with counts and latency, and the observed "
                           "topology"}
SUB_BUDGET_NOTE = ("Budget: answer the question now with what you have read; do not call "
                   "more tools.")


def orchestrator_prompt(backend: str, context: str = "", agents=("metrics", "logs", "traces"),
                        with_l3: bool = True) -> str:
    text = system_prompt(backend, context, with_l3)
    if SINGLE_EVIDENCE_SENTENCE not in text:
        raise AssertionError("single-agent evidence sentence not found in the template")
    phrase = ", ".join(AGENT_PHRASES[a] for a in agents)
    return text.replace(SINGLE_EVIDENCE_SENTENCE, DELEGATION_SENTENCE.format(agents=phrase))


def evidence_agent_prompt(modality: str) -> str:
    return EVIDENCE_AGENT_TEMPLATE.format(modality=modality, what=MODALITY_WHAT[modality])


def evidence_case_message(cache: dict, modality: str) -> str:
    """What an evidence agent sees: entities and its own modality only.

    No onsets and no evidence-only ranking: both combine all modalities.
    """
    avail = cache["availability"]
    if modality == "logs":
        available = bool(avail.get("logs"))
    elif modality == "traces":
        available = bool(avail.get("traces"))
    else:
        available = True
    body = {
        "case_id": cache["case_id"],
        "candidates": sorted(cache["candidates"]),
        "entry_service": cache["sli"],
        "entities": [{"name": n, "kind": v["kind"]} for n, v in sorted(cache["entities"].items())],
        "modality": modality,
        "available": available,
        "evidence": [_item(e) for e in cache["evidence"] if e.get("modality") == modality],
    }
    return "Case input:\n" + json.dumps(body, ensure_ascii=False, indent=1)
