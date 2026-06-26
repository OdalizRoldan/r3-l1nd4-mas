"""MAS-035 / CA2 smoke — the MoE produces an RCA for all 12 evaluation queries E2E.

1 rep, no judge. Confirms every query completes and yields a non-empty RCA without manual
intervention (the CA2 gate before the rigorous evaluation in M4). For fault scenarios it
also reports how many specialists were consulted.

Run:  uv run python agent/mas_12q_smoke.py
"""

from __future__ import annotations

import sys
import time

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from kg_pipeline.phase4_benchmark_runner import BENCHMARKS
from rag_corpus.scenarios import FAULT_SCENARIOS

from mas.agent import MasAgent

# The 12 evaluation queries: 7 KG benchmarks (Q1-Q7) + 5 fault scenarios (S1-S5).
# Optional subset arg: "benchmarks" | "scenarios" (default: all 12).
subset = sys.argv[1] if len(sys.argv) > 1 else "all"
items: list[dict] = []
if subset in ("all", "benchmarks"):
    for bq in BENCHMARKS:
        items.append({"id": bq["id"], "scenario_id": None, "question": bq["pregunta"]})
if subset in ("all", "scenarios"):
    for s in FAULT_SCENARIOS:
        items.append({"id": s["scenario_id"], "scenario_id": s["scenario_id"],
                      "question": s["evaluation_questions"][0]})

agent = MasAgent(verbose=False)
rows: list[tuple] = []

for it in items:
    t0 = time.perf_counter()
    try:
        res = agent.diagnose(it["question"], scenario_id=it["scenario_id"])
        dt = time.perf_counter() - t0
        ok = bool(res.answer and res.answer.strip())
        specialists = sorted({f["agent"] for f in res.evidence}
                             & {"topology", "logs", "persistence"})
        rows.append((it["id"], ok, len(res.answer or ""),
                     res.input_tokens + res.output_tokens, specialists, dt))
        print(f"[{'OK ' if ok else 'EMPTY'}] {it['id']:>3}  "
              f"chars={len(res.answer or ''):>5}  specialists={specialists}  "
              f"tok={res.input_tokens + res.output_tokens:>6}  {dt:.0f}s", flush=True)
    except Exception as e:  # keep going; CA2 needs the whole picture
        dt = time.perf_counter() - t0
        rows.append((it["id"], False, 0, 0, [], dt))
        print(f"[FAIL] {it['id']:>3}  {type(e).__name__}: {e}  {dt:.0f}s", flush=True)

n_ok = sum(1 for r in rows if r[1])
total_tok = sum(r[3] for r in rows)
total_s = sum(r[5] for r in rows)
print("\n=== CA2 summary ===")
print(f"{n_ok}/{len(rows)} queries produced an RCA E2E  |  "
      f"total tokens={total_tok}  |  {total_s:.0f}s")
print("CA2 GREEN" if n_ok == len(rows) else "CA2 NOT MET")
sys.exit(0 if n_ok == len(rows) else 1)
