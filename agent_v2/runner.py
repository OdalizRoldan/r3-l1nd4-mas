"""Runner for the LLM arms (spec 007 RDS-050, RDS-064; spec 008 runs).

    uv run python -m agent_v2.runner --arm A1 --model gpt-oss-120b --system OB --split dev \
        --limit 3 --run-id smoke-a1

For each case of the registry (``experiments/v2/cases.csv``) of the requested split:

1. loads the L0 cache ``experiments/v2/cache_l0/main/<case_id>.json`` (built beforehand);
2. builds the knowledge backend of the arm, the chat model and the graph;
3. **leak gate (hard, RDS-064):** every text that reaches the model passes
   ``assert_no_leak`` for the case's label tokens; a hit stops the case before the model
   sees it and the case is recorded as ``error``. Perturbed runs (``--perturbation
   neutral``) get the renamed L0 entry, backend and candidates, plus the rename leak gate
   (``agent_v2/perturbation/gate.py``): a preflight over every channel before the first
   LLM call and the original names added to the runtime guard. It can only be turned off
   with ``--disable-rename-leak-gate REASON`` (logged; refused on the test split);
4. runs the graph and classifies the result with ``closed_set.validate``: ``scored``,
   ``abstain``, ``no_incident``, ``format_failure`` (with its reasons, RDS-050) or
   ``error`` (provider/runtime failure, budget exhausted with no valid answer, leak gate);
5. appends one JSON line per case to ``experiments/v2/runs/<run_id>/cases.jsonl`` and the
   full transcript to ``transcripts/<case_id>.json`` (not versioned).

Resumable: cases already in ``cases.jsonl`` are skipped unless ``--fresh``. A run directory
is bound to its configuration (arm, model, split, config hashes in ``run.json``); resuming
with a different configuration is refused.

Run order (OPEN-11): cases run in a seeded shuffle of the selected case ids, per (arm, model,
repetition): ``--order-seed`` (default 20261218) and ``--rep`` (default 1). Seed, derived seed,
order and its sha256 go to ``run.json`` (``run_order``); a resumed run recomputes the same order
and skips completed cases. Resuming with another seed or repetition is refused.

Retry (OPEN-19): an attempt that raises an infrastructure error (connection, timeout, 408/429/
5xx after the provider client's own retries, ngrok endpoint gone; see ``agent_v2.run_policy``)
re-runs the whole case, up to ``--max-attempts`` attempts in total (default 3). Model outcomes
are never retried. Every attempt is listed in the record (``attempts``); a case whose attempts
all fail stays ``error``. The policy goes to ``run.json`` (``retry_policy``).

The test split is refused unless ``--allow-test`` is given; test runs happen only after the
freeze (spec 008).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

from agent_v2.agents import prompts as P
from agent_v2.agents.evidence_tools import EVIDENCE_SPECS, VERIFY_SPEC, VERIFY_SPEC_FALLBACK
from agent_v2.agents.hierarchical import AGENTS, HierarchicalAgent
from agent_v2.agents.single import Budgets, LeakGateError, SingleAgent
from agent_v2.data.rcaeval import Case
from agent_v2.evidence.no_traces import drop_traces
from agent_v2.knowledge.interface import make_backend
from agent_v2.perturbation.gate import Perturbation
from agent_v2.perturbation.leak_test import assert_no_leak
from agent_v2.perturbation.rename_map import OUT_DIR as RENAME_DIR
from agent_v2 import run_policy as RP
from agent_v2.scoring.closed_set import Outcome, error, score, validate
from agent_v2.validation.consistency import TRACE, declared_edges, declared_edges_for, select_mode

ROOT = Path(__file__).resolve().parents[1]
ARMS_YAML = ROOT / "config/v2/arms.yaml"
MODELS_YAML = ROOT / "config/v2/models.yaml"
CASES_CSV = ROOT / "experiments/v2/cases.csv"
CACHE_DIR = ROOT / "experiments/v2/cache_l0/main"
RUNS_DIR = ROOT / "experiments/v2/runs"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_arms(path: Path = ARMS_YAML) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def read_cases(path: Path = CASES_CSV) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def select_cases(rows: list[dict], split: str, system: str | None, dataset: str,
                 ids: list[str] | None, limit: int | None, allow_test: bool) -> list[dict]:
    if split == "test" and not allow_test:
        raise SystemExit("the test split is closed until the freeze; pass --allow-test only "
                         "for the frozen evaluation (spec 008)")
    out = [r for r in rows if r["split"] == split and r["dataset"] == dataset
           and (system is None or r["system"] == system)]
    if ids:
        known = {r["case_id"] for r in out}
        missing = [i for i in ids if i not in known]
        if missing:
            raise SystemExit(f"cases not in the selected split/system: {missing}")
        out = [r for r in out if r["case_id"] in set(ids)]
    return out[:limit] if limit else out


def case_of(row: dict, data_root: Path) -> Case:
    """The label tuple of a registry row, used only to build the leak-gate tokens."""
    path = data_root / f"{row['dataset']}-{row['system']}" / f"{row['service']}_{row['fault']}" \
        / str(row["rep"])
    return Case(row["dataset"], row["system"], row["service"], row["fault"], int(row["rep"]),
                path.resolve())


def make_guard(case: Case, log: list, extra_tokens=()):
    """Label gate; ``extra_tokens``: the original names of a perturbed run (rename gate)."""
    def guard(obj: Any) -> None:
        try:
            assert_no_leak(obj, case, extra_tokens)
        except AssertionError as e:
            raise LeakGateError(str(e)) from None
        log.append(1)
    return guard


def classify(result, system: str, case_id: str, back_map=None) -> Outcome:
    if result.outcome_hint == "format_failure":
        if result.output is None:
            return Outcome(case_id, "format_failure", errors=tuple(result.errors))
        o = validate(result.output, system, case_id, back_map)
        return o if o.outcome == "format_failure" else \
            Outcome(case_id, "format_failure", errors=tuple(result.errors))
    if result.output is None:
        return error(case_id, "; ".join(result.errors) or "no output")
    return validate(result.output, system, case_id, back_map)


def config_hashes(arm_cfg: dict, model_name: str, cfg: dict) -> dict:
    prompt = P.SYSTEM_TEMPLATE + P.KNOWLEDGE_TOOLS + P.KNOWLEDGE_TEXT + P.KNOWLEDGE_NONE \
        + P.BUDGET_NOTE + P.NOT_CONFIRMED_NOTE + P.ADVICE_REJECTED + P.ADVICE_INCONCLUSIVE \
        + json.dumps(P.CASE_INPUT_KEYS) \
        + json.dumps(EVIDENCE_SPECS + [VERIFY_SPEC, VERIFY_SPEC_FALLBACK], sort_keys=True)
    if arm_cfg.get("architecture", "single") == "hierarchical":
        prompt += P.DELEGATION_SENTENCE + json.dumps(P.AGENT_PHRASES, sort_keys=True) \
            + json.dumps(P.ASK_DESCRIPTIONS, sort_keys=True) + P.EVIDENCE_AGENT_TEMPLATE \
            + json.dumps(P.MODALITY_WHAT, sort_keys=True) + P.SUB_BUDGET_NOTE
    if arm_cfg.get("architecture") == "simple_harness":
        from agent_v2.baselines.simple_harness import prompt_texts
        prompt = prompt_texts() + json.dumps(P.CASE_INPUT_KEYS)
    return {"arms_yaml": sha256_text(json.dumps(cfg, sort_keys=True)),
            "models_yaml": sha256_text(MODELS_YAML.read_text(encoding="utf-8")),
            "prompts": sha256_text(prompt),
            "arm": sha256_text(json.dumps(arm_cfg, sort_keys=True)),
            "model": model_name}


def l3_tol(l3_cfg: dict, cache: dict) -> float:
    """L3 ``tol``: ``tol_s`` (frozen, RCE-008) in trace mode; ``tol_fallback_s`` (approved
    2026-12-16, RCE-041) when the case has no traces. Falls back to ``tol_s`` if unset."""
    if select_mode(cache)["mode"] == TRACE:
        return float(l3_cfg["tol_s"])
    return float(l3_cfg.get("tol_fallback_s", l3_cfg["tol_s"]))


def rag_backend_kw(cfg: dict) -> dict:
    """``rag`` backend arguments from ``arms.yaml`` (RDS-044: variant and character cap)."""
    from agent_v2.knowledge.backends.rag import DEFAULT_VARIANT, MAX_RESULT_CHARS
    r = cfg["rag"]
    return {"embedder_id": r["embedder"], "k": r["k"],
            "variant": r.get("variant", DEFAULT_VARIANT),
            "max_result_chars": r.get("max_result_chars", MAX_RESULT_CHARS)}


def knowledge_result_stats(transcript: list) -> dict:
    """Characters (and a chars/4 token estimate) of the knowledge-tool results the top-level
    agent received, from the transcript (RDS-044: budget parity across RAG variants)."""
    from agent_v2.knowledge.interface import TOOL_NAMES
    sizes = [len(m.get("content") or "") for m in transcript
             if m.get("type") == "tool" and m.get("name") in TOOL_NAMES]
    total = sum(sizes)
    return {"n": len(sizes), "chars_total": total, "chars_max": max(sizes, default=0),
            "chars_mean": round(total / len(sizes), 1) if sizes else 0.0,
            "approx_tokens_total": -(-total // 4)}


def run_case(row: dict, arm_cfg: dict, cfg: dict, provider, data_root: Path,
             cache_dir: Path, backend_kw: dict, knowledge_cache: dict,
             perturbations: dict[str, Perturbation] | None = None,
             rename_gate: str | None = None) -> tuple[dict, list]:
    """``perturbations`` (per system) makes this a perturbed run; ``rename_gate`` is None
    (on) or the logged reason it was disabled."""
    cid, system = row["case_id"], row["system"]
    t0 = time.time()
    rec: dict[str, Any] = {"case_id": cid, "system": system}
    transcript: list = []
    gate_state = "inactive (unperturbed run)" if perturbations is None else \
        "on" if rename_gate is None else f"DISABLED: {rename_gate}"
    try:
        cache_path = cache_dir / f"{cid}.json"
        if not cache_path.exists():
            raise FileNotFoundError(f"no L0 cache for {cid}; build it with agent_v2.evidence.cache")
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        dropped = arm_cfg.get("drop_modality")
        if dropped is not None:                              # A9t (RCE-041)
            if dropped != "traces":
                raise ValueError(f"drop_modality {dropped!r} is not supported (only traces)")
            cache = drop_traces(cache)                       # before any renaming
        pert = None
        if perturbations is not None:
            if system not in perturbations:
                raise ValueError(f"no rename map loaded for system {system}")
            pert = perturbations[system]
            cache = pert.rename_cache(cache)
        gated = pert is not None and rename_gate is None
        scans: list = []
        if arm_cfg.get("architecture") == "simple_harness":       # baseline B2 (RDS-061)
            if pert is not None:
                raise ValueError("B2 cannot run perturbed: its raw tables are not renamed")
            from agent_v2.baselines import simple_harness
            case = case_of(row, data_root)
            agent = simple_harness.build(provider.chat_model(), cache,
                                         Budgets.from_dict(cfg["budgets"]), case.path,
                                         bool(arm_cfg.get("raw_tables")),
                                         guard=make_guard(case, scans))
        else:
            key = (arm_cfg["knowledge"], system)
            if key not in knowledge_cache:
                knowledge_cache[key] = pert.backend(arm_cfg["knowledge"], **backend_kw) if pert \
                    else make_backend(arm_cfg["knowledge"], system, **backend_kw)
            declared = None
            tol = l3_tol(cfg["l3"], cache)
            if arm_cfg["l3"] and select_mode(cache)["mode"] != TRACE:
                # L3 fallback on the declared topology (RCE-041); None when no KG exists.
                declared = declared_edges(pert.renamed_kg, pert.candidates) if pert \
                    else declared_edges_for(system)
            common = dict(budgets=Budgets.from_dict(cfg["budgets"]), tol=tol,
                          g_variant=cfg["l3"]["g_variant"], with_l3=bool(arm_cfg["l3"]),
                          declared=declared,
                          guard=make_guard(case_of(row, data_root), scans,
                                           pert.tokens if gated else ()),
                          back_map=pert.back_map if pert else None)
            if arm_cfg.get("architecture", "single") == "hierarchical":
                agent = HierarchicalAgent(provider.chat_model(), knowledge_cache[key], cache,
                                          evidence_agents=tuple(arm_cfg.get("evidence_agents", AGENTS)),
                                          **common)
            else:
                agent = SingleAgent(provider.chat_model(), knowledge_cache[key], cache, **common)
            if gated:
                gate_state = {"state": "on", **pert.preflight(agent)}   # before any LLM call
        if arm_cfg.get("l3") and hasattr(agent, "evidence"):
            rec["l3_mode"] = agent.evidence.l3_mode
        res = agent.run()
        out = classify(res, system, cid, pert.back_map if pert else None)
        transcript = res.transcript
        by_name: dict[str, int] = {}
        for m in transcript:
            for tc in m.get("tool_calls") or []:
                by_name[tc["name"]] = by_name.get(tc["name"], 0) + 1
        rec["tool_calls_by_name"] = dict(sorted(by_name.items()))   # top-level agent only
        rec["knowledge_results"] = knowledge_result_stats(transcript)
        rec.update(outcome=out.outcome, ranking=list(out.ranking), errors=list(out.errors),
                   output=res.output, counters=res.counters, l3_rounds=res.l3_rounds,
                   verdicts=res.verdicts, leak_gate={"label_scans": len(scans), "hits": 0,
                                                     "rename_gate": gate_state})
    except LeakGateError as e:
        rec.update(outcome="error", ranking=[], errors=[f"leak gate: {e}"], output=None,
                   leak_gate={"hits": "blocked", "rename_gate": gate_state})
    except Exception as e:     # provider or runtime failure: recorded and classified; the
        # caller re-runs the case only if the class is infrastructure (run_policy, OPEN-19)
        rec.update(outcome="error", ranking=[], output=None,
                   errors=[f"{type(e).__name__}: {e}"], trace=traceback.format_exc(limit=3),
                   **RP.classify_exception(e))
    rec["latency_s"] = round(time.time() - t0, 2)
    return rec, transcript


def attempt_summary(n: int, rec: dict) -> dict:
    """One entry of a record's ``attempts`` list."""
    out = {"attempt": n, "outcome": rec["outcome"], "latency_s": rec.get("latency_s")}
    if rec["outcome"] == "error":
        out.update(error_kind=rec.get("error_kind", RP.NON_INFRA),
                   error_class=rec.get("error_class"), status_code=rec.get("status_code"),
                   error=(rec.get("errors") or [None])[0])
    return out


