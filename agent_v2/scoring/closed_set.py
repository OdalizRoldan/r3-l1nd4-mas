"""Scorer for the LLM arms: output validation against the closed candidate set (RDS-050).

Contract: ``specs/007-redesign-v2/spec.md`` (output schema, FR5) and
``specs/007-redesign-v2/contracts/l0_and_interface.md`` §2. Spec 008 §3 fixes how
failures count.

Differences from ``rcaeval_metrics`` (kept for the classical baselines B1):

- No folding. Every name in ``ranking`` must be a canonical service name of the case's
  system, exactly as in ``agent_v2.evidence.entities.CANDIDATES``. A datastore
  (``redis-cart``, ``ts-order-mongo``), an alias (``frontendservice``), a different case
  (``CheckoutService``) or an unknown name makes the whole output a ``format_failure``.
  Nothing is repaired.
- Envelope (author's decisions 2026-12-28/29, preregistered): before ``json.loads``,
  ``extract_reply_json`` removes one code fence wrapping the reply and/or text before a JSON
  object that ends the reply. Same rule for every model and arm. It removes a wrapper only;
  the JSON is never edited, and text after the JSON or invalid JSON is still a
  ``format_failure``.
- Perturbed runs pass ``back_map`` (renamed -> original name); it is applied to the ranking
  before validation (FR15). A renamed name missing from the map is a ``format_failure``.
- Outcomes are ``scored`` (``status == incident`` with a valid ranking), ``abstain``,
  ``no_incident``, ``format_failure`` or ``error`` (provider/runtime error, no output).

Two views of AC@k (spec 008 §3): ``primary`` counts every non-scored outcome as a miss
over all cases; ``answered`` drops them (sensitivity). Chance for the LLM arms is
recomputed over the closed set (``chance_closed``).

This module must not import any LLM client (RDS-055, enforced by a test).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from agent_v2.evidence.entities import CANDIDATES
from agent_v2.scoring.rcaeval_metrics import hits_at, summarize

MAX_RANK = 5
STATUSES = ("incident", "no_incident", "abstain")
VALIDATIONS = ("confirmed", "unconfirmed", "not_run")
REQUIRED = ("case_id", "status", "ranking", "rejected", "claimed_edges",
            "affected_services", "evidence_ids", "validation")
OUTCOMES = ("scored", "abstain", "no_incident", "format_failure", "error")


def strip_one_fence(text: str) -> tuple[str, bool]:
    """Remove one code fence that wraps the whole reply; return (body, fence_removed).

    Only an opening line ```` ``` ```` or ```` ```json ```` at the very start and a closing
    ```` ``` ```` at the very end are removed; the JSON is not touched.
    """
    t = text.strip()
    if not (t.startswith("```") and t.endswith("```") and len(t) >= 6):
        return t, False
    body = t[3:-3]
    first, nl, rest = body.partition("\n")
    if first.strip().lower() in ("", "json"):
        body = rest if nl else ""
    elif not first.lstrip().startswith("{"):
        return t, False
    if "```" in body:
        return t, False
    return body.strip(), True


_DECODER = json.JSONDecoder()


def extract_reply_json(text: str) -> tuple[str, str | None]:
    """Envelope rule (author's decisions 2026-12-28/29, preregistered, every model and arm).

    Returns ``(body, envelope)``; ``body`` goes to ``json.loads``. ``envelope`` is ``None``
    (bare reply, or nothing could be extracted: the reply is returned as is and fails),
    ``"fence"`` (one code fence wraps the whole reply), ``"prose"`` (text, then one JSON
    object that ends the reply) or ``"prose+fence"`` (text, then one fenced JSON object that
    ends the reply). The JSON itself is never edited; the discarded text stays in the
    transcript. Anything after the JSON object is not removed, so such a reply fails.
    """
    t = text.strip()
    try:
        json.loads(t)
        return t, None
    except json.JSONDecodeError:
        pass
    body, fenced = strip_one_fence(t)
    if fenced:
        return body, "fence"
    kind, tail = "prose", t
    if t.endswith("```"):  # prose, then one fence that closes the reply
        open_at = t.rfind("```", 0, len(t) - 3)
        if open_at < 0:
            return t, None
        body, fenced = strip_one_fence(t[open_at:])
        if not fenced:
            return t, None
        kind, tail = "prose+fence", body
    i = tail.find("{")
    while i >= 0:  # the earliest "{" whose object runs exactly to the end of the reply
        try:
            obj, end = _DECODER.raw_decode(tail, i)
            if end == len(tail) and isinstance(obj, dict):
                return tail[i:], kind
        except json.JSONDecodeError:
            pass
        i = tail.find("{", i + 1)
    return t, None


@dataclass(frozen=True)
class Outcome:
    case_id: str
    outcome: str                      # one of OUTCOMES
    ranking: tuple[str, ...] = ()     # canonical services, original names, at most 5
    errors: tuple[str, ...] = field(default_factory=tuple)


