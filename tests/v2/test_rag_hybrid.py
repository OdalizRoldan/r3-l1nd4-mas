"""Code-aware hybrid RAG: BM25 + RRF (R1) and identifier query expansion (R4), spec 007 RDS-044.

Offline: the fake embedder of test_rag_backend stands in for the real model; no endpoint
and no LLM is called.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from agent_v2.knowledge.backends import rag as R
from agent_v2.knowledge.interface import TOOL_SPECS, ToolResult
from agent_v2.knowledge.rag import lexical as L
from agent_v2.knowledge.rag import retrieval_eval as RE
from agent_v2.knowledge.rag.corpus import chunk_text
from agent_v2.knowledge.rag.index import VectorIndex
from agent_v2.perturbation import apply as A
from agent_v2.perturbation.gate import Perturbation, knowledge_surface
from agent_v2.perturbation.leak_test import scan
from tests.v2.test_rag_backend import FakeEmbedder, _toy_index


# --- tokenizer ---------------------------------------------------------------------------

def test_tokenizer_splits_identifiers_and_keeps_whole_token():
    assert L.tokenize("CART_SERVICE_ADDR") == ["cart_service_addr", "cart", "service", "addr"]
    assert L.tokenize("ts-order-service:12031") == ["ts-order-service", "ts", "order", "service",
                                                    "12031"]
    assert L.tokenize("pb.NewCartServiceClient(conn)") == [
        "pb.newcartserviceclient", "pb", "newcartserviceclient", "new", "cart", "service",
        "client", "conn"]
    assert L.tokenize("HTTPServer") == ["httpserver", "http", "server"]


def test_tokenizer_drops_short_terms_and_separators():
    assert L.tokenize("a = b; x-") == []
    assert L.tokenize("--redis--") == ["redis"]
    assert L.tokenize("") == []


# --- BM25 --------------------------------------------------------------------------------

DOCS = ["cartservice redis REDIS_ADDR", "frontend calls cartservice and checkoutservice",
        "unrelated text about nothing", "CART_SERVICE_ADDR cartservice:7070"]


def test_bm25_parameters_are_fixed():
    assert (L.BM25_K1, L.BM25_B, L.RRF_K) == (1.2, 0.75, 60)
    b = L.BM25Index.build(DOCS)
    d = b.describe()
    assert d["k1"] == 1.2 and d["b"] == 0.75 and d["tokenizer"] == L.TOKENIZER_VERSION


def test_bm25_scores_match_the_formula():
    b = L.BM25Index.build(DOCS)
    s = b.scores("redis")
    n, df = 4, 1
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
    dl, avg = b.doc_len[0], b.avgdl
    f = b.doc_terms[0]["redis"]
    want = idf * f * 2.2 / (f + 1.2 * (1 - 0.75 + 0.75 * dl / avg))
    assert s[0] == pytest.approx(want) and s[2] == 0.0


def test_bm25_is_deterministic_and_only_positive_scores_rank():
    a = L.BM25Index.build(DOCS).ranking("cartservice redis")
    b = L.BM25Index.build(list(DOCS)).ranking("redis cartservice redis")  # dedup + order free
    assert a == b
    assert 2 not in a and a[0] == 0


def test_bm25_ties_break_by_chunk_order():
    b = L.BM25Index.build(["alpha beta", "alpha beta", "gamma"])
    assert b.ranking("alpha") == [0, 1]


# --- RRF ---------------------------------------------------------------------------------

def test_rrf_formula_and_ties():
    fused = L.rrf([[0, 1, 2], [2, 1]])
    s = {0: 1 / 61, 1: 1 / 62 + 1 / 62, 2: 1 / 63 + 1 / 61}
    assert fused == sorted(s, key=lambda i: (-s[i], i))
    assert L.rrf([[1, 0], [0, 1]]) == [0, 1]           # equal scores: lower index first
    assert L.rrf([[3], []]) == [3]


# --- R4 expansion --------------------------------------------------------------------------

def test_expansion_rule_examples():
    assert L.name_variants("cartservice") == [
        "cartservice", "cart-service", "cart_service", "CartService", "cartService",
        "CART_SERVICE", "CART_SERVICE_ADDR", "CART_SERVICE_HOST", "CART_SERVICE_PORT"]
    assert L.name_variants("ts-order-service") == [
        "ts-order-service", "tsorderservice", "ts_order_service", "TsOrderService",
        "tsOrderService", "TS_ORDER_SERVICE", "TS_ORDER_SERVICE_ADDR", "TS_ORDER_SERVICE_HOST",
        "TS_ORDER_SERVICE_PORT"]
    assert L.name_variants("redis") == ["redis", "Redis", "REDIS", "REDIS_ADDR", "REDIS_HOST",
                                        "REDIS_PORT"]
    assert L.name_variants("service")[:1] == ["service"]   # the suffix alone is not split
    assert L.name_variants("svc-03")[:4] == ["svc-03", "svc03", "svc_03", "Svc03"]


def test_expansion_uses_only_the_name():
    # A pure function of the string: no KG, no other entity, no hosts.
    assert L.name_variants("checkoutservice") == L.name_variants("checkoutservice")
    q = L.expand_query("Which services call cartservice?", ["cartservice"])
    assert q.startswith("Which services call cartservice?\n") and "CART_SERVICE_ADDR" in q
    assert L.expand_query("x", []) == "x"


def test_lexical_query_only_expands_in_v4_and_dense_query_is_unchanged():
    args = {"service": "cartservice"}
    assert R.lexical_query("get_dependents", args, False) == R.build_query("get_dependents", args)
    assert "CART_SERVICE_ADDR" in R.lexical_query("get_dependents", args, True)
    pa = R.lexical_query("get_paths", {"source": "frontend", "target": "redis"}, True)
    assert "FRONTEND_ADDR" in pa and "REDIS_HOST" in pa


# --- backend: variants, interface, cap ----------------------------------------------------

def _rag(variant, **kw):
    return R.RAGBackend("OB", embedder=FakeEmbedder(), index=_toy_index(), k=2, variant=variant, **kw)


def test_default_variant_is_r1_plus_r4():
    assert R.DEFAULT_VARIANT == "hybrid_qexp_v4"
    assert set(R.RAG_VARIANTS) == {"dense_v0", "hybrid_v1", "hybrid_qexp_v4"}
    with pytest.raises(ValueError, match="unknown rag variant"):
        _rag("bm25_v1")                                    # diagnostics are never an arm


def test_dense_v0_equals_the_previous_backend():
    idx, emb = _toy_index(), FakeEmbedder()
    b = _rag("dense_v0")
    for tool, args in (("get_dependencies", {"service": "checkoutservice"}),
                       ("get_paths", {"source": "frontend", "target": "redis"})):
        old = [c.id for c, _ in idx.search(emb.embed_query(R.build_query(tool, args)), 2)]
        assert b.call(tool, args).refs == old


@pytest.mark.parametrize("variant", sorted(R.RAG_VARIANTS))
def test_interface_unchanged_in_every_variant(variant):
    b = _rag(variant)
    assert b.tool_specs() is TOOL_SPECS and b.context() == ""
    r = b.call("get_dependents", {"service": "cartservice"})
    assert isinstance(r, ToolResult) and r.ok
    assert set(r.to_dict()) == {"tool", "args", "ok", "lines", "refs", "error"}
    assert len(r.lines) == len(r.refs) <= 2 and all(x.startswith("File: ") for x in r.lines)
    bad = b.call("get_dependents", {"service": "CartService"})
    assert not bad.ok and bad.error.startswith("unknown entity")


@pytest.mark.parametrize("variant", sorted(R.RAG_VARIANTS))
def test_backend_is_deterministic(variant):
    a = _rag(variant).call("get_paths", {"source": "frontend", "target": "redis", "max_hops": 2})
    b = _rag(variant).call("get_paths", {"source": "frontend", "target": "redis", "max_hops": 2})
    assert a == b


def test_hybrid_fuses_lexical_hits():
    texts = {f"src/s{i}/main.go": f"filler words number {i} lorem ipsum" for i in range(8)}
    texts["k8s/cart.yaml"] = "env:\n- name: CART_SERVICE_ADDR\n  value: x:7070"
    chunks = [c for rel, t in texts.items() for c in chunk_text(rel, t, "S1")]

    class Zero(FakeEmbedder):                 # dense ranking = chunk order
        def _vec(self, text):
            v = np.zeros(256, dtype=np.float32)
            v[0] = 1.0
            return v
    idx = VectorIndex(chunks, Zero().embed_documents([c.text for c in chunks]),
                      {"embedder": {"id": "fake"}})
    mk = lambda v: R.RAGBackend("OB", embedder=Zero(), index=idx, k=3, variant=v)
    dense = mk("dense_v0").call("get_dependents", {"service": "cartservice"}).refs
    v1 = mk("hybrid_v1").call("get_dependents", {"service": "cartservice"}).refs
    v4 = mk("hybrid_qexp_v4").call("get_dependents", {"service": "cartservice"}).refs
    assert "k8s/cart.yaml:1-3" not in dense
    assert "k8s/cart.yaml:1-3" not in v1          # 'cartservice' never occurs as a token
    assert v4[0] == "k8s/cart.yaml:1-3"           # the variant CART_SERVICE_ADDR does


def test_char_cap_truncates_at_line_boundary_and_logs():
    texts = ["File: a (lines 1-3)\n" + "x" * 50, "File: b (lines 1-3)\nshort\n" + "y" * 80,
             "File: c (lines 1-2)\nz"]
    out, refs, trunc = R.cap_lines(texts, ["a", "b", "c"], 160)
    assert trunc and refs == ["a", "b"] and sum(len(x) for x in out) <= 160
    assert out[1].endswith(R.TRUNCATION_MARK) and out[1].startswith("File: b (lines 1-3)\nshort")
    out, refs, trunc = R.cap_lines(texts, ["a", "b", "c"], 10_000)
    assert not trunc and out == texts
    out, refs, trunc = R.cap_lines(texts, ["a", "b", "c"], 75)
    assert trunc and refs == ["a"]                 # b's header + one line does not fit


@pytest.mark.parametrize("variant", sorted(R.RAG_VARIANTS))
def test_cap_is_the_same_for_every_variant_and_bounds_results(variant):
    b = _rag(variant, max_result_chars=60)
    r = b.call("get_dependencies", {"service": "checkoutservice"})
    assert sum(len(x) for x in r.lines) <= 60
    assert b.call_log[-1]["chars"] == sum(len(x) for x in r.lines)
    assert b.call_log[-1]["approx_tokens"] == -(-b.call_log[-1]["chars"] // 4)
    assert _rag(variant).max_result_chars == R.MAX_RESULT_CHARS == 12000


def test_describe_records_the_retrieval_configuration():
    d = _rag("hybrid_qexp_v4").describe()
    assert d["variant"] == "hybrid_qexp_v4" and d["rrf_k"] == 60 and d["bm25"]["k1"] == 1.2
    assert d["expansion"]["env_suffixes"] == ["_ADDR", "_HOST", "_PORT"]
    assert "bm25" not in _rag("dense_v0").describe()


def test_runner_reads_variant_and_cap_from_arms_yaml():
    from agent_v2 import runner
    cfg = runner.load_arms()
    kw = runner.rag_backend_kw(cfg)
    assert kw == {"embedder_id": "qwen3-embedding-8b", "k": 5, "variant": "hybrid_qexp_v4",
                  "max_result_chars": 12000}
    assert runner.rag_backend_kw({"rag": {"embedder": "e", "k": 5}})["variant"] == R.DEFAULT_VARIANT


def test_runner_logs_knowledge_result_sizes():
    from agent_v2.runner import knowledge_result_stats
    tr = [{"type": "tool", "name": "get_dependents", "content": "x" * 10},
          {"type": "tool", "name": "get_metrics", "content": "y" * 99},
          {"type": "tool", "name": "get_paths", "content": "z" * 7}, {"type": "ai", "content": "q"}]
    assert knowledge_result_stats(tr) == {"n": 2, "chars_total": 17, "chars_max": 10,
                                          "chars_mean": 8.5, "approx_tokens_total": 5}


# --- retrieval check (variants) -----------------------------------------------------------

def test_variant_eval_offline_with_cached_query_vectors(tmp_path):
    from tests.v2.test_retrieval_eval import _chunks_from_kg
    emb = FakeEmbedder()
    idxs = {}
    for s in RE.SYSTEMS:
        ch = _chunks_from_kg(s)
        idxs[s] = VectorIndex(ch, emb.embed_documents([c.text for c in ch]),
                              {"chunks_sha256": s, "vectors_sha256": s})
    load = lambda s, e: idxs[s]
    variants = ["dense_v0", "hybrid_v1", "hybrid_qexp_v4", "bm25_v1", "bm25_qexp_v4"]
    a = RE.evaluate_variants(variants, embedder_id="fake", load=load, make=lambda e: emb,
                             query_cache=tmp_path)
    assert a["query_vectors"]["endpoint_calls"] == len(a["queries"])
    b = RE.evaluate_variants(variants, embedder_id="fake", load=load, query_cache=tmp_path,
                             offline=True)                # second run: no embedder at all
    assert b["query_vectors"] == {"cache_hits": len(a["queries"]), "endpoint_calls": 0}
    assert a["aggregate"] == b["aggregate"] and a["per_query"] == b["per_query"]
    assert set(a["aggregate"]) == set(variants)
    for v in variants:
        assert a["result_size"][v]["overall"]["chars_max"] <= R.MAX_RESULT_CHARS
    md = RE.variants_to_markdown(a)
    assert "hybrid_qexp_v4 R@5" in md and "descriptive" in md
    with pytest.raises(RuntimeError, match="offline"):
        RE.evaluate_variants(["dense_v0"], embedder_id="fake", load=load,
                             query_cache=tmp_path / "empty", offline=True)


def test_lexical_only_diagnostics_need_no_embedder():
    from tests.v2.test_retrieval_eval import _chunks_from_kg
    idxs = {s: VectorIndex(_chunks_from_kg(s), np.zeros((1, 1)), {"chunks_sha256": s,
                                                                   "vectors_sha256": s})
            for s in RE.SYSTEMS}
    res = RE.evaluate_variants(["bm25_v1"], embedder_id="fake", load=lambda s, e: idxs[s],
                               make=lambda e: (_ for _ in ()).throw(AssertionError("no embedder")))
    assert "query_vectors" not in res and res["aggregate"]["bm25_v1"]["overall"]["n"] > 0


# --- perturbation: BM25 and expansion on the renamed corpus, covered by the leak gate -----

@pytest.fixture(scope="module")
def pert():
    return Perturbation.load("OB")


def _renamed(pert, variant, extra=None):
    chunks = A.rename_chunks(_toy_index().chunks, pert.rmap, pert.kg)
    if extra:
        chunks += chunk_text("notes.go", extra, "S2")
    vecs = FakeEmbedder().embed_documents([c.text for c in chunks])
    return pert.backend("rag", index=VectorIndex(chunks, np.asarray(vecs),
                                                 {"embedder": {"id": "fake"}}),
                        embedder=FakeEmbedder(), variant=variant, max_result_chars=5000)


@pytest.mark.parametrize("variant", sorted(R.RAG_VARIANTS))
def test_renamed_hybrid_backend_surface_is_clean(pert, variant):
    b = _renamed(pert, variant)
    assert b.variant == variant and b.max_result_chars == 5000
    surf = knowledge_surface(b)
    if R.RAG_VARIANTS[variant]["lexical"]:
        assert surf["lexical_vocabulary"]
    if R.RAG_VARIANTS[variant]["expand"]:
        exp = surf["query_expansion"]
        assert set(exp) == set(b.names.to_node)            # renamed names only
        assert all(not n.endswith("service") for n in exp if n in pert.candidates)
    assert scan(surf, pert.tokens) == []
    pert.check_knowledge(b)
    svc = sorted(pert.candidates)[0]
    r = b.call("get_dependents", {"service": svc})
    assert r.ok and scan(r.to_dict(), pert.tokens) == []


def test_gate_catches_an_original_name_glued_in_an_identifier(pert):
    # 'frontendServer' passes the whole-token text gate, but the identifier split puts the
    # original name 'frontend' in the BM25 vocabulary: the gate must see it.
    from agent_v2.agents.single import LeakGateError
    b = _renamed(pert, "hybrid_qexp_v4", extra="var frontendServer = 1")
    assert scan([c.to_dict() for c in b.index.chunks], pert.tokens) == []
    with pytest.raises(LeakGateError, match="lexical_vocabulary"):
        pert.check_knowledge(b)
    d = _renamed(pert, "dense_v0", extra="var frontendServer = 1")
    pert.check_knowledge(d)                                # no vocabulary in dense_v0


def test_gate_catches_an_original_name_in_the_expansion(pert, monkeypatch):
    from agent_v2.agents.single import LeakGateError
    b = _renamed(pert, "hybrid_qexp_v4")
    monkeypatch.setattr(b, "expansions", lambda: {"svc-01": ["svc-01", "CART_SERVICE_ADDR"]})
    hits = scan(knowledge_surface(b), pert.tokens)
    assert hits and hits[0].where.startswith("$.query_expansion")
    with pytest.raises(LeakGateError, match="query_expansion"):
        pert.check_knowledge(b)


def test_expansion_of_renamed_names_has_no_original_token(pert):
    for n in sorted(pert.candidates):
        assert scan(L.name_variants(n), pert.tokens) == [], n
