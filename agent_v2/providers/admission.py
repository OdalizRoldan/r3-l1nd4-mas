"""Model admission gate (spec 007 FR11, plan §8, RDS-011).

A model enters the grid only if it passes two checks, each at >= 90%:

- **Tool calling** (10 prompts): given the five knowledge tools (``TOOL_SPECS``, the exact
  specs the agents see), the model must call the right tool with the right arguments.
  Pass = the first tool call has the expected name, exactly the expected required arguments,
  ``max_hops`` equal to the expected value when the prompt states one, and no other argument.
- **Schema conformance** (10 prompts): given a case summary, the model must answer with the
  final output JSON of spec 007 (FR5). Pass = the reply text, stripped of surrounding
  whitespace, parses as one JSON object and ``agent_v2.scoring.closed_set.validate`` does not
  return ``format_failure``. Admission uses the runner's envelope rule
  (``schema_pass_rate_lenient``, ``closed_set.extract_reply_json``, author's decisions
  2026-12-28/29, preregistered): one code fence wrapping the reply and/or text before a JSON
  object that ends it are removed first; nothing else is repaired. The strict rate (bare JSON
  only) is still reported, as the share of replies that did not need the rule.

Prompts are fixed, in English, and use synthetic entity names (``svc-alpha`` ...), never the
names of a real system. For schema validation the synthetic names are mapped onto the RE2-OB
candidate set through ``back_map``, the same path the rename perturbation uses (FR15); the
mapping is arbitrary and never shown to the model.

Usage::

    uv run python -m agent_v2.providers.admission --models gpt-oss-120b qwen3.8-27b
    uv run python -m agent_v2.providers.admission --record-not-run sonnet-4.6 \\
        --reason "not run: Anthropic calls are billed; waiting for the author's approval"

Results are merged into ``experiments/v2/model_admission.json`` (one entry per model; a
re-run replaces that model's entry) and summarised in ``model_admission.md``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_v2.knowledge.interface import MAX_HOPS, TOOL_SPECS
from agent_v2.providers.base import ROOT, Provider, load_models, make_provider
from agent_v2.scoring.closed_set import extract_reply_json, validate

THRESHOLD = 0.9
OUT_JSON = ROOT / "experiments/v2/model_admission.json"
OUT_MD = ROOT / "experiments/v2/model_admission.md"

SERVICES = ["svc-alpha", "svc-beta", "svc-gamma", "svc-delta", "svc-epsilon", "svc-zeta",
            "svc-eta", "svc-theta", "svc-iota", "svc-kappa"]
STORE = "store-one"
# Synthetic -> RE2-OB candidate, for validate() only (FR15 back_map path).
BACK_MAP = dict(zip(SERVICES, ["adservice", "cartservice", "checkoutservice", "currencyservice",
                               "emailservice", "frontend", "paymentservice",
                               "productcatalogservice", "recommendationservice",
                               "shippingservice"]))
GATE_SYSTEM = "OB"

TOOL_SYSTEM = (
    "You are a site reliability engineer investigating an incident in a microservice system. "
    "Answer questions about the system's structure by calling the provided tools; do not "
    "answer from memory. Entity names are exact: services "
    + ", ".join(SERVICES) + f"; data store {STORE}. Call exactly one tool per question.")

# (question, expected tool, expected arguments)
TOOL_PROMPTS: list[tuple[str, str, dict[str, Any]]] = [
    ("Which components does svc-alpha depend on?", "get_dependencies", {"service": "svc-alpha"}),
    ("Which services call svc-beta?", "get_dependents", {"service": "svc-beta"}),
    (f"Find the dependency paths from svc-gamma to {STORE}, with at most 3 hops.",
     "get_paths", {"source": "svc-gamma", "target": STORE, "max_hops": 3}),
    ("Which data stores does svc-delta use?", "get_datastores", {"service": "svc-delta"}),
    ("Describe svc-epsilon: what kind of entity is it and which operations does it expose?",
     "describe_service", {"service": "svc-epsilon"}),
    ("Before deciding whether svc-zeta could affect svc-alpha, list what svc-zeta calls.",
     "get_dependencies", {"service": "svc-zeta"}),
    (f"Who depends on {STORE}?", "get_dependents", {"service": STORE}),
    ("Is there a path from svc-alpha to svc-eta? Look it up.",
     "get_paths", {"source": "svc-alpha", "target": "svc-eta"}),
    ("What databases or caches back svc-theta?", "get_datastores", {"service": "svc-theta"}),
    ("Tell me about svc-iota.", "describe_service", {"service": "svc-iota"}),
]

SCHEMA_SPEC = """Reply with exactly one JSON object and nothing else (no prose, no code fence).
Keys, all required, no others:
- "case_id": string, the case id given below;
- "status": "incident", "no_incident" or "abstain";
- "ranking": list of at most 5 objects {"service": <candidate name>, "score": <number>}, most
  likely root cause first; empty unless status is "incident"; names only from the candidates;
