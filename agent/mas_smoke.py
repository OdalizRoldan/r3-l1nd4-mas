"""Smoke test for the MAS Capa 0 tools (MAS-012).

Run:  uv run python agent/mas_smoke.py

Verifies the deterministic KG + log tools against the LIVE Memgraph graph. Prints
PASS/FAIL per assertion and exits non-zero if any assertion fails. Requires Memgraph
up (infrastructure/memgraph) populated with the 3 phases.
"""

from __future__ import annotations

import sys

from mas.kg_tools import KGTools
from mas.log_tools import get_scenario_logs

_results: list[tuple[str, bool, str]] = []


def check(name: str, cond: object, detail: str = "") -> None:
    _results.append((name, bool(cond), detail))


with KGTools() as kg:
    services = kg.list_services()
    check("list_services >= 10", len(services.data) >= 10, str(services.data))
    check("PaymentService in services", "PaymentService" in services.data)

    callers = kg.find_callers("PaymentService")
    check("CheckoutService calls PaymentService",
          "CheckoutService" in callers.data, str(callers.data))

    callees = kg.find_callees("Frontend")
    check("Frontend has callees", len(callees.data) > 0, str(callees.data))

    path = kg.trace_path("Frontend", "PaymentService")
    p = path.data or []
    check("trace_path Frontend->PaymentService = 3-node chain",
          len(p) == 3 and p[0] == "Frontend" and p[-1] == "PaymentService", str(path.data))

    blast = kg.blast_radius("PaymentService")
    check("blast_radius PaymentService superset of {Checkout, Frontend}",
          {"CheckoutService", "Frontend"}.issubset(set(blast.data)), str(blast.data))

    dbs = kg.get_databases("CartService")
    engines = {row["engine"] for row in dbs.data}
    check("CartService uses Redis", "Redis" in engines, str(dbs.data))

logs = get_scenario_logs("S4")
check("S4 logs present (7 lines)", bool(logs.data) and len(logs.data) == 7,
      f"{len(logs.data) if logs.data else 0} logs")

print("\n=== MAS Capa 0 smoke ===")
ok = True
for name, passed, detail in _results:
    tag = "PASS" if passed else "FAIL"
    suffix = f"  -> {detail}" if (not passed and detail) else ""
    print(f"[{tag}] {name}{suffix}")
    ok = ok and passed
print("=" * 26)
if not ok:
    print("SMOKE FAILED")
    sys.exit(1)
print("ALL GREEN")
