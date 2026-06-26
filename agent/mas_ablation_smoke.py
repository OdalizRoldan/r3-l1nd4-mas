"""MAS-041 / CA3 — the ablation flags all produce VALID runs on S4.

CA3 gate = every configuration runs to completion with a non-empty RCA, and the
counterfactual gate is wired in only where expected. Whether each ablation gets S4 *right*
is NOT a gate — it is an observation (the ablations are meant to reveal what each component
contributes; a wrong answer under an ablation is a finding, measured properly in M4).

Saves the four answers to experiments/mas_ablation_s4.json for inspection.

Run:  uv run python agent/mas_ablation_smoke.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from mas.agent import MasAgent

QUESTION = ("El endpoint /cart/checkout falla pero /cart funciona. "
            "¿Cuál es la ruta completa desde Frontend hasta el servicio fallido real?")

CONFIGS = [
    ("full",              {}),                          # MoE + counterfactual + memory
    ("single-agent",      {"single_agent": True}),
    ("no-counterfactual", {"counterfactual": False}),
    ("no-memory",         {"memory": False}),
]

OUT = Path(__file__).resolve().parents[1] / "experiments" / "mas_ablation_s4.json"
records: list[dict] = []
checks: list[tuple[str, bool]] = []

for name, kw in CONFIGS:
    t0 = time.perf_counter()
    res = MasAgent(verbose=False, **kw).diagnose(QUESTION, scenario_id="S4")
    dt = time.perf_counter() - t0
    low = (res.answer or "").lower()
    cf = [f for f in res.evidence if f["agent"] == "counterfactual"]
    cf_verdict = cf[0]["claim"].split(":")[0] if cf else "(none)"

    valid = bool((res.answer or "").strip())                 # CA3 gate: a non-empty RCA
    cf_expected = name in ("full", "no-memory")
    cf_wired = (len(cf) > 0) == cf_expected                  # CA3 gate: correct wiring
    names_payment = "paymentservice" in low or "payment service" in low   # observation

    checks.append((f"{name}: valid (non-empty) run", valid))
    checks.append((f"{name}: counterfactual {'present' if cf_expected else 'absent'}", cf_wired))

    records.append({"config": name, "valid": valid, "cf_verdict": cf_verdict,
                    "names_payment": names_payment, "tokens": res.input_tokens + res.output_tokens,
                    "latency_ms": round(res.latency_ms), "answer": res.answer})
    print(f"[{name:>17}] valid={valid}  cf={cf_verdict}  names_payment={names_payment}  "
          f"tok={res.input_tokens + res.output_tokens}  {dt:.0f}s", flush=True)

OUT.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\nanswers saved -> {OUT}")

print("\n=== CA3 checks (valid run + correct wiring) ===")
ok = True
for nm, passed in checks:
    print(f"[{'PASS' if passed else 'FAIL'}] {nm}")
    ok = ok and passed
print("=" * 40)
print("CA3 GREEN" if ok else "CA3 NOT MET")
sys.exit(0 if ok else 1)
