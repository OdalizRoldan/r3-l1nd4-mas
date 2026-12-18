"""RCE-050: paired statistics of LLM-arm runs (offline, no LLM, no KG)."""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import binomtest

from agent_v2.reporting import macros as M
from agent_v2.stats import compare as C
from agent_v2.stats import methods as S

COMMIT = "abc1234"
CFG = {"arms_yaml": "a" * 64, "models_yaml": "b" * 64, "prompts": "c" * 64}
# case_id, service, fault, split, quality_flag
REGISTRY = [
    ("c1", "cartservice", "cpu", "dev", "ok"),
    ("c2", "emailservice", "cpu", "dev", "ok"),
    ("c3", "adservice", "mem", "dev", "ok"),
    ("c4", "frontend", "mem", "dev", "truncated"),
    ("c5", "cartservice", "delay", "dev", "ok"),
    ("c6", "emailservice", "delay", "dev", "ok"),
    ("t1", "cartservice", "cpu", "test", "ok"),
]
SVC = {c: s for c, s, *_ in REGISTRY}
OTHERS = ["currencyservice", "paymentservice", "shippingservice", "recommendationservice",
          "checkoutservice", "productcatalogservice"]


# ---------------------------------------------------------------------------- fixtures

def _rank(answer: str, pos: int | None) -> list[str]:
    r = [o for o in OTHERS if o != answer][:5]
    if pos is not None:
        r = r[:4]
        r.insert(pos - 1, answer)
    return r


def _rec(cid: str, arm: str, model: str, pos: int | None = 1, outcome: str = "scored") -> dict:
    return {"case_id": cid, "system": "OB", "outcome": outcome, "arm": arm, "model": model,
            "ranking": _rank(SVC[cid], pos) if outcome == "scored" else [],
            "errors": [] if outcome == "scored" else ["x"]}


def _write_registry(root: Path) -> Path:
    reg = root / "experiments/v2/cases.csv"
    reg.parent.mkdir(parents=True, exist_ok=True)
    lines = ["case_id,dataset,system,service,fault,rep,split,quality_flag"]
    lines += [f"{c},RE2,OB,{s},{f},1,{sp},{q}" for c, s, f, sp, q in REGISTRY]
    reg.write_bytes(("\n".join(lines) + "\n").encode())
    return reg


def _write_run(root: Path, run_id: str, arm: str, model: str, positions: dict,
               split: str = "dev") -> Path:
    """``positions``: case_id -> rank of the true service (None: absent, 'ff': format failure)."""
    d = root / "experiments/v2/runs" / run_id
    d.mkdir(parents=True)
    meta = {"run_id": run_id, "arm": arm, "arm_config": {"architecture": "x"}, "split": split,
            "dataset": "RE2", "system": "OB",
            "config_sha256": {**CFG, "arm": arm.lower() * 32, "model": model},
            "budgets": {"max_llm_calls": 30}, "l3": {"g_variant": "strict"}}
    recs = [_rec(c, arm, model, outcome="format_failure") if p == "ff"
            else _rec(c, arm, model, pos=p) for c, p in positions.items()]
    (d / "run.json").write_bytes((json.dumps(meta) + "\n").encode())
    (d / "cases.jsonl").write_bytes("".join(json.dumps(r) + "\n" for r in recs).encode())
    return d


# A2 vs A4, model m1: rank-1 hits A2 = c1 c2 c3 c5 (c4 at 2, c6 format failure),
# A4 = c1 c4. Discordant: b = 3 (c2, c3, c5), c = 1 (c4).
A2_M1 = {"c1": 1, "c2": 1, "c3": 1, "c4": 2, "c5": 1, "c6": "ff"}
A4_M1 = {"c1": 1, "c2": None, "c3": 3, "c4": 1, "c5": None, "c6": 2}
# model m2: A2 hits all six, A4 none -> b = 6, c = 0.
A2_M2 = {c: 1 for c in A2_M1}
A4_M2 = {c: 2 for c in A2_M1}


