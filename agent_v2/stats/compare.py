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

Analysis options (decision sheet ``experiments/v2/prereg_open_points.md``; code ready,
defaults unchanged until the author decides; every option is recorded in
``parameters.analysis_options`` and any non-default one switches the schema id to
``rce050-stats/2``):

- OPEN-12: ``--signflip`` adds a cluster sign-flip test on the per-case AC@1 differences
  (clusters as in the bootstrap; exact for few clusters, seeded Monte Carlo otherwise),
  reported next to McNemar; ``--family-test signflip`` makes it the p-value entering Holm.
- OPEN-13: ``--bootstrap-strata system`` stratifies the bootstrap by (dataset, system)
  instead of (dataset, system, fault).
- OPEN-10: ``--unequal-reps rep1`` pairs arms with different repetition counts on
  repetition 1 (first run in path order) instead of refusing.
- OPEN-4: ``--families <yaml>`` declares the secondary family (contrasts per model,
  e.g. ``config/v2/analysis_families.yaml``) instead of "every non-primary pair present".
- OPEN-16 (H5): ``--model-interaction A2:A4`` adds the difference of differences
  (A2 - A4 | model i) - (A2 - A4 | model j), tested with the cluster sign-flip.

Output is deterministic (sorted keys, floats rounded to 6 decimals, no timestamps). The
JSON schema is documented in ``agent_v2/README.md`` ("Statistics (RCE-050)").
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np

from agent_v2.reporting import macros as M
from agent_v2.stats import methods as S

SCHEMA = "rce050-stats/1"
SCHEMA_OPTIONS = "rce050-stats/2"     # any non-default analysis option (additive keys)
FAMILIES_SCHEMA = "rce050-families/1"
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


# ---------------------------------------------------------------------------- options

DEFAULT_SIGNFLIP_FLIPS = 100_000
DEFAULT_SIGNFLIP_EXACT_MAX = 20
STRATA = {"system_fault": ("dataset", "system", "fault"), "system": ("dataset", "system")}
CLUSTER = ("dataset", "system", "service", "fault")
FAMILY_TESTS = ("mcnemar", "signflip")
UNEQUAL_REPS = ("refuse", "rep1")


@dataclass(frozen=True)
class Options:
    """Analysis options of the decision sheet. The defaults reproduce rce050-stats/1."""
    signflip: bool = False                     # OPEN-12: report the cluster sign-flip test
    signflip_flips: int = DEFAULT_SIGNFLIP_FLIPS
    signflip_seed: int = DEFAULT_SEED
    signflip_exact_max: int = DEFAULT_SIGNFLIP_EXACT_MAX
    family_test: str = "mcnemar"               # OPEN-12: p-value entering Holm
    bootstrap_strata: str = "system_fault"     # OPEN-13
    unequal_reps: str = "refuse"               # OPEN-10
    families: Path | None = None               # OPEN-4: declared secondary family (YAML)
    model_interactions: tuple[str, ...] = ()   # OPEN-16: H5 difference of differences

    def validate(self) -> None:
        if self.family_test not in FAMILY_TESTS:
            raise StatsError(f"family_test must be one of {FAMILY_TESTS}")
        if self.bootstrap_strata not in STRATA:
            raise StatsError(f"bootstrap_strata must be one of {tuple(STRATA)}")
        if self.unequal_reps not in UNEQUAL_REPS:
            raise StatsError(f"unequal_reps must be one of {UNEQUAL_REPS}")
        if self.signflip_flips < 1 or self.signflip_exact_max < 0:
            raise StatsError("signflip_flips must be >= 1 and signflip_exact_max >= 0")
        for spec in self.model_interactions:
            parse_pair(spec)

    @property
    def want_signflip(self) -> bool:
        return self.signflip or self.family_test == "signflip"

    def changes_content(self) -> bool:
        """True when the output differs from the rce050-stats/1 defaults."""
        return (self.want_signflip or self.bootstrap_strata != "system_fault"
                or self.unequal_reps != "refuse" or self.families is not None
                or bool(self.model_interactions))

    def record(self, root: Path) -> dict:
        return {
            "signflip": {"enabled": self.want_signflip, "flips": self.signflip_flips,
                         "seed": self.signflip_seed, "exact_max_clusters":
                         self.signflip_exact_max, "cluster": list(CLUSTER),
                         "statistic": "mean over cases of the per-case AC@1 difference",
                         "open_point": "OPEN-12"},
            "family_test": {"value": self.family_test, "choices": list(FAMILY_TESTS),
                            "open_point": "OPEN-12"},
            "bootstrap_strata": {"value": self.bootstrap_strata,
                                 "strata": list(STRATA[self.bootstrap_strata]),
                                 "choices": list(STRATA), "open_point": "OPEN-13"},
            "unequal_reps": {"value": self.unequal_reps, "choices": list(UNEQUAL_REPS),
                             "open_point": "OPEN-10"},
            "secondary_family": {"value": "declared" if self.families else "pairs_present",
                                 "path": M.rel(self.families, root) if self.families
                                 else None, "open_point": "OPEN-4"},
            "model_interactions": {"value": list(self.model_interactions),
                                   "test": "cluster sign-flip", "open_point": "OPEN-16"},
            "defaults": not self.changes_content(),
        }


