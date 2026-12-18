"""S4 observed source: call topology from the NORMAL window of RCAEval traces.

Two derivations (experiments/v2/rcaeval_data_notes.md section 5):

- client spans ("method B"): caller = span serviceName, callee and method parsed
  from a client operation name (`hipstershop.<Service>/<Method>`). Recovers
  callees that emit no spans (half-traced edges).
- parent -> child ("method A"): a span whose parent belongs to another service.
  Needs both ends instrumented.

Only spans with startTimeMillis < inject_time * 1000 are read, so nothing
after the fault injection (where the label lives) reaches the KG. The output
is an aggregate over cases with no case directory names in it: label leakage
through the KG is impossible by construction (the KG is identical for every
case).

Data is untrusted: this module only parses CSV text; run it with `python -I`.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from agent_v2.kg.model import Candidate, Evidence, Profile

USECOLS = ["traceID", "spanID", "parentSpanID", "serviceName", "operationName", "startTimeMillis"]


def iter_case_dirs(dataset_root: Path, reps: Iterable[int] | None = None,
                   require_traces: bool = True) -> list[Path]:
    """`<root>/<service>_<fault>/<rep>/` with a numeric rep and an inject_time.txt
    (and a traces.csv unless `require_traces` is False: RE2-SS has none).

    Non-case content (multi-source-data, zips, .DS_Store) is skipped.
    """
    wanted = {str(r) for r in reps} if reps is not None else None
    out = []
    for case in sorted(p for p in dataset_root.iterdir() if p.is_dir()):
        for rep in sorted(p for p in case.iterdir() if p.is_dir() and p.name.isdigit()):
            if wanted is not None and rep.name not in wanted:
                continue
            if (rep / "inject_time.txt").exists() and (not require_traces or (rep / "traces.csv").exists()):
                out.append(rep)
    return out


def read_inject_time(case_dir: Path) -> int:
    return int(float((case_dir / "inject_time.txt").read_text(encoding="utf-8").strip()))


def observe_case(traces_csv: Path, inject_time: int, profile: Profile) -> dict[str, Any]:
    """Edges observed in one case's normal window. Keys are KG node names."""
    import pandas as pd  # local import: tests of the aggregation do not need pandas

    tr = profile.raw["trace"]
    client_re = re.compile(tr["client_op_regex"])
    server_re = re.compile(tr["server_op_regex"])
    noise_re = re.compile(tr["noise_op_regex"])
    ds_re = re.compile(tr["datastore_op_regex"]) if tr.get("datastore_op_regex") else None
    by_trace = profile.by_trace_name()
    by_proto = profile.by_proto_service()

    csv.field_size_limit(1 << 30)
    df = pd.read_csv(traces_csv, usecols=USECOLS, dtype=str, keep_default_na=False, engine="c")
    t = pd.to_numeric(df["startTimeMillis"], errors="coerce")
    df = df[t < inject_time * 1000]
    df = df[~df["operationName"].str.contains(noise_re, regex=True)]

    unmapped = Counter(s for s in df["serviceName"].unique() if s not in by_trace)
    datastore_ops = int(df["operationName"].str.contains(ds_re, regex=True).sum()) if ds_re else 0

    client: Counter = Counter()
    ops = df.groupby(["serviceName", "operationName"]).size()
    for (svc, op), n in ops.items():
        m = client_re.match(op)
        if not m or svc not in by_trace:
            continue
        caller, callee = by_trace[svc], by_proto.get(m.group("service"))
        if callee is None or callee == caller:
            continue
        client[(caller, callee, m.group("method"))] += int(n)

    parent_child: Counter = Counter()
    left = df[df["parentSpanID"] != ""][["traceID", "parentSpanID", "serviceName", "operationName"]]
    right = df[["traceID", "spanID", "serviceName", "operationName"]].rename(
        columns={"spanID": "parentSpanID", "serviceName": "pService", "operationName": "pOp"})
    j = left.merge(right, on=["traceID", "parentSpanID"], how="inner")
    j = j[j["serviceName"] != j["pService"]]
    for (psvc, csvc, cop, pop), n in j.groupby(["pService", "serviceName", "operationName", "pOp"]).size().items():
        if psvc not in by_trace or csvc not in by_trace:
            continue
        caller, callee = by_trace[psvc], by_trace[csvc]
        method = ""
        # Method from the callee's server span, else from the caller's client
        # span; only if the operation names the gRPC service the callee implements.
        for m in (server_re.match(cop), client_re.match(pop)):
            if m and by_proto.get(m.group("service")) == callee:
                method = m.group("method")
                break
        parent_child[(caller, callee, method)] += int(n)

    return {
        "spans_normal": int(len(df)),
        "client": {"|".join(k): v for k, v in sorted(client.items())},
        "parent_child": {"|".join(k): v for k, v in sorted(parent_child.items())},
        "unmapped_services": sorted(unmapped),
        "datastore_ops": datastore_ops,
    }


