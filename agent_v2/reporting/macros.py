"""LaTeX macros and a booktabs table from LLM-arm runs, with provenance (spec 007 RDS-070).

    uv run python -m agent_v2.reporting.macros experiments/v2/runs/<run_id> [...] \
        --out ../docs-r3l1nd4/generated/results_macros.tex \
        --table-out ../docs-r3l1nd4/generated/results_table.tex

Pure post-processing: reads ``run.json`` and ``cases.jsonl`` of one or more run directories
written by ``agent_v2.runner`` plus the case registry (ground truth); never calls an LLM, an
API or the KG.

Unit of analysis (spec 008, objection C4): the incident (case). Runs are grouped by
(dataset, system, split, arm, perturbation, model). When several run directories of one
group cover the same case (repeated runs for non-determinism), the case's hit flags and
counters are averaged over its repetitions first, then averaged over cases. The model is a
factor (one macro set per model), never a replicate. Every case of a group must have the
same number of repetitions.

Metrics per group (all at case level):

- ``ac1``, ``ac3``, ``avg5``: primary view, every non-scored outcome (format failure,
  error, abstain, no_incident) counts as a miss; ``n`` cases, ``nreps`` repetitions;
- ``ans-ac1``, ``ans-ac3``, ``ans-avg5``, ``ans-n``: answered view (sensitivity), only
  scored records; a case with no scored repetition is dropped;
- ``nscored``, ``nff``, ``nerr``, ``nabst``, ``nnoinc``: outcome counts over records;
- ``tokin``, ``tokout``, ``tok``: input, output and total tokens per case; ``wall``: agent
  wall clock (``counters.wall_clock_s``) in seconds per case.

Macro names: ``res-<split>-<arm>-<model>[-p<level>]-<metric>-<dataset>-<system>``, all
lowercase, model reduced to ``[a-z0-9]`` (``gpt-oss-120b`` -> ``gptoss120b``). Example:
``\\NUM{res-test-a2-gptoss120b-ac1-re2-ob}``. The ``res-`` prefix keeps them apart from the
classical-baseline macros of ``generated/macros.tex`` in the docs repo; a duplicate name
is an error both here and when LaTeX loads the file.

Each value is written as ``\\genres@set{<name>}{<value>}`` preceded by one comment line per
source, ``% <path> | <key> | <commit> | sha256:<hash>``, the convention of the docs repo
generator. The hash is the sha256 of the LF-normalized file (equal to the committed blob
for text files, whatever ``core.autocrlf`` does to the working tree).

Guards: the test split is refused unless ``--allow-test`` (recorded in the header); a run
whose cases are not in its declared split, runs of one arm with different configuration
hashes (``config_sha256`` minus the model, budgets, L3 settings), records whose arm or
model disagree with ``run.json``, duplicate cases inside one run, sources not committed
(unless ``--allow-dirty``, recorded) and overwriting a file this tool did not write.
Output is deterministic: sorted groups, fixed float formats, ASCII, LF.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from agent_v2.scoring.rcaeval_metrics import hits_at

ROOT = Path(__file__).resolve().parents[2]
CASES_CSV = ROOT / "experiments/v2/cases.csv"
MAX_K = 5
MARKER = "% Produced by agent_v2.reporting.macros"
OUTCOME_COUNTS = (("nscored", "scored"), ("nff", "format_failure"), ("nerr", "error"),
                  ("nabst", "abstain"), ("nnoinc", "no_incident"))

PREAMBLE = r"""\makeatletter
\providecommand{\NUM}[1]{[NUM:~#1]}
\ifdefined\genres@placeholder\else
  \let\genres@placeholder\NUM
  \renewcommand{\NUM}[1]{\ifcsname gen@num@#1\endcsname\csname gen@num@#1\endcsname\else\genres@placeholder{#1}\fi}
\fi
\providecommand{\genres@set}[2]{\ifcsname gen@num@#1\endcsname\PackageError{genres}{duplicate generated number #1}{}\else\expandafter\def\csname gen@num@#1\endcsname{#2}\fi}
"""


class ReportError(ValueError):
    """A run set that must not be turned into reported numbers."""


# ---------------------------------------------------------------------------- sources

def sha256_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        raise ReportError(f"{path} is outside the repository root {root}") from None


def read_registry(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


@dataclass
class Run:
    path: str                    # run dir, relative to root
    meta: dict
    records: list[dict]
    sha_cases: str
    sha_meta: str

    @property
    def cases_path(self) -> str:
        return f"{self.path}/cases.jsonl"

    @property
    def meta_path(self) -> str:
        return f"{self.path}/run.json"


def load_run(run_dir: Path, root: Path) -> Run:
    meta_f, cases_f = run_dir / "run.json", run_dir / "cases.jsonl"
    for f in (meta_f, cases_f):
        if not f.is_file():
            raise ReportError(f"{f} is missing")
    meta = json.loads(meta_f.read_text(encoding="utf-8"))
    recs = [json.loads(l) for l in cases_f.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not recs:
        raise ReportError(f"{cases_f} has no records")
    return Run(rel(run_dir, root), meta, recs, sha256_lf(cases_f), sha256_lf(meta_f))


def model_of(run: Run) -> str:
    return run.meta["config_sha256"]["model"]


def condition_of(run: Run) -> str:
    p = run.meta.get("perturbation")
    return p["level"] if p else ""


# ----------------------------------------------------------------------------- checks

def _arm_config(run: Run) -> dict:
    h = {k: v for k, v in run.meta["config_sha256"].items() if k not in ("model", "perturbation")}
    return {"config_sha256": h, "budgets": run.meta.get("budgets"), "l3": run.meta.get("l3"),
            "arm_config": run.meta.get("arm_config")}


def check_runs(runs: list[Run], registry: dict[str, dict], allow_test: bool) -> str:
    """Validate the run set; return its split."""
    splits = {r.meta["split"] for r in runs}
    if len(splits) != 1:
        raise ReportError(f"runs mix splits {sorted(splits)}; report one split at a time")
    split = splits.pop()
    if split == "test" and not allow_test:
        raise ReportError("test-split runs are refused; pass --allow-test (recorded in the output)")
    for run in runs:
        ids = [rec["case_id"] for rec in run.records]
        if len(set(ids)) != len(ids):
            raise ReportError(f"{run.path}: duplicate case ids inside one run")
        for rec in run.records:
            cid = rec["case_id"]
            if cid not in registry:
                raise ReportError(f"{run.path}: case {cid} not in the registry")
            if registry[cid]["split"] != split:
                raise ReportError(f"{run.path}: case {cid} is in split "
                                  f"{registry[cid]['split']!r}, run declares {split!r}")
            if registry[cid]["dataset"] != run.meta["dataset"]:
                raise ReportError(f"{run.path}: case {cid} is not in dataset {run.meta['dataset']}")
            if rec.get("arm") != run.meta["arm"] or rec.get("model") != model_of(run):
                raise ReportError(f"{run.path}: record {cid} arm/model disagree with run.json")
            if rec.get("system") != registry[cid]["system"]:
                raise ReportError(f"{run.path}: record {cid} system disagrees with the registry")
    by_arm: dict[str, list[Run]] = {}
    for run in runs:
        by_arm.setdefault(run.meta["arm"], []).append(run)
    for arm, rs in sorted(by_arm.items()):
        ref = _arm_config(rs[0])
        for r in rs[1:]:
            if _arm_config(r) != ref:
                raise ReportError(f"arm {arm}: {r.path} has a different configuration than "
                                  f"{rs[0].path} (config hashes, budgets, L3 or arm config)")
        by_cond: dict[str, dict] = {}
        for r in rs:
            p = r.meta["config_sha256"].get("perturbation")
            if by_cond.setdefault(condition_of(r), p) != p:
                raise ReportError(f"arm {arm}: {r.path} has a different perturbation hash")
    return split


# ---------------------------------------------------------------------------- metrics

@dataclass
class Group:
    dataset: str
    system: str
    split: str
    arm: str
    condition: str
    model: str
    runs: list[Run] = field(default_factory=list)
    # case_id -> list of (run, record)
    cases: dict[str, list[tuple[Run, dict]]] = field(default_factory=dict)

    @property
    def key(self) -> tuple:
        return (self.dataset, self.system, self.arm, self.condition, self.model)


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]", "", text.lower())
    if not s:
        raise ReportError(f"cannot build a macro name from {text!r}")
    return s


def macro_name(g: Group, metric: str) -> str:
    cond = f"-p{slug(g.condition)}" if g.condition else ""
    return (f"res-{g.split}-{slug(g.arm)}-{slug(g.model)}{cond}-{metric}"
            f"-{slug(g.dataset)}-{slug(g.system)}")


def group_runs(runs: list[Run], split: str) -> list[Group]:
    groups: dict[tuple, Group] = {}
    for run in sorted(runs, key=lambda r: r.path):
        for rec in run.records:
            g0 = Group(run.meta["dataset"], rec["system"], split, run.meta["arm"],
                       condition_of(run), model_of(run))
            g = groups.setdefault(g0.key, g0)
            if run not in g.runs:
                g.runs.append(run)
            g.cases.setdefault(rec["case_id"], []).append((run, rec))
    for g in groups.values():
        reps = {len(v) for v in g.cases.values()}
        if len(reps) != 1:
            raise ReportError(f"{macro_name(g, '*')}: unbalanced repetitions per case "
                              f"{sorted(reps)}; complete or drop the partial run")
    return [groups[k] for k in sorted(groups)]


def _mean(xs: Iterable[float]) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


def case_hit_table(g: Group, answers: dict[str, str], view: str) -> dict[str, list[float]]:
    """case_id -> hit@1..hit@5 averaged over the case's repetitions (case = unit of analysis).

    ``view == "primary"``: a non-scored record counts as a miss; otherwise (answered view)
    only scored records count and a case with none is left out. Also used by
    ``agent_v2.stats`` (RCE-050) so that macros and statistics share one definition.
    """
    table: dict[str, list[float]] = {}
    for cid in sorted(g.cases):
        reps = []
        for _, rec in g.cases[cid]:
            if rec["outcome"] == "scored":
                reps.append(hits_at(list(rec["ranking"]), answers[cid], MAX_K))
            elif view == "primary":
                reps.append([0] * MAX_K)
        if reps:
            table[cid] = [_mean(h[k] for h in reps) for k in range(MAX_K)]
    return table


def case_hits(g: Group, answers: dict[str, str], view: str) -> list[list[float]]:
    """Per-case hit flags averaged over repetitions, in case_id order."""
    return list(case_hit_table(g, answers, view).values())


def ac_summary(rows: list[list[float]]) -> dict[str, float]:
    n = len(rows)
    ac = {k: sum(r[k - 1] for r in rows) / n for k in range(1, MAX_K + 1)}
    return {"ac1": ac[1], "ac3": ac[3], "avg5": sum(ac.values()) / MAX_K}


def counter_per_case(g: Group, fn) -> tuple[float | None, int]:
    """Mean over cases of the per-case mean of ``fn(record)``; records returning None skipped."""
    per_case, skipped = [], 0
    for cid in sorted(g.cases):
        vals = []
        for _, rec in g.cases[cid]:
            v = fn(rec)
            if v is None:
                skipped += 1
            else:
                vals.append(float(v))
        if vals:
            per_case.append(_mean(vals))
    return (_mean(per_case) if per_case else None), skipped


def _counter(name: str):
    def fn(rec: dict):
        c = rec.get("counters") or {}
        return c.get(name)
    return fn


def _tok_total(rec: dict):
    c = rec.get("counters") or {}
    if "input_tokens" in c and "output_tokens" in c:
        return c["input_tokens"] + c["output_tokens"]
    return None


def f3(x: float) -> str:
    return f"{x:.3f}"


def f0(x: float) -> str:
    return f"{x:.0f}"


def f1(x: float) -> str:
    return f"{x:.1f}"


# ---------------------------------------------------------------------------- emitter

class Emitter:
    def __init__(self, commit: str):
        self.commit, self.lines, self.names = commit, [], set()

    def prov(self, path: str, key: str, sha: str) -> str:
        return f"% {path} | {key} | {self.commit} | sha256:{sha}"

    def add(self, name: str, value: str, sources: list[tuple[str, str, str]]) -> None:
        if name in self.names:
            raise ReportError(f"duplicate macro {name}")
        if not sources:
            raise ReportError(f"macro {name} has no provenance")
        if not re.fullmatch(r"[a-z0-9-]+", name) or not re.fullmatch(r"[0-9.\-]+", value):
            raise ReportError(f"macro {name}={value!r} is not a plain name/number")
        self.names.add(name)
        self.lines.extend(self.prov(*s) for s in sources)
        self.lines.append(f"\\genres@set{{{name}}}{{{value}}}")


def emit_group(em: Emitter, g: Group, answers: dict[str, str], reg_src: tuple[str, str]
               ) -> dict[str, str]:
    """Add the macros of one group; return metric -> macro name (for the table)."""
    reps = len(next(iter(g.cases.values())))
    note = f"case mean over {reps} rep(s)"
    jsonl = lambda key: [(r.cases_path, key, r.sha_cases) for r in g.runs]
    gt = [(reg_src[0], "service (ground truth) by case_id", reg_src[1])]
    names: dict[str, str] = {}

    def add(metric: str, value: str, sources):
        names[metric] = macro_name(g, metric)
        em.add(names[metric], value, sources)

    em.lines.append(f"% --- {g.dataset}-{g.system} {g.arm}"
                    f"{' perturbation=' + g.condition if g.condition else ''} {g.model} ---")
    for r in g.runs:
        em.lines.append(em.prov(r.meta_path, "config_sha256, budgets, l3 (equal within arm)",
                                r.sha_meta))
    add("n", str(len(g.cases)), jsonl("distinct case_id"))
    add("nreps", str(reps), jsonl("records per case_id"))
    prim = ac_summary(case_hits(g, answers, "primary"))
    for m, label in (("ac1", "AC@1"), ("ac3", "AC@3"), ("avg5", "Avg@5")):
        add(m, f3(prim[m]), jsonl(f"{label} primary view (non-scored = miss), {note}") + gt)
    ans_rows = case_hits(g, answers, "answered")
    add("ans-n", str(len(ans_rows)), jsonl("cases with >= 1 scored record"))
    if ans_rows:
        ans = ac_summary(ans_rows)
        for m, label in (("ac1", "AC@1"), ("ac3", "AC@3"), ("avg5", "Avg@5")):
            add(f"ans-{m}", f3(ans[m]),
                jsonl(f"{label} answered view (scored records only), {note}") + gt)
    recs = [rec for v in g.cases.values() for _, rec in v]
    for metric, outcome in OUTCOME_COUNTS:
        add(metric, str(sum(rec["outcome"] == outcome for rec in recs)),
            jsonl(f"count of records with outcome == {outcome}"))
    for metric, fn, label, fmt in (
            ("tokin", _counter("input_tokens"), "counters.input_tokens", f0),
            ("tokout", _counter("output_tokens"), "counters.output_tokens", f0),
            ("tok", _tok_total, "counters.input_tokens + output_tokens", f0),
            ("wall", _counter("wall_clock_s"), "counters.wall_clock_s", f1)):
        val, skipped = counter_per_case(g, fn)
        if val is None:
            continue
        extra = f"; {skipped} record(s) without the counter skipped" if skipped else ""
        add(metric, fmt(val), jsonl(f"{label} per case, {note}{extra}"))
    return names


# ------------------------------------------------------------------------------ table

def tex_escape(s: str) -> str:
    return re.sub(r"([_&%#$])", r"\\\1", s)


TABLE_COLS = (("n", "$n$"), ("ac1", "AC@1"), ("ac3", "AC@3"), ("avg5", "Avg@5"),
              ("nff", "FF"), ("nerr", "Err"), ("tok", "Tok/case"), ("wall", "s/case"))


def render_table(groups: list[Group], names: list[dict[str, str]], header: list[str]) -> str:
    out = list(header)
    out.append("% Requires \\usepackage{booktabs} and the macros file generated in the same run.")
    out.append("% Values are \\NUM{} references; provenance is on each macro in the macros file.")
    out.append("% FF = format failures, Err = errors (records); AC@k with non-scored = miss.")
    out.append("\\begin{tabular}{lll" + "r" * len(TABLE_COLS) + "}")
    out.append("\\toprule")
    out.append(" & ".join(["System", "Arm", "Model"] + [h for _, h in TABLE_COLS]) + " \\\\")
    out.append("\\midrule")
    prev = None
    for g, nm in zip(groups, names):
        sysid = f"{g.dataset}-{g.system}"
        if prev is not None and sysid != prev:
            out.append("\\midrule")
        prev = sysid
        arm = g.arm + (f" ({g.condition})" if g.condition else "")
        cells = [tex_escape(sysid), tex_escape(arm), tex_escape(g.model)]
        cells += [f"\\NUM{{{nm[m]}}}" if m in nm else "--" for m, _ in TABLE_COLS]
        out.append(" & ".join(cells) + " \\\\")
    out.append("\\bottomrule")
    out.append("\\end{tabular}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------ build

def build(run_dirs: list[Path], root: Path, registry_path: Path, commit: str,
          allow_test: bool = False, allow_dirty_note: str = "") -> tuple[str, str]:
    """Return (macros_tex, table_tex). ``commit`` is written verbatim in the provenance."""
    if not run_dirs:
        raise ReportError("no run directories given")
    registry = read_registry(registry_path)
    runs = [load_run(Path(d), root) for d in sorted({Path(d).resolve() for d in run_dirs})]
    split = check_runs(runs, registry, allow_test)
    groups = group_runs(runs, split)
    answers = {cid: registry[cid]["service"] for g in groups for cid in g.cases}
    reg_src = (rel(registry_path, root), sha256_lf(registry_path))

    header = [
        "% GENERATED FILE - do not edit by hand.",
        f"{MARKER} (spec 007 RDS-070) from r3-l1nd4-mas commit {commit}.",
        "% Provenance before each value: <source path> | <key> | <commit> | sha256:<hash>",
        "% (sha256 of the LF-normalized file, equal to the committed blob for text files).",
        "% Unit of analysis: the incident (case). Repetitions of one case are averaged before",
        "% averaging over cases; the model is a factor, never a replicate.",
        f"% Split: {split}" + (" (test split allowed explicitly with --allow-test)"
                               if split == "test" else ""),
    ]
    if allow_dirty_note:
        header.append(f"% WARNING: {allow_dirty_note}")
    header.append("% Runs: " + ", ".join(r.path for r in runs))

    em = Emitter(commit)
    names = [emit_group(em, g, answers, reg_src) for g in groups]
    macros = "\n".join(header + [
        "% Load after shared/todo.tex; the order relative to generated/macros.tex does not",
        "% matter. \\NUM{name} prints the value; a name defined twice is a LaTeX error.",
    ]) + "\n" + PREAMBLE + "\n".join(em.lines) + "\n\\makeatother\n"
    table = render_table(groups, names, header)
    for text in (macros, table):
        if not text.isascii():
            raise ReportError("generated text is not ASCII")
    return macros, table


# ---------------------------------------------------------------------------- git/CLI

def git_commit(root: Path, sources: list[Path]) -> tuple[str | None, list[str]]:
    """(short HEAD or None if not a repo, list of sources with uncommitted changes)."""
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None, [str(s) for s in sources]
    paths = [str(Path(s).resolve()) for s in sources]
    git = lambda *args: subprocess.run(["git", "-C", str(root), *args, "--", *paths],
                                       capture_output=True, text=True, check=True).stdout
    dirty = {l[3:] for l in git("status", "--porcelain").splitlines() if l.strip()}
    tracked = {str((root / l).resolve()) for l in git("ls-files", "--full-name").splitlines()}
    dirty |= {p for p in paths if p not in tracked}
    return head, sorted(dirty)


def safe_write(path: Path, text: str) -> None:
    if path.exists():
        first = path.read_text(encoding="utf-8", errors="replace").splitlines()[:3]
        if not any(l.startswith(MARKER) for l in first):
            raise ReportError(f"refusing to overwrite {path}: not written by this tool")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=Path, help="run directories (run.json + cases.jsonl)")
    ap.add_argument("--registry", type=Path, default=CASES_CSV)
    ap.add_argument("--root", type=Path, default=ROOT,
                    help="repository root; provenance paths are relative to it")
    ap.add_argument("--out", type=Path, help="macros file (default: stdout)")
    ap.add_argument("--table-out", type=Path, help="booktabs table file")
    ap.add_argument("--allow-test", action="store_true",
                    help="accept test-split runs (recorded in the output header)")
    ap.add_argument("--allow-dirty", action="store_true",
                    help="accept sources not committed at HEAD (recorded in the output header)")
    a = ap.parse_args(argv)
    if a.out and a.table_out and a.out.resolve() == a.table_out.resolve():
        ap.error("--out and --table-out must differ")
    sources = [a.registry] + [d / f for d in a.runs for f in ("run.json", "cases.jsonl")]
    head, dirty = git_commit(a.root, sources)
    note = ""
    if head is None or dirty:
        what = "not in a git repository" if head is None else f"uncommitted sources {dirty[:3]}"
        if not a.allow_dirty:
            raise SystemExit(f"provenance would be unverifiable: {what}; commit the run "
                             "records first or pass --allow-dirty")
        note = f"--allow-dirty: {what}; hashes describe the working tree"
        head = f"{head}+dirty" if head else "nogit"
    try:
        macros, table = build(a.runs, a.root, a.registry, head, a.allow_test, note)
        if a.out:
            safe_write(a.out, macros)
        else:
            sys.stdout.write(macros)
        if a.table_out:
            safe_write(a.table_out, table)
    except ReportError as e:
        raise SystemExit(f"[macros] {e}") from None
    n = macros.count("\\genres@set{")
    print(f"[macros] {n} macros from {head}"
          + (f" -> {a.out}" if a.out else "") + (f", table -> {a.table_out}" if a.table_out else ""),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
