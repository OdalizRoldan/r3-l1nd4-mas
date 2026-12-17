"""Power, type I error and TOST reachability for the v2 primary endpoint (RCE-013 open points).

    uv run python experiments/v2/results/prereg_sim/power_sim.py \
        --out experiments/v2/results/prereg_sim/power_sim.json

Pure post-processing: reads frozen dev run records (``experiments/v2/runs/*/cases.jsonl``),
the case registry and the RCAEval classical-baseline JSON; never calls an LLM, an API or
the KG. Every input is recorded with its sha256 (LF-normalised, as in
``agent_v2.reporting.macros.sha256_lf``) and the commit.

What it estimates (all numbers are DEVELOPMENT-DERIVED, not test results):

1. From dev (RE2-OB rep 1, 30 cases, gpt-oss-120b, option C input): the mean rank-1 hit
   rate of A2/A4, the rank-1 hit disagreement between two runs of the same arm, and the
   hit disagreement between A2 and A4 runs. These calibrate a latent-probit model: each
   case has a hit probability per arm, p = Phi(mu_arm + s * (sqrt(rho) Z + sqrt(1 - rho)
   W_arm)), Z shared by both arms of the case, Z = sqrt(icc) C_cluster + sqrt(1 - icc) E.
2. From B1 (classical methods, RE2-OB test and RE2-TT): the within-(service, fault)
   intra-class correlation of the rank-1 hit, used as ``icc``.
3. Monte Carlo over the test design of the primary endpoint: OB 30 clusters x 2 cases
   (reps 2-3) + TT 30 clusters x 3 cases = 150 cases, strata (system, fault), R
   repetitions per case and arm. A true marginal AC@1 difference ``delta`` (A2 - A4) is
   imposed. For each data set: exact McNemar on the strict-majority hit, exact McNemar on
   the first repetition only, the stratified cluster bootstrap of ``agent_v2.stats.methods``
   (strata (system, fault), as implemented), the same bootstrap stratified by system only,
   and a cluster sign-flip randomisation test on the per-case mean differences.
4. TOST reachability: probability that the 90 % bootstrap interval of the difference lies
   inside +-margin when the true difference is 0, for the primary pair and for the
   perturbation contrast (OB test, 60 cases, same arm original vs perturbed).
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from agent_v2.reporting.macros import sha256_lf  # noqa: E402
from agent_v2.stats import methods as S  # noqa: E402

SEED = 20261217
REGISTRY = ROOT / "experiments/v2/cases.csv"
# Option C (reduced case input) dev runs of the primary pair, gpt-oss-120b.
RUNS_A2 = ["tune-4-A2-gptoss", "tune-4b-A2-gptoss", "tune-5-A2-gptoss"]
RUNS_A4 = ["tune-4-A4-gptoss", "tune-5-A4-gptoss"]
B1 = [("re2-ob", m) for m in ("baro", "circa", "rcd", "mmbaro", "mmcirca", "tracerca")] + \
     [("re2-tt", m) for m in ("baro", "mmbaro", "tracerca", "rcd", "mmcirca")]


# ---------------------------------------------------------------------------- inputs

def read_registry():
    with REGISTRY.open(encoding="utf-8") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def run_hits(run: str, reg) -> dict[str, int]:
    out = {}
    with (ROOT / "experiments/v2/runs" / run / "cases.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            gt = reg[r["case_id"]]["service"]
            out[r["case_id"]] = int(r["outcome"] == "scored" and bool(r["ranking"])
                                    and r["ranking"][0] == gt)
    return out


def dev_calibration(reg) -> dict:
    H = {r: run_hits(r, reg) for r in RUNS_A2 + RUNS_A4}
    cids = sorted(H[RUNS_A2[0]])
    for r in H:
        if sorted(H[r]) != cids:
            raise SystemExit(f"{r}: case set differs")

    def dis(a, b):
        return sum(H[a][c] != H[b][c] for c in cids) / len(cids)

    within = [dis(a, b) for g in (RUNS_A2, RUNS_A4) for i, a in enumerate(g) for b in g[i + 1:]]
    cross = [dis(a, b) for a in RUNS_A2 for b in RUNS_A4]
    rates = {r: sum(H[r].values()) / len(cids) for r in H}
    return {"n_cases": len(cids), "ac1_per_run": rates,
            "mean_ac1": float(np.mean(list(rates.values()))),
            "within_arm_hit_disagreement": float(np.mean(within)),
            "within_arm_pairs": len(within),
            "cross_arm_hit_disagreement": float(np.mean(cross)),
            "cross_arm_pairs": len(cross)}


def b1_icc(reg) -> dict:
    out = {}
    for ds, m in B1:
        d = json.loads((ROOT / "experiments/v2/baselines" / ds / f"{m}.json")
                       .read_text(encoding="utf-8"))
        groups: dict[tuple, list[float]] = {}
        for r in d["per_case"]:
            c = reg[r["case_id"]]
            if ds == "re2-ob" and c["split"] != "test":
                continue
            h = r["hits"][0] if r.get("hits") else 0
            groups.setdefault((c["service"], c["fault"]), []).append(float(h))
        g = [np.array(v) for v in groups.values()]
        n, G = sum(len(x) for x in g), len(g)
        k = n / G
        grand = np.concatenate(g).mean()
        msb = sum(len(x) * (x.mean() - grand) ** 2 for x in g) / (G - 1)
        msw = sum(((x - x.mean()) ** 2).sum() for x in g) / (n - G)
        out[f"{ds}/{m}"] = float((msb - msw) / (msb + (k - 1) * msw))
    vals = sorted(out.values())
    return {"per_method": out, "median": float(np.median(vals))}


# ------------------------------------------------------------------------ calibration

_GH_X, _GH_W = np.polynomial.hermite_e.hermegauss(120)
_GH_W = _GH_W / _GH_W.sum()          # expectation over a standard normal


def _mu_for(mean: float, s: float) -> float:
    """E[Phi(mu + s X)] = Phi(mu / sqrt(1 + s^2)) for X ~ N(0, 1)."""
    return float(norm.ppf(mean) * np.sqrt(1 + s * s))


def calibrate(mean: float, d_within: float, d_cross: float) -> dict:
    """s from the within-arm disagreement 2 E[p(1-p)]; rho from the cross-arm one.

    Given Z, the two arms' p are independent with conditional mean
    q(Z) = Phi((mu + s sqrt(rho) Z) / sqrt(1 + s^2 (1 - rho))), so the cross-arm
    disagreement is 2 E[q(Z)(1 - q(Z))] (Gauss-Hermite quadrature, no sampling).
    """
    def within(s):
        p = norm.cdf(_mu_for(mean, s) + s * _GH_X)
        return 2 * float(_GH_W @ (p * (1 - p)))

    lo, hi = 1e-4, 20.0
    for _ in range(80):
        s = (lo + hi) / 2
        lo, hi = (s, hi) if within(s) > d_within else (lo, s)
    s = (lo + hi) / 2
    mu = _mu_for(mean, s)

    def cross(rho):
        q = norm.cdf((mu + s * np.sqrt(rho) * _GH_X) / np.sqrt(1 + s * s * (1 - rho)))
        return 2 * float(_GH_W @ (q * (1 - q)))

    lo, hi = 0.0, 1.0
    for _ in range(80):
        rho = (lo + hi) / 2
        lo, hi = (rho, hi) if cross(rho) > d_cross else (lo, rho)
    return {"s": s, "rho": (lo + hi) / 2, "mu": mu,
            "check_within": within(s), "check_cross": cross((lo + hi) / 2)}


def mus_for_delta(mean: float, delta: float, s: float) -> tuple[float, float]:
    return _mu_for(min(0.999, mean + delta / 2), s), _mu_for(max(0.001, mean - delta / 2), s)


# -------------------------------------------------------------------------- simulation

def design(systems):
    """Cases of the primary endpoint: (system, cluster, stratum) per case."""
    sys_, cl, st = [], [], []
    for name, n_clusters, per in systems:
        for g in range(n_clusters):
            fault = g % 6
            for _ in range(per):
                sys_.append(name)
                cl.append((name, g))
                st.append((name, fault))
    return np.array(sys_), cl, st


def signflip_p(diff: np.ndarray, cl_idx: np.ndarray, n_cl: int, rng, flips: int):
    sums = np.bincount(cl_idx, weights=diff, minlength=n_cl)
    obs = sums.sum()
    signs = rng.choice((-1.0, 1.0), size=(flips, n_cl))
    null = signs @ sums
    p_greater = (1 + np.sum(null >= obs - 1e-12)) / (flips + 1)
    p_two = (1 + np.sum(np.abs(null) >= abs(obs) - 1e-12)) / (flips + 1)
    return min(1.0, p_two), p_greater


def boot_p(samples: np.ndarray):
    p_greater = float(np.mean(samples <= 0))
    return min(1.0, 2 * min(p_greater, 1 - p_greater)), p_greater


def simulate(cfg: dict, n_sim: int, resamples: int, flips: int, seed: int) -> dict:
    rng = np.random.Generator(np.random.PCG64(seed))
    sysv, cl, st = design(cfg["systems"])
    st_sys = [(s[0],) for s in st]
    cl_keys = sorted(set(cl))
    cl_idx = np.array([cl_keys.index(c) for c in cl])
    n_cl, n = len(cl_keys), len(cl)
    s, rho, icc, R = cfg["s"], cfg["rho"], cfg["icc"], cfg["reps"]
    mu_a = np.array([cfg["mu"][x][0] for x in sysv])
    mu_b = np.array([cfg["mu"][x][1] for x in sysv])
    margins = cfg.get("tost_margins", [])
    rec = {k: [] for k in ("mc_major", "mc_rep1", "boot_strat", "boot_sys", "signflip")}
    tost = {m: 0 for m in margins}
    est = []
    for i in range(n_sim):
        C = rng.standard_normal(n_cl)[cl_idx]
        Z = np.sqrt(icc) * C + np.sqrt(1 - icc) * rng.standard_normal(n)
        pa = norm.cdf(mu_a + s * (np.sqrt(rho) * Z + np.sqrt(1 - rho) * rng.standard_normal(n)))
        pb = norm.cdf(mu_b + s * (np.sqrt(rho) * Z + np.sqrt(1 - rho) * rng.standard_normal(n)))
        ha = rng.random((n, R)) < pa[:, None]
        hb = rng.random((n, R)) < pb[:, None]
        ma, mb = ha.mean(1), hb.mean(1)
        diff = ma - mb
        est.append(diff.mean())
        # McNemar on strict majority (R odd: no ties) and on the first repetition.
        for key, xa, xb in (("mc_major", ma > 0.5, mb > 0.5), ("mc_rep1", ha[:, 0], hb[:, 0])):
            r = S.mcnemar_exact(int(np.sum(xa & ~xb)), int(np.sum(xb & ~xa)))
            rec[key].append((r["p_two_sided"], r["p_greater"]))
        bs = S.cluster_bootstrap(diff[:, None], cl, st, resamples, seed + 7 + i).samples[:, 0]
        rec["boot_strat"].append(boot_p(bs))
        for m in margins:
            lo, hi = np.quantile(bs, [0.05, 0.95])
            tost[m] += bool(lo > -m and hi < m)
        bsy = S.cluster_bootstrap(diff[:, None], cl, st_sys, resamples, seed + 7 + i).samples[:, 0]
        rec["boot_sys"].append(boot_p(bsy))
        rec["signflip"].append(signflip_p(diff, cl_idx, n_cl, rng, flips))
    out = {"n_cases": n, "n_clusters": n_cl, "mean_estimate": float(np.mean(est)),
           "sd_estimate": float(np.std(est, ddof=1)), "reject": {}}
    for k, v in rec.items():
        a = np.array(v)
        out["reject"][k] = {
            "two_sided_0.05": float(np.mean(a[:, 0] < 0.05)),
            "one_sided_0.05": float(np.mean(a[:, 1] < 0.05)),
            "one_sided_0.025": float(np.mean(a[:, 1] < 0.025)),
            "two_sided_0.025": float(np.mean(a[:, 0] < 0.025)),
        }
    if margins:
        out["tost_shown_90ci"] = {f"{m:g}": tost[m] / n_sim for m in margins}
    return out


# ------------------------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n-sim", type=int, default=1000)
    ap.add_argument("--resamples", type=int, default=2000)
    ap.add_argument("--flips", type=int, default=2000)
    a = ap.parse_args(argv)

    reg = read_registry()
    dev = dev_calibration(reg)
    icc = b1_icc(reg)
    cal = calibrate(dev["mean_ac1"], dev["within_arm_hit_disagreement"],
                    dev["cross_arm_hit_disagreement"])
    s, rho = cal["s"], cal["rho"]
    base_icc = round(icc["median"], 2)
    m_ob = dev["mean_ac1"]
    primary = [("OB", 30, 2), ("TT", 30, 3)]

    def cfg(delta, reps=3, icc_=base_icc, rho_=rho, m_tt=m_ob, systems=primary,
            margins=(0.05, 0.10, 0.15)):
        return {"s": s, "rho": rho_, "icc": icc_, "reps": reps, "systems": systems,
                "mu": {"OB": mus_for_delta(m_ob, delta, s), "TT": mus_for_delta(m_tt, delta, s)},
                "tost_margins": list(margins) if delta == 0 else []}

    cells = []
    for d in (0.0, 0.05, 0.075, 0.10, 0.125, 0.15, 0.20):
        for R in (3, 1):
            cells.append((f"primary delta={d:g} reps={R}",
                          {"delta": d, "reps": R, "scenario": "base"}, cfg(d, R)))
    for d in (0.0, 0.10):
        cells.append((f"icc=0 delta={d:g}", {"delta": d, "reps": 3, "scenario": "icc 0"},
                      cfg(d, icc_=0.0)))
        cells.append((f"icc=0.8 delta={d:g}", {"delta": d, "reps": 3, "scenario": "icc 0.8"},
                      cfg(d, icc_=0.8)))
        cells.append((f"rho=0.7 delta={d:g}", {"delta": d, "reps": 3, "scenario": "rho 0.7"},
                      cfg(d, rho_=0.7)))
        cells.append((f"TT base 0.35 delta={d:g}", {"delta": d, "reps": 3,
                      "scenario": "TT AC@1 0.35"}, cfg(d, m_tt=0.35)))
    ob_only = [("OB", 30, 2)]
    for R in (1, 3):
        for rho_p, lab in ((1.0, "same p (run noise only)"), (rho, "rho as A2 vs A4")):
            cells.append((f"perturbation OB reps={R} {lab}",
                          {"delta": 0.0, "reps": R, "scenario": f"perturbation, {lab}"},
                          cfg(0.0, R, rho_=rho_p, systems=ob_only)))

    results = []
    for i, (name, meta, c) in enumerate(cells):
        r = simulate(c, a.n_sim, a.resamples, a.flips, SEED + 1000 * i)
        results.append({"cell": name, **meta, "icc": c["icc"], "rho": c["rho"],
                        "systems": c["systems"], **r})
        print(f"[sim] {name}: {json.dumps(r['reject']['boot_strat'])}", file=sys.stderr)

    inputs = [REGISTRY] + [ROOT / "experiments/v2/runs" / r / "cases.jsonl"
                           for r in RUNS_A2 + RUNS_A4] + \
             [ROOT / "experiments/v2/baselines" / ds / f"{m}.json" for ds, m in B1] + \
             [ROOT / "agent_v2/stats/methods.py", Path(__file__).resolve()]
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    doc = {
        "generator": "experiments/v2/results/prereg_sim/power_sim.py",
        "status": "development-derived simulation (dev split RE2-OB rep 1 and B1); "
                  "NOT evaluation results",
        "commit_at_run": commit, "seed": SEED, "n_sim": a.n_sim,
        "bootstrap_resamples": a.resamples, "signflip_flips": a.flips,
        "inputs_sha256": {p.resolve().relative_to(ROOT).as_posix(): sha256_lf(p)
                          for p in inputs},
        "dev": dev, "b1_icc": icc,
        "calibration": {**cal, "icc_used": base_icc,
                        "model": "p = Phi(mu_arm + s (sqrt(rho) Z + sqrt(1-rho) W)), "
                                 "Z = sqrt(icc) C_cluster + sqrt(1-icc) E_case"},
        "cells": results,
    }

    def rnd(o):
        if isinstance(o, float):
            return round(o, 4)
        if isinstance(o, dict):
            return {k: rnd(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [rnd(v) for v in o]
        return o

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(rnd(doc), indent=1, sort_keys=True) + "\n",
                     encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