def _is_str_list(x: Any) -> bool:
    return isinstance(x, list) and all(isinstance(s, str) for s in x)


def validate(output: Any, system: str, case_id: str,
             back_map: Mapping[str, str] | None = None) -> Outcome:
    """Validate one arm output; never raises on bad input, returns ``format_failure``."""
    cands = CANDIDATES[system]
    errs: list[str] = []
    if not isinstance(output, dict):
        return Outcome(case_id, "format_failure", errors=("output is not a JSON object",))
    missing = [k for k in REQUIRED if k not in output]
    if missing:
        errs.append(f"missing keys: {missing}")
    extra = sorted(set(output) - set(REQUIRED))
    if extra:
        errs.append(f"unknown keys: {extra}")
    if output.get("case_id") != case_id:
        errs.append("case_id does not match the case")
    status = output.get("status")
    if status not in STATUSES:
        errs.append(f"status {status!r} not in {STATUSES}")
    if output.get("validation") not in VALIDATIONS:
        errs.append(f"validation {output.get('validation')!r} not in {VALIDATIONS}")

    ranking: list[str] = []
    raw = output.get("ranking")
    if not isinstance(raw, list):
        errs.append("ranking is not a list")
    else:
        if len(raw) > MAX_RANK:
            errs.append(f"ranking has {len(raw)} entries (max {MAX_RANK})")
        for i, item in enumerate(raw):
            if not isinstance(item, dict) or set(item) != {"service", "score"}:
                errs.append(f"ranking[{i}] must be {{service, score}}")
                continue
            name, score = item["service"], item["score"]
            if not isinstance(score, (int, float)) or isinstance(score, bool) \
                    or not math.isfinite(score):
                errs.append(f"ranking[{i}].score is not a finite number")
            if not isinstance(name, str):
                errs.append(f"ranking[{i}].service is not a string")
                continue
            if back_map is not None:
                if name not in back_map:
                    errs.append(f"ranking[{i}].service {name!r} not in the rename map")
                    continue
                name = back_map[name]
            if name not in cands:
                errs.append(f"ranking[{i}].service {name!r} is not a candidate of {system}")
                continue
            if name in ranking:
                errs.append(f"ranking[{i}].service {name!r} is repeated")
                continue
            ranking.append(name)

    rej = output.get("rejected")
    if not (isinstance(rej, list) and all(
            isinstance(r, dict) and isinstance(r.get("service"), str)
            and isinstance(r.get("reason"), str) and _is_str_list(r.get("evidence_ids"))
            for r in rej)):
        errs.append("rejected must be a list of {service, reason, evidence_ids}")
    edges = output.get("claimed_edges")
    if not (isinstance(edges, list) and all(_is_str_list(e) and len(e) == 2 for e in edges)):
        errs.append("claimed_edges must be a list of [caller, callee]")
    for k in ("affected_services", "evidence_ids"):
        if not _is_str_list(output.get(k)):
            errs.append(f"{k} must be a list of strings")
    if status == "incident" and not ranking and not errs:
        errs.append("status incident with an empty ranking")

    if errs:
        return Outcome(case_id, "format_failure", errors=tuple(errs))
    if status == "incident":
        return Outcome(case_id, "scored", tuple(ranking))
    return Outcome(case_id, status, tuple(ranking))


def error(case_id: str, reason: str) -> Outcome:
    """A run that produced no output (provider error, budget crash)."""
    return Outcome(case_id, "error", errors=(reason,))


def score(outcomes: Iterable[Outcome], answers: Mapping[str, str],
          view: str = "primary") -> dict:
    """AC@1..5 and Avg@5. ``primary``: failures are misses; ``answered``: dropped."""
    if view not in ("primary", "answered"):
        raise ValueError(f"unknown view {view!r}")
    outs = list(outcomes)
    ids = [o.case_id for o in outs]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate case ids")
    unknown = set(ids) - set(answers)
    if unknown:
        raise ValueError(f"no answer for {sorted(unknown)[:3]}")
    counts = {k: sum(o.outcome == k for o in outs) for k in OUTCOMES}
    rows = []
    for o in outs:
        if o.outcome == "scored":
            rows.append(hits_at(list(o.ranking), answers[o.case_id], MAX_RANK))
        elif view == "primary":
            rows.append([0] * MAX_RANK)
    res = summarize(rows, MAX_RANK) if rows else {"n": 0}
    return {"view": view, "n_cases": len(outs), "outcomes": counts, **res}


def chance_closed(system: str, max_k: int = MAX_RANK) -> dict:
    """B0 over the closed candidate set: P(hit@k) = min(k, N) / N, identical for every case."""
    n = len(CANDIDATES[system])
    ac = {f"AC@{k}": min(k, n) / n for k in range(1, max_k + 1)}
    return {"N": n, **ac, f"Avg@{max_k}": sum(ac.values()) / max_k}