def open_points(opts: Options) -> dict:
    """OPEN_POINTS with the entries a non-default option settles rewritten."""
    out = dict(OPEN_POINTS)
    if opts.want_signflip:
        out["OPEN-12"] = ("cluster sign-flip test on per-case AC@1 differences (clusters "
                          f"{'/'.join(CLUSTER)}) reported; Holm uses "
                          f"{'sign-flip' if opts.family_test == 'signflip' else 'McNemar'}"
                          "; McNemar on strict-majority hit reported alongside.")
    if opts.bootstrap_strata != "system_fault":
        out["OPEN-13"] = ("bootstrap scheme: clusters resampled with replacement inside "
                          f"({', '.join(STRATA[opts.bootstrap_strata])}) strata, "
                          "percentile intervals.")
    if opts.unequal_reps != "refuse":
        out["OPEN-10"] = ("arms with unequal repetitions are paired on repetition 1 (first "
                          "run in path order); equal repetitions are averaged.")
    if opts.families is not None:
        out["OPEN-2/OPEN-4"] = ("Holm is applied to the main block only; secondary family "
                                "declared in the families YAML (fixed list, missing tests "
                                "enter Holm with p = 1).")
    if opts.model_interactions or opts.families is not None:
        out["OPEN-16"] = ("H5 as the difference of differences across models, cluster "
                          "sign-flip test; logistic regression / GEE not implemented.")
    return out


# ---------------------------------------------------------------------- families YAML

@dataclass(frozen=True)
class FamilyEntry:
    id: str
    kind: str                      # pair | interaction | model_interaction
    pairs: tuple                   # parsed pairs: 1 (pair, model_interaction) or 2
    models: tuple[str, ...]