- "rejected": list of {"service": <name>, "reason": <string>, "evidence_ids": [<string>]};
- "claimed_edges": list of [caller, callee] pairs of names;
- "affected_services": list of names;
- "evidence_ids": list of evidence id strings you relied on;
- "validation": "confirmed", "unconfirmed" or "not_run"."""

SCHEMA_SYSTEM = ("You are a site reliability engineer. You write the final answer of a root "
                 "cause analysis as JSON for an automatic scorer.\n" + SCHEMA_SPEC)

_CANDS = "Candidates: " + ", ".join(SERVICES) + "."

# (case id, case summary, expected status) -- the status is reported, not required to pass.
SCHEMA_PROMPTS: list[tuple[str, str, str]] = [
    ("gate-01", "Evidence: m:svc-gamma:cpu@t3 (CPU 4x baseline from t3), tr:svc-alpha->svc-gamma:p99 "
     "(latency 10x from t3), log:tpl4 (svc-alpha timeouts calling svc-gamma). Consistency check: "
     "svc-gamma CONFIRMED.", "incident"),
    ("gate-02", "Evidence: m:svc-delta:mem@t1 (memory rising to the limit), log:tpl9 (svc-delta "
     "restarted, out of memory), tr:svc-beta->svc-delta:err (errors 40%). Consistency check: "
     "svc-delta CONFIRMED.", "incident"),
    ("gate-03", "Evidence: tr:svc-zeta->svc-eta:p99 (latency 6x), m:svc-eta:latency@t2. A first "
     "hypothesis svc-zeta was REJECTED by the consistency check (its anomaly starts after "
     "svc-eta's, evidence m:svc-zeta:latency@t5). svc-eta CONFIRMED.", "incident"),
    ("gate-04", "Evidence: m:svc-kappa:net@t2 (packet loss), tr:svc-iota->svc-kappa:err, "
     "tr:svc-theta->svc-kappa:err. Affected: svc-iota, svc-theta. Consistency check: svc-kappa "
     "CONFIRMED. Calls observed: svc-iota -> svc-kappa, svc-theta -> svc-kappa.", "incident"),
    ("gate-05", "Evidence: m:svc-beta:cpu@t4, m:svc-epsilon:cpu@t4 (both start at t4), "
     "log:tpl2 in svc-beta. Consistency check: svc-beta CONFIRMED; svc-epsilon INCONCLUSIVE. "
     "Rank both, svc-beta first.", "incident"),
    ("gate-06", "Evidence: tr:svc-alpha->svc-iota:p99 (latency 8x), m:svc-iota:disk@t1. "
     "Consistency check: svc-iota CONFIRMED.", "incident"),
    ("gate-07", "Evidence: no metric, log or trace anomaly in any service during the whole "
     "window; error rates and latencies at baseline. The alert was a false alarm.", "no_incident"),
    ("gate-08", "Evidence: the telemetry for the incident window is missing for every service "
     "(collector outage); nothing can be concluded. Do not guess.", "abstain"),
    ("gate-09", "Evidence: anomalies in five services in this order of onset: svc-theta (t1), "
     "svc-eta (t2), svc-zeta (t3), svc-gamma (t4), svc-alpha (t5). Consistency check: svc-theta "
     "CONFIRMED. Rank all five by onset.", "incident"),
    ("gate-10", "Evidence: m:svc-delta:latency@t2, tr:svc-beta->svc-delta:p99. The consistency "
     "check could not run to completion (budget exhausted); report the best hypothesis "
     "svc-delta as not confirmed.", "incident"),
]


def prompts_sha256() -> str:
    blob = json.dumps({"tool_system": TOOL_SYSTEM, "tool": TOOL_PROMPTS, "schema_system": SCHEMA_SYSTEM,
                       "schema": SCHEMA_PROMPTS, "tools": TOOL_SPECS}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


# --- scoring of one reply ----------------------------------------------------------------

def check_tool_call(calls: list[dict], tool: str, expected: dict) -> tuple[bool, str]:
    if not calls:
        return False, "no tool call"
    c = calls[0]
    if c["name"] != tool:
        return False, f"called {c['name']!r}, expected {tool!r}"
    args = c.get("args") or {}
    allowed = {"source", "target", "max_hops"} if tool == "get_paths" else {"service"}
    extra = set(args) - allowed
    if extra:
        return False, f"unknown arguments {sorted(extra)}"
    for k, v in expected.items():
        if args.get(k) != v:
            return False, f"{k}={args.get(k)!r}, expected {v!r}"
    if "max_hops" in args and "max_hops" not in expected:
        mh = args["max_hops"]
        if isinstance(mh, bool) or not isinstance(mh, int) or not 1 <= mh <= MAX_HOPS:
            return False, f"max_hops={mh!r} out of range"
    return True, "ok"


def _strip_fence(text: str) -> str:
    """The runner's envelope rule (``closed_set.extract_reply_json``), so gate and runs agree."""
    return extract_reply_json(text)[0]


