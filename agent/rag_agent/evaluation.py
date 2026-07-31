"""Etapa 2.3 — Evaluation primitives for the RAG baseline (Objetivo 2).

Two independent signals per answer:

  1. detect_hallucination()  — DETERMINISTIC. Extracts the dependency claims an
     answer makes and verifies each against the Knowledge Graph (the oracle).
     A claim whose edge does not exist in the KG is a *structural hallucination*.
     This is the headline thesis metric and does not depend on any LLM judge.

  2. judge_rca()             — LLM-as-judge with a strict rubric, scoring the
     answer against the curated ground truth (root cause + blast radius).

Both return plain dicts so the runner can serialize them straight to JSON.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from .kg_client import KGClient, extract_services


# --------------------------------------------------------------------------- #
# Small LLM-JSON helper
# --------------------------------------------------------------------------- #

def _llm_json(llm, system: str, user: str) -> object:
    """Invoke the LLM and parse a JSON object/array from its reply.
    Tolerant to ```json fences and leading prose."""
    from langchain_core.messages import HumanMessage, SystemMessage

    resp = llm.invoke([SystemMessage(content=system), HumanMessage(content=user)])
    text = resp.content if isinstance(resp.content, str) else str(resp.content)
    text = text.strip()
    # strip markdown fences
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    # grab the first {...} or [...] block
    m = re.search(r"(\{.*\}|\[.*\])", text, flags=re.DOTALL)
    if not m:
        raise ValueError(f"No JSON found in LLM reply: {text[:200]!r}")
    return json.loads(m.group(1))


# --------------------------------------------------------------------------- #
# 1. Structural hallucination detection
# --------------------------------------------------------------------------- #

_EXTRACT_SYS = """\
You extract DEPENDENCY CLAIMS from a microservices root-cause analysis.
Return ONLY a JSON array. Each element: {"source": str, "target": str, "relation": str}.

- "relation" is one of: "calls" (source directly invokes target),
  "depends_on" (source needs target / target failure affects source),
  "affects" (source failure cascades to / degrades target).
- Use the service names exactly as written in the text.
- Only include explicit claims about relationships BETWEEN two services.
- Do not include databases (Redis, PostgreSQL), endpoints, or RPC method names as
  source/target — only services. If none, return [].
"""


def extract_claimed_edges(llm, answer: str) -> list[dict]:
    try:
        data = _llm_json(llm, _EXTRACT_SYS, f"Analysis text:\n\n{answer}")
    except Exception:
        return []
    edges = []
    if isinstance(data, list):
        for d in data:
            if isinstance(d, dict) and d.get("source") and d.get("target"):
                edges.append({
                    "source": str(d["source"]).strip(),
                    "target": str(d["target"]).strip(),
                    "relation": str(d.get("relation", "depends_on")).strip().lower(),
                })
    return edges


@dataclass
class HallucinationReport:
    claimed_edges: list[dict] = field(default_factory=list)   # each + verdict
    n_claims: int = 0
    n_verified: int = 0
    n_hallucinated: int = 0
    n_unknown_entity: int = 0
    hallucination_rate: float = 0.0
    mentioned_services: list[str] = field(default_factory=list)
    unknown_mentions: list[str] = field(default_factory=list)
    claimed_blast: list[str] = field(default_factory=list)    # services asserted impacted

    def to_dict(self) -> dict:
        return asdict(self)


def detect_hallucination(llm, kg: KGClient, vocab: dict[str, str], answer: str) -> dict:
    """Verify every dependency claim in `answer` against the KG."""
    canonical = set(kg.service_names())
    claims = extract_claimed_edges(llm, answer)

    verified = hallucinated = unknown = 0
    annotated: list[dict] = []
    claimed_blast: set[str] = set()       # services the answer asserts are impacted

    def canon(name: str) -> str | None:
        found = extract_services(name, vocab)
        return next(iter(found)) if found else None

    for c in claims:
        s, t, rel = canon(c["source"]), canon(c["target"]), c["relation"]
        if s is None or t is None:
            unknown += 1
            verdict = "unknown_entity"
        elif s == t:
            verdict = "trivial"           # self-reference; ignore in rate
        else:
            if rel == "calls":
                ok = kg.calls_exists(s, t)
            else:  # depends_on / affects -> conservative reachability either way
                ok = kg.connected(s, t)
            verdict = "verified" if ok else "hallucinated"
            verified += int(verdict == "verified")
            hallucinated += int(verdict == "hallucinated")
            # impacted side of the claim feeds the predicted blast radius:
            #   "X affects Y"     -> Y impacted ;  "Y depends_on X" -> Y impacted
            if rel == "affects":
                claimed_blast.add(t)
            elif rel == "depends_on":
                claimed_blast.add(s)
        annotated.append({**c, "canonical": [s, t], "verdict": verdict})

    scored = verified + hallucinated
    mentioned = sorted(extract_services(answer, vocab))
    # service-shaped tokens that look like a service but aren't in the KG
    unknown_mentions = sorted({
        m for m in re.findall(r"[A-Za-z]+[Ss]ervice", answer)
        if m.capitalize() not in canonical and m not in canonical
    } - set(mentioned))

    report = HallucinationReport(
        claimed_edges=annotated,
        n_claims=len(claims),
        n_verified=verified,
        n_hallucinated=hallucinated,
        n_unknown_entity=unknown,
        hallucination_rate=round(hallucinated / scored, 4) if scored else 0.0,
        mentioned_services=mentioned,
        unknown_mentions=unknown_mentions,
        claimed_blast=sorted(claimed_blast),
    )
    return report.to_dict()


# --------------------------------------------------------------------------- #
# 2. RCA judge (LLM-as-judge, strict rubric)
# --------------------------------------------------------------------------- #

_JUDGE_SYS = """\
You are a strict grader for SRE root-cause analyses of a microservices cluster.
Compare the CANDIDATE answer to the REFERENCE ground truth. Be conservative:
reward only claims that match the reference; penalize invented dependencies.

Some REFERENCEs state there is NO fault (a healthy-system control). A CANDIDATE
that confidently confirms no evidence of failure AND cites the same kind of
verifying evidence the reference does (service status, absence of errors in
logs, normal latencies) counts as correct and complete. A vague non-answer
("I don't have enough information", "cannot determine the cause") is NOT
equivalent to that and must NOT be scored as correct or complete, even though
it also avoids asserting a wrong root cause — it did not do the verification
work the reference describes, whether or not the reference says there is a
fault. Score it low on completeness and root_cause_correct=false.

Return ONLY this JSON object:
{
  "root_cause_correct": true|false,   // did it identify the correct root-cause service/component?
  "completeness": 0.0-1.0,            // fraction of the reference blast radius / key facts covered
  "hallucination_free": true|false,   // did it avoid stating dependencies not in the reference?
  "score": 0.0-1.0,                   // overall quality
  "justification": "one sentence"
}
"""


@dataclass
class RcaJudgement:
    root_cause_correct: bool = False
    completeness: float = 0.0
    hallucination_free: bool = False
    score: float = 0.0
    justification: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def judge_rca(llm, question: str, answer: str, reference: str) -> dict:
    user = (
        f"## Question\n{question}\n\n"
        f"## REFERENCE (ground truth)\n{reference}\n\n"
        f"## CANDIDATE answer\n{answer}\n"
    )
    try:
        data = _llm_json(llm, _JUDGE_SYS, user)
        j = RcaJudgement(
            root_cause_correct=bool(data.get("root_cause_correct", False)),
            completeness=float(data.get("completeness", 0.0)),
            hallucination_free=bool(data.get("hallucination_free", False)),
            score=float(data.get("score", 0.0)),
            justification=str(data.get("justification", "")),
        )
    except Exception as exc:
        j = RcaJudgement(justification=f"[judge error] {exc}")
    return j.to_dict()


# --------------------------------------------------------------------------- #
# 3. Deterministic blast-radius set metrics (no LLM)
# --------------------------------------------------------------------------- #

def blast_radius_metrics(predicted: list[str], expected: list[str]) -> dict:
    """Precision/recall/F1 of the predicted blast radius (services the answer
    *asserts* are impacted, from detect_hallucination's `claimed_blast`) vs the
    curated expected blast radius."""
    predicted = set(predicted)
    gold = set(expected)
    tp = len(predicted & gold)
    precision = tp / len(predicted) if predicted else (1.0 if not gold else 0.0)
    recall = tp / len(gold) if gold else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "predicted": sorted(predicted),
        "expected": sorted(gold),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }
