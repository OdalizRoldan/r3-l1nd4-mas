"""E2E for M3 — the full MoE resolves S4 and consults >= 2 modality specialists.

Validates the orchestration end-to-end on the entity-blindness scenario: the System Agent
must route to the specialists, aggregate their Findings, and produce the correct RCA.

Run:  uv run python agent/mas_moe_e2e.py
"""

from __future__ import annotations

import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from mas.agent import MasAgent
from rag_agent.kg_client import KGClient, build_service_vocab, extract_services

QUESTION = ("El endpoint /cart/checkout falla pero /cart funciona. "
            "¿Cuál es la ruta completa desde Frontend hasta el servicio fallido real?")

agent = MasAgent(verbose=True)               # default = full MoE
res = agent.diagnose(QUESTION, scenario_id="S4")

print("\n=== MoE answer (S4) ===")
print(res.answer)
print("\n=== findings (working memory — who contributed what) ===")
for f in res.evidence:
    claim = (f["claim"] or "").replace("\n", " ")
    print(f"  [{f['agent']}] {claim[:130]}...  ({len(f['edges_cited'])} tool-calls)")
print(f"\ntokens in/out: {res.input_tokens}/{res.output_tokens} | "
      f"tool-calls: {res.n_tool_calls} | {res.latency_ms:.0f} ms")

low = (res.answer or "").lower()
agents = {f["agent"] for f in res.evidence} & {"topology", "logs", "persistence"}
checks: list[tuple[str, bool]] = [
    ("orchestrator consulted >= 2 specialists", len(agents) >= 2),
    ("names PaymentService as root cause",
     "paymentservice" in low or "payment service" in low),
    ("does NOT blame redis/cart as root cause",
     not any(w in low for w in ["redis", "redis-cart"])),
]

with KGClient() as kg:
    vocab = build_service_vocab(kg.service_names())
    mentioned = extract_services(res.answer or "", vocab)
    checks.append(("mentions the Frontend->Checkout->Payment path",
                   {"Frontend", "CheckoutService", "PaymentService"}.issubset(mentioned)))

print(f"\nspecialists consulted: {sorted(agents)}")
print("\n=== M3 / MoE checks (S4) ===")
ok = True
for name, passed in checks:
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    ok = ok and passed
print("=" * 30)
print("MoE S4 GREEN" if ok else "MoE S4 NOT MET")
sys.exit(0 if ok else 1)