@pytest.fixture
def repo(tmp_path: Path):
    reg = _write_registry(tmp_path)
    runs = [_write_run(tmp_path, "a2-m1", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a4-m1", "A4", "m1", A4_M1),
            _write_run(tmp_path, "a2-m2", "A2", "m2", A2_M2),
            _write_run(tmp_path, "a4-m2", "A4", "m2", A4_M2)]
    return tmp_path, reg, runs


def _build(root, reg, runs, **kw):
    kw.setdefault("resamples", 2000)
    return C.build(runs, root, reg, COMMIT, **kw)


def _cmp(doc, model, first="A2", second="A4"):
    return next(c for c in doc["comparisons"]
                if c["model"] == model and c["first"] == first and c["second"] == second)


# ------------------------------------------------------------------------------ McNemar

@pytest.mark.parametrize("b,c,two,greater,less", [
    (2, 4, Fraction(44, 64), Fraction(57, 64), Fraction(22, 64)),   # 2*(1+6+15)/64
    (3, 1, Fraction(10, 16), Fraction(5, 16), Fraction(15, 16)),
    (7, 0, Fraction(2, 128), Fraction(1, 128), Fraction(1)),
    (1, 9, Fraction(22, 1024), Fraction(1023, 1024), Fraction(11, 1024)),
    (5, 5, Fraction(1), Fraction(638, 1024), Fraction(638, 1024)),   # 2*P(X<=5) > 1, capped
])
def test_mcnemar_exact_hand_computed(b, c, two, greater, less):
    r = S.mcnemar_exact(b, c)
    assert r["n_discordant"] == b + c
    assert r["p_two_sided"] == pytest.approx(float(two), abs=1e-15)
    assert r["p_greater"] == pytest.approx(float(greater), abs=1e-15)
    assert r["p_less"] == pytest.approx(float(less), abs=1e-15)
    assert r["p_two_sided"] == pytest.approx(binomtest(b, b + c, 0.5).pvalue, abs=1e-12)


def test_mcnemar_no_discordant_pairs_and_bad_input():
    assert S.mcnemar_exact(0, 0)["p_two_sided"] == 1.0
    with pytest.raises(ValueError):
        S.mcnemar_exact(-1, 2)


# --------------------------------------------------------------------------------- Holm

def test_holm_step_down_and_monotone():
    adj = S.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adj == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    assert S.holm({"x": 0.7, "y": 0.6}) == {"x": 1.0, "y": 1.0}
    assert S.holm({"only": 0.02}) == {"only": 0.02}


# ---------------------------------------------------------------------------- bootstrap

def test_bootstrap_seeded_and_mean():
    v = np.array([[1.0], [0.0], [1.0], [1.0], [0.0], [1.0]])
    cl = ["a", "b", "c", "d", "e", "f"]
    st = ["s"] * 6
    b1 = S.cluster_bootstrap(v, cl, st, 500, seed=7)
    b2 = S.cluster_bootstrap(v, cl, st, 500, seed=7)
    b3 = S.cluster_bootstrap(v, cl, st, 500, seed=8)
    assert b1.estimate[0] == pytest.approx(4 / 6)
    assert np.array_equal(b1.samples, b2.samples)
    assert not np.array_equal(b1.samples, b3.samples)
    lo, hi = b1.interval(0.95)[:, 0]
    assert lo <= 4 / 6 <= hi


def test_bootstrap_keeps_clusters_intact_and_respects_strata():
    # one stratum, cluster A = two hits, cluster B = two misses: means only 0, .5 or 1
    b = S.cluster_bootstrap(np.array([[1.0], [1.0], [0.0], [0.0]]), ["A", "A", "B", "B"],
                            ["s"] * 4, 1000, seed=1)
    assert set(np.round(b.samples[:, 0], 9)) <= {0.0, 0.5, 1.0}
    assert b.n_clusters == 2 and b.n_strata == 1
    # stratum s1 all hits, s2 all misses, equal sizes: every resample has mean exactly 0.5
    b = S.cluster_bootstrap(np.array([[1.0], [1.0], [0.0], [0.0]]), ["a", "b", "c", "d"],
                            ["s1", "s1", "s2", "s2"], 1000, seed=1)
    assert np.allclose(b.samples[:, 0], 0.5)
    # one cluster per stratum: no variance at all
    b = S.cluster_bootstrap(np.array([[1.0], [0.0]]), ["a", "b"], ["s1", "s2"], 100, seed=1)
    assert b.singleton_strata == 2 and np.allclose(b.interval(0.95), 0.5)


def test_bootstrap_rejects_cluster_across_strata():
    with pytest.raises(ValueError, match="more than one stratum"):
        S.cluster_bootstrap(np.array([[1.0], [0.0]]), ["a", "a"], ["s1", "s2"], 10, seed=1)


# --------------------------------------------------------------------------------- TOST

def test_tost_wording():
    narrow = np.linspace(-0.01, 0.01, 1001)
    t = S.tost_from_bootstrap(narrow, margin=0.05, alpha=0.05)
    assert t["equivalence_shown"] and t["ci_level"] == pytest.approx(0.9)
    wide = np.linspace(-0.2, 0.2, 1001)
    t = S.tost_from_bootstrap(wide, margin=0.05, alpha=0.05)
    assert not t["equivalence_shown"] and t["wording"] == "not shown to be equivalent"
    with pytest.raises(ValueError):
        S.tost_from_bootstrap(narrow, margin=0, alpha=0.05)


# ---------------------------------------------------------------------- non-determinism

def test_rank1_agreement_hand_example():
    r = S.rank1_agreement({"c1": ["a", "a", "a"], "c2": ["a", "b", "a"],
                           "c3": ["a", "b", "c"], "c4": [None, None, "a"]})
    assert r["all_agree"] == 1 and r["reps"] == 3 and r["n_cases"] == 4
    assert r["modal_share_counts"] == {"3/3": 1, "2/3": 2, "1/3": 1}
    # pairs (1,2): c1, c4 -> 2; (1,3): c1, c2 -> 2; (2,3): c1 -> 1
    assert [p["same_rank1"] for p in r["pairwise"]] == [2, 2, 1]
    assert r["mean_pairwise_agreement"] == pytest.approx(5 / 12)
    with pytest.raises(ValueError, match="unequal"):
        S.rank1_agreement({"c1": ["a", "a"], "c2": ["a"]})
    with pytest.raises(ValueError, match="at least two"):
        S.rank1_agreement({"c1": ["a"]})


# -------------------------------------------------------------------------- end to end

def test_paired_values_hand_computed(repo):
    doc = _build(*repo)
    assert doc["schema"] == C.SCHEMA and doc["split"] == "dev"
    assert "NOT evaluation results" in doc["status"]
    c = _cmp(doc, "m1")
    assert c["role"] == "primary"
    main = c["results"]["primary"]["all"]["pooled"]
    assert main["n"] == 6
    assert main["first"]["AC@1"] == pytest.approx(4 / 6, abs=1e-6)
    assert main["second"]["AC@1"] == pytest.approx(2 / 6, abs=1e-6)
    assert main["difference"]["AC@1"]["estimate"] == pytest.approx(1 / 3, abs=1e-6)
    assert main["difference"]["AC@3"]["estimate"] == pytest.approx(1 / 6, abs=1e-6)
    lo, hi = main["difference"]["AC@1"]["ci"]
    assert lo <= 1 / 3 <= hi
    mc = main["mcnemar_ac1"]
    assert (mc["b"], mc["c"]) == (3, 1) and mc["p_two_sided"] == pytest.approx(0.625)
    assert main["within_run_noise_ac1"] is False
    # answered view drops c6 (format failure in A2): A2 4/5, A4 2/5
    ans = c["results"]["answered"]["all"]["pooled"]
    assert ans["n"] == 5 and ans["difference"]["AC@1"]["estimate"] == pytest.approx(0.4)
    # quality_ok drops c4 (truncated): A2 4/5, A4 1/5
    ok = c["results"]["primary"]["quality_ok"]["pooled"]
    assert ok["n"] == 5 and ok["difference"]["AC@1"]["estimate"] == pytest.approx(0.6)
    assert c["results"]["primary"]["all"]["RE2-OB"] == main
    arm = next(a for a in doc["arms"] if a["arm"] == "A2" and a["model"] == "m1")
    assert arm["results"]["primary"]["all"]["pooled"]["metrics"]["AC@1"]["estimate"] \
        == pytest.approx(4 / 6, abs=1e-6)
    assert arm["per_case_primary"]["c6"] == [0, 0, 0, 0, 0]


def test_holm_confirmatory_across_models(repo):
    doc = _build(*repo)
    tests = {t["test"]: t for t in doc["multiplicity"]["confirmatory"]["tests"]}
    assert tests["A2-A4|m2"]["p"] == pytest.approx(1 / 32)
    assert tests["A2-A4|m2"]["p_holm"] == pytest.approx(1 / 16)
    assert tests["A2-A4|m1"]["p_holm"] == pytest.approx(0.625)
    assert doc["multiplicity"]["secondary"]["tests"] == []


def test_one_sided_primary_alternative(repo):
    doc = _build(*repo, alternative="greater")
    tests = {t["test"]: t["p"] for t in doc["multiplicity"]["confirmatory"]["tests"]}
    assert tests["A2-A4|m1"] == pytest.approx(5 / 16)     # P(X >= 3 | n = 4)


def test_deterministic_output(repo):
    a = C.to_json(_build(*repo))
    b = C.to_json(_build(*repo))
    assert a == b and a.isascii()
    assert C.to_json(_build(*repo, seed=1)) != a


def test_provenance_recorded(repo):
    root, reg, runs = repo
    doc = _build(*repo)
    assert doc["commit"] == COMMIT
    assert doc["inputs"]["registry"] == {"path": "experiments/v2/cases.csv",
                                         "sha256": M.sha256_lf(reg)}
    by = {r["path"]: r for r in doc["inputs"]["runs"]}
    r = by["experiments/v2/runs/a2-m1"]
    assert r["cases_jsonl_sha256"] == M.sha256_lf(runs[0] / "cases.jsonl")
    assert r["run_json_sha256"] == M.sha256_lf(runs[0] / "run.json")
    assert doc["parameters"]["bootstrap"]["seed"] == C.DEFAULT_SEED


def test_tost_only_with_margin(repo):
    main = _cmp(_build(*repo), "m1")["results"]["primary"]["all"]["pooled"]
    assert "tost_ac1" not in main
    main = _cmp(_build(*repo, tost_margin=0.05), "m1")["results"]["primary"]["all"]["pooled"]
    assert main["tost_ac1"]["wording"] == "not shown to be equivalent"


def test_test_split_refused_unless_allowed(tmp_path):
    reg = _write_registry(tmp_path)
    runs = [_write_run(tmp_path, "a2", "A2", "m1", {"t1": 1}, split="test"),
            _write_run(tmp_path, "a4", "A4", "m1", {"t1": 2}, split="test")]
    with pytest.raises(M.ReportError, match="--allow-test"):
        C.build(runs, tmp_path, reg, COMMIT, resamples=10)
    doc = C.build(runs, tmp_path, reg, COMMIT, resamples=10, allow_test=True)
    assert doc["allow_test"] is True and "allowed explicitly" in doc["status"]


def test_pairing_error_when_case_sets_differ(tmp_path):
    reg = _write_registry(tmp_path)
    a4 = dict(A4_M1)
    del a4["c6"]
    runs = [_write_run(tmp_path, "a2", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a4", "A4", "m1", a4)]
    with pytest.raises(C.StatsError, match="pairing error"):
        C.build(runs, tmp_path, reg, COMMIT, resamples=10)


def test_unequal_repetitions_across_paired_arms_refused(tmp_path):
    reg = _write_registry(tmp_path)
    runs = [_write_run(tmp_path, "a2-r1", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a2-r2", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a4-r1", "A4", "m1", A4_M1)]
    with pytest.raises(C.StatsError, match="unequal repetitions"):
        C.build(runs, tmp_path, reg, COMMIT, resamples=10)


def test_unbalanced_repetitions_within_arm_refused(tmp_path):
    reg = _write_registry(tmp_path)
    partial = {c: p for c, p in A2_M1.items() if c != "c6"}
    runs = [_write_run(tmp_path, "a2-r1", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a2-r2", "A2", "m1", partial),
            _write_run(tmp_path, "a4-r1", "A4", "m1", A4_M1),
            _write_run(tmp_path, "a4-r2", "A4", "m1", A4_M1)]
    with pytest.raises(M.ReportError, match="unbalanced repetitions"):
        C.build(runs, tmp_path, reg, COMMIT, resamples=10)


def test_explicit_pair_with_missing_arm_refused(repo):
    root, reg, runs = repo
    with pytest.raises(C.StatsError, match="no runs for model"):
        C.build(runs, root, reg, COMMIT, resamples=10, pairs=["A2:A7"] + [],
                primary="A2:A7")
    with pytest.raises(C.StatsError):
        C.parse_pair("A2")
    with pytest.raises(C.StatsError):
        C.parse_pair("A2:A2")


def test_repetitions_averaged_ties_and_agreement(tmp_path):
    """Two repetitions: per-case mean hit, ties at 0.5 reported, rank-1 agreement."""
    reg = _write_registry(tmp_path)
    r2 = dict(A2_M1, c1=2)            # c1: hit in rep 1, miss in rep 2 -> 0.5 (tie)
    runs = [_write_run(tmp_path, "a2-r1", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a2-r2", "A2", "m1", r2),
            _write_run(tmp_path, "a4-r1", "A4", "m1", A4_M1),
            _write_run(tmp_path, "a4-r2", "A4", "m1", A4_M1)]
    doc = C.build(runs, tmp_path, reg, COMMIT, resamples=200)
    main = _cmp(doc, "m1")["results"]["primary"]["all"]["pooled"]
    assert main["first"]["AC@1"] == pytest.approx(3.5 / 6, abs=1e-6)
    mc = main["mcnemar_ac1"]
    assert mc["ties_at_threshold"] == 1 and (mc["b"], mc["c"]) == (3, 2)
    nd = {n["arm"]: n for n in doc["nondeterminism"]}
    assert nd["A2"]["all_agree"] == 5 and nd["A4"]["all_agree"] == 6
    assert main["within_run_noise_ac1"] is False   # noise rule only for single runs


def test_perturbation_pair_by_condition(tmp_path):
    reg = _write_registry(tmp_path)
    orig = _write_run(tmp_path, "a2", "A2", "m1", A2_M1)
    pert = _write_run(tmp_path, "a2p", "A2", "m1", A4_M1)
    meta = json.loads((pert / "run.json").read_text())
    meta["perturbation"] = {"level": "neutral"}
    meta["config_sha256"]["perturbation"] = "p" * 64
    (pert / "run.json").write_bytes((json.dumps(meta) + "\n").encode())
    doc = C.build([orig, pert], tmp_path, reg, COMMIT, resamples=200,
                  pairs=["A2:A2@neutral"], tost_margin=0.05)
    c = _cmp(doc, "m1", "A2", "A2@neutral")
    assert c["results"]["primary"]["all"]["pooled"]["difference"]["AC@1"]["estimate"] \
        == pytest.approx(1 / 3, abs=1e-6)


def test_cli_writes_and_refuses_foreign_files(repo, tmp_path):
    root, reg, runs = repo
    out = root / "experiments/v2/results/x.json"
    md = root / "experiments/v2/results/x.md"
    args = [str(r) for r in runs] + ["--root", str(root), "--registry", str(reg),
                                     "--out", str(out), "--md-out", str(md),
                                     "--resamples", "50"]
    with pytest.raises(SystemExit, match="unverifiable"):   # tmp dir is not a git repo
        C.main(args)
    assert C.main(args + ["--allow-dirty"]) == 0
    doc = json.loads(out.read_text())
    assert doc["commit"] == "nogit" and doc["warnings"]
    assert md.read_text().startswith(C.MD_MARKER)
    assert C.main(args + ["--allow-dirty"]) == 0          # own files may be rewritten
    foreign = root / "experiments/v2/results/foreign.json"
    foreign.write_text("{}\n")
    with pytest.raises(SystemExit, match="refusing to overwrite"):
        C.main([str(r) for r in runs] + ["--root", str(root), "--registry", str(reg),
                                         "--out", str(foreign), "--resamples", "50",
                                         "--allow-dirty"])


def test_stats_package_imports_no_llm_or_kg_client():
    import re
    for f in Path(C.__file__).parent.glob("*.py"):
        src = f.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+(langchain|langgraph|openai|anthropic|boto3|"
                             r"google|neo4j|gqlalchemy|agent_v2\.(agents|providers|kg|"
                             r"knowledge|runner))", src, re.M), f.name


# ------------------------------------------------------- analysis options (decision sheet)

def _brute_signflip(values, clusters):
    """Reference: enumerate every sign pattern over clusters with itertools."""
    from itertools import product
    keys = sorted(set(clusters), key=repr)
    sums = [sum(v for v, c in zip(values, clusters) if c == k) for k in keys]
    n = len(values)
    t_obs = sum(sums) / n
    ts = [sum(s * x for s, x in zip(signs, sums)) / n
          for signs in product((1, -1), repeat=len(keys))]
    eps = 1e-12
    return (sum(abs(t) >= abs(t_obs) - eps for t in ts) / len(ts),
            sum(t >= t_obs - eps for t in ts) / len(ts),
            sum(t <= t_obs + eps for t in ts) / len(ts))


def test_signflip_exact_tiny_case_hand_computed():
    # three clusters, sums 1, 1, 0.5; n = 3: only the all-plus and all-minus patterns reach
    # |T| >= 2.5/3, so p two-sided = 2/8, greater = 1/8, less = 8/8
    r = S.cluster_signflip([1.0, 1.0, 0.5], ["a", "b", "c"], flips=10, seed=1)
    assert r["method"] == "exact" and r["n_patterns"] == 8 and r["seed"] is None
    assert r["estimate"] == pytest.approx(2.5 / 3)
    assert (r["p_two_sided"], r["p_greater"], r["p_less"]) == (0.25, 0.125, 1.0)
    # clusters of several cases, zero-sum clusters, fractional (averaged) differences
    vals = [1 / 3, -1 / 3, 2 / 3, 0.0, -1.0, 1.0, 1 / 3, 0.5, -0.5]
    cls = ["k1", "k1", "k2", "k3", "k3", "k3", "k4", "k5", "k5"]
    r = S.cluster_signflip(vals, cls, flips=10, seed=1)
    two, gt, lt = _brute_signflip(vals, cls)
    assert r["n_clusters"] == 5 and r["method"] == "exact"
    assert (r["p_two_sided"], r["p_greater"], r["p_less"]) == pytest.approx((two, gt, lt))


def test_signflip_monte_carlo_seeded_and_close_to_exact():
    rng = np.random.default_rng(3)
    vals = rng.normal(0.3, 1.0, size=24)
    cls = [i // 2 for i in range(24)]                       # 12 clusters of 2 cases
    exact = S.cluster_signflip(vals, cls, flips=1, seed=1, exact_max=20)
    mc1 = S.cluster_signflip(vals, cls, flips=20_000, seed=5, exact_max=0)
    mc2 = S.cluster_signflip(vals, cls, flips=20_000, seed=5, exact_max=0)
    mc3 = S.cluster_signflip(vals, cls, flips=20_000, seed=6, exact_max=0)
    assert exact["method"] == "exact" and mc1["method"] == "monte_carlo"
    assert mc1 == mc2 and mc1["seed"] == 5 and mc1["p_two_sided"] > 0
    assert mc3["p_two_sided"] != mc1["p_two_sided"]
    assert mc1["p_two_sided"] == pytest.approx(exact["p_two_sided"], abs=0.015)
    with pytest.raises(ValueError):
        S.cluster_signflip([], [], flips=10, seed=1)
    with pytest.raises(ValueError):
        S.cluster_signflip([1.0], ["a", "b"], flips=10, seed=1)


def _null_case_means(rng, n_clusters=30, per_cluster=1, reps=3):
    """Per-case AC@1 means of two exchangeable arms: same per-case hit probability (with a
    cluster random effect), independent repetitions; H0 of no arm difference holds."""
    out_a, out_b, cls = [], [], []
    for k in range(n_clusters):
        base = rng.uniform(0.1, 0.9)
        for _ in range(per_cluster):
            p = min(0.98, max(0.02, base + rng.normal(0, 0.05)))
            out_a.append(rng.binomial(1, p, reps).mean())
            out_b.append(rng.binomial(1, p, reps).mean())
            cls.append(k)
    return np.array(out_a), np.array(out_b), cls


def test_signflip_type_one_error_on_null_data():
    """Fixed seed: rejection rate at 0.05 under H0 stays near the nominal level."""
    rng = np.random.default_rng(20261217)
    n_sim, rej, rej_dd = 400, 0, 0
    for i in range(n_sim):
        a, b, cls = _null_case_means(rng, n_clusters=30, per_cluster=2)
        r = S.cluster_signflip(a - b, cls, flips=499, seed=i, exact_max=0)
        rej += r["p_two_sided"] <= 0.05
        # difference of differences (arm x model) under H0: two independent null models
        c, d, _ = _null_case_means(rng, n_clusters=30, per_cluster=2)
        r = S.cluster_signflip((a - b) - (c - d), cls, flips=499, seed=i, exact_max=0)
        rej_dd += r["p_two_sided"] <= 0.05
    # binomial(400, 0.05) sd ~ 0.011: accept [0.015, 0.085]
    assert 0.015 <= rej / n_sim <= 0.085, rej / n_sim
    assert 0.015 <= rej_dd / n_sim <= 0.085, rej_dd / n_sim


def test_bootstrap_system_strata_null_coverage():
    """Option OPEN-13: percentile CI95 of a null paired difference excludes 0 rarely."""
    rng = np.random.default_rng(7)
    miss = 0
    n_sim = 150
    for i in range(n_sim):
        a, b, cls = _null_case_means(rng, n_clusters=30)
        st = ["OB" if k < 12 else "TT" for k in cls]
        bt = S.cluster_bootstrap((a - b)[:, None], cls, st, 500, seed=i)
        lo, hi = bt.interval(0.95)[:, 0]
        miss += not (lo <= 0.0 <= hi)
    assert miss / n_sim <= 0.12, miss / n_sim


def test_default_options_recorded_and_output_shape_unchanged(repo):
    doc = _build(*repo)
    assert doc["schema"] == "rce050-stats/1"
    ao = doc["parameters"]["analysis_options"]
    assert ao["defaults"] is True
    assert ao["signflip"]["enabled"] is False and ao["family_test"]["value"] == "mcnemar"
    assert ao["bootstrap_strata"]["value"] == "system_fault"
    assert ao["unequal_reps"]["value"] == "refuse"
    assert ao["secondary_family"] == {"value": "pairs_present", "path": None,
                                      "open_point": "OPEN-4"}
    assert ao["model_interactions"]["value"] == []
    assert doc["parameters"]["bootstrap"]["strata"] == ["dataset", "system", "fault"]
    assert doc["open_points"] == C.OPEN_POINTS
    assert "interactions" not in doc and "families" not in doc["inputs"]
    assert "test" not in doc["multiplicity"]["confirmatory"]
    for c in doc["comparisons"]:
        assert "pairing" not in c
        assert "signflip_ac1" not in c["results"]["primary"]["all"]["pooled"]
    # explicit default Options give the same bytes as no options
    assert C.to_json(_build(*repo, options=C.Options())) == C.to_json(doc)
    md = C.render_md(doc, "x.json")
    assert "sign-flip" not in md and "Interactions" not in md


def test_signflip_option_reported_and_family_test(repo):
    doc = _build(*repo, options=C.Options(signflip=True))
    assert doc["schema"] == C.SCHEMA_OPTIONS
    assert doc["parameters"]["analysis_options"]["signflip"]["enabled"] is True
    m1 = _cmp(doc, "m1")["results"]["primary"]["all"]["pooled"]
    sf = m1["signflip_ac1"]
    # per-case dAC@1 (m1) = [0, 1, 1, -1, 1, 0] on 6 singleton clusters: |sum| >= 2 in
    # 10 of the 16 patterns of the four non-zero clusters
    assert sf["method"] == "exact" and sf["n_clusters"] == 6
    assert sf["p_two_sided"] == pytest.approx(10 / 16)
    assert m1["mcnemar_ac1"]["p_two_sided"] == pytest.approx(0.625)   # still reported
    # Holm still on McNemar unless --family-test signflip
    assert "test" not in doc["multiplicity"]["confirmatory"]
    doc = _build(*repo, options=C.Options(family_test="signflip"))
    conf = doc["multiplicity"]["confirmatory"]
    assert conf["test"] == "signflip" and "cluster sign-flip" in doc["multiplicity"]["block"]
    tests = {t["test"]: t["p"] for t in conf["tests"]}
    assert tests["A2-A4|m2"] == pytest.approx(2 / 64)
    assert "OPEN-12" in doc["open_points"] and "sign-flip" in doc["open_points"]["OPEN-12"]


def test_bootstrap_strata_option(repo):
    d0 = _cmp(_build(*repo), "m1")["results"]["primary"]["all"]["pooled"]
    doc = _build(*repo, options=C.Options(bootstrap_strata="system"))
    d1 = _cmp(doc, "m1")["results"]["primary"]["all"]["pooled"]
    assert doc["parameters"]["bootstrap"]["strata"] == ["dataset", "system"]
    assert doc["parameters"]["analysis_options"]["bootstrap_strata"]["value"] == "system"
    assert (d0["n_strata"], d1["n_strata"]) == (3, 1)
    assert d1["difference"]["AC@1"]["estimate"] == d0["difference"]["AC@1"]["estimate"]
    assert d1["difference"]["AC@1"]["ci"] != d0["difference"]["AC@1"]["ci"]
    assert "(dataset, system) strata" in doc["open_points"]["OPEN-13"]


def test_unequal_reps_rep1_option(tmp_path):
    reg = _write_registry(tmp_path)
    r2 = dict(A2_M1, c1=2, c2=2)                  # rep 2 differs: rep 1 must be used
    runs = [_write_run(tmp_path, "a2-r1", "A2", "m1", A2_M1),
            _write_run(tmp_path, "a2-r2", "A2", "m1", r2),
            _write_run(tmp_path, "a4-r1", "A4", "m1", A4_M1)]
    with pytest.raises(C.StatsError, match="unequal repetitions"):
        C.build(runs, tmp_path, reg, COMMIT, resamples=50)
    doc = C.build(runs, tmp_path, reg, COMMIT, resamples=50,
                  options=C.Options(unequal_reps="rep1"))
    c = _cmp(doc, "m1")
    assert c["reps"] == 1
    assert c["pairing"]["rule"] == "rep1"
    assert c["pairing"]["reps_available"] == {"first": 2, "second": 1}
    assert c["pairing"]["rep1_runs"] == ["experiments/v2/runs/a2-r1",
                                         "experiments/v2/runs/a4-r1"]
    main = c["results"]["primary"]["all"]["pooled"]
    assert main["first"]["AC@1"] == pytest.approx(4 / 6, abs=1e-6)      # rep 1 of A2
    assert main["within_run_noise_ac1"] is False                         # |d| = 1/3
    # the arm summary still averages both repetitions
    a2 = next(a for a in doc["arms"] if a["arm"] == "A2")
    assert a2["reps"] == 2
    assert a2["results"]["primary"]["all"]["pooled"]["metrics"]["AC@1"]["estimate"] \
        == pytest.approx(3 / 6, abs=1e-6)
    # equal repetitions are still averaged under the option
    doc = C.build(runs[:1] + runs[2:], tmp_path, reg, COMMIT, resamples=50,
                  options=C.Options(unequal_reps="rep1"))
    assert "pairing" not in _cmp(doc, "m1")


def _write_families(root: Path, body: str) -> Path:
    p = root / "config/v2/analysis_families.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body.encode())
    return p


FAMILIES = """schema: rce050-families/1
models: [m1, m2]
secondary:
  - id: H7-kg
    pair: "A2:A1"
  - id: H5
    model_interaction: "A2:A4"
"""


def test_declared_family_and_model_interaction(repo):
    root, reg, runs = repo
    a1 = _write_run(root, "a1-m1", "A1", "m1", A4_M1)          # A1 = A4 hits on m1 only
    fam = _write_families(root, FAMILIES)
    doc = C.build(runs + [a1], root, reg, COMMIT, resamples=200,
                  options=C.Options(families=fam))
    assert doc["schema"] == C.SCHEMA_OPTIONS
    assert doc["inputs"]["families"] == {"path": "config/v2/analysis_families.yaml",
                                         "sha256": M.sha256_lf(fam)}
    sec = doc["multiplicity"]["secondary"]
    assert sec["composition"] == "declared"
    tests = {t["test"]: t for t in sec["tests"]}
    assert sorted(tests) == ["H5|m1-vs-m2", "H7-kg|m1", "H7-kg|m2"]   # m fixed at 3
    assert tests["H7-kg|m2"]["p"] is None and "missing" in tests["H7-kg|m2"]
    assert tests["H7-kg|m1"]["p"] == pytest.approx(0.625)            # McNemar (3, 1)
    # H5: dd per case = (A2-A4|m1) - (A2-A4|m2) = [-1, 0, 0, -2, 0, -1]: estimate -4/6,
    # exact sign-flip over three non-zero clusters: p two-sided 2/8
    assert tests["H5|m1-vs-m2"]["p"] == pytest.approx(0.25)
    assert tests["H5|m1-vs-m2"]["p_source"] == "signflip"
    # Holm with the missing test at p = 1: sorted 0.25, 0.625, 1 -> 0.75, 1.0, 1.0
    assert tests["H5|m1-vs-m2"]["p_holm"] == pytest.approx(0.75)
    assert any("without runs" in w for w in doc["warnings"])
    it = next(i for i in doc["interactions"] if i["kind"] == "model_interaction")
    blk = it["results"]["primary"]["all"]["pooled"]
    assert blk["contrast"]["AC@1"]["estimate"] == pytest.approx(-4 / 6, abs=1e-6)
    assert blk["signflip_ac1"]["p_less"] == pytest.approx(1 / 8)
    roles = {(c["first"], c["second"], c["model"]): c["role"] for c in doc["comparisons"]}
    assert roles[("A2", "A4", "m1")] == "primary"
    assert roles[("A2", "A1", "m1")] == "secondary"
    md = C.render_md(doc, "x.json")
    assert "H7-kg|m2 missing" in md and "## Interactions" in md


def test_model_interaction_cli_option(repo):
    root, reg, runs = repo
    doc = C.build(runs, root, reg, COMMIT, resamples=200,
                  options=C.Options(model_interactions=("A2:A4",)))
    it = doc["interactions"]
    assert len(it) == 1 and it[0]["source"] == "cli" and it[0]["id"] == "(A2-A4|m1) - (A2-A4|m2)"
    assert [t["weight"] for t in it[0]["terms"]] == [1.0, -1.0, -1.0, 1.0]
    sf = it[0]["results"]["primary"]["all"]["pooled"]["signflip_ac1"]
    assert sf["p_two_sided"] == pytest.approx(0.25)
    # secondary family still the default (pairs present): interactions are not in Holm
    assert doc["multiplicity"]["secondary"]["tests"] == []
    with pytest.raises(C.StatsError, match="at least two models"):
        C.build(runs[:2], root, reg, COMMIT, resamples=10,
                options=C.Options(model_interactions=("A2:A4",)))


def test_families_yaml_validation(repo, tmp_path):
    root, reg, runs = repo
    bad = _write_families(root, FAMILIES.replace("rce050-families/1", "x"))
    with pytest.raises(C.StatsError, match="schema"):
        C.build(runs, root, reg, COMMIT, resamples=10, options=C.Options(families=bad))
    prim = _write_families(root, FAMILIES.replace('"A2:A1"', '"A2:A4"'))
    with pytest.raises(C.StatsError, match="primary pair"):
        C.build(runs, root, reg, COMMIT, resamples=10, options=C.Options(families=prim))
    two = _write_families(root, FAMILIES + "  - id: H5\n    pair: \"A4:A2\"\n")
    with pytest.raises(C.StatsError, match="duplicate id"):
        C.build(runs, root, reg, COMMIT, resamples=10, options=C.Options(families=two))
    with pytest.raises(C.StatsError):
        C.build(runs, root, reg, COMMIT, resamples=10,
                options=C.Options(bootstrap_strata="fault"))


def test_cli_option_flags_recorded(repo):
    root, reg, runs = repo
    out = root / "experiments/v2/results/opt.json"
    assert C.main([str(r) for r in runs] + [
        "--root", str(root), "--registry", str(reg), "--out", str(out), "--resamples", "50",
        "--allow-dirty", "--signflip", "--signflip-flips", "999", "--signflip-seed", "11",
        "--bootstrap-strata", "system", "--unequal-reps", "rep1",
        "--model-interaction", "A2:A4"]) == 0
    ao = json.loads(out.read_text())["parameters"]["analysis_options"]
    assert ao["defaults"] is False
    assert (ao["signflip"]["enabled"], ao["signflip"]["flips"], ao["signflip"]["seed"]) \
        == (True, 999, 11)
    assert ao["bootstrap_strata"]["value"] == "system"
    assert ao["unequal_reps"]["value"] == "rep1"
    assert ao["model_interactions"]["value"] == ["A2:A4"]