def load_families(path: Path) -> list[FamilyEntry]:
    import yaml
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise StatsError(f"cannot read families file {path}: {e}") from None
    if not isinstance(data, dict) or data.get("schema") != FAMILIES_SCHEMA:
        raise StatsError(f"{path}: schema must be {FAMILIES_SCHEMA}")
    top = data.get("models")
    entries, seen = [], set()
    for raw in data.get("secondary") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            raise StatsError(f"{path}: every secondary entry needs an id")
        eid = str(raw["id"])
        if eid in seen:
            raise StatsError(f"{path}: duplicate id {eid}")
        seen.add(eid)
        kinds = [k for k in ("pair", "interaction", "model_interaction") if k in raw]
        if len(kinds) != 1:
            raise StatsError(f"{path}: {eid} needs exactly one of pair / interaction / "
                             "model_interaction")
        kind = kinds[0]
        models = raw.get("models", top)
        if not isinstance(models, list) or not models or len(set(models)) != len(models):
            raise StatsError(f"{path}: {eid} needs a non-empty list of distinct models")
        if kind == "interaction":
            if not isinstance(raw[kind], list) or len(raw[kind]) != 2:
                raise StatsError(f"{path}: {eid} interaction must list two pairs")
            pairs = tuple(parse_pair(x) for x in raw[kind])
        else:
            pairs = (parse_pair(raw[kind]),)
        if kind == "model_interaction" and len(models) != 2:
            raise StatsError(f"{path}: {eid} model_interaction needs exactly two models")
        entries.append(FamilyEntry(eid, kind, pairs, tuple(str(m) for m in models)))
    if not entries:
        raise StatsError(f"{path}: empty secondary family")
    return entries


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
    hits_rep1: dict[str, dict[str, list[float]]] = field(default_factory=dict)  # rep 1 only
    rep1_runs: set[str] = field(default_factory=set)

    def table(self, view: str, rep1: bool = False) -> dict[str, list[float]]:
        return (self.hits_rep1 if rep1 else self.hits)[view]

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
        # repetition 1 = the first run of the case in path order (group_runs sorts runs)
        g1 = dataclasses.replace(g, cases={cid: lst[:1] for cid, lst in g.cases.items()})
        for view in VIEWS:
            ad.hits.setdefault(view, {}).update(M.case_hit_table(g, answers, view))
            ad.hits_rep1.setdefault(view, {}).update(M.case_hit_table(g1, answers, view))
        for cid, lst in g.cases.items():
            ad.rank1[cid] = [_rank1(rec) for _, rec in lst]
            ad.rep1_runs.add(lst[0][0].path)
    for ad in out.values():
        ad.runs.sort(key=lambda r: r.path)
    return out


# ----------------------------------------------------------------------------- blocks

def _vec(row: list[float]) -> list[float]:
    return [row[0], row[2], sum(row[:M.MAX_K]) / M.MAX_K]


class Analyzer:
    def __init__(self, registry: dict[str, dict], resamples: int, seed: int,
                 ci: float, alpha: float, tost_margin: float | None, binarize_threshold=0.5,
                 options: Options | None = None):
        self.reg, self.B, self.seed, self.ci, self.alpha = registry, resamples, seed, ci, alpha
        self.margin, self.thr = tost_margin, binarize_threshold
        self.opts = options or Options()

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

    def _clusters(self, cids: list[str]) -> list[tuple]:
        return [tuple(self.reg[c][k] for k in CLUSTER) for c in cids]

    def _boot(self, cids: list[str], values: np.ndarray) -> S.Bootstrap:
        st = [tuple(self.reg[c][k] for k in STRATA[self.opts.bootstrap_strata])
              for c in cids]
        return S.cluster_bootstrap(values, self._clusters(cids), st, self.B, self.seed)

    def _signflip(self, cids: list[str], diff: np.ndarray) -> dict:
        o = self.opts
        return S.cluster_signflip(diff, self._clusters(cids), flips=o.signflip_flips,
                                  seed=o.signflip_seed, exact_max=o.signflip_exact_max)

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
        if self.opts.want_signflip:
            out["signflip_ac1"] = self._signflip(cids, va[:, 0] - vb[:, 0])
        return out

    def contrast_block(self, terms: list[tuple[dict, float]], cids: list[str]) -> dict | None:
        """Linear contrast sum_j w_j * arm_j over cases (difference of differences)."""
        if not cids:
            return None
        v = sum(w * np.array([_vec(rows[c]) for c in cids]) for rows, w in terms)
        b = self._boot(cids, v)
        iv = b.interval(self.ci)
        return {**self._design(b),
                "contrast": {m: {"estimate": float(b.estimate[i]),
                                 "ci": [float(iv[0, i]), float(iv[1, i])]}
                             for i, m in enumerate(METRICS)},
                "signflip_ac1": self._signflip(cids, v[:, 0])}


# ------------------------------------------------------------------------------ build

