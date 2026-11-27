"""
v1 ground-truth errata (Block B) -- corrected GT copies + deterministic recompute.
==================================================================================
Pure post-processing over FROZEN artifacts. No API, no LLM judge, no Memgraph:

  * The topology used to derive the corrected ground truth is parsed from the frozen
    Cypher in knowledge_graph/ (phase1 + phase3), never from a live database.
  * Blast-radius F1 is recomputed per repetition from the frozen `claimed_blast`
    (already extracted at run time) against the corrected expected sets, then fed to
    the UNMODIFIED statistics code of agent/mas_vs_baseline.py (pilot) and
    experiments/benchmark_v2_analysis.py (v2), with their RNGs re-seeded exactly as
    in a fresh run, so the only thing that changes is the ground truth.
  * Metrics that depend on the LLM judge (score, root_cause_correct, FP rate as
    published) are NOT recomputed: items whose reference text changes are listed as
    "requires re-judging, not done", with best/worst-case bounds.
  * The L3 verifier (agent/mas/counterfactual.py) is deterministic, so its verdicts are
    replayed offline on the frozen scenario logs with a stub KG built from the Cypher,
    and cross-checked against the verdicts logged in experiments/mas_findings.jsonl.
  * Healthy controls are reclassified from manual labels (control_labels.json); each
    label's decisive quote is verified to occur verbatim in the frozen answer.

Nothing under experiments/*.json is written. Outputs go to experiments/v1_errata/.

Usage (from the repo root):
    uv run python experiments/v1_errata/recompute_errata.py
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
EXP = ROOT / "experiments"
KGDIR = ROOT / "knowledge_graph"
sys.path.insert(0, str(ROOT / "agent"))

from mas.counterfactual import verify_hypothesis          # noqa: E402  (real L3 code)
from rag_corpus.scenarios import ALL_FAULT_SCENARIOS      # noqa: E402  (logs the MAS saw)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MVB = _load_module("mas_vs_baseline_frozen", ROOT / "agent" / "mas_vs_baseline.py")
BVA = _load_module("benchmark_v2_analysis_frozen", EXP / "benchmark_v2_analysis.py")

INPUTS = {
    "phase1_cypher": KGDIR / "phase1_knowledge_graph.cypher",
    "phase3_cypher": KGDIR / "phase3_db_schema_enrichment.cypher",
    "eval_set_v2": EXP / "eval_set_v2.json",
    "eval_set_v2_perturbed": EXP / "eval_set_v2_perturbed.json",
    "rag_pilot": EXP / "rag_baseline_results.json",
    "mas_pilot": EXP / "mas_results.json",
    "mas_single_agent": EXP / "mas_results_single-agent.json",
    "mas_no_counterfactual": EXP / "mas_results_no-counterfactual.json",
    "mas_no_memory": EXP / "mas_results_no-memory.json",
    "rag_v2": EXP / "rag_baseline_results__v2.json",
    "mas_v2": EXP / "mas_results__v2.json",
    "rag_pert": EXP / "rag_baseline_results__perturbed.json",
    "mas_pert": EXP / "mas_results__perturbed.json",
    "comparison_pilot": EXP / "comparison.json",
    "comparison_ablations": EXP / "comparison_ablations.json",
    "comparison_v2": EXP / "comparison_v2.json",
    # Gitignored runtime log (2 MB); override with MAS_FINDINGS=<path> if it lives elsewhere.
    "mas_findings": Path(os.environ.get("MAS_FINDINGS", EXP / "mas_findings.jsonl")),
    "control_labels": HERE / "control_labels.json",
}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# 1. Frozen KG (parsed from Cypher, no Memgraph)
# --------------------------------------------------------------------------- #

class FrozenKG:
    def __init__(self):
        p1 = INPUTS["phase1_cypher"].read_text(encoding="utf-8")
        p3 = INPUTS["phase3_cypher"].read_text(encoding="utf-8")
        self.services = re.findall(r'^CREATE \(:\w+ \{name: "(\w+)"', p1, re.M)
        self.calls = re.findall(
            r'MATCH \(a \{name: "(\w+)"\}\), \(b \{name: "(\w+)"\}\) CREATE \(a\)-\[:CALLS '
            r'\{method: "(\w+)"', p1)
        self.dbs = {db: (owner, engine) for owner, db, engine in re.findall(
            r'MATCH \(s \{name: "(\w+)"\}\) CREATE \(db:Database \{name: "(\w+)", engine: "(\w+)"\}\)',
            p1)}
        self.edges = {(a, b) for a, b, _ in self.calls}
        self.p3 = p3
        assert len(self.services) == 10 and len(self.calls) == 20 and len(self.dbs) == 3

    def callers(self, s):
        return {a for a, b in self.edges if b == s}

    def callees(self, s):
        return {b for a, b in self.edges if a == s}

    def tcallers(self, s):
        seen, frontier = set(), {s}
        while frontier:
            nxt = set().union(*(self.callers(x) for x in frontier)) - seen
            seen |= nxt
            frontier = nxt
        return seen - {s}

    def leaves(self):
        return {s for s in self.services if not self.callees(s)}

    def fanin(self):
        return {s: len(self.callers(s)) for s in self.services}

    def chains_from(self, src="Frontend", max_hops=3):
        """Distinct node sequences src -> ... -> leaf (phase4 Q2 semantics: CALLS*1..3,
        leaf = no outgoing CALLS). Parallel per-method edges collapse to one chain."""
        out, leaves = [], self.leaves()

        def dfs(path):
            if len(path) > 1 and path[-1] in leaves:
                out.append(tuple(path))
            if len(path) - 1 >= max_hops:
                return
            for nb in sorted(self.callees(path[-1])):
                if nb not in path:
                    dfs(path + [nb])
        dfs([src])
        return sorted(out, key=lambda c: (len(c), c))

    def product_id_locations(self):
        """Where the product identifier lives, per persistence technology, read off the
        phase3 Cypher (asserted, not assumed)."""
        p3 = self.p3
        assert re.search(r'SchemaColumn \{name: "product_id".*table: "order_items"', p3)
        assert not re.search(r'SchemaColumn \{name: "product_id".*table: "shipping_addresses"', p3)
        assert re.search(r'rf_items_product_id:SchemaField \{name: "product_id"', p3)
        assert re.search(r'\(rf_items\)-\[:HAS_FIELD\]->\(rf_items_product_id\)', p3)
        assert re.search(r'SchemaField \{name: "products".*child_fields: \["id"', p3)
        inv = {engine: (db, owner) for db, (owner, engine) in self.dbs.items()}
        return [
            ("JSON", inv["JSON"][0], inv["JSON"][1], "products[].id"),
            ("PostgreSQL", inv["PostgreSQL"][0], inv["PostgreSQL"][1], "order_items.product_id"),
            ("Redis", inv["Redis"][0], inv["Redis"][1],
             "key <user_id> -> hipstershop.Cart.items[].product_id"),
        ]

    # stub with the interface verify_hypothesis() needs (kg.blast_radius(svc).data)
    def as_tools(self):
        kg = self

        class _Tools:
            def blast_radius(self, svc):
                hit = [s for s in kg.services if s.lower() == str(svc).lower()]
                return SimpleNamespace(data=sorted(kg.tcallers(hit[0])) if hit else [])
        return _Tools()


# --------------------------------------------------------------------------- #
# 2. Blast-radius definitions (erratum 10.2)
# --------------------------------------------------------------------------- #

# Faulty component per scenario: ("svc", name) or ("db", Database node name).
FAULT_COMPONENTS = {
    "S1": [("db", "CartService_db")], "S2": [("db", "CheckoutService_db")],
    "S3": [("svc", "ProductCatalogService")], "S4": [("svc", "PaymentService")],
    "S5": [("svc", "AdService")], "S6": [("svc", "CurrencyService")],
    "S7": [("svc", "RecommendationService")], "S8": [("svc", "CheckoutService")],
    "S9": [("svc", "AdService"), ("svc", "CurrencyService")], "S10": [("svc", "EmailService")],
}

# D2 (PRIMARY) -- functional impact observed in the scenario logs: services, other than
# the faulty one, that emit ERROR-level failures, non-2xx responses or sustained latency
# attributable to the fault. Graceful degradation (WARN + HTTP 200, feature silently
# empty) is NOT impact. Each entry cites the log evidence (see README section 3).
D2_FUNCTIONAL = {
    "S1": ["CartService", "Frontend", "CheckoutService"],  # cartservice ERROR (redis refused);
                                             # frontend HTTP 500 /cart; checkout aborts PlaceOrder
    "S2": ["Frontend", "CheckoutService"],   # checkout cannot persist; frontend HTTP 500 checkout
    "S3": ["Frontend", "RecommendationService", "CheckoutService"],  # DeadlineExceeded x3
    "S4": ["CheckoutService", "Frontend"],   # checkout Charge Unavailable; frontend HTTP 500 checkout
    "S5": [],                                # frontend WARN, HTTP 200 (empty ads)
    "S6": ["Frontend", "CheckoutService"],   # sustained latency in both callers
    "S7": [],                                # frontend WARN, HTTP 200 (empty recommendations)
    "S8": ["Frontend"],                      # frontend checkout fails; ShippingService healthy
    "S9": ["Frontend", "CheckoutService"],   # Currency latency on /product and checkout
    "S10": [],                               # checkout WARN, orders succeed
}


def blast_sets(kg: FrozenKG) -> dict:
    d0, d1 = {}, {}
    for sid, comps in FAULT_COMPONENTS.items():
        s0, s1 = set(), set()
        for kind, name in comps:
            if kind == "db":
                users = {kg.dbs[name][0]}
                s0 |= users
                s1 |= users | set().union(*(kg.tcallers(u) for u in users))
            else:
                s0 |= kg.callers(name)
                s1 |= kg.tcallers(name)
        faulty = {n for k, n in comps if k == "svc"}
        d0[sid], d1[sid] = sorted(s0 - faulty), sorted(s1 - faulty)
    return {"D0_direct": d0, "D1_transitive": d1,
            "D2_functional": {k: sorted(v) for k, v in D2_FUNCTIONAL.items()}}


# scenario items whose question is NOT about impact keep their frozen expected set
NON_IMPACT_SCENARIO_ITEMS = {"S2-Q2", "S5-Q2"}
# items whose question names the failing service as its subject ("si CartService no
# puede conectarse a Redis, que servicios pierden funcionalidad?"): the subject is the
# premise, not part of the answer set
QUESTION_SUBJECT = {"S1-Q2": "CartService", "S4-Q2": "PaymentService"}


def scenario_of(item_id: str) -> str | None:
    m = re.match(r"^(S\d+)(?:-Q\d+)?$", item_id)
    return m.group(1) if m else None


def blast_suffix(services: list[str]) -> str:
    return f"Blast radius: {', '.join(services) if services else '(none)'}."


# --------------------------------------------------------------------------- #
# 3. Corrected GT (errata 10.1, 10.3, 10.4 + extra findings E6, E7)
# --------------------------------------------------------------------------- #

S5_RCA_CORRECTED = ("AdService is a stateless leaf service (no outgoing calls, no database); "
                    "its only caller, Frontend, handles the failure gracefully (empty ads "
                    "section, HTTP 200), so there is no functional cascade")


def text_corrections(kg: FrozenKG) -> dict:
    chains = kg.chains_from("Frontend")
    fan = kg.fanin()
    top = max(fan.values())
    second = sorted({v for v in fan.values() if v < top}, reverse=True)[0]
    q6 = [f"{s}: {fan[s]} dependientes" for s in sorted(fan, key=lambda s: (-fan[s], s))
          if fan[s] >= second]
    locs = kg.product_id_locations()
    chain_services = sorted({s for c in chains for s in c})
    return {
        "Q2": {
            "erratum": "10.3",
            "reference": " | ".join(" → ".join(c) for c in chains),
            "expected_services": chain_services,
            "n_chains": len(chains),
        },
        "Q6": {
            "erratum": "E6",
            "reference": " | ".join(q6),
            "expected_services": sorted(s for s in fan if fan[s] >= second),
        },
        "KG-DB-product_id-crossdb": {
            "erratum": "10.4",
            "reference": " | ".join(f"{eng} ({db}, owner {own}): {path}" for eng, db, own, path in locs),
            "expected_services": sorted({own for _, _, own, _ in locs}),
        },
        "KG-FD-postgresql": {
            "erratum": "E7",
            "reference": ", ".join(sorted({kg.dbs["CheckoutService_db"][0]}
                                          | kg.callers(kg.dbs["CheckoutService_db"][0]))),
        },
    }


def correct_item(item: dict, definition: str, sets: dict, texts: dict,
                 rename: dict | None = None) -> tuple[dict, list[str]]:
    """Return (corrected copy, list of changed fields)."""
    it = copy.deepcopy(item)
    changed = []
    ren = (lambda s: rename.get(s, s)) if rename else (lambda s: s)
    iid = it["id"]

    if iid in texts:
        t = texts[iid]
        if "reference" in t and t["reference"] != it["reference"]:
            it["reference"] = t["reference"]
            changed.append("reference")
        if "expected_services" in t and sorted(t["expected_services"]) != sorted(it["expected_services"]):
            it["expected_services"] = sorted(t["expected_services"])
            changed.append("expected_services")

    sid = scenario_of(iid)
    if it.get("kind") == "scenario" and sid and iid not in NON_IMPACT_SCENARIO_ITEMS:
        new = sorted(ren(s) for s in sets[definition][sid]
                     if s != QUESTION_SUBJECT.get(iid))
        if new != sorted(it["expected_services"]):
            it["expected_services"] = new
            changed.append("expected_services")
        ref = it["reference"]
        if sid == "S5" and iid == "S5" and "no other service depends on it" in ref:
            ref = re.sub(r"Root cause: .*?\. Blast radius:",
                         f"Root cause: {S5_RCA_CORRECTED}. Blast radius:", ref, flags=re.S)
        m = re.search(r"Blast radius: [^\n]*\.$", ref)
        if m and "expected_services" in changed:
            ref = ref[:m.start()] + blast_suffix(new)
        if ref != it["reference"]:
            it["reference"] = ref
            changed.append("reference")
    return it, sorted(set(changed))


# --------------------------------------------------------------------------- #
# 4. Deterministic recompute of blast-F1
# --------------------------------------------------------------------------- #

def blast_radius_metrics(predicted, expected):   # verbatim copy of rag_agent.evaluation
    predicted, gold = set(predicted), set(expected)
    tp = len(predicted & gold)
    precision = tp / len(predicted) if predicted else (1.0 if not gold else 0.0)
    recall = tp / len(gold) if gold else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {"predicted": sorted(predicted), "expected": sorted(gold),
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def rescore(results: dict, expected_by_id: dict) -> dict:
    data = copy.deepcopy(results)
    for r in data["results"]:
        exp = expected_by_id.get(r["id"], r["expected_services"])
        r["expected_services"] = sorted(exp)
        f1s = []
        for rep in r["reps"]:
            rep["blast_radius"] = blast_radius_metrics(rep["hallucination"]["claimed_blast"], exp)
            f1s.append(rep["blast_radius"]["f1"])
        r["aggregate"]["blast_f1_mean"] = round(statistics.mean(f1s), 4) if f1s else 0.0
    return data


def check_frozen_reproduction(results: dict, label: str) -> dict:
    """With the ORIGINAL GT, every per-rep and per-item F1 must equal the frozen value."""
    bad = 0
    for r in results["results"]:
        f1s = []
        for rep in r["reps"]:
            m = blast_radius_metrics(rep["hallucination"]["claimed_blast"], r["expected_services"])
            bad += int(abs(m["f1"] - rep["blast_radius"]["f1"]) > 1e-9)
            f1s.append(m["f1"])
        bad += int(abs(round(statistics.mean(f1s), 4) - r["aggregate"]["blast_f1_mean"]) > 1e-9)
    return {"file": label, "mismatches": bad}


def run_pilot(rag, mas, abl: dict) -> dict:
    MVB.RNG = np.random.default_rng(0)
    MVB.RNG_UNGROUNDED = np.random.default_rng(1)
    main = MVB.compare(rag, mas, "baseline", "mas-kg")
    MVB.RNG = np.random.default_rng(0)
    MVB.RNG_UNGROUNDED = np.random.default_rng(1)
    ab = {tag: MVB.compare(mas, d, "mas-full", f"mas-{tag}") for tag, d in abl.items()}
    return {"rag_vs_mas": main, "ablations": ab}


def run_v2(rag, mas, rag_p, mas_p, blast_ids: set | None = None) -> dict:
    orig = BVA.is_blast_applicable
    if blast_ids is not None:          # E5 sensitivity: honour the stored per-item flag
        BVA.is_blast_applicable = lambda kind, category, _ids=blast_ids: True  # noqa: E731
        BVA._paired_orig = getattr(BVA, "_paired_orig", BVA._paired)

        def _paired(ref_items, sys_items, key, only_blast):
            ids = [i for i in ref_items if i in sys_items]
            if only_blast:
                ids = [i for i in ids if i in blast_ids]
            ref = np.array([ref_items[i]["aggregate"].get(key, 0.0) for i in ids], float)
            sys_ = np.array([sys_items[i]["aggregate"].get(key, 0.0) for i in ids], float)
            return ids, ref, sys_
        BVA._paired = _paired
    try:
        BVA.RNG = np.random.default_rng(0)
        BVA.RNG_UNGROUNDED = np.random.default_rng(1)
        base = BVA.compare(rag, mas, "RAG", "MAS-KG")
        pr = BVA.compare(rag, rag_p, "RAG-base", "RAG-perturbado",
                         id_filter=set(BVA.items_by_id(rag_p)))
        pm = BVA.compare(mas, mas_p, "MAS-base", "MAS-perturbado",
                         id_filter=set(BVA.items_by_id(mas_p)))
    finally:
        BVA.is_blast_applicable = orig
        if blast_ids is not None:
            BVA._paired = BVA._paired_orig
    return {"rag_vs_mas": base, "pert_rag": pr, "pert_mas": pm}


def blast_of(cmp: dict) -> dict:
    return cmp["metrics"]["blast_f1_mean"]


# --------------------------------------------------------------------------- #
# 5. Judge-dependent metrics: affected items + bounds (no re-judging)
# --------------------------------------------------------------------------- #

def hit(item) -> int:
    return int(item["aggregate"].get("root_cause_hit_rate", 0.0) >= 0.5)


def judge_bounds(rag, mas, affected: list[str]) -> dict:
    R, M = BVA.items_by_id(rag), BVA.items_by_id(mas)
    common = [i for i in R if i in M]
    rh, mh = sum(hit(R[i]) for i in common), sum(hit(M[i]) for i in common)
    aff = [i for i in affected if i in R and i in M]
    out = {"n": len(common), "rag_hits": rh, "mas_hits": mh,
           "affected_items": {i: {"rag_hit": hit(R[i]), "mas_hit": hit(M[i])} for i in aff}}
    # worst case for MAS: affected MAS hits -> miss, affected RAG misses -> hit (and vice versa)
    def mcn(rhs, mhs):
        b = sum(1 for i in common if rhs[i] == 1 and mhs[i] == 0)
        c = sum(1 for i in common if rhs[i] == 0 and mhs[i] == 1)
        return {"rag_hits": sum(rhs.values()), "mas_hits": sum(mhs.values()),
                "b": b, "c": c, "mcnemar_p": round(BVA.mcnemar_exact(b, c), 6)}
    r0 = {i: hit(R[i]) for i in common}
    m0 = {i: hit(M[i]) for i in common}
    worst_r, worst_m = dict(r0), dict(m0)
    best_r, best_m = dict(r0), dict(m0)
    for i in aff:
        worst_r[i], worst_m[i] = 1, 0
        best_r[i], best_m[i] = 0, 1
    out["frozen"] = mcn(r0, m0)
    out["worst_case_for_mas"] = mcn(worst_r, worst_m)
    out["best_case_for_mas"] = mcn(best_r, best_m)
    return out


# --------------------------------------------------------------------------- #
# 6. L3 verifier: offline replay + logged verdicts (S7 analysis)
# --------------------------------------------------------------------------- #

TRUE_CAUSE = {"S1": {"CartService"}, "S2": {"CheckoutService"}, "S3": {"ProductCatalogService"},
              "S4": {"PaymentService"}, "S5": {"AdService"}, "S6": {"CurrencyService"},
              "S7": {"RecommendationService"}, "S8": {"CheckoutService"},
              "S9": {"AdService", "CurrencyService"}, "S10": {"EmailService"}}
CLAIM_RE = re.compile(r"^(confirmed|rejected): (?:consistente: la caída de )?(\S+?) ")


def verifier_offline(kg: FrozenKG) -> dict:
    tools = kg.as_tools()
    out = {}
    for sc in ALL_FAULT_SCENARIOS:
        sid = sc["scenario_id"]
        rows = {}
        for h in kg.services:
            r = verify_hypothesis(tools, sc["observable_logs"], h, kg.services)
            rows[h] = {"verdict": r.verdict, "observed_failing": r.observed_failing,
                       "observed_healthy": r.observed_healthy,
                       "under": r.under_explained, "over": r.over_predicted}
        out[sid] = {
            "observed_failing": rows[kg.services[0]]["observed_failing"],
            "observed_healthy": rows[kg.services[0]]["observed_healthy"],
            "confirmed": sorted(h for h, v in rows.items() if v["verdict"] == "confirmed"),
            "true_cause_verdicts": {h: rows[h]["verdict"] for h in sorted(TRUE_CAUSE[sid])},
            "true_cause_reason": {h: {"under": rows[h]["under"], "over": rows[h]["over"]}
                                  for h in sorted(TRUE_CAUSE[sid])},
            "wrong_confirmed": sorted(h for h, v in rows.items()
                                      if v["verdict"] == "confirmed" and h not in TRUE_CAUSE[sid]),
        }
    n_true = sum(len(TRUE_CAUSE[s]) for s in out)
    n_wrong = sum(len(kg.services) - len(TRUE_CAUSE[s]) for s in out)
    tp = sum(sum(v == "confirmed" for v in out[s]["true_cause_verdicts"].values()) for s in out)
    fp = sum(len(out[s]["wrong_confirmed"]) for s in out)
    out["_summary"] = {"true_cause_hypotheses": n_true, "true_cause_confirmed": tp,
                       "wrong_hypotheses": n_wrong, "wrong_confirmed": fp,
                       "sensitivity": round(tp / n_true, 4),
                       "specificity": round(1 - fp / n_wrong, 4)}
    return out


def findings_runs() -> dict:
    runs: dict = {}
    for line in INPUTS["mas_findings"].read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        runs.setdefault(d["run_id"], {"scenario_id": d["scenario_id"], "cf": []})
        if d["agent"] == "counterfactual":
            m = CLAIM_RE.match(d["claim"])
            if m:
                runs[d["run_id"]]["cf"].append((m.group(1), m.group(2)))
    return runs


def verifier_empirical(results: dict, runs: dict, lo: str, hi: str, offline: dict) -> dict:
    """Map each scenario repetition of a frozen MAS run to its findings run (same order),
    check the mapping against the stored per-rep verdict, and tabulate verifier behaviour."""
    win = [(rid, v) for rid, v in sorted(runs.items())
           if lo <= rid <= hi and v["scenario_id"] is not None]
    reps = [(r["id"], rep) for r in results["results"] if r["kind"] == "scenario"
            for rep in r["reps"]]
    assert len(win) == len(reps), (len(win), len(reps))
    per_rep, checks = [], {"total": 0, "true_cause_checked": 0, "true_cause_rejected": 0,
                           "wrong_cause_checked": 0, "wrong_cause_confirmed": 0}
    mapping_ok = 0
    for (iid, rep), (rid, run) in zip(reps, win):
        sid = scenario_of(iid)
        assert run["scenario_id"] == sid, (iid, rid, run["scenario_id"])
        cf = run["cf"]
        last = cf[-1][0] if cf else None
        mapping_ok += int(last == rep.get("counterfactual"))
        for verdict, hyp in cf:
            checks["total"] += 1
            true = hyp in TRUE_CAUSE[sid]
            if true:
                checks["true_cause_checked"] += 1
                checks["true_cause_rejected"] += int(verdict == "rejected")
            else:
                checks["wrong_cause_checked"] += 1
                checks["wrong_cause_confirmed"] += int(verdict == "confirmed")
        confirmed = [h for v, h in cf if v == "confirmed"]
        last_conf = confirmed[-1] if confirmed else None
        rc = bool(rep["judge"].get("root_cause_correct"))
        if last_conf and last_conf in TRUE_CAUSE[sid]:
            cat = "A_finalized_on_confirmed_true_cause"
        elif last_conf and rc:
            cat = "B_confirmed_other_service_but_answer_names_true_cause"
        elif last_conf:
            cat = "C_confirmed_other_service_answer_wrong"
        elif cf and rc:
            cat = "D_no_confirmation_answer_names_true_cause"
        elif cf:
            cat = "E_no_confirmation_answer_wrong"
        else:
            cat = "F_verifier_never_called"
        per_rep.append({"item": iid, "rep": rep["rep"], "run_id": rid, "checks": cf,
                        "last_confirmed": last_conf, "judge_root_cause_correct": rc,
                        "category": cat})
    cats: dict = {}
    for p in per_rep:
        cats.setdefault(p["category"], 0)
        cats[p["category"]] += 1
    by_sc: dict = {}
    for p in per_rep:
        s = scenario_of(p["item"])
        d = by_sc.setdefault(s, {"reps": 0, "true_cause_checks": 0, "true_cause_rejections": 0,
                                 "categories": {}})
        d["reps"] += 1
        for v, h in p["checks"]:
            if h in TRUE_CAUSE[s]:
                d["true_cause_checks"] += 1
                d["true_cause_rejections"] += int(v == "rejected")
        d["categories"][p["category"]] = d["categories"].get(p["category"], 0) + 1
    return {"window": [lo, hi], "n_scenario_reps": len(reps),
            "mapping_check_last_verdict_matches_frozen": f"{mapping_ok}/{len(reps)}",
            "checks": checks, "rep_categories": cats, "by_scenario": by_sc, "per_rep": per_rep}


def offline_vs_logged(runs: dict, offline: dict, lo: str, hi: str, kg: FrozenKG) -> dict:
    """Every logged (scenario, canonical hypothesis) verdict in the window must equal the
    offline replay -- validates the stub KG + log inputs."""
    agree = total = 0
    diffs = []
    tools = kg.as_tools()
    logs = {s["scenario_id"]: s["observable_logs"] for s in ALL_FAULT_SCENARIOS}
    for rid, run in runs.items():
        if not (lo <= rid <= hi) or run["scenario_id"] not in logs:
            continue
        for verdict, hyp in run["cf"]:
            if hyp not in kg.services:
                continue
            total += 1
            off = verify_hypothesis(tools, logs[run["scenario_id"]], hyp, kg.services).verdict
            agree += int(off == verdict)
            if off != verdict:
                diffs.append((rid, run["scenario_id"], hyp, verdict, off))
    return {"compared": total, "agree": agree, "disagreements": diffs}


# --------------------------------------------------------------------------- #
# 7. Healthy controls: three-way reclassification
# --------------------------------------------------------------------------- #

def clopper_pearson(k: int, n: int, alpha: float = 0.05):
    from scipy.stats import beta
    lo = 0.0 if k == 0 else float(beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [round(lo, 4), round(hi, 4)]


def controls(labels: dict, files: dict) -> dict:
    out = {}
    for cond, systems in labels["labels"].items():
        for sysname, by_q in systems.items():
            res = BVA.items_by_id(files[(cond, sysname)])
            reps_lab, q_major, missing, judge_rc, cf_seen = [], {}, [], 0, set()
            for qid, labs in by_q.items():
                item = res[qid]
                assert item["kind"] == "control"
                for rep, (lab, quote) in zip(item["reps"], labs):
                    if quote not in rep["answer"]:
                        missing.append(f"{qid}/rep{rep['rep']}")
                    reps_lab.append(lab)
                    judge_rc += int(bool(rep["judge"].get("root_cause_correct")))
                    cf_seen.add(rep.get("counterfactual"))
                cnt = {c: sum(1 for l, _ in labs if l == c) for c in ("TN", "FP", "ABST")}
                q_major[qid] = max(cnt, key=cnt.get) if max(cnt.values()) >= 2 else "MIXED"
            n = len(reps_lab)
            k = {c: reps_lab.count(c) for c in ("TN", "FP", "ABST")}
            out[f"{cond}/{sysname}"] = {
                "n_reps": n, "counts": k,
                "rates": {c: round(v / n, 4) for c, v in k.items()},
                "ci95_clopper_pearson_reps": {c: clopper_pearson(v, n) for c, v in k.items()},
                "question_majority": q_major,
                "question_level_counts": {c: list(q_major.values()).count(c)
                                          for c in ("TN", "FP", "ABST", "MIXED")},
                "ci95_clopper_pearson_questions_FP": clopper_pearson(
                    list(q_major.values()).count("FP"), len(q_major)),
                "frozen_judge_root_cause_correct": judge_rc,
                "counterfactual_field_values": sorted(str(x) for x in cf_seen),
                "quotes_not_found": missing,
            }
    return out


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def git_head() -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def main() -> None:
    kg = FrozenKG()
    sets = blast_sets(kg)
    texts = text_corrections(kg)
    F = {k: (jload(p) if p.suffix == ".json" else None) for k, p in INPUTS.items()}
    rename = F["eval_set_v2_perturbed"]["rename_map"]

    # ---- frozen reproduction sanity -------------------------------------------------
    sanity = [check_frozen_reproduction(F[k], k) for k in
              ("rag_pilot", "mas_pilot", "mas_single_agent", "mas_no_counterfactual",
               "mas_no_memory", "rag_v2", "mas_v2", "rag_pert", "mas_pert")]
    pilot0 = run_pilot(F["rag_pilot"], F["mas_pilot"],
                       {"single-agent": F["mas_single_agent"],
                        "no-counterfactual": F["mas_no_counterfactual"],
                        "no-memory": F["mas_no_memory"]})
    v20 = run_v2(F["rag_v2"], F["mas_v2"], F["rag_pert"], F["mas_pert"])
    frozen_cmp = {
        "pilot": F["comparison_pilot"][0]["metrics"]["blast_f1_mean"],
        "v2": F["comparison_v2"]["rag_vs_mas"]["metrics"]["blast_f1_mean"],
        "pert_rag": F["comparison_v2"]["perturbation_delta"]["rag"]["metrics"]["blast_f1_mean"],
        "pert_mas": F["comparison_v2"]["perturbation_delta"]["mas"]["metrics"]["blast_f1_mean"],
    }
    for i, c in enumerate(F["comparison_ablations"]):
        frozen_cmp[f"abl_{c['sys']}"] = c["metrics"]["blast_f1_mean"]
    replayed = {"pilot": blast_of(pilot0["rag_vs_mas"]), "v2": blast_of(v20["rag_vs_mas"]),
                "pert_rag": blast_of(v20["pert_rag"]), "pert_mas": blast_of(v20["pert_mas"])}
    for tag, c in pilot0["ablations"].items():
        replayed[f"abl_mas-{tag}"] = blast_of(c)
    stats_repro = {k: (json.dumps(replayed[k], sort_keys=True) ==
                       json.dumps(frozen_cmp[k], sort_keys=True)) for k in frozen_cmp}

    # ---- corrected GT copies ---------------------------------------------------------
    pilot_items = [{k: r[k] for k in ("id", "kind", "category", "question", "reference",
                                      "expected_services")} for r in F["rag_pilot"]["results"]]
    gt_out, diffs = {}, {}
    for definition in sets:
        v2_items, p_items, pe_items = [], [], []
        for it in F["eval_set_v2"]["items"]:
            c, ch = correct_item(it, definition, sets, texts)
            v2_items.append(c)
            if ch:
                diffs.setdefault(definition, {}).setdefault("v2", {})[it["id"]] = {
                    f: {"before": it[f], "after": c[f]} for f in ch}
        for it in pilot_items:
            c, ch = correct_item(it, definition, sets, texts)
            p_items.append(c)
            if ch:
                diffs.setdefault(definition, {}).setdefault("pilot", {})[it["id"]] = {
                    f: {"before": it[f], "after": c[f]} for f in ch}
        for it in F["eval_set_v2_perturbed"]["items"]:
            c, ch = correct_item(it, definition, sets, {}, rename=rename)
            pe_items.append(c)
            if ch:
                diffs.setdefault(definition, {}).setdefault("perturbed", {})[it["id"]] = {
                    f: {"before": it[f], "after": c[f]} for f in ch}
        gt_out[definition] = {"pilot": p_items, "v2": v2_items, "perturbed": pe_items}

    primary = "D2_functional"
    meta = {"errata_of": "v1.0-online-boutique", "blast_radius_definition": primary,
            "generated_by": "experiments/v1_errata/recompute_errata.py",
            "note": "Corrected copy. The frozen file is untouched."}
    (HERE / "eval_set_v2_corrected.json").write_text(json.dumps(
        {**{k: v for k, v in F["eval_set_v2"].items() if k != "items"}, **meta,
         "items": gt_out[primary]["v2"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (HERE / "eval_set_v2_perturbed_corrected.json").write_text(json.dumps(
        {**{k: v for k, v in F["eval_set_v2_perturbed"].items() if k != "items"}, **meta,
         "items": gt_out[primary]["perturbed"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (HERE / "eval_set_v1_pilot_corrected.json").write_text(json.dumps(
        {**meta, "source": "header fields of experiments/rag_baseline_results.json "
                           "(the 12-question pilot GT is built in code, not stored as a file)",
         "items": gt_out[primary]["pilot"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (HERE / "gt_diff.json").write_text(json.dumps(
        {"blast_sets": sets, "frozen_scenario_blast": {
            sid: sorted(next(it["expected_services"] for it in F["eval_set_v2"]["items"]
                             if it["id"] == sid or it["id"] == f"{sid}-Q1"))
            for sid in FAULT_COMPONENTS},
         "text_corrections": texts, "diffs": diffs}, ensure_ascii=False, indent=2),
        encoding="utf-8")

    # ---- recompute blast-F1 under each definition -----------------------------------
    def exp_map(items):
        return {it["id"]: it["expected_services"] for it in items}

    recompute = {}
    stored_flag_ids = {it["id"] for it in F["eval_set_v2"]["items"]
                       if it.get("blast_applicable")}
    for definition in sets:
        g = gt_out[definition]
        pr, pm = rescore(F["rag_pilot"], exp_map(g["pilot"])), rescore(F["mas_pilot"], exp_map(g["pilot"]))
        abl = {t: rescore(F[k], exp_map(g["pilot"])) for t, k in
               (("single-agent", "mas_single_agent"), ("no-counterfactual", "mas_no_counterfactual"),
                ("no-memory", "mas_no_memory"))}
        P = run_pilot(pr, pm, abl)
        vr, vm = rescore(F["rag_v2"], exp_map(g["v2"])), rescore(F["mas_v2"], exp_map(g["v2"]))
        pe_r = rescore(F["rag_pert"], exp_map(g["perturbed"]))
        pe_m = rescore(F["mas_pert"], exp_map(g["perturbed"]))
        V = run_v2(vr, vm, pe_r, pe_m)
        entry = {"pilot": blast_of(P["rag_vs_mas"]),
                 "pilot_ablations": {t: blast_of(c) for t, c in P["ablations"].items()},
                 "v2": blast_of(V["rag_vs_mas"]), "pert_rag": blast_of(V["pert_rag"]),
                 "pert_mas": blast_of(V["pert_mas"])}
        if definition == primary:
            VE = run_v2(vr, vm, pe_r, pe_m, blast_ids=stored_flag_ids)
            entry["v2_E5_stored_flag"] = blast_of(VE["rag_vs_mas"])
            per_item = {}
            for src, dst in (("rag_v2", vr), ("mas_v2", vm)):
                for r0, r1 in zip(F[src]["results"], dst["results"]):
                    if r0["aggregate"]["blast_f1_mean"] != r1["aggregate"]["blast_f1_mean"]:
                        per_item.setdefault(r0["id"], {})[src] = [
                            r0["aggregate"]["blast_f1_mean"], r1["aggregate"]["blast_f1_mean"]]
            for src, dst in (("rag_pilot", pr), ("mas_pilot", pm)):
                for r0, r1 in zip(F[src]["results"], dst["results"]):
                    if r0["aggregate"]["blast_f1_mean"] != r1["aggregate"]["blast_f1_mean"]:
                        per_item.setdefault("pilot:" + r0["id"], {})[src] = [
                            r0["aggregate"]["blast_f1_mean"], r1["aggregate"]["blast_f1_mean"]]
            entry["per_item_changes"] = per_item
        recompute[definition] = entry
    VE0 = run_v2(F["rag_v2"], F["mas_v2"], F["rag_pert"], F["mas_pert"], blast_ids=stored_flag_ids)
    recompute["frozen_GT_E5_stored_flag"] = {"v2": blast_of(VE0["rag_vs_mas"])}

    # ---- judge-dependent: affected items + bounds ------------------------------------
    affected_v2 = sorted(set(diffs[primary].get("v2", {})) & {
        i for i, d in diffs[primary].get("v2", {}).items() if "reference" in d})
    affected_pilot = sorted(i for i, d in diffs[primary].get("pilot", {}).items()
                            if "reference" in d)
    judge = {"v2": judge_bounds(F["rag_v2"], F["mas_v2"], affected_v2),
             "pilot": judge_bounds(F["rag_pilot"], F["mas_pilot"], affected_pilot),
             "status": "requires re-judging, not done"}

    # ---- verifier -----------------------------------------------------------------
    offline = verifier_offline(kg)
    previous = HERE / "errata_results.json"
    if INPUTS["mas_findings"].exists():
        runs = findings_runs()
        windows = {"pilot": ("20260626T145321", "20260626T152138", F["mas_pilot"]),
                   "v2": ("20260711T194943", "20260711T220104", F["mas_v2"])}
        empirical = {k: verifier_empirical(res, runs, lo, hi, offline)
                     for k, (lo, hi, res) in windows.items()}
        agreement = {k: offline_vs_logged(runs, offline, lo, hi, kg)
                     for k, (lo, hi, _) in windows.items()}
        s7_trace = [p for p in empirical["v2"]["per_rep"] if p["item"].startswith("S7")]
        verifier = {"offline": offline, "offline_vs_logged": agreement,
                    "empirical": {k: {kk: vv for kk, vv in v.items() if kk != "per_rep"}
                                  for k, v in empirical.items()},
                    "s7_v2_trace": s7_trace}
    else:
        # The empirical part needs the gitignored findings log; keep the committed values.
        print(f"[warn] {INPUTS['mas_findings']} not found: keeping the empirical verifier "
              "section from the committed errata_results.json", file=sys.stderr)
        kept = jload(previous)["verifier"] if previous.exists() else {}
        verifier = {**kept, "offline": offline}

    # ---- controls -------------------------------------------------------------------
    labels = F["control_labels"]
    ctrl = controls(labels, {("v2_base", "rag"): F["rag_v2"], ("v2_base", "mas"): F["mas_v2"],
                             ("v2_perturbed", "rag"): F["rag_pert"],
                             ("v2_perturbed", "mas"): F["mas_pert"]})
    ctrl["published_fp_rate_controls"] = F["comparison_v2"]["fp_rate_controls"]
    ctrl["mas_control_logs_access"] = {
        "control_ids_in_ALL_FAULT_SCENARIOS": sorted(
            s["scenario_id"] for s in ALL_FAULT_SCENARIOS if s["scenario_id"].startswith("S0")),
        "note": "agent/mas_eval_runner.py passes scenario_id=None for kind=='control', so the "
                "MAS received no logs and no verify_root_cause tool on S0a-S0d; the RAG corpus "
                "did index the healthy logs (rag_corpus_builder.py healthy_log group)."}

    out = {
        "provenance": {"git_head": git_head(),
                       "inputs_sha256": {k: (sha256(p) if p.exists() else "missing")
                                         for k, p in INPUTS.items()}},
        "sanity": {"per_rep_f1_reproduction": sanity, "stats_reproduction": stats_repro},
        "kg_facts": {"services": kg.services, "n_calls_edges": len(kg.calls),
                     "leaves": sorted(kg.leaves()), "fanin": kg.fanin(),
                     "frontend_leaf_chains": [" -> ".join(c) for c in kg.chains_from()],
                     "product_id_locations": kg.product_id_locations()},
        "blast_sets": sets,
        "recompute_blast_f1": recompute,
        "frozen_blast_f1": frozen_cmp,
        "judge_dependent": judge,
        "verifier": verifier,
        "controls": ctrl,
    }
    (HERE / "errata_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                              encoding="utf-8")

    # ---- console summary --------------------------------------------------------------
    print("sanity per-rep:", sanity)
    print("sanity stats:", stats_repro)
    for d, e in recompute.items():
        for k in ("pilot", "v2", "pert_rag", "pert_mas", "v2_E5_stored_flag"):
            if k in e:
                m = e[k]
                print(f"{d:28s} {k:18s} n={m['n']:2d} ref={m['ref_mean']:.4f} "
                      f"sys={m['sys_mean']:.4f} d={m['delta_mean']:+.4f} ci={m['ci95']} "
                      f"p={m['wilcoxon_p']}")
    print("judge v2:", json.dumps({k: v for k, v in judge["v2"].items() if k != "affected_items"}))
    print("judge pilot:", json.dumps({k: v for k, v in judge["pilot"].items() if k != "affected_items"}))
    print("verifier agreement:", {k: (v["agree"], v["compared"])
                                   for k, v in verifier.get("offline_vs_logged", {}).items()})
    for k, v in verifier.get("empirical", {}).items():
        print("verifier", k, v["mapping_check_last_verdict_matches_frozen"], v["checks"],
              v["rep_categories"])
    for k, v in ctrl.items():
        if "counts" in v:
            print("controls", k, v["counts"], v["question_level_counts"],
                  "missing quotes:", v["quotes_not_found"])


if __name__ == "__main__":
    main()
