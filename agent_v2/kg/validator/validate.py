"""KG validator (spec 007 FR9, plan section 4): P/R/F1, constraints, drift.

    uv run python -I agent_v2/kg/cli.py validate \
        --profile config/v2/profiles/ob_upstream.yaml \
        --kg-dir experiments/v2/kg/ob \
        --reference agent_v2/kg/validator/reference/ob.yaml \
        --observed-all experiments/v2/kg/ob/s4_observed_all.json \
        [--data-root <rcaeval>/full] [--cypher-assertions experiments/v2/kg/ob/memgraph_assertions.json] \
        --out experiments/v2/kg_validation/ob

Reference = manual annotation UNION normal-window trace topology over all
cases, minus adjudicated exclusions. Levels: service pair (caller, callee),
method (caller, callee, method), datastore (type, service, datastore).
P = |KG & REF| / |KG|, R = |KG & REF| / |REF|.

Variants: each source alone (through the same fusion rules), the fused KG,
and the fused KG without S4 (the strictly independent comparison, since S4
is also part of the reference).

Without a trace source (RE2-TT: no S4 until the author decides how to build
one), `--observed-all` is omitted: the reference is the manual annotation
alone, there is no manual-vs-trace adjudication (K11 passes vacuously), and the
drift and observed-calls sections are reported as not applicable.

Without `--reference` (RE2-SS until the author's annotation exists, spec 008 RCE-040)
only the checks that need no reference run (`structural`): counts, per-source edge
sets, constraints, deployment conformance, extractor logs, Cypher assertions.

Inter-annotator agreement (FR9.1): every annotation file next to the reference
(`<stem>*.yaml` with `annotator` and `calls`, TEMPLATE skipped; or --annotators)
is compared pairwise with Cohen's kappa per level, disagreements are listed with
their adjudication (`<stem>_annotator_adjudication.yaml`), and the KG gets P/R/F1
against each annotator alone. Report section 9; the other sections are unchanged.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from itertools import product
from pathlib import Path
from typing import Any

import yaml

from agent_v2.kg import fusion
from agent_v2.kg.build import candidates_from_json, kg_document
from agent_v2.kg.model import SOURCE_NAMES, Profile, load_profile
from agent_v2.kg.validator.constraints import run_python_checks

LEVELS = ("service_pair", "method", "datastore")


# --- reference ---------------------------------------------------------------
def trace_reference(observed: dict[str, Any]) -> dict[str, set[tuple]]:
    pairs, methods = set(), set()
    for view in ("client", "parent_child"):
        for e in observed[view]:
            pairs.add((e["src"], e["dst"]))
            if e["method"]:
                methods.add((e["src"], e["dst"], e["method"]))
    return {"service_pair": pairs, "method": methods, "datastore": set()}


def _ds_item(x: dict[str, Any]) -> tuple:
    """Datastore edge as (type, service, datastore). Accepts the A1 schema
    {type, src, dst} and the annotation-template schema {relation, service, datastore}."""
    return (x.get("type") or x.get("relation"), x.get("src") or x.get("service"),
            x.get("dst") or x.get("datastore"))


def manual_reference(ref: dict[str, Any]) -> dict[str, set[tuple]]:
    methods = {(c["src"], c["dst"], c["method"]) for c in ref.get("calls") or []}
    pairs = {(s, d) for s, d, _ in methods} | {(x["src"], x["dst"]) for x in ref.get("dependencies") or []}
    ds = {d for d in (_ds_item(x) for x in ref.get("datastores") or []) if d[0] in DS_TYPES}
    return {"service_pair": pairs, "method": methods, "datastore": ds}


def build_reference(ref: dict[str, Any], observed_all: dict[str, Any] | None) -> dict[str, Any]:
    manual = manual_reference(ref)
    if observed_all is None:  # no trace part: the manual annotation is the reference
        empty: dict[str, set] = {lvl: set() for lvl in LEVELS}
        return {"manual": manual, "traces": empty, "final": {lvl: set(manual[lvl]) for lvl in LEVELS},
                "disagreements": {lvl: [] for lvl in LEVELS}, "missing_adjudication": [],
                "stale_adjudication": [{"level": a["level"], "edge": a["edge"]} for a in ref.get("adjudication", [])]}
    traces = trace_reference(observed_all)
    adj = {(a["level"], tuple(a["edge"])): a for a in ref.get("adjudication", [])}
    final, disagreements, missing = {}, {}, []
    for lvl in LEVELS:
        union = manual[lvl] | traces[lvl]
        dis = sorted(manual[lvl] ^ traces[lvl])
        disagreements[lvl] = []
        for e in dis:
            a = adj.get((lvl, tuple(e)))
            disagreements[lvl].append({
                "edge": list(e), "manual": e in manual[lvl], "traces": e in traces[lvl],
                "decision": a["decision"] if a else None, "rationale": a.get("rationale") if a else None})
            if a is None:
                missing.append({"level": lvl, "edge": list(e)})
        excluded = {e for e in dis if (a := adj.get((lvl, tuple(e)))) and a["decision"] == "exclude"}
        final[lvl] = union - excluded
    stale = [{"level": k[0], "edge": list(k[1])} for k in adj
             if k[0] in LEVELS and tuple(k[1]) not in (manual[k[0]] ^ traces[k[0]])]
    return {"manual": manual, "traces": traces, "final": final, "disagreements": disagreements,
            "missing_adjudication": missing, "stale_adjudication": stale}


# --- metrics -------------------------------------------------------------------
def prf(pred: set, ref: set) -> dict[str, Any]:
    tp = len(pred & ref)
    p = tp / len(pred) if pred else None
    r = tp / len(ref) if ref else None
    f = (2 * p * r / (p + r)) if p is not None and r is not None and (p + r) > 0 else (0.0 if p is not None and r is not None else None)
    return {"n_kg": len(pred), "n_ref": len(ref), "tp": tp, "fp": len(pred - ref), "fn": len(ref - pred),
            "precision": p, "recall": r, "f1": f,
            "fp_items": [list(x) for x in sorted(pred - ref)], "fn_items": [list(x) for x in sorted(ref - pred)]}


def cohen_kappa(a: set, b: set, universe: set) -> dict[str, Any]:
    n = len(universe)
    if n == 0:
        return {"kappa": None, "n": 0}
    both = len(a & b & universe)
    only_a = len((a - b) & universe)
    only_b = len((b - a) & universe)
    neither = n - both - only_a - only_b
    po = (both + neither) / n
    pa, pb = len(a & universe) / n, len(b & universe) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    k = (po - pe) / (1 - pe) if pe < 1 else None
    return {"kappa": k, "n": n, "both": both, "only_manual": only_a, "only_traces": only_b,
            "neither": neither, "observed_agreement": po}


def candidate_universe(profile: Profile, contract: dict[str, list[str]]) -> dict[str, set[tuple]]:
    svcs = [s["name"] for s in profile.services]
    pairs = {(a, b) for a, b in product(svcs, svcs) if a != b}
    by_proto = profile.by_contract_unit()
    methods = {(a, by_proto[p], m) for a in svcs for p, ms in contract.items() if p in by_proto
               for m in ms if a != by_proto[p]}
    return {"service_pair": pairs, "method": methods}


DS_TYPES = ("USES_DB",)  # OWNS_DB dropped 2026-12-10; annotated OWNS_DB items are ignored


def annotation_universe(profile: Profile, contract: dict[str, list[str]]) -> dict[str, set[tuple]]:
    """candidate_universe plus a datastore level: every (type, service, datastore)."""
    u = candidate_universe(profile, contract)
    u["datastore"] = {(t, s["name"], d["name"]) for t in DS_TYPES for s in profile.services
                      for d in profile.datastores}
    return u


# --- inter-annotator agreement (FR9.1) --------------------------------------------
def discover_annotations(ref_path: Path, explicit: list[Path] | None = None) -> list[Path]:
    """Annotation files to compare. Default: the main reference plus every
    `<stem>*.yaml` next to it that has `annotator` and `calls` keys and is not a
    TEMPLATE, so a new file (e.g. ob_human.yaml) is picked up with no code change."""
    if explicit:
        return [Path(p) for p in explicit]
    found = [ref_path]
    for p in sorted(ref_path.parent.glob(f"{ref_path.stem}*.yaml")):
        if p.resolve() == ref_path.resolve() or "TEMPLATE" in p.name.upper():
            continue
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and "calls" in doc and "annotator" in doc:
            found.append(p)
    return found


def annotator_label(doc: dict[str, Any], path: Path, taken: set[str]) -> str:
    raw = str(doc.get("annotator") or "").split()
    label = raw[0] if raw else path.stem
    while label in taken:
        label = f"{label}:{path.stem}"
    return label


def default_annotator_adjudication(ref_path: Path) -> Path:
    return ref_path.parent / f"{ref_path.stem}_annotator_adjudication.yaml"


def inter_annotator(profile: Profile, contract: dict[str, list[str]], var: dict[str, dict[str, set[tuple]]],
                    paths: list[Path], adjudication_path: Path | None = None) -> dict[str, Any]:
    """Pairwise Cohen's kappa per level, item-level disagreements (with their
    adjudication, if any), and P/R/F1 of the KG against each annotator alone."""
    universe = annotation_universe(profile, contract)
    anns: list[dict[str, Any]] = []
    taken: set[str] = set()
    for p in paths:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        lab = annotator_label(doc, p, taken)
        taken.add(lab)
        anns.append({"label": lab, "path": p.as_posix(), "annotator": doc.get("annotator"),
                     "annotated_on": str(doc.get("annotated_on") or ""), "sets": manual_reference(doc)})
    # items annotated outside the candidate universe still count (they are real disagreements)
    out_of_universe = {lvl: sorted({e for a in anns for e in a["sets"][lvl]} - universe[lvl]) for lvl in LEVELS}
    full = {lvl: universe[lvl] | set(out_of_universe[lvl]) for lvl in LEVELS}

    adj_doc: dict[str, Any] = {}
    if adjudication_path is not None and adjudication_path.exists():
        adj_doc = yaml.safe_load(adjudication_path.read_text(encoding="utf-8")) or {}
    adj = {(a["level"], tuple(a["edge"])): a for a in adj_doc.get("adjudication") or []}

    pairs_out, all_dis = [], set()
    for i in range(len(anns)):
        for j in range(i + 1, len(anns)):
            a, b = anns[i], anns[j]
            levels = {}
            for lvl in LEVELS:
                k = cohen_kappa(a["sets"][lvl], b["sets"][lvl], full[lvl])
                dis = []
                for e in sorted(a["sets"][lvl] ^ b["sets"][lvl]):
                    all_dis.add((lvl, e))
                    d = adj.get((lvl, e))
                    in_a = e in a["sets"][lvl]
                    dis.append({"edge": list(e), "present_in": a["label"] if in_a else b["label"],
                                "absent_in": b["label"] if in_a else a["label"],
                                "decision": d["decision"] if d else None,
                                "rationale": d.get("rationale") if d else None})
                levels[lvl] = {"kappa": k["kappa"], "n": k["n"], "both": k["both"],
                               "only_a": k["only_manual"], "only_b": k["only_traces"],
                               "neither": k["neither"], "observed_agreement": k["observed_agreement"],
                               "disagreements": dis}
            pairs_out.append({"a": a["label"], "b": b["label"], "levels": levels})

    prf_by = {a["label"]: {v: {lvl: prf(var[v][lvl], a["sets"][lvl]) for lvl in LEVELS}
                           for v in ("fused", "fused_without_S4")} for a in anns}
    missing = [{"level": lv, "edge": list(e)} for lv, e in sorted(all_dis) if (lv, e) not in adj]
    stale = [{"level": k[0], "edge": list(k[1])} for k in adj if k not in all_dis]
    return {
        "annotators": [{"label": a["label"], "path": a["path"], "annotator": a["annotator"],
                        "annotated_on": a["annotated_on"],
                        "sizes": {lvl: len(a["sets"][lvl]) for lvl in LEVELS}} for a in anns],
        "universe_sizes": {lvl: len(full[lvl]) for lvl in LEVELS},
        "universe_note": "service_pair and method: the candidate universe of the source kappa; datastore: "
                         "every (USES_DB, service, datastore) of the profile; plus any annotated item "
                         "outside it",
        "out_of_universe": {lvl: [list(e) for e in v] for lvl, v in out_of_universe.items()},
        "pairs": pairs_out,
        "prf_vs_annotator": prf_by,
        "adjudication_path": adjudication_path.as_posix() if adjudication_path else None,
        "adjudication": adj_doc.get("adjudication") or [],
        "notes": adj_doc.get("notes") or [],
        "missing_adjudication": missing,
        "stale_adjudication": stale,
    }


def apply_annotator_adjudication(ref: dict[str, Any], path: Path | None) -> list[dict[str, Any]]:
    """Inter-annotator adjudication corrects the reference: an item adjudicated `exclude`
    leaves `final`, one adjudicated `include` enters it. The annotation files are never
    edited; the corrections are listed in the report."""
    if path is None or not path.exists():
        return []
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    applied = []
    for a in doc.get("adjudication") or []:
        lvl, e = a["level"], tuple(a["edge"])
        if lvl not in LEVELS:
            continue
        present = e in ref["final"][lvl]
        if a["decision"] == "exclude" and present:
            ref["final"][lvl].discard(e)
        elif a["decision"] == "include" and not present:
            ref["final"][lvl].add(e)
        else:
            continue
        applied.append({"level": lvl, "edge": list(e), "decision": a["decision"],
                        "corrects": a.get("corrects"), "rationale": a.get("rationale")})
    return applied


def datastore_by_relation(pred: set, ref: set) -> dict[str, Any]:
    rels = sorted({e[0] for e in pred | ref})
    return {r: prf({e for e in pred if e[0] == r}, {e for e in ref if e[0] == r}) for r in rels}


def variants(profile: Profile, cand_doc: dict[str, Any]) -> dict[str, dict[str, set[tuple]]]:
    cands = candidates_from_json(cand_doc)
    out = {}
    for s in ("S1", "S2", "S3", "S4", "S5"):
        others = [x for x in SOURCE_NAMES if x != s]
        out[s] = fusion.projections(fusion.fuse(cands, profile, exclude=others)["edges"])
    out["fused"] = fusion.projections(fusion.fuse(cands, profile)["edges"])
    out["fused_without_S4"] = fusion.projections(fusion.fuse(cands, profile, exclude=["S4"])["edges"])
    return out


# --- drift (FR9.3) -------------------------------------------------------------
def drift(profile: Profile, cand_doc: dict[str, Any], observed: dict[str, Any]) -> dict[str, Any]:
    cands = candidates_from_json(cand_doc)
    declared = fusion.projections(fusion.fuse(cands, profile, exclude=["S4", "S5"])["edges"])
    obs = trace_reference(observed)
    emitters = {e["src"] for e in observed["client"]} | {e["src"] for e in observed["parent_child"]} \
        | {e["dst"] for e in observed["parent_child"]}
    half = {(e["src"], e["dst"]) for e in observed["client"]} - {(e["src"], e["dst"]) for e in observed["parent_child"]}
    datastores = {d["name"] for d in profile.datastores}

    def why_unobserved(lvl, e):
        if lvl == "datastore":
            return "datastore access emits no spans (invisible)"
        s, d = e[0], e[1]
        if s not in emitters:
            return "caller emits no spans (not instrumented)"
        if lvl == "method" and (s, d) in obs["service_pair"]:
            return "pair observed, method never exercised by the RCAEval workload"
        return "not observed"

    out: dict[str, Any] = {"observed_split": observed["split"], "observed_cases": observed["n_cases"],
                           "span_emitting_services": sorted(emitters),
                           "half_traced_pairs": [list(x) for x in sorted(half)]}
    for lvl in LEVELS:
        dn = sorted(declared[lvl] - obs[lvl])
        on = sorted(obs[lvl] - declared[lvl])
        out[lvl] = {
            "declared": len(declared[lvl]), "observed": len(obs[lvl]),
            "declared_not_observed": [{"edge": list(e), "explanation": why_unobserved(lvl, e)} for e in dn],
            "observed_not_declared": [{"edge": list(e)} for e in on],
        }
    return out


# --- deployment conformance and source-pin checks --------------------------------
_POD = re.compile(r"^(?P<wl>.+)-[a-z0-9]{6,10}-[a-z0-9]{5}$")  # pod-template-hash is 6-10 chars


def deployment_conformance(data_root: Path, profile: Profile, workloads: list[str]) -> dict[str, Any]:
    from agent_v2.kg.sources.s4_traces import iter_case_dirs
    root = data_root / profile.raw["rcaeval"]["dataset_dir"]
    seen: list[frozenset] = []
    for case in iter_case_dirs(root, require_traces=False):
        pods = set()
        for f in sorted(case.glob("pod-node-*.csv")):
            for line in f.read_text(encoding="utf-8").splitlines()[1:]:
                pod = line.split(",", 1)[0].strip()
                m = _POD.match(pod)
                if pod:
                    pods.add(m.group("wl") if m else pod)
        seen.append(frozenset(pods))
    union = set().union(*seen) if seen else set()
    out = {"n_cases": len(seen), "distinct_pod_sets": len(set(seen)),
           "rcaeval_workloads": sorted(union), "manifest_workloads": sorted(workloads),
           "only_rcaeval": sorted(union - set(workloads)), "only_manifests": sorted(set(workloads) - union),
           "match": union == set(workloads)}
    # Workloads RCAEval added on its own (Sock Shop: its load generator), declared with a
    # reason in the profile; reported separately, the strict `match` is unchanged.
    extra = {x["k8s"]: x["reason"] for x in profile.raw.get("deployment_extra_workloads") or []}
    if extra:
        out["declared_extra_workloads"] = extra
        out["match_with_declared_extras"] = union == set(workloads) | set(extra)
    return out


# --- driver -----------------------------------------------------------------------
def _ser(x):
    if isinstance(x, set):
        return [list(e) for e in sorted(x)]
    raise TypeError(type(x))


def validate(profile: Profile, kg_dir: Path, ref_path: Path, observed_all_path: Path | None,
             data_root: Path | None = None, cypher_assertions: Path | None = None,
             annotators: list[Path] | None = None, annotator_adjudication: Path | None = None) -> dict[str, Any]:
    cand_doc = json.loads((kg_dir / "candidates.json").read_text(encoding="utf-8"))
    observed_all = json.loads(observed_all_path.read_text(encoding="utf-8")) if observed_all_path else None
    s4_in = cand_doc.get("s4_input")
    observed_dev = json.loads(Path(s4_in["path"]).read_text(encoding="utf-8")) \
        if s4_in and Path(s4_in["path"]).exists() else None
    ref_raw = yaml.safe_load(ref_path.read_text(encoding="utf-8"))
    ref = build_reference(ref_raw, observed_all)
    ann_adj_path = annotator_adjudication or default_annotator_adjudication(ref_path)
    adj_applied = apply_annotator_adjudication(ref, ann_adj_path)
    kg = kg_document(profile, cand_doc)
    kg_no_s4 = kg_document(profile, cand_doc, exclude=["S4"])

    var = variants(profile, cand_doc)
    results: dict[str, Any] = {}
    for name, proj in var.items():
        results[name] = {lvl: prf(proj[lvl], ref["final"][lvl]) for lvl in LEVELS}
    parts = ("manual", "traces") if observed_all is not None else ("manual",)
    secondary = {
        f"{name}_vs_{part}": {lvl: prf(var[name][lvl], ref[part][lvl]) for lvl in LEVELS}
        for name in ("fused", "fused_without_S4") for part in parts
    }
    universe = candidate_universe(profile, cand_doc["s3"]["contract"])
    kappa = None
    pin = None
    if observed_all is not None:
        kappa = {lvl: cohen_kappa(ref["manual"][lvl], ref["traces"][lvl], universe[lvl]) for lvl in universe}
        pin = {
            "observed_methods_all_cases": len(ref["traces"]["method"]),
            "observed_methods_not_in_code": [list(e) for e in sorted(ref["traces"]["method"] - var["S2"]["method"])],
        }
        pin["all_observed_calls_are_code_call_sites"] = not pin["observed_methods_not_in_code"]

    out = {
        "system": profile.system,
        "profile": profile.path.as_posix(), "profile_sha256": profile.sha256(),
        "source": cand_doc["source"], "tooling": cand_doc["tooling"],
        "kg": {"n_nodes": kg["n_nodes"], "n_edges": kg["n_edges"], "edge_counts": kg["edge_counts"],
               "confidence": _count(kg["edges"], "confidence"), "rules": _count(kg["edges"], "rule"),
               "without_S4": {"n_nodes": kg_no_s4["n_nodes"], "n_edges": kg_no_s4["n_edges"],
                              "edge_counts": kg_no_s4["edge_counts"]}},
        "reference": {
            "path": ref_path.as_posix(), "annotator": ref_raw.get("annotator"),
            "traces_input": {"path": observed_all_path.as_posix(), "split": observed_all["split"],
                             "n_cases": observed_all["n_cases"],
                             "client_distinct_edge_sets": observed_all["client_distinct_edge_sets"],
                             "parent_child_distinct_edge_sets": observed_all["parent_child_distinct_edge_sets"],
                             "datastore_ops_total": observed_all["datastore_ops_total"],
                             "unmapped_services": observed_all["unmapped_services"]} if observed_all else None,
            "sizes": {part: {lvl: len(ref[part][lvl]) for lvl in LEVELS} for part in ("manual", "traces", "final")},
            "final": {lvl: _ser(ref["final"][lvl]) for lvl in LEVELS},
            "disagreements": ref["disagreements"],
            "missing_adjudication": ref["missing_adjudication"],
            "stale_adjudication": ref["stale_adjudication"],
            "annotator_adjudication_applied": adj_applied,
            "kappa_manual_vs_traces": kappa,
            "kappa_note": "agreement between the two reference SOURCES over all candidate items; "
                          "not inter-annotator agreement (single annotator)",
        },
        "prf": results,
        "prf_secondary": secondary,
        "prf_datastore_by_relation": {v: datastore_by_relation(var[v]["datastore"], ref["final"]["datastore"])
                                      for v in ("fused", "fused_without_S4")},
        "constraints": run_python_checks(kg),
        "drift": drift(profile, cand_doc, observed_dev or observed_all) if (observed_dev or observed_all) else None,
        "source_pin": pin,
        "s2_dropped": cand_doc["s2"]["dropped"],
        "s2_unresolved": cand_doc["s2"]["unresolved"],
        "deployment_notes": profile.raw.get("deployment_notes", []),
    }
    out["constraints"].append({
        "id": "K11", "description": "every manual-vs-trace disagreement is adjudicated"
                                  + ("" if observed_all is not None else " (no trace part: vacuous)"),
        "passed": not ref["missing_adjudication"], "violations": ref["missing_adjudication"]})
    if data_root is not None:
        out["deployment_conformance"] = deployment_conformance(data_root, profile, cand_doc["s1"]["workloads"])
    if cypher_assertions is not None and cypher_assertions.exists():
        out["memgraph"] = json.loads(cypher_assertions.read_text(encoding="utf-8"))
    out["inter_annotator"] = inter_annotator(
        profile, cand_doc["s3"]["contract"], var, discover_annotations(ref_path, annotators),
        ann_adj_path)
    return out


def sweep_bound(kg: dict[str, Any], sweep: dict[str, Any]) -> dict[str, Any]:
    """KG service pairs and datastore edges vs the plain-text host-name sweep
    (agent_v2/kg/audit/text_sweep.py), an extractor-independent recall bound: a KG pair
    the sweep does not find names no host in the caller's code or config; a sweep pair
    the KG lacks is either noise (a workload name used as an ordinary word, a shared
    library package) or a missed edge, to be decided by a person."""
    names = {n["name"]: n.get("k8s_name") for n in kg["nodes"]}
    kg_pairs = {(names[e["src"]], names[e["dst"]]) for e in kg["edges"]
                if e["type"] in ("CALLS", "DEPENDS_ON", "USES_DB")}
    sw = {(p["src"], p["dst"]): p for p in sweep["pairs"]}
    active = {k for k, p in sw.items() if p["active_hits"]}
    return {"rule": sweep["rule"], "files_scanned": sweep["files_scanned"],
            "kg_pairs": len(kg_pairs), "kg_pairs_in_sweep": len(kg_pairs & active),
            "kg_pairs_not_in_sweep": [list(x) for x in sorted(kg_pairs - active)],
            "sweep_pairs_not_in_kg": [{"src": a, "dst": b, "active_hits": sw[(a, b)]["active_hits"],
                                       "url_hits": sw[(a, b)]["url_hits"], "refs": sw[(a, b)]["refs"]}
                                      for a, b in sorted(active - kg_pairs)]}


def structural(profile: Profile, kg_dir: Path, data_root: Path | None = None,
               cypher_assertions: Path | None = None, text_sweep: Path | None = None) -> dict[str, Any]:
    """Checks that need no reference annotation (RE2-SS before the author's annotation,
    spec 008 RCE-040): KG counts with and without S5, edge sets per source through the
    same fusion rules, constraints K1-K10, deployment conformance, S1/S2/S3 logs and the
    Cypher assertions of the loaded graph. No P/R/F1: that needs the reference."""
    cand_doc = json.loads((kg_dir / "candidates.json").read_text(encoding="utf-8"))
    kg = kg_document(profile, cand_doc)
    kg_no_s5 = kg_document(profile, cand_doc, exclude=["S5"])
    var = variants(profile, cand_doc)
    var["fused_without_S5"] = fusion.projections(fusion.fuse(candidates_from_json(cand_doc), profile,
                                                             exclude=["S5"])["edges"])
    universe = annotation_universe(profile, cand_doc["s3"]["contract"])
    out = {
        "system": profile.system, "mode": "structural (no reference yet)",
        "profile": profile.path.as_posix(), "profile_sha256": profile.sha256(),
        "source": cand_doc["source"], "tooling": cand_doc["tooling"],
        "kg": {"n_nodes": kg["n_nodes"], "n_edges": kg["n_edges"], "edge_counts": kg["edge_counts"],
               "confidence": _count(kg["edges"], "confidence"), "rules": _count(kg["edges"], "rule"),
               "without_S5": {"n_nodes": kg_no_s5["n_nodes"], "n_edges": kg_no_s5["n_edges"],
                              "edge_counts": kg_no_s5["edge_counts"]}},
        "edge_sets": {name: {lvl: sorted(list(e) for e in proj[lvl]) for lvl in LEVELS}
                      for name, proj in var.items()},
        "edge_set_sizes": {name: {lvl: len(proj[lvl]) for lvl in LEVELS} for name, proj in var.items()},
        "annotation_universe_sizes": {lvl: len(universe[lvl]) for lvl in LEVELS},
        "constraints": run_python_checks(kg),
        "s1_unresolved": cand_doc["s1"]["unresolved_env"],
        "s2_dropped": cand_doc["s2"]["dropped"],
        "s2_unresolved": cand_doc["s2"]["unresolved"],
        "s3_unresolved": cand_doc["s3"].get("unresolved_mappings", []),
        "curated": [{"type": e["type"], "src": e["src"], "dst": e["dst"], "method": e["method"],
                     "ref": x["ref"], "detail": x["detail"]}
                    for e in kg["edges"] for x in e["evidence"] if x["source"] == "S5"],
        "deployment_notes": profile.raw.get("deployment_notes", []),
    }
    if data_root is not None:
        out["deployment_conformance"] = deployment_conformance(data_root, profile, cand_doc["s1"]["workloads"])
    if cypher_assertions is not None and cypher_assertions.exists():
        out["memgraph"] = json.loads(cypher_assertions.read_text(encoding="utf-8"))
    if text_sweep is not None:
        out["text_sweep"] = sweep_bound(kg, json.loads(text_sweep.read_text(encoding="utf-8")))
    return out


def _count(edges, key):
    c: dict[str, int] = {}
    for e in edges:
        c[e[key]] = c.get(e[key], 0) + 1
    return dict(sorted(c.items()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate a v2 KG against its reference (spec 007 FR9)")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--kg-dir", required=True)
    ap.add_argument("--reference", default=None,
                    help="reference annotation; without it only the structural checks run "
                         "(no P/R/F1; RE2-SS until the author's annotation exists)")
    ap.add_argument("--observed-all", default=None,
                    help="S4 aggregate over all cases (trace part of the reference); omit when the system "
                         "has no trace source (the manual annotation is then the whole reference)")
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--cypher-assertions", default=None)
    ap.add_argument("--annotators", nargs="*", default=None,
                    help="annotation files for inter-annotator agreement; default: the reference plus every "
                         "<stem>*.yaml next to it with annotator+calls keys (TEMPLATE files skipped)")
    ap.add_argument("--annotator-adjudication", default=None,
                    help="adjudication of inter-annotator disagreements; default <stem>_annotator_adjudication.yaml")
    ap.add_argument("--text-sweep", default=None,
                    help="structural mode only: text sweep JSON (audit/text_sweep.py) as a recall bound")
    ap.add_argument("--out", required=True, help="output path without extension (.json and .md)")
    a = ap.parse_args(argv)

    from agent_v2.kg.validator.report import render_markdown, render_structural

    prof = load_profile(a.profile)
    if a.reference is None:
        if a.observed_all or a.annotators or a.annotator_adjudication:
            ap.error("--observed-all/--annotators/--annotator-adjudication need --reference")
        res = structural(prof, Path(a.kg_dir), Path(a.data_root) if a.data_root else None,
                         Path(a.cypher_assertions) if a.cypher_assertions else None,
                         Path(a.text_sweep) if a.text_sweep else None)
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_suffix(".json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
        out.with_suffix(".md").write_text(render_structural(res), encoding="utf-8")
        failed = [c["id"] for c in res["constraints"] if not c["passed"]]
        print(f"[validate] structural only (no reference): KG {res['kg']['n_nodes']} nodes / "
              f"{res['kg']['n_edges']} edges; constraints failed: {failed or 'none'}", file=sys.stderr)
        return 0 if not failed else 1
    res = validate(prof, Path(a.kg_dir), Path(a.reference), Path(a.observed_all) if a.observed_all else None,
                   Path(a.data_root) if a.data_root else None,
                   Path(a.cypher_assertions) if a.cypher_assertions else None,
                   [Path(x) for x in a.annotators] if a.annotators else None,
                   Path(a.annotator_adjudication) if a.annotator_adjudication else None)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(render_markdown(res), encoding="utf-8")
    f = res["prf"]["fused"]
    print("[validate] fused F1 pair/method/datastore: "
          + " / ".join(f"{f[l]['f1']:.3f}" if f[l]["f1"] is not None else "n/a" for l in LEVELS), file=sys.stderr)
    for pr in res["inter_annotator"]["pairs"]:
        print(f"[validate] kappa {pr['a']} vs {pr['b']} pair/method/datastore: "
              + " / ".join(f"{pr['levels'][l]['kappa']:.3f}" if pr["levels"][l]["kappa"] is not None else "n/a"
                           for l in LEVELS), file=sys.stderr)
    failed = [c["id"] for c in res["constraints"] if not c["passed"]]
    print(f"[validate] constraints failed: {failed or 'none'}", file=sys.stderr)
    return 0 if not failed else 1
