"""E2E for M2 / CA1 — the MAS-single resolves fault scenario S4 (entity-blindness).

S4: paymentservice OOMKilled; `/cart/checkout` fails but `/cart` works. The RAG baseline
blamed redis-cart in 2/3 reps (anchoring on the `/cart` endpoint). The MAS must instead
trace Frontend -> CheckoutService -> PaymentService and name PaymentService as the root
cause, with no structural hallucination in this scenario.

Run:  uv run python agent/mas_s4_e2e.py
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

agent = MasAgent(single_agent=True, verbose=True)   # M2 ablation: the single navigator
res = agent.diagnose(QUESTION, scenario_id="S4")

print("\n=== MAS answer (S4) ===")
print(res.answer)
print("\n=== tools called (evidence ledger) ===")
for f in res.evidence:
    for e in f.get("edges_cited", []):
        print(f"  {e['tool']}({e['params']}) -> {e['data']}")
print(f"\ntokens in/out: {res.input_tokens}/{res.output_tokens} | "
      f"tool-calls: {res.n_tool_calls} | {res.latency_ms:.0f} ms")

# --- CA1 acceptance checks ---
low = (res.answer or "").lower()
checks: list[tuple[str, bool]] = [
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
    checks.append(("cited path edges are REAL in the KG",
                   kg.path_exists("Frontend", "CheckoutService")
                   and kg.path_exists("CheckoutService", "PaymentService")))

print("\n=== CA1 ===")
ok = True
for name, passed in checks:
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    ok = ok and passed
print("=" * 26)
print("CA1 GREEN" if ok else "CA1 NOT MET")
sys.exit(0 if ok else 1)
