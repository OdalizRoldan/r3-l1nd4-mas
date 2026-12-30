"""Labelled retrieval check for the RAG embedder choice (spec 007 FR12, plan §5, RDS-042).

Query set
---------
Each query is one knowledge-tool call (tool + canonical arguments) turned into text with the
``rag`` backend's own template (``build_query``), so the check measures exactly what the
agent's tool calls will retrieve.

Candidates per system, from the KG export ``experiments/v2/kg/<sys>/kg.json`` (the fused KG,
whose OB and TT validation against the reference is in ``experiments/v2/kg_validation/``):

- ``get_dependencies(s)``: every service with an outgoing CALLS / DEPENDS_ON / USES_DB edge;
- ``get_dependents(e)``: every entity with an incoming such edge;
- ``get_datastores(s)``: every service with a USES_DB edge;
- ``describe_service(s)``: every service with an EXPOSES edge;
- ``get_paths(a, b)``: every ordered pair whose shortest dependency path has two hops.

Gold: the KG edges that answer the call (for ``get_paths``, the edges of every two-hop path
from a to b) and, for each edge, its S1/S2/S3 evidence items (S4 evidence cites traces, not a
file, and S5 is empty for both systems). An evidence item ``path:line`` is covered by every
chunk of that path whose line range contains the line; an item ``path#.../NAME`` (S1 env
vars, no line) by every chunk of that path whose text contains ``NAME``. An item is retrieved
at k when any covering chunk is in the top k.

Selection (fixed before any embedder was run): per system and tool, candidates sorted by
argument, then ``random.Random(f"rds042-{system}-{tool}").sample(candidates, 4)`` (all of
them when fewer than 4). Queries whose gold set is empty are dropped and listed. 2 systems x
5 tools x 4 = 40 queries at most.

Metrics per query, averaged over queries (macro): ``recall@k`` = retrieved gold evidence
items / gold evidence items; ``hit@k`` = 1 if at least one gold item is retrieved. Reported
per system, per tool and overall, for k = 5 and 10. With many gold items (a TT service called
by many others), recall@k is bounded by k / |gold|; the bound is the same for both embedders.

Decision rule (FR12, stated before running): the embedder with the higher overall recall@5
wins; if equal at three decimals, higher overall recall@10; if still equal, the local model
(``nomic-embed-text``), which has no endpoint dependency.

Leakage: the query set is built from the system topology (KG), not from RCAEval cases, so it
touches neither the dev nor the test split.

Usage::

    uv run python -m agent_v2.knowledge.rag.retrieval_eval            # both embedders

RDS-044: retrieval variants (code-aware RAG)
--------------------------------------------
``--variants`` runs the same queries, gold and metrics with the frozen embedder
(``qwen3-embedding-8b``) under the retrieval variants of the ``rag`` backend
(``backends/rag.py``: ``dense_v0`` = RDS-042, ``hybrid_v1`` = R1, ``hybrid_qexp_v4`` = R1+R4)
and writes ``experiments/v2/rag/retrieval_eval_rds044.{json,md}``. The lexical-only
diagnostics ``bm25_v1`` and ``bm25_qexp_v4`` need no embeddings and are never an arm.
Decision rule (preregistration note of 2026-12-22, written before this run): the author
adopted R1+R4 (``hybrid_qexp_v4``) on 2026-12-22; the recall@5/10 per tool of every variant
are descriptive evidence only and no parameter is tuned on them. Per variant the check also
reports the characters (and a chars/4 token estimate) of the five returned chunks after the
license filter and the per-call cap. The dense query is the template text in every variant,
so one query vector per query serves all of them; vectors are cached under
``experiments/v2/rag/cache/queries/`` (unversioned) so the check can be re-run offline.

    uv run python -m agent_v2.knowledge.rag.retrieval_eval --variants dense_v0 hybrid_v1 \\
        hybrid_qexp_v4 bm25_v1 bm25_qexp_v4
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from agent_v2.knowledge.backends.rag import build_query
from agent_v2.knowledge.interface import ROOT, EntityNames, load_kg
from agent_v2.knowledge.rag.corpus import Chunk

SYSTEMS = ("OB", "TT")
TOOLS = ("get_dependencies", "get_dependents", "get_paths", "get_datastores", "describe_service")
DEP_EDGES = ("CALLS", "DEPENDS_ON", "USES_DB")
PER_TOOL = 4
KS = (5, 10)
EMBEDDERS = ("nomic-embed-text", "qwen3-embedding-8b")
LOCAL = "nomic-embed-text"
OUT = ROOT / "experiments/v2/rag/retrieval_eval"


@dataclass
class Query:
    system: str
    tool: str
    args: dict
    text: str
    gold: list[str]                       # evidence item refs
    covering: dict[str, list[str]] = field(default_factory=dict)  # ref -> chunk ids


def _edges_answering(kg: dict, names: EntityNames, tool: str, args: dict) -> list[dict]:
    node = names.to_node
    if tool == "get_dependencies":
        return [e for e in kg["edges"] if e["type"] in DEP_EDGES and e["src"] == node[args["service"]]]
    if tool == "get_dependents":
        return [e for e in kg["edges"] if e["type"] in DEP_EDGES and e["dst"] == node[args["service"]]]
    if tool == "get_datastores":
        return [e for e in kg["edges"] if e["type"] == "USES_DB" and e["src"] == node[args["service"]]]
    if tool == "describe_service":
        return [e for e in kg["edges"] if e["type"] == "EXPOSES" and e["src"] == node[args["service"]]]
    if tool == "get_paths":
        a, b = node[args["source"]], node[args["target"]]
        dep = [e for e in kg["edges"] if e["type"] in DEP_EDGES]
        mids = {e["dst"] for e in dep if e["src"] == a} & {e["src"] for e in dep if e["dst"] == b}
        return [e for e in dep if (e["src"] == a and e["dst"] in mids) or (e["dst"] == b and e["src"] in mids)]
    raise ValueError(tool)


def candidates(kg: dict, names: EntityNames, tool: str) -> list[dict]:
    canon = names.to_canonical
    dep = [e for e in kg["edges"] if e["type"] in DEP_EDGES and e["src"] in canon and e["dst"] in canon]
    if tool == "get_dependencies":
        return [{"service": s} for s in sorted({canon[e["src"]] for e in dep})]
    if tool == "get_dependents":
        return [{"service": s} for s in sorted({canon[e["dst"]] for e in dep})]
    if tool == "get_datastores":
        return [{"service": s} for s in sorted({canon[e["src"]] for e in dep if e["type"] == "USES_DB"})]
    if tool == "describe_service":
        return [{"service": s} for s in
                sorted({canon[e["src"]] for e in kg["edges"] if e["type"] == "EXPOSES" and e["src"] in canon})]
    if tool == "get_paths":
        out_n = defaultdict(set)
        for e in dep:
            out_n[e["src"]].add(e["dst"])
        pairs = set()
        for a in out_n:
            for m in out_n[a]:
                for b in out_n.get(m, ()):
                    if b != a and b not in out_n[a]:
                        pairs.add((canon[a], canon[b]))
        return [{"source": a, "target": b} for a, b in sorted(pairs)]
    raise ValueError(tool)


def covering_chunks(ref: str, by_path: dict[str, list[Chunk]]) -> list[str]:
    if "#" in ref:
        path, anchor = ref.split("#", 1)
        token = anchor.rsplit("/", 1)[-1]
        return [c.id for c in by_path.get(path, []) if token in c.text.split("\n", 1)[1]]
    path, _, line = ref.rpartition(":")
    n = int(line)
    return [c.id for c in by_path.get(path, []) if c.start <= n <= c.end]


def build_queries(system: str, chunks: list[Chunk]) -> tuple[list[Query], list[dict]]:
    kg = load_kg(system)
    names = EntityNames.from_kg(kg)
    by_path: dict[str, list[Chunk]] = defaultdict(list)
    for c in chunks:
        by_path[c.path].append(c)
    queries, dropped = [], []
    for tool in TOOLS:
        cands = candidates(kg, names, tool)
        picked = cands if len(cands) <= PER_TOOL else \
            random.Random(f"rds042-{system}-{tool}").sample(cands, PER_TOOL)
        for args in picked:
            refs = sorted({x["ref"] for e in _edges_answering(kg, names, tool, args)
                           for x in e["evidence"] if x["source"] in ("S1", "S2", "S3")})
            cov = {r: covering_chunks(r, by_path) for r in refs}
            gold = [r for r in refs if cov[r]]
            if not gold:
                dropped.append({"system": system, "tool": tool, "args": args,
                                "reason": "no S1-S3 evidence item covered by a corpus chunk"
                                if refs else "answering edges carry only S4 evidence"})
                continue
            queries.append(Query(system, tool, args, build_query(tool, args), gold,
                                 {r: cov[r] for r in gold}))
    return queries, dropped


def score(q: Query, ranked: list[str]) -> dict:
    out = {}
    for k in KS:
        top = set(ranked[:k])
        got = sum(1 for r in q.gold if top & set(q.covering[r]))
        out[f"recall@{k}"] = got / len(q.gold)
        out[f"hit@{k}"] = 1.0 if got else 0.0
    return out


def _mean(rows: list[dict]) -> dict:
    keys = [f"{m}@{k}" for m in ("recall", "hit") for k in KS]
    return {"n": len(rows), **{k: round(sum(r[k] for r in rows) / len(rows), 4) for k in keys}} if rows else {"n": 0}


def aggregate(per_query: list[dict]) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in per_query:
        groups["overall"].append(r)
        groups[f"system:{r['system']}"].append(r)
        groups[f"tool:{r['tool']}"].append(r)
    return {g: _mean(rows) for g, rows in sorted(groups.items())}


def decide(results: dict[str, dict]) -> tuple[str, str]:
    """results: embedder -> aggregate. Returns (winner, reason)."""
    a, b = EMBEDDERS
    for key in ("recall@5", "recall@10"):
        va, vb = round(results[a]["overall"][key], 3), round(results[b]["overall"][key], 3)
        if va != vb:
            w = a if va > vb else b
            return w, f"higher overall {key} ({max(va, vb):.3f} vs {min(va, vb):.3f})"
    return LOCAL, "tie on recall@5 and recall@10; local model preferred"


def evaluate(embedder_ids=EMBEDDERS, load=None, make=None) -> dict:
    if load is None:
        from agent_v2.knowledge.rag.index import load_index as load
    if make is None:
        from agent_v2.knowledge.rag.embedders import make_embedder as make
    out = {"per_query": {}, "aggregate": {}, "queries": [], "dropped": [], "indexes": {}}
    qsets: dict[str, list[Query]] = {}
    for emb_id in embedder_ids:
        emb = make(emb_id)
        rows = []
        for system in SYSTEMS:
            idx = load(system, emb_id)
            if system not in qsets:
                qsets[system], dropped = build_queries(system, idx.chunks)
                out["dropped"] += dropped
                out["queries"] += [asdict(q) for q in qsets[system]]
            out["indexes"][f"{system}/{emb_id}"] = {"chunks_sha256": idx.manifest["chunks_sha256"],
                                                    "vectors_sha256": idx.manifest["vectors_sha256"]}
            for q in qsets[system]:
                ranked = [c.id for c, _ in idx.search(emb.embed_query(q.text), max(KS))]
                rows.append({"system": system, "tool": q.tool, "args": q.args,
                             "n_gold": len(q.gold), "top10": ranked, **score(q, ranked)})
        out["per_query"][emb_id] = rows
        out["aggregate"][emb_id] = aggregate(rows)
    if set(EMBEDDERS) <= set(embedder_ids):
        w, why = decide(out["aggregate"])
        out["winner"], out["decision"] = w, why
    return out


# --- RDS-044 variants ------------------------------------------------------------------

FROZEN_EMBEDDER = "qwen3-embedding-8b"
VARIANT_OUT = ROOT / "experiments/v2/rag/retrieval_eval_rds044"
RDS042_JSON = ROOT / "experiments/v2/rag/retrieval_eval.json"


class CachedQueryEmbedder:
    """Query vectors keyed by sha256 of the query text, persisted per embedder; with
    ``offline=True`` a missing vector raises instead of calling the endpoint."""

    def __init__(self, inner, cache_dir: Path, offline: bool = False,
                 embedder_id: str | None = None):
        import numpy as np
        self.inner, self.offline = inner, offline
        self.id = embedder_id or inner.id
        self.path = cache_dir / f"{self.id}.npz"
        self.vecs: dict = dict(np.load(self.path)) if self.path.is_file() else {}
        self.hits = self.misses = 0

    def embed_query(self, text: str):
        import hashlib
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self.vecs:
            self.hits += 1
            return self.vecs[key]
        if self.offline or self.inner is None:
            raise RuntimeError(f"no cached query vector for {text[:60]!r} (offline mode)")
        self.misses += 1
        v = self.inner.embed_query(text)
        self.vecs[key] = v
        return v

    def save(self) -> None:
        import numpy as np
        if self.misses:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(self.path, **self.vecs)


def _result_size(chunks: list[Chunk], top: list[int], max_chars: int) -> dict:
    from agent_v2.knowledge.backends.rag import cap_lines, strip_license
    texts = [strip_license(chunks[i].text) for i in top]
    lines, _, truncated = cap_lines(texts, [chunks[i].id for i in top], max_chars)
    chars = sum(len(x) for x in lines)
    return {"chars": chars, "approx_tokens": -(-chars // 4), "truncated": truncated}


def _size_mean(rows: list[dict]) -> dict:
    if not rows:
        return {}
    return {"chars_mean": round(sum(r["chars"] for r in rows) / len(rows), 1),
            "chars_max": max(r["chars"] for r in rows),
            "approx_tokens_mean": round(sum(r["approx_tokens"] for r in rows) / len(rows), 1),
            "n_truncated": sum(1 for r in rows if r["truncated"])}


def evaluate_variants(variants, embedder_id: str = FROZEN_EMBEDDER, load=None, make=None,
                      query_cache: Path | None = None, offline: bool = False) -> dict:
    """RDS-044: the RDS-042 queries under each retrieval variant (descriptive)."""
    from agent_v2.knowledge.backends.rag import (DEFAULT_K, MAX_RESULT_CHARS, rank_chunks,
                                                 variant_spec)
    from agent_v2.knowledge.rag.lexical import RRF_K, BM25Index
    if load is None:
        from agent_v2.knowledge.rag.index import load_index as load
    specs = {v: variant_spec(v, diagnostic=True) for v in variants}
    need_dense = any(sp["dense"] for sp in specs.values())
    emb = None
    if need_dense:
        if make is None and not offline:
            from agent_v2.knowledge.rag.embedders import make_embedder as make
        if query_cache is None:
            from agent_v2.knowledge.rag.embedders import default_cache_dir
            query_cache = default_cache_dir() / "queries"
        emb = CachedQueryEmbedder(None if offline else make(embedder_id), query_cache,
                                  offline, embedder_id)
    out = {"embedder": embedder_id, "k": DEFAULT_K, "max_result_chars": MAX_RESULT_CHARS,
           "rrf_k": RRF_K, "variants": {v: specs[v] for v in variants},
           "per_query": {v: [] for v in variants}, "aggregate": {}, "result_size": {},
           "queries": [], "dropped": [], "indexes": {}, "bm25": {}}
    for system in SYSTEMS:
        idx = load(system, embedder_id)
        queries, dropped = build_queries(system, idx.chunks)
        out["dropped"] += dropped
        out["queries"] += [asdict(q) for q in queries]
        out["indexes"][system] = {"chunks_sha256": idx.manifest["chunks_sha256"],
                                  "vectors_sha256": idx.manifest["vectors_sha256"]}
        bm25 = BM25Index.build([c.text for c in idx.chunks])
        out["bm25"][system] = bm25.describe()
        for q in queries:
            qv = emb.embed_query(q.text) if need_dense else None
            for v in variants:
                order = rank_chunks(idx, None, bm25, q.tool, q.args, v, diagnostic=True,
                                    query_vec=qv)
                ranked = [idx.chunks[i].id for i in order[:max(KS)]]
                out["per_query"][v].append({"system": system, "tool": q.tool, "args": q.args,
                                            "n_gold": len(q.gold), "top10": ranked,
                                            **score(q, ranked),
                                            **_result_size(idx.chunks, order[:DEFAULT_K],
                                                           MAX_RESULT_CHARS)})
    for v in variants:
        rows = out["per_query"][v]
        out["aggregate"][v] = aggregate(rows)
        groups: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            groups["overall"].append(r)
            groups[f"system:{r['system']}"].append(r)
            groups[f"tool:{r['tool']}"].append(r)
        out["result_size"][v] = {g: _size_mean(rs) for g, rs in sorted(groups.items())}
    if emb is not None:
        emb.save()
        out["query_vectors"] = {"cache_hits": emb.hits, "endpoint_calls": emb.misses}
    if "dense_v0" in variants and RDS042_JSON.is_file():
        old = json.loads(RDS042_JSON.read_text(encoding="utf-8"))["per_query"].get(embedder_id, [])
        key = lambda r: (r["system"], r["tool"], json.dumps(r["args"], sort_keys=True))
        ref = {key(r): r["top10"] for r in old}
        same = [ref.get(key(r)) == r["top10"] for r in out["per_query"]["dense_v0"]]
        out["dense_v0_vs_rds042"] = {"queries": len(same), "identical_top10": sum(same)}
    return out


def variants_to_markdown(res: dict) -> str:
    vs = list(res["aggregate"])
    groups = list(res["aggregate"][vs[0]].keys())
    lines = ["# Code-aware RAG retrieval check (RDS-044)", "",
             "Generated by `agent_v2/knowledge/rag/retrieval_eval.py --variants` (rules in its "
             "docstring and in `agent_v2/knowledge/rag/lexical.py`).",
             f"Embedder `{res['embedder']}`, k = {res['k']}, RRF constant {res['rrf_k']}, "
             f"cap {res['max_result_chars']} characters per call. "
             f"{len(res['queries'])} queries, {len(res['dropped'])} dropped. Macro averages.", "",
             "Decision: R1+R4 (`hybrid_qexp_v4`) adopted by the author on 2026-12-22 before this "
             "run; the numbers below are descriptive and nothing was tuned on them. `bm25_*` are "
             "lexical-only diagnostics, never an arm.", "",
             "## Recall@5 / recall@10 / hit@5", "",
             "| Group | n | " + " | ".join(f"{v} R@5 | {v} R@10 | {v} hit@5" for v in vs) + " |",
             "|---|---|" + "---|---|---|" * len(vs)]
    for g in groups:
        cells = []
        for v in vs:
            a = res["aggregate"][v][g]
            cells += [f"{a['recall@5']:.3f}", f"{a['recall@10']:.3f}", f"{a['hit@5']:.3f}"]
        lines.append(f"| {g} | {res['aggregate'][vs[0]][g]['n']} | " + " | ".join(cells) + " |")
    lines += ["", "## Returned size per call (top 5, license filter and cap applied)", "",
              "| Group | " + " | ".join(f"{v} chars | {v} ~tokens" for v in vs) + " |",
              "|---|" + "---|---|" * len(vs)]
    for g in groups:
        cells = []
        for v in vs:
            z = res["result_size"][v][g]
            cells += [f"{z['chars_mean']:.0f}", f"{z['approx_tokens_mean']:.0f}"]
        lines.append(f"| {g} | " + " | ".join(cells) + " |")
    lines += ["", "Truncated calls: " + ", ".join(
        f"{v} {res['result_size'][v]['overall']['n_truncated']}" for v in vs) + "."]
    if "dense_v0_vs_rds042" in res:
        d = res["dense_v0_vs_rds042"]
        lines += ["", f"`dense_v0` top-10 identical to the RDS-042 record in "
                      f"{d['identical_top10']} of {d['queries']} queries."]
    return "\n".join(lines) + "\n"


def to_markdown(res: dict) -> str:
    groups = list(next(iter(res["aggregate"].values())).keys())
    lines = ["# RAG embedder retrieval check (RDS-042)", "",
             "Generated by `agent_v2/knowledge/rag/retrieval_eval.py` (rules in its docstring).",
             f"{len(res['queries'])} queries, {len(res['dropped'])} dropped. Macro averages over queries.", "",
             "| Group | n | " + " | ".join(f"{e} R@5 | {e} R@10 | {e} hit@5" for e in res["aggregate"]) + " |",
             "|---|---|" + "---|---|---|" * len(res["aggregate"])]
    for g in groups:
        cells = []
        for e, agg in res["aggregate"].items():
            a = agg[g]
            cells += [f"{a['recall@5']:.3f}", f"{a['recall@10']:.3f}", f"{a['hit@5']:.3f}"]
        lines.append(f"| {g} | {next(iter(res['aggregate'].values()))[g]['n']} | " + " | ".join(cells) + " |")
    if "winner" in res:
        lines += ["", f"**Winner:** `{res['winner']}`: {res['decision']}."]
    if res["dropped"]:
        lines += ["", "Dropped queries:", ""]
        lines += [f"- {d['system']} {d['tool']} {d['args']}: {d['reason']}" for d in res["dropped"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--embedders", nargs="+", default=list(EMBEDDERS))
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--variants", nargs="+", default=None,
                   help="RDS-044: evaluate retrieval variants with the frozen embedder")
    p.add_argument("--offline", action="store_true",
                   help="use only cached query vectors (no endpoint call)")
    a = p.parse_args(argv)
    if a.variants:
        res = evaluate_variants(a.variants, offline=a.offline)
        out = a.out or VARIANT_OUT
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_suffix(".json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
        out.with_suffix(".md").write_text(variants_to_markdown(res), encoding="utf-8")
        print(variants_to_markdown(res))
        return 0
    a.out = a.out or OUT
    res = evaluate(a.embedders)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.with_suffix(".json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    a.out.with_suffix(".md").write_text(to_markdown(res), encoding="utf-8")
    print(to_markdown(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
