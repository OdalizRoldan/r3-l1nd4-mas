"""RDS-070: result runs -> LaTeX macros and table with provenance (offline, no LLM, no KG)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from agent_v2.reporting import macros as M
from agent_v2.scoring.closed_set import Outcome, score

FIX = Path(__file__).parent / "fixtures" / "reporting"
COMMIT = "abc1234"
CFG = {"arms_yaml": "a" * 64, "models_yaml": "b" * 64, "prompts": "c" * 64}
REGISTRY = [  # case_id, service, split
    ("c1", "cartservice", "dev"), ("c2", "emailservice", "dev"),
    ("c3", "adservice", "dev"), ("c4", "frontend", "dev"), ("t1", "cartservice", "test"),
]
OTHERS = ["currencyservice", "paymentservice", "shippingservice", "recommendationservice",
          "checkoutservice", "productcatalogservice"]


def _rank(answer: str, pos: int | None) -> list[str]:
    """A 5-entry ranking with the answer at 1-based ``pos`` (None: absent)."""
    r = OTHERS[:5]
    if pos is not None:
        r = OTHERS[:4]
        r.insert(pos - 1, answer)
    return r


def _rec(cid, arm, model, outcome="scored", pos=1, tin=100, tout=10, wall=2.0, counters=True):
    svc = dict((c, s) for c, s, _ in REGISTRY)[cid]
    rec = {"case_id": cid, "system": "OB", "outcome": outcome,
           "ranking": _rank(svc, pos) if outcome == "scored" else [],
           "errors": [] if outcome == "scored" else ["x"], "arm": arm, "model": model}
    if counters:
        rec["counters"] = {"llm_calls": 3, "tool_calls": 2, "input_tokens": tin,
                           "output_tokens": tout, "wall_clock_s": wall}
    return rec


def _write_run(root: Path, run_id: str, arm: str, model: str, recs: list[dict],
               split: str = "dev", cfg: dict | None = None, perturbation: str | None = None):
    d = root / "experiments/v2/runs" / run_id
    d.mkdir(parents=True)
    meta = {"run_id": run_id, "arm": arm, "arm_config": {"architecture": "single"},
            "split": split, "dataset": "RE2", "system": "OB",
            "config_sha256": {**(cfg or CFG), "arm": arm.lower() * 32, "model": model},
            "budgets": {"max_llm_calls": 20}, "l3": {"g_variant": "strict"}}
    if perturbation:
        meta["perturbation"] = {"level": perturbation}
        meta["config_sha256"]["perturbation"] = "p" * 64
    (d / "run.json").write_bytes((json.dumps(meta, indent=1) + "\n").encode())
    (d / "cases.jsonl").write_bytes("".join(json.dumps(r) + "\n" for r in recs).encode())
    return d


def _fixture(root: Path) -> list[Path]:
    """Two repetitions of A1 and one of A2 on four dev cases (values worked out in tests)."""
    reg = root / "experiments/v2/cases.csv"
    reg.parent.mkdir(parents=True, exist_ok=True)
    lines = ["case_id,dataset,system,service,fault,rep,split"]
    lines += [f"{c},RE2,OB,{s},cpu,1,{sp}" for c, s, sp in REGISTRY]
    reg.write_bytes(("\n".join(lines) + "\n").encode())
    m = "m-1"
    r1 = _write_run(root, "a1-r1", "A1", m, [
        _rec("c1", "A1", m, pos=1), _rec("c2", "A1", m, pos=2),
        _rec("c3", "A1", m, outcome="format_failure"),
        _rec("c4", "A1", m, outcome="error", counters=False)])
    r2 = _write_run(root, "a1-r2", "A1", m, [
        _rec("c1", "A1", m, pos=1, tin=300, wall=6.0), _rec("c2", "A1", m, pos=None),
        _rec("c3", "A1", m, pos=3), _rec("c4", "A1", m, pos=1)])
    r3 = _write_run(root, "a2-r1", "A2", m, [
        _rec(c, "A2", m, pos=p) for c, p in (("c1", 2), ("c2", 1), ("c3", 1), ("c4", 5))])
    return [r1, r2, r3]


def _build(root: Path, runs: list[Path], **kw) -> tuple[str, str]:
    return M.build(runs, root, root / "experiments/v2/cases.csv", COMMIT, **kw)


def _values(text: str) -> dict[str, str]:
    return dict(re.findall(r"^\\genres@set\{([^}]*)\}\{([^}]*)\}$", text, re.M))


# --------------------------------------------------------------------------- content

def test_fixture_matches_expected_files(tmp_path):
    macros, table = _build(tmp_path, _fixture(tmp_path))
    assert macros == (FIX / "expected_macros.tex").read_text(encoding="utf-8")
    assert table == (FIX / "expected_table.tex").read_text(encoding="utf-8")


def test_case_level_aggregation_over_repetitions(tmp_path):
    v = _values(_build(tmp_path, _fixture(tmp_path))[0])
    p = "res-dev-a1-m1-{}-re2-ob"
    # per case, averaged over 2 reps first: c1 hit@1 twice, c2 hit@2 / miss,
    # c3 format failure / hit@3, c4 error / hit@1
    assert v[p.format("n")] == "4" and v[p.format("nreps")] == "2"
    assert v[p.format("ac1")] == "0.375"      # (1 + 0 + 0 + .5) / 4
    assert v[p.format("ac3")] == "0.625"      # (1 + .5 + .5 + .5) / 4
    assert v[p.format("avg5")] == "0.550"
    assert v[p.format("ans-n")] == "4"
    assert v[p.format("ans-ac1")] == "0.500"  # c3 and c4 keep only their scored rep
    assert v[p.format("ans-avg5")] == "0.750"
    assert (v[p.format("nscored")], v[p.format("nff")], v[p.format("nerr")]) == ("6", "1", "1")
    assert v[p.format("tokin")] == "125"      # c1 (100+300)/2, others 100; c4 r1 has no counters
    assert v[p.format("tok")] == "135" and v[p.format("wall")] == "2.5"


def test_single_rep_agrees_with_closed_set_score(tmp_path):
    runs = _fixture(tmp_path)
    v = _values(_build(tmp_path, [runs[2]])[0])
    recs = [json.loads(l) for l in (runs[2] / "cases.jsonl").read_text().splitlines()]
    answers = {c: s for c, s, _ in REGISTRY}
    outs = [Outcome(r["case_id"], r["outcome"], tuple(r["ranking"])) for r in recs]
    for view, pre in (("primary", ""), ("answered", "ans-")):
        ref = score(outs, answers, view)
        for m, k in (("ac1", "AC@1"), ("ac3", "AC@3"), ("avg5", "Avg@5")):
            assert v[f"res-dev-a2-m1-{pre}{m}-re2-ob"] == f"{ref[k]:.3f}"


def test_every_value_has_provenance_with_true_hashes(tmp_path):
    macros, _ = _build(tmp_path, _fixture(tmp_path))
    lines = macros.splitlines()
    sets = [i for i, l in enumerate(lines) if l.startswith("\\genres@set{")]
    assert len(sets) == len(_values(macros)) > 0
    prov = re.compile(r"^% (\S+) \| [^|]+ \| abc1234 \| sha256:([0-9a-f]{64})$")
    for i in sets:
        assert prov.match(lines[i - 1]), lines[i - 1]
        j = i - 1
        while j >= 0 and prov.match(lines[j]):
            path, sha = prov.match(lines[j]).groups()
            assert hashlib.sha256((tmp_path / path).read_bytes()).hexdigest() == sha
            j -= 1
    gt = [l for l in lines if "service (ground truth)" in l]
    assert gt and all(l.startswith("% experiments/v2/cases.csv |") for l in gt)


def test_crlf_working_tree_hashes_like_the_committed_blob(tmp_path):
    f = tmp_path / "x.jsonl"
    f.write_bytes(b'{"a": 1}\r\n')
    assert M.sha256_lf(f) == hashlib.sha256(b'{"a": 1}\n').hexdigest()


def test_output_is_deterministic_ascii_lf(tmp_path):
    runs = _fixture(tmp_path)
    a = _build(tmp_path, runs)
    b = _build(tmp_path, list(reversed(runs)))
    assert a == b
    for text in a:
        assert text.isascii() and "\r" not in text and text.endswith("\n")


def test_perturbation_is_its_own_condition(tmp_path):
    _fixture(tmp_path)
    m = "m-1"
    d = _write_run(tmp_path, "a2-pn", "A2", m, [_rec("c1", "A2", m)], perturbation="neutral")
    v = _values(_build(tmp_path, [tmp_path / "experiments/v2/runs/a2-r1", d])[0])
    assert "res-dev-a2-m1-pneutral-ac1-re2-ob" in v and "res-dev-a2-m1-ac1-re2-ob" in v


# -------------------------------------------------------------------------- refusals

def test_duplicate_macro_names_are_refused(tmp_path):
    runs = _fixture(tmp_path)
    d = _write_run(tmp_path, "a2-other", "A2", "m_1",   # slug collides with "m-1"
                   [_rec(c, "A2", "m_1") for c in ("c1", "c2")])
    with pytest.raises(M.ReportError, match="duplicate macro"):
        _build(tmp_path, [runs[2], d])
    em = M.Emitter(COMMIT)
    em.add("res-x", "1", [("p", "k", "0" * 64)])
    with pytest.raises(M.ReportError, match="duplicate macro"):
        em.add("res-x", "2", [("p", "k", "0" * 64)])


def test_test_split_needs_explicit_flag_and_is_recorded(tmp_path):
    _fixture(tmp_path)
    d = _write_run(tmp_path, "t", "A1", "m-1", [_rec("t1", "A1", "m-1")], split="test")
    with pytest.raises(M.ReportError, match="--allow-test"):
        _build(tmp_path, [d])
    macros, table = _build(tmp_path, [d], allow_test=True)
    for text in (macros, table):
        assert "% Split: test (test split allowed explicitly with --allow-test)" in text
    assert "res-test-a1-m1-ac1-re2-ob" in _values(macros)


def test_case_outside_declared_split_is_refused(tmp_path):
    _fixture(tmp_path)
    d = _write_run(tmp_path, "leak", "A1", "m-1", [_rec("t1", "A1", "m-1")], split="dev")
    with pytest.raises(M.ReportError, match="split"):
        _build(tmp_path, [d])


def test_mixed_splits_are_refused(tmp_path):
    runs = _fixture(tmp_path)
    d = _write_run(tmp_path, "t", "A3", "m-1", [_rec("t1", "A3", "m-1")], split="test")
    with pytest.raises(M.ReportError, match="mix splits"):
        _build(tmp_path, [runs[0], d], allow_test=True)


def test_config_hash_mismatch_within_an_arm_is_refused(tmp_path):
    runs = _fixture(tmp_path)
    d = _write_run(tmp_path, "a1-r3", "A1", "m-1", [_rec("c1", "A1", "m-1")],
                   cfg={**CFG, "prompts": "d" * 64})
    with pytest.raises(M.ReportError, match="different configuration"):
        _build(tmp_path, [runs[0], d])


def test_other_model_same_arm_is_a_factor_not_a_conflict(tmp_path):
    runs = _fixture(tmp_path)
    d = _write_run(tmp_path, "a2-m2", "A2", "m-2", [_rec(c, "A2", "m-2") for c in ("c1", "c2")])
    v = _values(_build(tmp_path, [runs[2], d])[0])
    assert v["res-dev-a2-m1-n-re2-ob"] == "4" and v["res-dev-a2-m2-n-re2-ob"] == "2"


def test_unbalanced_repetitions_are_refused(tmp_path):
    runs = _fixture(tmp_path)
    d = _write_run(tmp_path, "a1-r3", "A1", "m-1", [_rec("c1", "A1", "m-1")])
    with pytest.raises(M.ReportError, match="unbalanced"):
        _build(tmp_path, runs[:2] + [d])


def test_record_disagreeing_with_run_json_is_refused(tmp_path):
    _fixture(tmp_path)
    d = _write_run(tmp_path, "bad", "A1", "m-1", [_rec("c1", "A2", "m-1")])
    with pytest.raises(M.ReportError, match="disagree"):
        _build(tmp_path, [d])


def test_duplicate_case_inside_a_run_is_refused(tmp_path):
    _fixture(tmp_path)
    d = _write_run(tmp_path, "dup", "A1", "m-1", [_rec("c1", "A1", "m-1")] * 2)
    with pytest.raises(M.ReportError, match="duplicate case"):
        _build(tmp_path, [d])


# ------------------------------------------------------------------------------- CLI

def test_cli_writes_only_the_requested_files(tmp_path, capsys):
    runs = _fixture(tmp_path)
    out = tmp_path / "docs/generated"
    before = sorted(p for p in tmp_path.rglob("*"))
    rc = M.main([str(r) for r in runs] + [
        "--root", str(tmp_path), "--registry", str(tmp_path / "experiments/v2/cases.csv"),
        "--out", str(out / "res.tex"), "--table-out", str(out / "tab.tex"), "--allow-dirty"])
    assert rc == 0
    new = sorted(set(tmp_path.rglob("*")) - set(before))
    assert new == [out.parent, out, out / "res.tex", out / "tab.tex"]
    text = (out / "res.tex").read_bytes()
    assert b"\r" not in text and b"% WARNING: --allow-dirty: not in a git repository" in text
    assert b"| nogit | sha256:" in text


def test_cli_refuses_unverifiable_provenance_without_flag(tmp_path):
    runs = _fixture(tmp_path)
    with pytest.raises(SystemExit, match="--allow-dirty"):
        M.main([str(runs[0]), "--root", str(tmp_path),
                "--registry", str(tmp_path / "experiments/v2/cases.csv")])


def test_cli_refuses_to_overwrite_a_foreign_file(tmp_path):
    runs = _fixture(tmp_path)
    foreign = tmp_path / "macros.tex"
    foreign.write_text("% GENERATED FILE - do not edit by hand.\n% other generator\n")
    with pytest.raises(SystemExit, match="refusing to overwrite"):
        M.main([str(runs[0]), "--root", str(tmp_path), "--allow-dirty",
                "--registry", str(tmp_path / "experiments/v2/cases.csv"), "--out", str(foreign)])
    assert "other generator" in foreign.read_text()
    own = tmp_path / "own.tex"
    for _ in range(2):   # a file it wrote itself can be refreshed
        M.main([str(runs[0]), "--root", str(tmp_path), "--allow-dirty",
                "--registry", str(tmp_path / "experiments/v2/cases.csv"), "--out", str(own)])


def test_module_imports_no_llm_client():
    src = Path(M.__file__).read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s+(langchain|openai|anthropic|neo4j|gqlalchemy)",
                         src, re.M)


# ----------------------------------------------------------------------------- LaTeX

# Copy of the preamble of the docs-repo generator (scripts/gen_baseline_macros.py) plus one
# value, to check that both generated files load together in either order.
BASELINE = r"""\makeatletter
\let\gen@numplaceholder\NUM
\renewcommand{\NUM}[1]{\ifcsname gen@num@#1\endcsname\csname gen@num@#1\endcsname\else\gen@numplaceholder{#1}\fi}
\newcommand{\gen@set}[2]{\expandafter\def\csname gen@num@#1\endcsname{#2}}
\gen@set{baro-ac1-re2-ob}{0.111}
\makeatother
"""


def _pdflatex() -> str | None:
    exe = shutil.which("pdflatex")
    if not exe:
        return None
    try:
        ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60,
                             stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return exe if ver else None


def _compile(tmp: Path, body_inputs: str) -> tuple[int, str]:
    exe = _pdflatex()
    doc = (r"\documentclass{article}" "\n" r"\usepackage{booktabs}" "\n"
           r"\newcommand{\NUM}[1]{[NUM:#1]}" "\n" + body_inputs +
           r"\begin{document}" "\n" r"\input{tab}" "\n"
           r"\typeout{CHECK ac1=\NUM{res-dev-a1-m1-ac1-re2-ob}}" "\n"
           r"\typeout{CHECK base=\NUM{baro-ac1-re2-ob}}" "\n"
           r"\typeout{CHECK pending=\NUM{not-generated}}" "\n"
           r"\end{document}" "\n")
    (tmp / "doc.tex").write_text(doc, encoding="utf-8", newline="\n")
    cmd = [exe, "-interaction=nonstopmode", "-halt-on-error", "doc.tex"]
    ver = subprocess.run([exe, "--version"], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL).stdout
    if "MiKTeX" in ver:
        cmd.insert(1, "--disable-installer")   # never prompt to install packages
    p = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=300,
                       stdin=subprocess.DEVNULL)
    log = (tmp / "doc.log").read_text(encoding="latin-1") if (tmp / "doc.log").exists() else ""
    return p.returncode, log + p.stdout


@pytest.mark.skipif(_pdflatex() is None, reason="pdflatex not installed")
@pytest.mark.parametrize("order", ["results_only", "baseline_first", "results_first"])
def test_generated_files_compile_in_latex(tmp_path, order):
    root = tmp_path / "repo"
    macros, table = _build(root, _fixture(root))
    (tmp_path / "res.tex").write_text(macros, encoding="utf-8", newline="\n")
    (tmp_path / "tab.tex").write_text(table, encoding="utf-8", newline="\n")
    (tmp_path / "base.tex").write_text(BASELINE, encoding="utf-8", newline="\n")
    inputs = {"results_only": "\\input{res}\n",
              "baseline_first": "\\input{base}\n\\input{res}\n",
              "results_first": "\\input{res}\n\\input{base}\n"}[order]
    rc, log = _compile(tmp_path, inputs)
    assert rc == 0, log[-3000:]
    assert "CHECK ac1=0.375" in log
    assert "CHECK pending=[NUM:not-generated]" in log
    if order != "results_only":
        assert "CHECK base=0.111" in log
    assert (tmp_path / "doc.pdf").exists()


@pytest.mark.skipif(_pdflatex() is None, reason="pdflatex not installed")
def test_latex_rejects_a_name_defined_twice(tmp_path):
    root = tmp_path / "repo"
    macros, table = _build(root, _fixture(root))
    (tmp_path / "res.tex").write_text(macros, encoding="utf-8", newline="\n")
    (tmp_path / "tab.tex").write_text(table, encoding="utf-8", newline="\n")
    rc, log = _compile(tmp_path, "\\input{res}\n\\input{res}\n")
    assert rc != 0 and "duplicate generated number" in log