def _cache_name(case_dir: Path, dataset_root: Path) -> str:
    # Opaque file name: the case directory name encodes the label.
    rel = case_dir.relative_to(dataset_root).as_posix()
    return hashlib.sha256(rel.encode()).hexdigest()[:16] + ".json"


def scan(dataset_root: Path, profile: Profile, reps: Iterable[int] | None,
         cache_dir: Path | None = None, log=print) -> dict[str, Any]:
    """Aggregate normal-window observations over the selected cases."""
    cases = iter_case_dirs(dataset_root, reps)
    per_case: list[dict[str, Any]] = []
    for i, case in enumerate(cases, 1):
        cached = cache_dir / _cache_name(case, dataset_root) if cache_dir else None
        if cached is not None and cached.exists():
            obs = json.loads(cached.read_text(encoding="utf-8"))
        else:
            obs = observe_case(case / "traces.csv", read_inject_time(case), profile)
            if cached is not None:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_text(json.dumps(obs), encoding="utf-8")
        per_case.append(obs)
        log(f"[s4] {i}/{len(cases)} cases scanned")
    return aggregate(per_case)


def aggregate(per_case: list[dict[str, Any]]) -> dict[str, Any]:
    """Union over cases, with the number of cases in which each edge appears."""
    out: dict[str, Any] = {"n_cases": len(per_case)}
    for view in ("client", "parent_child"):
        seen: Counter = Counter()
        spans: Counter = Counter()
        for obs in per_case:
            for k, n in obs[view].items():
                seen[k] += 1
                spans[k] += n
        out[view] = [
            {"src": k.split("|")[0], "dst": k.split("|")[1], "method": k.split("|")[2] or None,
             "cases_observed": seen[k], "spans": spans[k]}
            for k in sorted(seen)
        ]
        distinct = {tuple(sorted(obs[view])) for obs in per_case}
        out[f"{view}_distinct_edge_sets"] = len(distinct)
    out["unmapped_services"] = sorted({s for obs in per_case for s in obs["unmapped_services"]})
    out["datastore_ops_total"] = sum(obs["datastore_ops"] for obs in per_case)
    out["spans_normal_total"] = sum(obs["spans_normal"] for obs in per_case)
    return out


def candidates(observed: dict[str, Any], channel: str) -> list[Candidate]:
    """S4 candidates from an aggregate produced by `scan` (CALLS, method level)."""
    out: list[Candidate] = []
    n = observed["n_cases"]
    for view, kind in (("client", "client_span"), ("parent_child", "parent_child")):
        for e in observed[view]:
            ev = Evidence("S4", kind, channel,
                          f"seen in {e['cases_observed']}/{n} normal windows, {e['spans']} spans")
            if e["method"]:
                out.append(Candidate("CALLS", e["src"], e["dst"], e["method"], ev))
            else:
                out.append(Candidate("DEPENDS_ON", e["src"], e["dst"], None, ev))
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from agent_v2.kg.model import load_profile

    ap = argparse.ArgumentParser(description="S4: normal-window trace topology (aggregate, label-free)")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--data-root", required=True, help="directory holding <dataset_dir>/ (RCAEval full)")
    ap.add_argument("--split", choices=["dev", "all"], required=True,
                    help="dev = profile rcaeval.dev_reps only (KG source); all = every case (reference)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache-dir", default=None, help="per-case cache (opaque names), outside the repo")
    a = ap.parse_args(argv)
    prof = load_profile(a.profile)
    root = Path(a.data_root) / prof.raw["rcaeval"]["dataset_dir"]
    reps = prof.raw["rcaeval"]["dev_reps"] if a.split == "dev" else None
    agg = scan(root, prof, reps, Path(a.cache_dir) if a.cache_dir else None,
               log=lambda m: print(m, file=sys.stderr, flush=True))
    agg = {"system": prof.system, "split": a.split, "window": "normal (start < inject_time)",
           "profile_sha256": prof.sha256(), **agg}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(agg, indent=2) + "\n", encoding="utf-8")
    print(f"[s4] wrote {a.out}", file=sys.stderr)
    return 0