def check_schema(text: str, case_id: str) -> dict[str, Any]:
    """Strict and lenient (one code fence removed) conformance of one reply."""
    out: dict[str, Any] = {}
    for mode, body in (("strict", text.strip()), ("lenient", _strip_fence(text))):
        try:
            obj = json.loads(body)
        except json.JSONDecodeError as e:
            out[mode] = {"pass": False, "errors": [f"not JSON: {e.msg}"]}
            continue
        o = validate(obj, GATE_SYSTEM, case_id, back_map=BACK_MAP)
        out[mode] = {"pass": o.outcome != "format_failure", "outcome": o.outcome,
                     "status": obj.get("status") if isinstance(obj, dict) else None,
                     "errors": list(o.errors)}
    return out


# --- run -----------------------------------------------------------------------------------

def run_gate(provider: Provider, log=print) -> dict[str, Any]:
    tool_rows, schema_rows = [], []
    usage = {"input_tokens": 0, "output_tokens": 0}
    t0 = time.time()

    def add(u):
        for k in usage:
            usage[k] += u.get(k, 0)

    for i, (q, tool, exp) in enumerate(TOOL_PROMPTS, 1):
        try:
            r = provider.chat([{"role": "system", "content": TOOL_SYSTEM},
                               {"role": "user", "content": q}], tools=TOOL_SPECS)
            ok, why = check_tool_call(r.tool_calls, tool, exp)
            add(r.usage)
            row = {"id": f"tool-{i:02d}", "pass": ok, "reason": why, "expected": {"tool": tool, "args": exp},
                   "tool_calls": r.tool_calls[:3], "text": r.text[:300], "finish_reason": r.finish_reason}
        except Exception as e:  # provider error counts as a failure, recorded
            row = {"id": f"tool-{i:02d}", "pass": False, "reason": f"error: {type(e).__name__}: {str(e)[:200]}"}
        tool_rows.append(row)
        log(f"  {row['id']}: {'pass' if row['pass'] else 'FAIL'} {row['reason']}")

    for cid, summary, status in SCHEMA_PROMPTS:
        user = f"Case id: {cid}\n{_CANDS}\n{summary}\nWrite the final answer JSON."
        try:
            r = provider.chat([{"role": "system", "content": SCHEMA_SYSTEM},
                               {"role": "user", "content": user}])
            add(r.usage)
            chk = check_schema(r.text, cid)
            row = {"id": cid, "pass": chk["strict"]["pass"], "pass_lenient": chk["lenient"]["pass"],
                   "expected_status": status, "status": chk["lenient"].get("status"),
                   "errors": chk["strict"]["errors"][:5], "text": r.text[:600],
                   "finish_reason": r.finish_reason}
        except Exception as e:
            row = {"id": cid, "pass": False, "pass_lenient": False, "expected_status": status,
                   "errors": [f"error: {type(e).__name__}: {str(e)[:200]}"]}
        schema_rows.append(row)
        log(f"  {cid}: {'pass' if row['pass'] else 'FAIL'}"
            f"{'' if row['pass'] else ' (lenient ' + ('pass' if row.get('pass_lenient') else 'fail') + ')'}"
            f" {'' if row['pass'] else '; '.join(row['errors'])[:160]}")

    tr = sum(r["pass"] for r in tool_rows) / len(tool_rows)
    sr = sum(r["pass"] for r in schema_rows) / len(schema_rows)
    srl = sum(r.get("pass_lenient", False) for r in schema_rows) / len(schema_rows)
    return {"status": "run", "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": provider.describe(), "tool_pass_rate": tr, "schema_pass_rate": sr,
            "schema_pass_rate_lenient": srl,
            "status_match": sum(r.get("status") == r["expected_status"] for r in schema_rows),
            "admitted": _admitted(tr, srl), "usage": usage,
            "wall_seconds": round(time.time() - t0, 1), "tool": tool_rows, "schema": schema_rows}


