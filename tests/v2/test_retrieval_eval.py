"""Retrieval check for the RAG embedder choice (spec 007 RDS-042). Offline."""
from __future__ import annotations

import pytest

from agent_v2.knowledge.backends.rag import build_query
from agent_v2.knowledge.interface import EntityNames, load_kg
from agent_v2.knowledge.rag import retrieval_eval as re_
from agent_v2.knowledge.rag.corpus import Chunk, chunk_text


def _chunks_from_kg(system: str) -> list[Chunk]:
    """Synthetic corpus: one file per evidence path, long enough to cover every cited line and
    holding every env-var name cited with a ``#`` anchor."""
    kg = load_kg(system)
    lines: dict[str, int] = {}
    tokens: dict[str, set] = {}
    for e in kg["edges"]:
        for x in e["evidence"]:
            if x["source"] not in ("S1", "S2", "S3"):
                continue
            if "#" in x["ref"]:
                path, anchor = x["ref"].split("#", 1)
                tokens.setdefault(path, set()).add(anchor.rsplit("/", 1)[-1])
                lines.setdefault(path, 1)
            else:
                path, _, n = x["ref"].rpartition(":")
                lines[path] = max(lines.get(path, 1), int(n))
    out = []
    for path in sorted(lines):
        body = [f"line {i}" for i in range(1, lines[path] + 1)] + sorted(tokens.get(path, ()))
        out += chunk_text(path, chr(10).join(body), "S2")
    return out


@pytest.mark.parametrize("system", ["OB", "TT"])
def test_query_set_is_deterministic_and_covers_all_tools(system):
    chunks = _chunks_from_kg(system)
    a, _ = re_.build_queries(system, chunks)
    b, _ = re_.build_queries(system, chunks)
    assert [(q.tool, q.args) for q in a] == [(q.tool, q.args) for q in b]
    assert {q.tool for q in a} == set(re_.TOOLS)
    for q in a:
        assert q.text == build_query(q.tool, q.args)
        assert q.gold and all(q.covering[r] for r in q.gold)
        assert len([x for x in a if x.tool == q.tool]) <= re_.PER_TOOL


def test_candidates_use_canonical_names():
    kg = load_kg("OB")
    names = EntityNames.from_kg(kg)
    for tool in re_.TOOLS:
        for args in re_.candidates(kg, names, tool):
            for k, v in args.items():
                assert names.check(v) is None, (tool, args)


def test_two_hop_paths_are_not_direct_edges():
    kg = load_kg("OB")
    names = EntityNames.from_kg(kg)
    direct = {(names.to_canonical[e["src"]], names.to_canonical[e["dst"]])
              for e in kg["edges"] if e["type"] in re_.DEP_EDGES
              and e["src"] in names.to_canonical and e["dst"] in names.to_canonical}
    pairs = re_.candidates(kg, names, "get_paths")
    assert pairs
    for p in pairs:
        assert (p["source"], p["target"]) not in direct


def test_covering_line_and_anchor_refs():
    chunks = chunk_text("a.yaml", "\n".join(["x"] * 50 + ["  - name: CART_ADDR"] + ["y"] * 70), "S1")
    by_path = {"a.yaml": chunks}
    ids = re_.covering_chunks("a.yaml#svc/server/env/CART_ADDR", by_path)
    assert ids and all("CART_ADDR" in c.text for c in chunks if c.id in ids)
    line_ids = re_.covering_chunks("a.yaml:100", by_path)
    assert all(c.start <= 100 <= c.end for c in chunks if c.id in line_ids) and line_ids
    assert re_.covering_chunks("missing.go:3", by_path) == []


def test_score_recall_and_hit():
    q = re_.Query("OB", "get_dependencies", {"service": "frontend"}, "t", ["r1", "r2"],
                  {"r1": ["c1"], "r2": ["c9"]})
    s = re_.score(q, ["c1"] + [f"x{i}" for i in range(8)] + ["c9"])
    assert s["recall@5"] == 0.5 and s["hit@5"] == 1.0
    assert s["recall@10"] == 1.0


def _agg(r5, r10):
    return {"overall": {"recall@5": r5, "recall@10": r10}}


def test_decision_rule():
    nomic, qwen = re_.EMBEDDERS
    assert re_.decide({nomic: _agg(0.5, 0.9), qwen: _agg(0.6, 0.1)})[0] == qwen
    assert re_.decide({nomic: _agg(0.6001, 0.5), qwen: _agg(0.6004, 0.7)})[0] == qwen  # tie at 3 dp
    assert re_.decide({nomic: _agg(0.6, 0.7), qwen: _agg(0.6, 0.7)})[0] == re_.LOCAL


def test_evaluate_with_fake_index():
    from tests.v2.test_rag_backend import FakeEmbedder
    from agent_v2.knowledge.rag.index import VectorIndex

    class E(FakeEmbedder):
        def __init__(self, id_):
            self.id = id_

    cache = {}

    def load(system, emb_id):
        if system not in cache:
            ch = _chunks_from_kg(system)
            cache[system] = VectorIndex(ch, FakeEmbedder().embed_documents([c.text for c in ch]),
                                        {"chunks_sha256": "x", "vectors_sha256": "y"})
        return cache[system]

    res = re_.evaluate(re_.EMBEDDERS, load=load, make=E)
    assert res["winner"] == re_.LOCAL  # identical fake embedders tie
    assert res["aggregate"][re_.LOCAL]["overall"]["n"] == len(res["queries"])
    assert "Winner" in re_.to_markdown(res)
