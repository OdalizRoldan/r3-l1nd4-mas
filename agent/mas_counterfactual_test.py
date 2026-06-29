"""MAS-040 — deterministic test of the counterfactual validator (NO LLM, free & fast).

Confirms that each fault scenario's true root-cause service is ACCEPTED, and that false
hypotheses — including S4 -> CartService, the exact mistake the RAG baseline made — are
REJECTED. Counts the rejected hypotheses (the metric the counterfactual contributes).

Run:  uv run python agent/mas_counterfactual_test.py
"""

from __future__ import annotations

import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from mas.counterfactual import verify_hypothesis
from mas.kg_tools import KGTools
from rag_corpus.scenarios import FAULT_SCENARIOS

# True root-cause SERVICE per scenario (test oracle — not used by the system).
TRUE_ROOT = {
    "S1": "CartService",            # redis-cart down -> cartservice cannot serve
    "S2": "CheckoutService",        # postgres-checkout down -> checkout cannot persist
    "S3": "ProductCatalogService",  # catalog overloaded (highest fan-in)
    "S4": "PaymentService",         # paymentservice OOMKilled
    "S5": "AdService",              # leaf node down
}
# False hypotheses that MUST be rejected.
FALSE_CASES = [
    ("S4", "CartService"),          # the baseline's entity-blindness error
    ("S5", "CheckoutService"),
    ("S1", "PaymentService"),
]

logs_by = {s["scenario_id"]: s["observable_logs"] for s in FAULT_SCENARIOS}
checks: list[tuple[str, bool, str]] = []
rejected_count = 0

with KGTools() as kg:
    services = list(kg.kg.service_names())

    for sid, root in TRUE_ROOT.items():
        r = verify_hypothesis(kg, logs_by[sid], root, services)
        checks.append((f"{sid}: true root {root} -> CONFIRMED",
                       r.verdict == "confirmed", r.reason))

    for sid, bad in FALSE_CASES:
        r = verify_hypothesis(kg, logs_by[sid], bad, services)
        rejected_count += int(r.rejected)
        checks.append((f"{sid}: false hyp {bad} -> REJECTED", r.rejected, r.reason))

print("=== MAS-040 counterfactual validation ===")
ok = True
for name, passed, reason in checks:
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    print(f"        -> {reason}")
    ok = ok and passed
print("=" * 42)
print(f"rejected hypotheses counted: {rejected_count}/{len(FALSE_CASES)}")
print("MAS-040 GREEN" if ok else "MAS-040 FAILED")
sys.exit(0 if ok else 1)