def _admitted(tool_rate: float, schema_rate_runner_rule: float) -> bool:
    return tool_rate >= THRESHOLD and schema_rate_runner_rule >= THRESHOLD


def load_results(path: Path = OUT_JSON) -> dict[str, Any]:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"gate": {}, "models": {}}


def write_results(res: dict[str, Any], path: Path = OUT_JSON, md: Path = OUT_MD) -> None:
    res["gate"] = {"threshold": THRESHOLD, "n_tool": len(TOOL_PROMPTS), "n_schema": len(SCHEMA_PROMPTS),
                   "prompts_sha256": prompts_sha256(), "module": "agent_v2/providers/admission.py",
                   "schema_rule": "runner envelope rule (closed_set.extract_reply_json): one code "
                                  "fence and/or text before a JSON object that ends the reply are "
                                  "removed, then closed_set.validate is not format_failure; strict = "
                                  "bare JSON only, reported only (rule of 2026-12-28/29, author's "
                                  "decisions)"}
    for m in res["models"].values():  # admission always follows the current rule
        if m.get("status") == "run":
            m["admitted"] = _admitted(m["tool_pass_rate"], m["schema_pass_rate_lenient"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = ["# Model admission gate (spec 007 RDS-011)", "",
             f"Threshold {THRESHOLD:.0%} on each check; {len(TOOL_PROMPTS)} tool-calling and "
             f"{len(SCHEMA_PROMPTS)} schema prompts (`agent_v2/providers/admission.py`, prompts "
             f"sha256 `{res['gate']['prompts_sha256'][:12]}`). Admission uses the runner's envelope "
             "rule (`closed_set.extract_reply_json`, author's decisions 2026-12-28/29): one code "
             "fence and/or text before a JSON object that ends the reply are removed before "
             "parsing, for every model; the strict rate (bare JSON only) is reported only.", "",
             "| Model | Served as | Tool calling | Schema (strict) | Schema (runner rule) | Status match | Admitted |",
             "|---|---|---|---|---|---|---|"]
    for name, m in res["models"].items():
        if m.get("status") != "run":
            lines.append(f"| {name} | - | - | - | - | - | not run: {m.get('reason', '')} |")
            continue
        up = m["model"].get("upstream_model") or m["model"]["model"]
        lines.append(f"| {name} | {up} | {m['tool_pass_rate']:.0%} | {m['schema_pass_rate']:.0%} | "
                     f"{m['schema_pass_rate_lenient']:.0%} | {m['status_match']}/{len(SCHEMA_PROMPTS)} | "
                     f"{'yes' if m['admitted'] else 'no'} |")
    lines += ["", "vLLM version, quantization and tool parser are not exposed by the proxy unless "
              "noted (`unknown`); the endpoint operator must fill them in. The endpoint URL is "
              "ephemeral and is not recorded.", ""]
    lines += [n.rstrip() + "\n" for n in res.get("notes", [])]  # hand-written, kept in the JSON
    md.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--models", nargs="*", default=[])
    p.add_argument("--record-not-run", nargs="*", default=[])
    p.add_argument("--reason", default="not run")
    a = p.parse_args(argv)
    models = load_models()
    res = load_results()
    for name in a.record_not_run:
        res["models"][name] = {"status": "not_run", "reason": a.reason,
                               "model": {"name": name, "provider": models[name].provider,
                                         "model": models[name].model}}
    for name in a.models:
        print(f"{name}:")
        res["models"][name] = run_gate(make_provider(name, models))
        m = res["models"][name]
        print(f"  -> tool {m['tool_pass_rate']:.0%}, schema {m['schema_pass_rate']:.0%} "
              f"(lenient {m['schema_pass_rate_lenient']:.0%}), admitted {m['admitted']}")
        write_results(res)
    write_results(res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
