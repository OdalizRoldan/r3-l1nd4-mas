"""Paired statistics of LLM-arm runs -> results JSON + markdown summary (spec 008 RCE-050).

    uv run python -m agent_v2.stats.compare experiments/v2/runs/<run> [...] \
        --out experiments/v2/results/<name>.json --md-out experiments/v2/results/<name>.md

Pure post-processing: reads ``run.json`` / ``cases.jsonl`` of run directories written by
``agent_v2.runner`` and the case registry (ground truth, clusters, quality flag); never
calls an LLM, an API or the KG. Loading and validation are those of
``agent_v2.reporting.macros`` (RDS-070): same split guard (test refused unless
``--allow-test``), same per-arm configuration check, same refusal of unbalanced
repetitions, same per-case averaging (``case_hit_table``).

What is computed (spec 008 §3-4, plan §4, preregistration §5-6):

- Unit = case. Repetitions of a case are averaged first; the model is a factor (every
  statistic is per model; arms are only paired within one model).
- Per arm: AC@1, AC@3, Avg@5 with a stratified cluster bootstrap CI (clusters =
  (dataset, system, service, fault), strata = (dataset, system, fault), percentile).
- Per pair (first minus second, same model): differences of the three metrics with the
  same bootstrap (paired: the case-level differences are resampled), exact McNemar on the
  rank-1 hit, TOST on the AC@1 difference when ``--tost-margin`` is given.
- Multiplicity: Holm over the confirmatory family (primary pair, AC@1, primary view, all
  cases, pooled systems; one test per model) and, separately, over the secondary family
  (every other pair in the file, same block, two-sided). Sensitivity blocks carry raw
  p-values only.
- Every block is computed for two failure views (``primary``: non-scored = miss;
  ``answered``: scored records only), two case subsets (``all``, ``quality_ok``) and the
  scopes ``pooled`` plus each dataset-system.
- Non-determinism (RCE-026): per-case rank-1 agreement across repetitions for every arm
  with two or more repetitions.

Output is deterministic (sorted keys, floats rounded to 6 decimals, no timestamps). The
JSON schema is documented in ``agent_v2/README.md`` ("Statistics (RCE-050)").
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent_v2.reporting import macros as M
from agent_v2.stats import methods as S

SCHEMA = "rce050-stats/1"
GENERATOR = "agent_v2.stats.compare"
METRICS = ("AC@1", "AC@3", "Avg@5")
VIEWS = ("primary", "answered")
SUBSETS = ("all", "quality_ok")
POOLED = "pooled"
DEFAULT_SEED = 20261216
DEFAULT_RESAMPLES = 10_000
# Pre-registered comparisons (preregistration §2), written so that a positive difference
# favours the first arm: H1 (primary) A2-A4; fallback rule A1-A3; H7 hierarchical minus
# single for each substrate; H6 A2-A7 (L3); H4 no-traces contrast A9t-A2 vs A9t-A4.
DEFAULT_PRIMARY = "A2:A4"
DEFAULT_PAIRS = ("A2:A4", "A1:A3", "A2:A1", "A4:A3", "A2:A7", "A9t-A2:A9t-A4")
NOISE_AC1 = 0.1   # preregistration §6.6: single-run AC@1 differences below this are noise
CODE_FILES = ("agent_v2/stats/compare.py", "agent_v2/stats/methods.py",
              "agent_v2/reporting/macros.py", "agent_v2/scoring/rcaeval_metrics.py")
OPEN_POINTS = {
    "OPEN-3": "H1 direction: --alternative selects the p-value of the primary pair "
              "(default two-sided); one-sided superiority or non-inferiority not decided.",
    "OPEN-7": "alpha and seeds are not fixed in the preregistration; the values used are "
              "parameters recorded in 'parameters'.",
    "OPEN-12": "McNemar on averaged repetitions: rank-1 hit binarized by strict majority "
               "(mean > 0.5; ties counted as miss and reported); McNemar ignores the "
               "(system, service, fault) clustering.",
    "OPEN-13": "bootstrap scheme: clusters resampled with replacement inside (dataset, "
               "system, fault) strata, percentile intervals.",
    "OPEN-15": "TOST margin not pre-registered; TOST is computed only when --tost-margin "
               "is given, on the AC@1 difference.",
    "OPEN-2/OPEN-4": "Holm is applied to the main block only; secondary family = every "
                     "non-primary pair present in this file.",
    "OPEN-16": "cross-model logistic regression / GEE (hit ~ arm * model + system + "
               "fault) is not implemented here.",
}


class StatsError(M.ReportError):
    """A run set or pair specification that must not produce statistics."""


# ------------------------------------------------------------------------------- data

@dataclass
class ArmData:
    arm: str
    condition: str
    model: str
    reps: int
    runs: list[M.Run] = field(default_factory=list)
    hits: dict[str, dict[str, list[float]]] = field(default_factory=dict)  # view -> cid -> row
    rank1: dict[str, list[str]] = field(default_factory=dict)              # cid -> per rep

    @property
    def label(self) -> str:
        return arm_label(self.arm, self.condition)

    @property
    def cases(self) -> set[str]:
        return set(self.rank1)


def arm_label(arm: str, condition: str) -> str:
    return f"{arm}@{condition}" if condition else arm


def parse_arm_ref(text: str) -> tuple[str, str]:
    arm, _, cond = text.strip().partition("@")
    if not arm:
        raise StatsError(f"empty arm in {text!r}")
    return arm, cond


def parse_pair(text: str) -> tuple[tuple[str, str], tuple[str, str]]:
    parts = text.split(":")
    if len(parts) != 2:
        raise StatsError(f"pair {text!r} must be FIRST:SECOND (ARM or ARM@condition)")
    a, b = parse_arm_ref(parts[0]), parse_arm_ref(parts[1])
    if a == b:
        raise StatsError(f"pair {text!r} compares an arm with itself")
    return a, b


def _rank1(rec: dict) -> str:
    if rec["outcome"] == "scored" and rec["ranking"]:
        return rec["ranking"][0]
    return f"<{rec['outcome']}>"


def collect(groups: list[M.Group], answers: dict[str, str]) -> dict[tuple, ArmData]:
    """(arm, condition, model) -> ArmData, merging the systems/datasets of one arm."""
    out: dict[tuple, ArmData] = {}
    for g in groups:
        reps = len(next(iter(g.cases.values())))
        key = (g.arm, g.condition, g.model)
        ad = out.setdefault(key, ArmData(g.arm, g.condition, g.model, reps))
        if ad.reps != reps:
            raise StatsError(f"{ad.label} {g.model}: {reps} repetition(s) per case on "
                             f"{g.dataset}-{g.system} but {ad.reps} elsewhere; every case "
                             "of an arm must have the same number of repetitions")
        for r in g.runs:
            if r not in ad.runs:
                ad.runs.append(r)
        for view in VIEWS:
            ad.hits.setdefault(view, {}).update(M.case_hit_table(g, answers, view))
        for cid, lst in g.cases.items():
            ad.rank1[cid] = [_rank1(rec) for _, rec in lst]
    for ad in out.values():
        ad.runs.sort(key=lambda r: r.path)
    return out


# ----------------------------------------------------------------------------- blocks

def _vec(row: list[float]) -> list[float]:
    return [row[0], row[2], sum(row[:M.MAX_K]) / M.MAX_K]


class Analyzer:
    def __init__(self, registry: dict[str, dict], resamples: int, seed: int,
                 ci: float, alpha: float, tost_margin: float | None, binarize_threshold=0.5):
        self.reg, self.B, self.seed, self.ci, self.alpha = registry, resamples, seed, ci, alpha
        self.margin, self.thr = tost_margin, binarize_threshold

    def scope_of(self, cid: str) -> str:
        r = self.reg[cid]
        return f"{r['dataset']}-{r['system']}"

    def select(self, cids, subset: str, scope: str) -> list[str]:
        out = []
        for c in sorted(cids):
            if scope != POOLED and self.scope_of(c) != scope:
                continue
            if subset == "quality_ok" and self.reg[c].get("quality_flag") != "ok":
                continue
            out.append(c)
        return out

    def scopes(self, cids) -> list[str]:
        return [POOLED] + sorted({self.scope_of(c) for c in cids})

    def _boot(self, cids: list[str], values: np.ndarray) -> S.Bootstrap:
        cl = [(self.reg[c]["dataset"], self.reg[c]["system"], self.reg[c]["service"],
               self.reg[c]["fault"]) for c in cids]
        st = [(self.reg[c]["dataset"], self.reg[c]["system"], self.reg[c]["fault"])
              for c in cids]
        return S.cluster_bootstrap(values, cl, st, self.B, self.seed)

    @staticmethod
    def _design(b: S.Bootstrap) -> dict:
        return {"n": b.n_cases, "n_clusters": b.n_clusters, "n_strata": b.n_strata,
                "singleton_strata": b.singleton_strata}

    def arm_block(self, rows: dict[str, list[float]], cids: list[str]) -> dict | None:
        if not cids:
            return None
        b = self._boot(cids, np.array([_vec(rows[c]) for c in cids]))
        iv = b.interval(self.ci)
        return {**self._design(b), "metrics": {
            m: {"estimate": float(b.estimate[i]), "ci": [float(iv[0, i]), float(iv[1, i])]}
            for i, m in enumerate(METRICS)}}

    def pair_block(self, ra: dict, rb: dict, cids: list[str], reps: int) -> dict | None:
        if not cids:
            return None
        va = np.array([_vec(ra[c]) for c in cids])
        vb = np.array([_vec(rb[c]) for c in cids])
        b = self._boot(cids, va - vb)
        iv = b.interval(self.ci)
        hit_a = [ra[c][0] for c in cids]
        hit_b = [rb[c][0] for c in cids]
        bin_a = [h > self.thr for h in hit_a]
        bin_b = [h > self.thr for h in hit_b]
        ties = sum(1 for h in hit_a + hit_b if h == self.thr)
        mc = S.mcnemar_exact(sum(1 for x, y in zip(bin_a, bin_b) if x and not y),
                             sum(1 for x, y in zip(bin_a, bin_b) if y and not x))
        mc.update({"binarize": f"rank-1 hit = mean over repetitions > {self.thr:g}",
                   "ties_at_threshold": ties})
        d1 = float(b.estimate[0])
        out = {**self._design(b),
               "first": {m: float(va[:, i].mean()) for i, m in enumerate(METRICS)},
               "second": {m: float(vb[:, i].mean()) for i, m in enumerate(METRICS)},
               "difference": {m: {"estimate": float(b.estimate[i]),
                                  "ci": [float(iv[0, i]), float(iv[1, i])]}
                              for i, m in enumerate(METRICS)},
               "mcnemar_ac1": mc,
               "within_run_noise_ac1": bool(reps == 1 and abs(d1) < NOISE_AC1)}
        if self.margin is not None:
            out["tost_ac1"] = S.tost_from_bootstrap(b.samples[:, 0], self.margin, self.alpha)
        return out


# ------------------------------------------------------------------------------ build

def resolve_pairs(arms: dict[tuple, ArmData], pairs: list[str] | None, primary: str
                  ) -> list[tuple[tuple, tuple, bool]]:
    """[(key_first, key_second, is_primary)] per model, checked for pairing."""
    explicit = pairs is not None
    specs = list(pairs) if explicit else list(DEFAULT_PAIRS)
    if primary not in specs:
        specs.insert(0, primary)
    p_first, p_second = parse_pair(primary)
    models = sorted({k[2] for k in arms})
    out, seen = [], set()
    for spec in specs:
        a, b = parse_pair(spec)
        for model in models:
            ka, kb = (*a, model), (*b, model)
            have_a, have_b = ka in arms, kb in arms
            if not (have_a and have_b):
                if explicit and spec in pairs and (have_a or have_b):
                    missing = arm_label(*(b if have_a else a))
                    raise StatsError(f"pair {spec}: arm {missing} has no runs for model "
                                     f"{model}; arms are paired within a model only")
                continue
            if (ka, kb) in seen:
                continue
            seen.add((ka, kb))
            check_pairing(arms[ka], arms[kb])
            out.append((ka, kb, (a, b) == (p_first, p_second)))
    if explicit and not out:
        raise StatsError("none of the requested pairs has runs for both arms")
    return out


def check_pairing(x: ArmData, y: ArmData) -> None:
    if x.cases != y.cases:
        only_x, only_y = sorted(x.cases - y.cases), sorted(y.cases - x.cases)
        raise StatsError(f"pairing error {x.label} vs {y.label} ({x.model}): case sets "
                         f"differ ({len(only_x)} only in {x.label}: {only_x[:3]}; "
                         f"{len(only_y)} only in {y.label}: {only_y[:3]})")
    if x.reps != y.reps:
        raise StatsError(f"unequal repetitions {x.label} ({x.reps}) vs {y.label} ({y.reps}) "
                         f"for {x.model}; run the same number of repetitions per arm")


def _views(an: Analyzer, cids_all, fn) -> dict:
    return {view: {subset: {scope: fn(view, an.select(cids_all, subset, scope))
                            for scope in an.scopes(cids_all)}
                   for subset in SUBSETS}
            for view in VIEWS}


def build(run_dirs: list[Path], root: Path, registry_path: Path, commit: str, *,
          pairs: list[str] | None = None, primary: str = DEFAULT_PRIMARY,
          seed: int = DEFAULT_SEED, resamples: int = DEFAULT_RESAMPLES, ci: float = 0.95,
          alpha: float = 0.05, alternative: str = "two-sided",
          tost_margin: float | None = None, allow_test: bool = False,
          dirty_note: str = "") -> dict:
    if not run_dirs:
        raise StatsError("no run directories given")
    if alternative not in ("two-sided", "greater"):
        raise StatsError("alternative must be two-sided or greater")
    registry = M.read_registry(registry_path)
    runs = [M.load_run(Path(d), root) for d in sorted({Path(d).resolve() for d in run_dirs})]
    split = M.check_runs(runs, registry, allow_test)
    groups = M.group_runs(runs, split)
    answers = {cid: registry[cid]["service"] for g in groups for cid in g.cases}
    arms = collect(groups, answers)
    pair_keys = resolve_pairs(arms, pairs, primary)
    an = Analyzer(registry, resamples, seed, ci, alpha, tost_margin)

    arm_out = []
    for key in sorted(arms):
        ad = arms[key]
        arm_out.append({
            "arm": ad.arm, "condition": ad.condition, "model": ad.model, "reps": ad.reps,
            "runs": [r.path for r in ad.runs], "n_cases": len(ad.cases),
            "results": _views(an, ad.cases,
                              lambda v, c, ad=ad: an.arm_block(
                                  ad.hits[v], [x for x in c if x in ad.hits[v]])),
            "per_case_primary": {c: ad.hits["primary"][c] for c in sorted(ad.cases)},
        })

    cmp_out = []
    for ka, kb, is_primary in pair_keys:
        x, y = arms[ka], arms[kb]
        cmp_out.append({
            "first": x.label, "second": y.label, "model": x.model,
            "role": "primary" if is_primary else "secondary", "reps": x.reps,
            "n_cases": len(x.cases),
            "results": _views(an, x.cases, lambda v, c, x=x, y=y: an.pair_block(
                x.hits[v], y.hits[v], [k for k in c if k in x.hits[v] and k in y.hits[v]],
                x.reps)),
        })

    def main_p(c: dict, key: str) -> float:
        return c["results"]["primary"]["all"][POOLED]["mcnemar_ac1"][key]

    p_key = "p_two_sided" if alternative == "two-sided" else "p_greater"
    fam_c = {f"{c['first']}-{c['second']}|{c['model']}": main_p(c, p_key)
             for c in cmp_out if c["role"] == "primary"}
    fam_s = {f"{c['first']}-{c['second']}|{c['model']}": main_p(c, "p_two_sided")
             for c in cmp_out if c["role"] == "secondary"}
    multiplicity = {
        "block": "view=primary, subset=all, scope=pooled, metric=AC@1, test=exact McNemar",
        "confirmatory": {"method": "holm", "alternative": alternative, "alpha": alpha,
                         "tests": _family(fam_c, alpha)},
        "secondary": {"method": "holm", "alternative": "two-sided", "alpha": alpha,
                      "tests": _family(fam_s, alpha)},
    }
    nondet = []
    for key in sorted(arms):
        ad = arms[key]
        if ad.reps >= 2:
            nondet.append({"arm": ad.label, "model": ad.model,
                           "runs": [r.path for r in ad.runs], **S.rank1_agreement(ad.rank1)})

    status = ("development: dev split (RE2-OB rep 1), tuning runs; NOT evaluation results"
              if split == "dev" else
              f"split {split}" + (" (allowed explicitly with --allow-test)"
                                  if split == "test" else ""))
    code = {p: M.sha256_lf(root / p) for p in CODE_FILES if (root / p).is_file()}
    doc = {
        "schema": SCHEMA, "generator": GENERATOR, "commit": commit, "split": split,
        "status": status, "allow_test": bool(allow_test),
        "warnings": [dirty_note] if dirty_note else [],
        "parameters": {
            "unit": "case; repetitions averaged per case before any statistic",
            "model": "factor; arms paired within one model only",
            "views": {"primary": "non-scored outcomes (format_failure, error, abstain, "
                                 "no_incident) count as misses",
                      "answered": "scored records only; paired on cases answered by both"},
            "subsets": {"all": "every case", "quality_ok": "registry quality_flag == ok"},
            "bootstrap": {"resamples": resamples, "seed": seed, "rng": "numpy PCG64",
                          "ci_level": ci, "ci_method": "percentile",
                          "cluster": ["dataset", "system", "service", "fault"],
                          "strata": ["dataset", "system", "fault"]},
            "alpha": alpha, "primary_pair": primary, "primary_alternative": alternative,
            "mcnemar_binarize_threshold": an.thr, "tost_margin_ac1": tost_margin,
            "noise_rule_ac1": NOISE_AC1,
        },
        "open_points": OPEN_POINTS,
        "inputs": {
            "registry": {"path": M.rel(registry_path, root),
                         "sha256": M.sha256_lf(registry_path)},
            "runs": [{"path": r.path, "arm": r.meta["arm"], "model": M.model_of(r),
                      "condition": M.condition_of(r), "split": r.meta["split"],
                      "records": len(r.records), "run_json_sha256": r.sha_meta,
                      "cases_jsonl_sha256": r.sha_cases} for r in runs],
            "code_sha256": code,
        },
        "arms": arm_out, "comparisons": cmp_out, "multiplicity": multiplicity,
        "nondeterminism": nondet,
    }
    return _round(doc)


def _family(pvals: dict[str, float], alpha: float) -> list[dict]:
    adj = S.holm(pvals)
    return [{"test": k, "p": pvals[k], "p_holm": adj[k], "reject_at_alpha": adj[k] < alpha}
            for k in sorted(pvals)]


def _round(obj):
    if isinstance(obj, float):
        r = round(obj, 6)
        return 0.0 if r == 0 else r
    if isinstance(obj, dict):
        return {k: _round(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round(v) for v in obj]
    if isinstance(obj, np.generic):
        return _round(obj.item())
    return obj


def to_json(doc: dict) -> str:
    return json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=True) + "\n"


# --------------------------------------------------------------------------- markdown

MD_MARKER = "<!-- Produced by agent_v2.stats.compare (RCE-050). Do not edit by hand. -->"


def _ci(m: dict) -> str:
    return f"{m['estimate']:.3f} [{m['ci'][0]:.3f}, {m['ci'][1]:.3f}]"


def render_md(doc: dict, json_name: str) -> str:
    p = doc["parameters"]
    bs = p["bootstrap"]
    L = [MD_MARKER, "", f"# Statistics summary: {json_name}", "",
         f"**Status:** {doc['status']}.", "",
         f"Commit `{doc['commit']}`; schema `{doc['schema']}`; registry sha256 "
         f"`{doc['inputs']['registry']['sha256'][:12]}`. Bootstrap: {bs['resamples']} "
         f"resamples, seed {bs['seed']}, {bs['ci_method']} CI{int(bs['ci_level'] * 100)}, "
         f"clusters {'/'.join(bs['cluster'])}, strata {'/'.join(bs['strata'])}. "
         f"Unit = case (repetitions averaged first); model is a factor.", ""]
    for w in doc["warnings"]:
        L += [f"WARNING: {w}", ""]
    L += ["Runs:", ""]
    L += [f"- `{r['path']}` ({r['arm']}, {r['model']}, {r['records']} records, cases.jsonl "
          f"sha256 `{r['cases_jsonl_sha256'][:12]}`)" for r in doc["inputs"]["runs"]]
    L += ["", "## Arms (primary view: failures = miss; all cases; pooled)", "",
          "| Arm | Model | n | reps | AC@1 [CI] | AC@3 [CI] | Avg@5 [CI] |",
          "|---|---|---|---|---|---|---|"]
    for a in doc["arms"]:
        b = a["results"]["primary"]["all"][POOLED]
        lab = arm_label(a["arm"], a["condition"])
        L.append(f"| {lab} | {a['model']} | {b['n']} | {a['reps']} | "
                 + " | ".join(_ci(b["metrics"][m]) for m in METRICS) + " |")
    L += ["", "## Paired differences (first - second; primary view; all cases; pooled)", "",
          "| Pair | Model | Role | n | dAC@1 [CI] | dAC@3 [CI] | dAvg@5 [CI] | McNemar b/c | "
          "p (two-sided) | noise |", "|---|---|---|---|---|---|---|---|---|---|"]
    for c in doc["comparisons"]:
        b = c["results"]["primary"]["all"][POOLED]
        mc = b["mcnemar_ac1"]
        L.append(f"| {c['first']} - {c['second']} | {c['model']} | {c['role']} | {b['n']} | "
                 + " | ".join(_ci(b["difference"][m]) for m in METRICS)
                 + f" | {mc['b']}/{mc['c']} | {mc['p_two_sided']:.4f} | "
                 + ("within run noise" if b["within_run_noise_ac1"] else "-") + " |")
        if "tost_ac1" in b:
            t = b["tost_ac1"]
            L.append(f"|  | TOST AC@1 +-{t['margin']:g}: {t['wording']} "
                     f"(CI{int(round(t['ci_level'] * 100))} {t['ci'][0]:.3f}, "
                     f"{t['ci'][1]:.3f}) | | | | | | | | |")
    L += ["", "Sensitivity (same pairs, dAC@1 [CI]):", ""]
    for c in doc["comparisons"]:
        parts = []
        for view in VIEWS:
            for subset in SUBSETS:
                b = c["results"][view][subset][POOLED]
                parts.append(f"{view}/{subset} n={b['n']}: {_ci(b['difference']['AC@1'])}"
                             if b else f"{view}/{subset}: no cases")
        L.append(f"- {c['first']} - {c['second']} ({c['model']}): " + "; ".join(parts))
    m = doc["multiplicity"]
    L += ["", f"## Multiplicity (Holm; {m['block']})", ""]
    if doc["split"] == "dev":
        L += ["Development split: the family structure is shown for checking the pipeline "
              "only; no p-value here supports a confirmatory or secondary claim.", ""]
    for fam in ("confirmatory", "secondary"):
        tests = m[fam]["tests"]
        if not tests:
            L.append(f"- {fam}: no test in this file")
        for t in tests:
            L.append(f"- {fam} ({m[fam]['alternative']}): {t['test']} p={t['p']:.4f}, "
                     f"Holm p={t['p_holm']:.4f}")
    L += ["", "## Non-determinism (rank-1 agreement across repetitions)", ""]
    if not doc["nondeterminism"]:
        L.append("- No arm has two or more repetitions per case.")
    for n in doc["nondeterminism"]:
        L.append(f"- {n['arm']} ({n['model']}): all {n['reps']} agree in {n['all_agree']}/"
                 f"{n['n_cases']} cases; mean pairwise agreement "
                 f"{n['mean_pairwise_agreement']:.3f}; modal share {n['modal_share_counts']}")
    L += ["", "## Open points (author)", ""]
    L += [f"- {k}: {v}" for k, v in sorted(doc["open_points"].items())]
    return "\n".join(L) + "\n"


# -------------------------------------------------------------------------------- CLI

def safe_write_json(path: Path, text: str) -> None:
    if path.exists():
        try:
            ok = json.loads(path.read_text(encoding="utf-8")).get("generator") == GENERATOR
        except (ValueError, AttributeError):
            ok = False
        if not ok:
            raise StatsError(f"refusing to overwrite {path}: not written by this tool")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def safe_write_md(path: Path, text: str) -> None:
    if path.exists() and not path.read_text(encoding="utf-8",
                                            errors="replace").startswith(MD_MARKER):
        raise StatsError(f"refusing to overwrite {path}: not written by this tool")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=Path, help="run directories (run.json + cases.jsonl)")
    ap.add_argument("--registry", type=Path, default=M.CASES_CSV)
    ap.add_argument("--root", type=Path, default=M.ROOT)
    ap.add_argument("--out", type=Path, required=True, help="results JSON")
    ap.add_argument("--md-out", type=Path, help="markdown summary")
    ap.add_argument("--pair", action="append", dest="pairs", metavar="FIRST:SECOND",
                    help="ARM[@condition]:ARM[@condition], first minus second; repeatable "
                         f"(default: the pre-registered pairs present, {', '.join(DEFAULT_PAIRS)})")
    ap.add_argument("--primary", default=DEFAULT_PRIMARY,
                    help="confirmatory pair (default A2:A4; A1:A3 under the fallback rule)")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--resamples", type=int, default=DEFAULT_RESAMPLES)
    ap.add_argument("--ci", type=float, default=0.95)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--alternative", choices=("two-sided", "greater"), default="two-sided",
                    help="p-value of the primary pair entering Holm (OPEN-3)")
    ap.add_argument("--tost-margin", type=float, default=None,
                    help="equivalence margin on the AC@1 difference (not pre-registered yet)")
    ap.add_argument("--allow-test", action="store_true",
                    help="accept test-split runs (recorded in the output)")
    ap.add_argument("--allow-dirty", action="store_true",
                    help="accept sources not committed at HEAD (recorded in the output)")
    a = ap.parse_args(argv)
    sources = [a.registry] + [d / f for d in a.runs for f in ("run.json", "cases.jsonl")]
    head, dirty = M.git_commit(a.root, sources)
    note = ""
    if head is None or dirty:
        what = "not in a git repository" if head is None else f"uncommitted sources {dirty[:3]}"
        if not a.allow_dirty:
            raise SystemExit(f"provenance would be unverifiable: {what}; commit the run "
                             "records first or pass --allow-dirty")
        note = f"--allow-dirty: {what}; hashes describe the working tree"
        head = f"{head}+dirty" if head else "nogit"
    try:
        doc = build(a.runs, a.root, a.registry, head, pairs=a.pairs, primary=a.primary,
                    seed=a.seed, resamples=a.resamples, ci=a.ci, alpha=a.alpha,
                    alternative=a.alternative, tost_margin=a.tost_margin,
                    allow_test=a.allow_test, dirty_note=note)
        safe_write_json(a.out, to_json(doc))
        if a.md_out:
            safe_write_md(a.md_out, render_md(doc, a.out.name))
    except M.ReportError as e:
        raise SystemExit(f"[stats] {e}") from None
    print(f"[stats] {len(doc['arms'])} arm(s), {len(doc['comparisons'])} comparison(s) "
          f"from {head} -> {a.out}" + (f", {a.md_out}" if a.md_out else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