def resolve_pairs(arms: dict[tuple, ArmData], pairs: list[str] | None, primary: str,
                  extra: list[str] | None = None, unequal: str = "refuse"
                  ) -> list[tuple[tuple, tuple, bool, str]]:
    """[(key_first, key_second, is_primary, pairing)] per model, checked for pairing.

    ``extra``: pairs of a declared family, computed when both arms have runs and skipped
    silently otherwise (the family reports them as missing). ``pairing`` is ``averaged``
    or, with ``unequal == "rep1"`` and different repetition counts, ``rep1``.
    """
    explicit = pairs is not None
    specs = list(pairs) if explicit else list(DEFAULT_PAIRS)
    if primary not in specs:
        specs.insert(0, primary)
    for spec in extra or []:
        if spec not in specs:
            specs.append(spec)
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
            mode = check_pairing(arms[ka], arms[kb], unequal)
            out.append((ka, kb, (a, b) == (p_first, p_second), mode))
    if explicit and not out:
        raise StatsError("none of the requested pairs has runs for both arms")
    return out


def check_pairing(x: ArmData, y: ArmData, unequal: str = "refuse") -> str:
    if x.cases != y.cases:
        only_x, only_y = sorted(x.cases - y.cases), sorted(y.cases - x.cases)
        raise StatsError(f"pairing error {x.label} vs {y.label} ({x.model}): case sets "
                         f"differ ({len(only_x)} only in {x.label}: {only_x[:3]}; "
                         f"{len(only_y)} only in {y.label}: {only_y[:3]})")
    if x.reps != y.reps:
        if unequal == "rep1":
            return "rep1"
        raise StatsError(f"unequal repetitions {x.label} ({x.reps}) vs {y.label} ({y.reps}) "
                         f"for {x.model}; run the same number of repetitions per arm "
                         "(or pair on repetition 1 with --unequal-reps rep1)")
    return "averaged"


def _views(an: Analyzer, cids_all, fn) -> dict:
    return {view: {subset: {scope: fn(view, an.select(cids_all, subset, scope))
                            for scope in an.scopes(cids_all)}
                   for subset in SUBSETS}
            for view in VIEWS}


@dataclass
class Contrast:
    id: str
    kind: str                                   # arm_interaction | model_interaction
    terms: list[tuple[tuple, float]]            # (arm key, weight)
    source: str                                 # cli | family


def _interaction_terms(p1, p2, m1: str, m2: str) -> list[tuple[tuple, float]]:
    """(p1 | m1) - (p2 | m2), each pair = first - second."""
    (a, b), (c, d) = p1, p2
    return [((*a, m1), 1.0), ((*b, m1), -1.0), ((*c, m2), -1.0), ((*d, m2), 1.0)]


def _pair_text(p) -> str:
    return f"{arm_label(*p[0])}-{arm_label(*p[1])}"


def plan_contrasts(arms: dict[tuple, ArmData], opts: Options,
                   family: list[FamilyEntry] | None) -> tuple[list[Contrast], dict]:
    """Interaction contrasts to compute and, per family entry/model, the label used.

    Returns (contrasts, family_map) where family_map maps a family test label to
    ("pair", (ka, kb)) or ("contrast", contrast id) or ("missing", reason).
    """
    out: list[Contrast] = []
    fam: dict[str, tuple] = {}
    models = sorted({k[2] for k in arms})
    for spec in opts.model_interactions:
        pr = parse_pair(spec)
        have = [m for m in models if (*pr[0], m) in arms and (*pr[1], m) in arms]
        if len(have) < 2:
            raise StatsError(f"model interaction {spec}: needs both arms on at least two "
                             f"models, found {have}")
        for m1, m2 in combinations(have, 2):
            out.append(Contrast(f"({_pair_text(pr)}|{m1}) - ({_pair_text(pr)}|{m2})",
                                "model_interaction", _interaction_terms(pr, pr, m1, m2),
                                "cli"))
    for e in family or []:
        if e.kind == "model_interaction":
            groups = [(f"{e.id}|{e.models[0]}-vs-{e.models[1]}",
                       _interaction_terms(e.pairs[0], e.pairs[0], *e.models),
                       "model_interaction",
                       f"({_pair_text(e.pairs[0])}|{e.models[0]}) - "
                       f"({_pair_text(e.pairs[0])}|{e.models[1]})")]
        elif e.kind == "interaction":
            groups = [(f"{e.id}|{m}", _interaction_terms(e.pairs[0], e.pairs[1], m, m),
                       "arm_interaction",
                       f"({_pair_text(e.pairs[0])}) - ({_pair_text(e.pairs[1])})|{m}")
                      for m in e.models]
        else:
            for m in e.models:
                ka, kb = (*e.pairs[0][0], m), (*e.pairs[0][1], m)
                fam[f"{e.id}|{m}"] = (("pair", (ka, kb)) if ka in arms and kb in arms
                                      else ("missing", "arm without runs for this model"))
            continue
        for label, terms, kind, cid in groups:
            if not all(k in arms for k, _ in terms):
                fam[label] = ("missing", "arm without runs for this model")
                continue
            if not any(c.id == cid for c in out):
                out.append(Contrast(cid, kind, terms, "family"))
            fam[label] = ("contrast", cid)
    return out, fam


