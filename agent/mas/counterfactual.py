"""Capa 3 — deterministic counterfactual validation (RF6).

Verifies a candidate root-cause hypothesis WITHOUT an LLM (RNF3): it simulates the
service's failure on the System KG and checks the predicted symptoms against the OBSERVED
logs. A hypothesis is REJECTED when it cannot explain an observed failure (a failing
service that does not depend on it) or when it predicts the failure of a service the logs
show as healthy. This is the mechanism that would have killed the baseline's `redis-cart`
false positive on S4.

Pure graph + log analysis — no model, no randomness — so a given (hypothesis, logs) always
yields the same verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rag_agent.kg_client import build_service_vocab, extract_services

from .kg_tools import KGTools

# Severity is taken from the "[<ts> SEVERITY]" bracket, not from the message text, so a
# message that merely contains the word "error" (e.g. "rpc error code=...") is not
# misread as a failing line.
_FAIL_SEVERITY = ("error]", "warn]")
_OK_MARKERS = ("200 ok", "returning 200", "unaffected", "operating normally", " normally")


@dataclass
class CounterfactualResult:
    hypothesis: str
    verdict: str                       # "confirmed" | "rejected"
    reason: str
    predicted_failing: list[str] = field(default_factory=list)
    observed_failing: list[str] = field(default_factory=list)
    observed_healthy: list[str] = field(default_factory=list)
    under_explained: list[str] = field(default_factory=list)   # observed-failing not predicted
    over_predicted: list[str] = field(default_factory=list)     # predicted-failing but observed-healthy

    @property
    def rejected(self) -> bool:
        return self.verdict == "rejected"

    def as_dict(self) -> dict:
        return {
            "hypothesis": self.hypothesis,
            "verdict": self.verdict,
            "reason": self.reason,
            "predicted_failing": self.predicted_failing,
            "observed_failing": self.observed_failing,
            "observed_healthy": self.observed_healthy,
            "under_explained": self.under_explained,
            "over_predicted": self.over_predicted,
        }


def parse_log_health(logs: list[str], services) -> tuple[set[str], set[str]]:
    """Deterministically split the services mentioned in `logs` into (failing, healthy).
    A service named on an ERROR/WARN line is failing; one named on an INFO line carrying a
    health marker (200 OK / unaffected / operating normally) is healthy."""
    failing: set[str] = set()
    healthy: set[str] = set()
    canon = {s: s.lower() for s in services}
    for line in logs:
        low = line.lower()
        is_fail = any(sev in low for sev in _FAIL_SEVERITY)
        is_ok = ("info]" in low) and any(m in low for m in _OK_MARKERS)
        for svc, svc_low in canon.items():
            if svc_low in low:
                if is_fail:
                    failing.add(svc)
                elif is_ok:
                    healthy.add(svc)
    return failing, healthy


def simulate_failure(kg: KGTools, svc: str) -> set[str]:
    """Predicted failing set if `svc` goes down = {svc} ∪ its transitive upstream callers
    (deterministic graph reachability via blast_radius)."""
    return {svc, *kg.blast_radius(svc).data}


def _canonical(name: str, services) -> str | None:
    """Map a free-form service mention (e.g. 'paymentservice', 'the Payment Service') to its
    canonical KG name, so set operations against the (canonical) log-derived sets line up."""
    matches = extract_services(name, build_service_vocab(tuple(services)))
    return sorted(matches)[0] if matches else None


def verify_hypothesis(kg: KGTools, logs: list[str], hypothesis: str,
                      services=None) -> CounterfactualResult:
    """Confirm or reject `hypothesis` as the sole root cause, by contrasting the predicted
    failure set against the observed log health."""
    services = list(services) if services is not None else list(kg.kg.service_names())
    hypothesis = _canonical(hypothesis, services) or hypothesis
    failing, healthy = parse_log_health(logs, services)
    predicted = simulate_failure(kg, hypothesis)
    healthy_strict = healthy - failing             # a service named both ways is "affected"

    under = failing - predicted
    over = predicted & healthy_strict

    if under:
        verdict = "rejected"
        reason = (f"{hypothesis} no explica el fallo observado de {sorted(under)} "
                  f"(no dependen de {hypothesis}).")
    elif over:
        verdict = "rejected"
        reason = (f"{hypothesis} predice la caída de {sorted(over)}, pero los logs los "
                  f"muestran sanos.")
    else:
        verdict = "confirmed"
        reason = (f"consistente: la caída de {hypothesis} explica {sorted(failing)} "
                  f"sin contradecir servicios sanos.")

    return CounterfactualResult(
        hypothesis=hypothesis, verdict=verdict, reason=reason,
        predicted_failing=sorted(predicted), observed_failing=sorted(failing),
        observed_healthy=sorted(healthy_strict), under_explained=sorted(under),
        over_predicted=sorted(over),
    )