def run_with_retry(run_one, max_attempts: int = RP.MAX_ATTEMPTS,
                   wait_s: float = RP.RETRY_WAIT_S, sleep=time.sleep,
                   on_retry=None) -> tuple[dict, list]:
    """Run ``run_one()`` (-> (record, transcript)) until it does not end in an infrastructure
    error or ``max_attempts`` attempts were made. Returns the last attempt's record with
    ``attempts`` (one summary per attempt) and ``n_attempts``; a case whose attempts all fail
    keeps ``outcome == "error"``. ``on_retry(n, rec, transcript)`` sees each failed attempt."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    attempts: list[dict] = []
    for n in range(1, max_attempts + 1):
        rec, transcript = run_one()
        attempts.append(attempt_summary(n, rec))
        retry = rec["outcome"] == "error" and rec.get("error_kind") == RP.INFRA
        if not retry or n == max_attempts:
            break
        if on_retry is not None:
            on_retry(n, rec, transcript)
        if wait_s > 0:
            sleep(wait_s)
    rec.update(attempts=attempts, n_attempts=len(attempts))
    return rec, transcript


def check_run_policy(old: dict, meta: dict, run_dir: Path) -> None:
    """Refuse resuming a run with another order seed / repetition or retry policy. Runs made
    before these fields existed (no key in ``run.json``) resume and adopt the current ones."""
    o_old, o_new = old.get("run_order"), meta["run_order"]
    if o_old is not None and (o_old["seed"], o_old["rep"]) != (o_new["seed"], o_new["rep"]):
        raise SystemExit(f"{run_dir} was made with order seed {o_old['seed']} rep {o_old['rep']}; "
                         "use the same --order-seed/--rep, --fresh or a new --run-id")
    r_old = old.get("retry_policy")
    if r_old is not None and r_old != meta["retry_policy"]:
        raise SystemExit(f"{run_dir} was made with retry policy {r_old}; use the same "
                         "--max-attempts/--retry-wait-s, --fresh or a new --run-id")
    if o_old is None:
        meta["run_order"]["note"] = ("adopted when resuming a run made before seeded ordering; "
                                     "its earlier records ran in registry order")
    elif o_old["order_sha256"] != o_new["order_sha256"]:      # another case selection
        meta["run_order"]["superseded"] = o_old.get("superseded", []) + [
            {k: o_old[k] for k in ("n", "order_sha256", "order")}]
    elif "superseded" in o_old:
        meta["run_order"]["superseded"] = o_old["superseded"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run an LLM arm over registry cases")
    ap.add_argument("--arm", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--dataset", default="RE2")
    ap.add_argument("--system", default=None)
    ap.add_argument("--case", action="append", dest="cases")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--allow-test", action="store_true")
    ap.add_argument("--perturbation", choices=["neutral"],
                    help="run on renamed artifacts; the rename leak gate is on")
    ap.add_argument("--rename-dir", type=Path, default=RENAME_DIR)
    ap.add_argument("--perturbed-kg-uri", help="Bolt URI of the separate renamed-KG stack")
    ap.add_argument("--disable-rename-leak-gate", metavar="REASON",
                    help="turn the rename gate off (logged in run.json and every record)")
    ap.add_argument("--data-root", type=Path, default=ROOT / "data/rcaeval/full")
    ap.add_argument("--cache-dir", type=Path, default=CACHE_DIR)
    ap.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    ap.add_argument("--workers", type=int, default=1,
                    help="cases run concurrently (default 1). Budgets are per case; wall-clock "
                         "figures of concurrent runs include endpoint queueing.")
    ap.add_argument("--order-seed", type=int, default=RP.ORDER_SEED,
                    help=f"seed of the case order (default {RP.ORDER_SEED}, OPEN-11)")
    ap.add_argument("--rep", type=int, default=1,
                    help="repetition number of this run (1-based); enters the order seed")
    ap.add_argument("--max-attempts", type=int, default=RP.MAX_ATTEMPTS,
                    help=f"attempts per case, retrying only infrastructure errors "
                         f"(default {RP.MAX_ATTEMPTS} = 1 + 2 retries; 1 disables retries)")
    ap.add_argument("--retry-wait-s", type=float, default=RP.RETRY_WAIT_S,
                    help=f"pause before re-running a case (default {RP.RETRY_WAIT_S:g} s)")
    a = ap.parse_args(argv)
    if a.max_attempts < 1:
        raise SystemExit("--max-attempts must be >= 1")
    if a.rep < 1:
        raise SystemExit("--rep must be >= 1")
    if a.retry_wait_s < 0:
        raise SystemExit("--retry-wait-s must be >= 0")

    rename_gate = a.disable_rename_leak_gate
    if rename_gate is not None:
        if not a.perturbation:
            raise SystemExit("--disable-rename-leak-gate only applies to --perturbation runs")
        if not rename_gate.strip():
            raise SystemExit("--disable-rename-leak-gate needs a non-empty reason")
        if a.split == "test":
            raise SystemExit("the rename leak gate cannot be disabled on the test split")
        print(f"[runner] WARNING: rename leak gate DISABLED ({rename_gate})")
    cfg = load_arms()
    if a.arm not in cfg["arms"]:
        raise SystemExit(f"unknown arm {a.arm!r}; known: {sorted(cfg['arms'])}")
    arm_cfg = cfg["arms"][a.arm]
    if arm_cfg["architecture"] not in ("single", "hierarchical", "simple_harness"):
        raise SystemExit(f"arm {a.arm}: unknown architecture {arm_cfg['architecture']!r}")
    from agent_v2.providers.base import make_provider
    provider = make_provider(a.model)
    if provider.spec.provider == "anthropic":
        print("[runner] note: this model is billed per token")
    backend_kw = rag_backend_kw(cfg) if arm_cfg["knowledge"] == "rag" else {}

    rows = select_cases(read_cases(), a.split, a.system, a.dataset, a.cases, a.limit, a.allow_test)
    perturbations = None
    if a.perturbation:
        perturbations = {s: Perturbation.load(s, a.rename_dir)
                         for s in sorted({r["system"] for r in rows})}
        if arm_cfg["knowledge"] == "kg":
            backend_kw = {"kg_uri": a.perturbed_kg_uri}
    run_dir = a.runs_dir / a.run_id
    (run_dir / "transcripts").mkdir(parents=True, exist_ok=True)
    meta = {"run_id": a.run_id, "arm": a.arm, "arm_config": arm_cfg, "split": a.split,
            "dataset": a.dataset, "system": a.system,
            "config_sha256": config_hashes(arm_cfg, a.model, cfg),
            "budgets": cfg["budgets"], "l3": cfg["l3"], "provider": provider.describe()}
    order = RP.run_order([r["case_id"] for r in rows], a.order_seed, a.arm, a.model, a.rep)
    # Run policy: outside config_sha256 on purpose (repetitions differ in rep, and
    # reporting/macros.py requires equal hashes across the runs of one arm).
    meta["run_order"] = RP.order_record(order, a.order_seed, a.arm, a.model, a.rep)
    meta["retry_policy"] = RP.retry_record(a.max_attempts, a.retry_wait_s)
    if perturbations is not None:
        meta["perturbation"] = {"level": a.perturbation,
                                "maps": {s: p.describe() for s, p in perturbations.items()},
                                "rename_gate": "on" if rename_gate is None
                                else {"disabled": rename_gate}}
        meta["config_sha256"]["perturbation"] = sha256_text(
            json.dumps(meta["perturbation"], sort_keys=True))
    run_json, jsonl = run_dir / "run.json", run_dir / "cases.jsonl"
    if a.fresh and jsonl.exists():
        jsonl.unlink()
    if run_json.exists() and jsonl.exists():
        old = json.loads(run_json.read_text(encoding="utf-8"))
        if old["config_sha256"] != meta["config_sha256"] or old["arm"] != a.arm:
            raise SystemExit(f"{run_dir} was made with another configuration; use --fresh or a new --run-id")
        check_run_policy(old, meta, run_dir)
    run_json.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    done = set()
    if jsonl.exists():
        done = {json.loads(l)["case_id"] for l in jsonl.read_text(encoding="utf-8").splitlines() if l}

    knowledge_cache: dict = {}
    by_id = {r["case_id"]: r for r in rows}
    todo = [(i, by_id[cid]) for i, cid in enumerate(order, 1) if cid not in done]
    if todo and a.workers > 1:
        # Build the shared backend once, before the threads start.
        key = (arm_cfg["knowledge"], todo[0][1]["system"])
        knowledge_cache[key] = make_backend(arm_cfg["knowledge"], key[1], **backend_kw)
    lock = threading.Lock()

    def one(i: int, row: dict) -> None:
        def failed_attempt(n: int, rec: dict, transcript: list) -> None:
            with lock:
                (run_dir / "transcripts" / f"{row['case_id']}.attempt{n}.json").write_text(
                    json.dumps(transcript, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"[runner] {i}/{len(rows)} {row['case_id']} attempt {n} "
                      f"{rec.get('error_class')}: retrying in {a.retry_wait_s:g}s", flush=True)

        rec, transcript = run_with_retry(
            lambda: run_case(row, arm_cfg, cfg, provider, a.data_root, a.cache_dir,
                             backend_kw, knowledge_cache, perturbations, rename_gate),
            a.max_attempts, a.retry_wait_s, on_retry=failed_attempt)
        rec.update(arm=a.arm, model=a.model, backend=arm_cfg["knowledge"])
        with lock:
            with jsonl.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            (run_dir / "transcripts" / f"{row['case_id']}.json").write_text(
                json.dumps(transcript, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"[runner] {i}/{len(rows)} {row['case_id']} {rec['outcome']} "
                  f"{rec.get('counters', {})} {rec['latency_s']}s", flush=True)

    if a.workers > 1:
        with ThreadPoolExecutor(max_workers=a.workers) as ex:
            for fut in [ex.submit(one, i, row) for i, row in todo]:
                fut.result()
    else:
        for i, row in todo:
            one(i, row)

    recs = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l]
    answers = {r["case_id"]: r["service"] for r in read_cases()}
    outs = [Outcome(r["case_id"], r["outcome"], tuple(r["ranking"]), tuple(r["errors"]))
            for r in recs]
    summary = {"run_id": a.run_id, "arm": a.arm, "model": a.model, "n": len(outs),
               "primary": score(outs, answers, "primary"),
               "answered": score(outs, answers, "answered"),
               "note": "development run; not a result"}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary["primary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