def check_contrast(arms: dict[tuple, ArmData], c: Contrast, unequal: str) -> str:
    ads = [arms[k] for k, _ in c.terms]
    first = ads[0]
    for ad in ads[1:]:
        if ad.cases != first.cases:
            raise StatsError(f"contrast {c.id}: case sets differ between "
                             f"{first.label}|{first.model} and {ad.label}|{ad.model}")
    if len({ad.reps for ad in ads}) > 1:
        if unequal == "rep1":
            return "rep1"
        raise StatsError(f"contrast {c.id}: unequal repetitions "
                         f"{[(ad.label, ad.model, ad.reps) for ad in ads]}; run the same "
                         "number of repetitions or use --unequal-reps rep1")
    return "averaged"


def build(run_dirs: list[Path], root: Path, registry_path: Path, commit: str, *,
          pairs: list[str] | None = None, primary: str = DEFAULT_PRIMARY,
          seed: int = DEFAULT_SEED, resamples: int = DEFAULT_RESAMPLES, ci: float = 0.95,
          alpha: float = 0.05, alternative: str = "two-sided",
          tost_margin: float | None = None, allow_test: bool = False,
          dirty_note: str = "", options: Options | None = None) -> dict:
    opts = options or Options()
    opts.validate()
    if not run_dirs:
        raise StatsError("no run directories given")
    if alternative not in ("two-sided", "greater"):
        raise StatsError("alternative must be two-sided or greater")
    family = load_families(opts.families) if opts.families is not None else None
    p_first, p_second = parse_pair(primary)
    fam_pairs: set[tuple] = set()
    extra: list[str] = []
    for e in family or []:
        if e.kind == "pair":
            if e.pairs[0] == (p_first, p_second):
                raise StatsError(f"family entry {e.id} is the primary pair; the secondary "
                                 "family must not contain the confirmatory test")
            fam_pairs.update((e.pairs[0][0], e.pairs[0][1], m) for m in e.models)
            extra.append(f"{arm_label(*e.pairs[0][0])}:{arm_label(*e.pairs[0][1])}")
    registry = M.read_registry(registry_path)
    runs = [M.load_run(Path(d), root) for d in sorted({Path(d).resolve() for d in run_dirs})]
    split = M.check_runs(runs, registry, allow_test)
    groups = M.group_runs(runs, split)
    answers = {cid: registry[cid]["service"] for g in groups for cid in g.cases}
    arms = collect(groups, answers)
    pair_keys = resolve_pairs(arms, pairs, primary, extra, opts.unequal_reps)
    contrasts, fam_map = plan_contrasts(arms, opts, family)
    an = Analyzer(registry, resamples, seed, ci, alpha, tost_margin, options=opts)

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

    def role(ka, kb, is_primary: bool) -> str:
        if is_primary:
            return "primary"
        if family is None:
            return "secondary"
        return "secondary" if (ka[:2], kb[:2], ka[2]) in fam_pairs else "outside_family"

    cmp_out = []
    by_keys: dict[tuple, dict] = {}
    for ka, kb, is_primary, mode in pair_keys:
        x, y = arms[ka], arms[kb]
        r1 = mode == "rep1"
        reps = 1 if r1 else x.reps
        entry = {
            "first": x.label, "second": y.label, "model": x.model,
            "role": role(ka, kb, is_primary), "reps": reps,
            "n_cases": len(x.cases),
            "results": _views(an, x.cases, lambda v, c, x=x, y=y, r1=r1, reps=reps:
                              an.pair_block(x.table(v, r1), y.table(v, r1),
                                            [k for k in c if k in x.table(v, r1)
                                             and k in y.table(v, r1)], reps)),
        }
        if r1:
            entry["pairing"] = {"rule": "rep1",
                                "definition": "repetition 1 = first run of the case in "
                                              "path order",
                                "reps_available": {"first": x.reps, "second": y.reps},
                                "rep1_runs": sorted(x.rep1_runs | y.rep1_runs)}
        cmp_out.append(entry)
        by_keys[(ka, kb)] = entry

    int_out = []
    by_contrast: dict[str, dict] = {}
    for c in contrasts:
        r1 = check_contrast(arms, c, opts.unequal_reps) == "rep1"
        ads = [(arms[k], w) for k, w in c.terms]
        cases = ads[0][0].cases

        def fn(v, cids, ads=ads, r1=r1):
            tabs = [(ad.table(v, r1), w) for ad, w in ads]
            return an.contrast_block(tabs, [k for k in cids if all(k in t for t, _ in tabs)])

        entry = {"id": c.id, "kind": c.kind, "source": c.source,
                 "terms": [{"arm": ad.label, "model": ad.model, "weight": w}
                           for ad, w in ads],
                 "pairing": "rep1" if r1 else "averaged",
                 "reps": 1 if r1 else ads[0][0].reps, "n_cases": len(cases),
                 "results": _views(an, cases, fn)}
        int_out.append(entry)
        by_contrast[c.id] = entry

    def main_p(c: dict, key: str) -> float:
        return c["results"]["primary"]["all"][POOLED]["mcnemar_ac1"][key]

    def fam_p(c: dict, key: str) -> float:
        if opts.family_test == "signflip":
            return c["results"]["primary"]["all"][POOLED]["signflip_ac1"][key]
        return main_p(c, key)

    p_key = "p_two_sided" if alternative == "two-sided" else "p_greater"
    fam_c = {f"{c['first']}-{c['second']}|{c['model']}": fam_p(c, p_key)
             for c in cmp_out if c["role"] == "primary"}
    test_name = "exact McNemar" if opts.family_test == "mcnemar" else "cluster sign-flip"
    multiplicity = {
        "block": f"view=primary, subset=all, scope=pooled, metric=AC@1, test={test_name}",
        "confirmatory": {"method": "holm", "alternative": alternative, "alpha": alpha,
                         "tests": _family(fam_c, alpha)},
    }
    if family is None:
        fam_s = {f"{c['first']}-{c['second']}|{c['model']}": fam_p(c, "p_two_sided")
                 for c in cmp_out if c["role"] == "secondary"}
        multiplicity["secondary"] = {"method": "holm", "alternative": "two-sided",
                                     "alpha": alpha, "tests": _family(fam_s, alpha)}
    else:
        decl: dict[str, dict] = {}
        for label, (kind, ref) in fam_map.items():
            if kind == "pair":
                c = by_keys[ref]
                decl[label] = {"p": fam_p(c, "p_two_sided"), "contrast":
                               f"{c['first']}-{c['second']}|{c['model']}",
                               "p_source": opts.family_test}
            elif kind == "contrast":
                blk = by_contrast[ref]["results"]["primary"]["all"][POOLED]
                decl[label] = {"p": blk["signflip_ac1"]["p_two_sided"], "contrast": ref,
                               "p_source": "signflip"}
            else:
                decl[label] = {"p": None, "contrast": None, "p_source": None,
                               "missing": ref}
        multiplicity["secondary"] = {
            "method": "holm", "alternative": "two-sided", "alpha": alpha,
            "composition": "declared",
            "families_file": M.rel(opts.families, root),
            "missing_rule": "a declared test without runs enters Holm with p = 1",
            "tests": _family_declared(decl, alpha)}
    if opts.family_test != "mcnemar":
        multiplicity["confirmatory"]["test"] = opts.family_test
        multiplicity["secondary"]["test"] = opts.family_test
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
    warnings = [dirty_note] if dirty_note else []
    missing = sorted(k for k, (kind, _) in fam_map.items() if kind == "missing")
    if missing:
        warnings.append(f"declared secondary tests without runs (p = 1 in Holm): {missing}")
    doc = {
        "schema": SCHEMA_OPTIONS if opts.changes_content() else SCHEMA,
        "generator": GENERATOR, "commit": commit, "split": split,
        "status": status, "allow_test": bool(allow_test),
        "warnings": warnings,
        "parameters": {
            "unit": "case; repetitions averaged per case before any statistic",
            "model": "factor; arms paired within one model only",
            "views": {"primary": "non-scored outcomes (format_failure, error, abstain, "
                                 "no_incident) count as misses",
                      "answered": "scored records only; paired on cases answered by both"},
            "subsets": {"all": "every case", "quality_ok": "registry quality_flag == ok"},
            "bootstrap": {"resamples": resamples, "seed": seed, "rng": "numpy PCG64",
                          "ci_level": ci, "ci_method": "percentile",
                          "cluster": list(CLUSTER),
                          "strata": list(STRATA[opts.bootstrap_strata])},
            "alpha": alpha, "primary_pair": primary, "primary_alternative": alternative,
            "mcnemar_binarize_threshold": an.thr, "tost_margin_ac1": tost_margin,
            "noise_rule_ac1": NOISE_AC1,
            "analysis_options": opts.record(root),
        },
        "open_points": open_points(opts),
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
    if opts.families is not None:
        doc["inputs"]["families"] = {"path": M.rel(opts.families, root),
                                     "sha256": M.sha256_lf(opts.families)}
    if int_out:
        doc["interactions"] = int_out
    return _round(doc)


def _family(pvals: dict[str, float], alpha: float) -> list[dict]:
    adj = S.holm(pvals)
    return [{"test": k, "p": pvals[k], "p_holm": adj[k], "reject_at_alpha": adj[k] < alpha}
            for k in sorted(pvals)]


def _family_declared(decl: dict[str, dict], alpha: float) -> list[dict]:
    """Holm over a fixed declared family; a missing test counts as p = 1 (m stays fixed)."""
    adj = S.holm({k: (1.0 if d["p"] is None else d["p"]) for k, d in decl.items()})
    out = []
    for k in sorted(decl):
        d = decl[k]
        row = {"test": k, "p": d["p"], "p_holm": adj[k],
               "reject_at_alpha": d["p"] is not None and adj[k] < alpha,
               "contrast": d["contrast"], "p_source": d["p_source"]}
        if "missing" in d:
            row["missing"] = d["missing"]
        out.append(row)
    return out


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
    L += _md_options(doc)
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
            if t["p"] is None:
                L.append(f"- {fam} ({m[fam]['alternative']}): {t['test']} missing "
                         f"({t.get('missing', 'no runs')}), p = 1 in Holm")
                continue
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


def _sf(t: dict) -> str:
    how = (f"exact over {t['n_patterns']} patterns" if t["method"] == "exact"
           else f"Monte Carlo {t['n_patterns']} flips, seed {t['seed']}")
    return (f"p two-sided {t['p_two_sided']:.4f} (greater {t['p_greater']:.4f}, less "
            f"{t['p_less']:.4f}; {t['n_clusters']} clusters, {how})")


def _md_options(doc: dict) -> list[str]:
    """Sections for non-default analysis options; empty for rce050-stats/1 defaults."""
    L: list[str] = []
    sf = [c for c in doc["comparisons"]
          if "signflip_ac1" in (c["results"]["primary"]["all"][POOLED] or {})]
    if sf:
        L += ["", "Cluster sign-flip test on dAC@1 (primary view; all cases; pooled; OPEN-12):",
              ""]
        for c in sf:
            L.append(f"- {c['first']} - {c['second']} ({c['model']}): "
                     + _sf(c["results"]["primary"]["all"][POOLED]["signflip_ac1"]))
    r1 = [c for c in doc["comparisons"] if "pairing" in c]
    if r1:
        L += ["", "Paired on repetition 1 (unequal repetitions; OPEN-10):", ""]
        L += [f"- {c['first']} - {c['second']} ({c['model']}): reps available "
              f"{c['pairing']['reps_available']['first']} / "
              f"{c['pairing']['reps_available']['second']}" for c in r1]
    if doc.get("interactions"):
        L += ["", "## Interactions (difference of differences; primary view; all cases; "
              "pooled)", ""]
        for it in doc["interactions"]:
            b = it["results"]["primary"]["all"][POOLED]
            if b is None:
                L.append(f"- {it['id']} ({it['kind']}): no cases")
                continue
            L.append(f"- {it['id']} ({it['kind']}, {it['pairing']}, n={b['n']}): "
                     f"dd AC@1 {_ci(b['contrast']['AC@1'])}; sign-flip "
                     + _sf(b["signflip_ac1"]))
    return L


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
    g = ap.add_argument_group("analysis options (decision sheet; defaults = rce050-stats/1)")
    g.add_argument("--signflip", action="store_true",
                   help="OPEN-12: add the cluster sign-flip test on dAC@1 next to McNemar")
    g.add_argument("--signflip-flips", type=int, default=DEFAULT_SIGNFLIP_FLIPS,
                   help="Monte Carlo sign patterns when clusters > --signflip-exact-max")
    g.add_argument("--signflip-seed", type=int, default=DEFAULT_SEED)
    g.add_argument("--signflip-exact-max", type=int, default=DEFAULT_SIGNFLIP_EXACT_MAX,
                   help="enumerate all 2^K patterns up to this many clusters")
    g.add_argument("--family-test", choices=FAMILY_TESTS, default="mcnemar",
                   help="OPEN-12: p-value entering Holm (signflip implies --signflip)")
    g.add_argument("--bootstrap-strata", choices=tuple(STRATA), default="system_fault",
                   help="OPEN-13: system_fault = (dataset, system, fault); "
                        "system = (dataset, system)")
    g.add_argument("--unequal-reps", choices=UNEQUAL_REPS, default="refuse",
                   help="OPEN-10: rep1 pairs arms with unequal repetitions on repetition 1")
    g.add_argument("--families", type=Path, default=None,
                   help="OPEN-4: YAML declaring the secondary family "
                        "(e.g. config/v2/analysis_families.yaml)")
    g.add_argument("--model-interaction", action="append", default=[], metavar="FIRST:SECOND",
                   help="OPEN-16/H5: (FIRST-SECOND | model i) - (FIRST-SECOND | model j), "
                        "cluster sign-flip; repeatable")
    a = ap.parse_args(argv)
    opts = Options(signflip=a.signflip, signflip_flips=a.signflip_flips,
                   signflip_seed=a.signflip_seed, signflip_exact_max=a.signflip_exact_max,
                   family_test=a.family_test, bootstrap_strata=a.bootstrap_strata,
                   unequal_reps=a.unequal_reps, families=a.families,
                   model_interactions=tuple(a.model_interaction))
    sources = [a.registry] + [d / f for d in a.runs for f in ("run.json", "cases.jsonl")]
    if a.families is not None:
        sources.append(a.families)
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
                    allow_test=a.allow_test, dirty_note=note, options=opts)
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
