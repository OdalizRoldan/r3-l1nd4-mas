"""Neutral rename maps and their application to every channel (spec 007 RDS-063).

Offline: real KG exports (versioned), synthetic chunks and a synthetic L0 entry shaped
like the cache. No model calls; the renamed index is embedded with a fake embedder.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from agent_v2.evidence.entities import CANDIDATES
from agent_v2.knowledge.backends.kg_text import KGTextBackend, serialise
from agent_v2.knowledge.backends.rag import RAGBackend
from agent_v2.knowledge.interface import EntityNames
from agent_v2.knowledge.rag.corpus import Chunk, chunk_text
from agent_v2.perturbation import apply as A
from agent_v2.perturbation.leak_test import rename_tokens, scan
from agent_v2.perturbation.rename_map import (Rewriter, build_map, camel, load_kg_export,
                                              load_map, parts, write_map)
from agent_v2.scoring.closed_set import score, validate

SYSTEMS = ("OB", "TT")


@pytest.fixture(scope="module")
def kgs():
    return {s: load_kg_export(s) for s in SYSTEMS}


@pytest.fixture(scope="module")
def maps(kgs):
    return {s: build_map(kgs[s], s) for s in SYSTEMS}


# --- the map ------------------------------------------------------------------------------

@pytest.mark.parametrize("s", SYSTEMS)
def test_map_is_deterministic_and_covers_every_token(s, kgs, maps):
    again = build_map(load_kg_export(s), s)
    assert again.to_dict() == maps[s].to_dict()
    assert set(maps[s].entries) == set(rename_tokens(kgs[s], s))


@pytest.mark.parametrize("s", SYSTEMS)
def test_bijection_over_entities(s, maps):
    m = maps[s]
    neutral = sorted(m.back_map)
    assert len(set(m.back_map.values())) == len(m.back_map)
    assert {m.forward(c) for c in CANDIDATES[s]} <= set(neutral)
    assert len(A.renamed_candidates(s, m)) == len(CANDIDATES[s])
    # every neutral token is used by exactly one entity/kind
    assert set(m.kinds) == set(m.entries.values())


def test_numbering_is_not_alphabetical(maps):
    services = sorted(c for c in CANDIDATES["TT"])
    first = maps["TT"].forward(services[0])
    assert first != "svc-01" or maps["TT"].forward(services[1]) != "svc-02"


@pytest.mark.parametrize("s", SYSTEMS)
def test_no_collision_with_existing_text(s, kgs, maps):
    neutral = set(maps[s].entries.values())
    original = {t.lower() for t in rename_tokens(kgs[s], s)}
    assert not neutral & original
    # neutral tokens never occur in the original artifacts
    assert scan(kgs[s], neutral) == []
    assert scan(_l0_fixture(s), neutral) == []


def test_engine_names_are_kept(maps):
    rw = Rewriter(maps["OB"])
    assert rw.text("redis") == "redis"
    assert maps["OB"].back_map.get("redis") == "redis"
    assert rw.text("mongodb://ts-order-mongo:27017").startswith("mongodb://") is True


# --- rewriting rules --------------------------------------------------------------------

def test_longest_first_and_whole_tokens(maps):
    tt, ob = Rewriter(maps["TT"]), Rewriter(maps["OB"])
    m = maps["TT"].entries
    assert tt.text("ts-order-other-service") == m["ts-order-other-service"]
    assert tt.text("ts-order-service") == m["ts-order-service"]
    assert m["ts-order-other-service"] != m["ts-order-service"]
    e = maps["OB"].entries
    assert ob.text("redis-cart") == e["redis-cart"] != e["cartservice"]
    assert ob.text("cartservice") == e["cartservice"]
    assert ob.text("cart") == "cart"                          # not a token
    assert ob.text("checkoutservicex") == "checkoutservicex"  # glued to a letter: no match


def test_separator_and_case_variants(maps):
    rw, n = Rewriter(maps["OB"]), maps["OB"].entries["checkoutservice"]
    for s in ("CheckoutService", "checkout-service", "checkout service", "CHECKOUT_SERVICE"):
        assert rw.text(s) == n, s
    assert rw.text("CHECKOUT_SERVICE_ADDR") == f"{n}_ADDR"
    assert rw.text("checkoutservice_cpu") == f"{n}_cpu"


def test_camel_compounds(maps):
    rw, e = Rewriter(maps["OB"]), maps["OB"].entries
    assert rw.text("NewCheckoutServiceClient") == f"New{camel(e['CheckoutService'])}Client"
    assert rw.text("GetQuoteRequest") == f"{camel(e['GetQuote'])}Request"
    assert rw.text("hipstershop.CheckoutService/PlaceOrder") == \
        f"{e['hipstershop']}.{e['CheckoutService']}/{e['PlaceOrder']}"


def test_parts_split():
    assert parts("TsAdminBasicInfoService") == ["ts", "admin", "basic", "info", "service"]
    assert parts("inside_pay_service") == ["inside", "pay", "service"]
    assert parts("travel2service") == ["travel", "2", "service"]
    assert camel("svc-03") == "Svc03"


# --- channels ----------------------------------------------------------------------------

@pytest.mark.parametrize("s", SYSTEMS)
def test_renamed_kg_feeds_entity_names_kg_text_and_cypher(s, kgs, maps):
    m = maps[s]
    rk = A.rename_kg(kgs[s], m)
    cands = A.renamed_candidates(s, m)
    names = EntityNames.from_kg(rk, cands)
    assert set(c for c, k in names.kinds.items() if k == "service") == set(cands)
    text = KGTextBackend(s, kg=rk, candidates=cands).context()
    assert text == serialise(rk, cands)
    assert scan(text, rename_tokens(kgs[s], s)) == []
    cy = A.kg_cypher(rk)
    assert scan(cy, rename_tokens(kgs[s], s)) == []
    assert rk["system"] == kgs[s]["system"] and rk["n_edges"] == kgs[s]["n_edges"]
    # the same facts survive: one relation line per original relation line
    orig = serialise(kgs[s])
    assert orig.count("\n") == text.count("\n")


def test_unrenamed_candidates_are_refused_on_a_renamed_kg(kgs, maps):
    rk = A.rename_kg(kgs["OB"], maps["OB"])
    with pytest.raises(ValueError, match="differ from the candidate set"):
        EntityNames.from_kg(rk)


def _chunks():
    code = ("package main\n"
            "conn := pb.NewCheckoutServiceClient(cc)\n"
            "resp, err := conn.PlaceOrder(ctx, &pb.PlaceOrderRequest{})\n"
            "addr := os.Getenv(\"CHECKOUT_SERVICE_ADDR\") // hipstershop.CheckoutService\n"
            "redisAddr := \"redis-cart:6379\" // cartservice store, engine redis\n")
    return chunk_text("src/checkoutservice/main.go", code, "S2") + \
        chunk_text("kubernetes-manifests/cartservice.yaml", "name: cartservice\nimage: cartservice\n", "S1")


def test_chunks_are_renamed_with_paths_and_ids(kgs, maps):
    rc = A.rename_chunks(_chunks(), maps["OB"], kgs["OB"])
    n = maps["OB"].entries
    assert rc[0].path == f"src/{n['checkoutservice']}/main.go"
    assert rc[0].id.startswith(rc[0].path + ":")
    assert scan([c.to_dict() for c in rc], rename_tokens(kgs["OB"], "OB")) == []
    assert "redis" in rc[0].text                                # engine kept


class FakeEmbedder:
    id = "fake"

    def embed_documents(self, texts):
        v = np.array([[len(t) % 7 + 1.0, t.count("svc") + 1.0, 1.0] for t in texts], dtype=np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def embed_query(self, text):
        return self.embed_documents([text])[0]

    def describe(self):
        return {"id": self.id}


def test_renamed_index_round_trip(tmp_path, kgs, maps):
    from agent_v2.knowledge.rag.index import index_dir, load_index
    src = index_dir("OB", "fake", tmp_path)
    src.mkdir(parents=True)
    chunks = _chunks()
    (src / "chunks.jsonl").write_text("".join(json.dumps(c.to_dict()) + "\n" for c in chunks),
                                      encoding="utf-8")
    np.save(src / "vectors.npy", FakeEmbedder().embed_documents([c.text for c in chunks]))
    import hashlib
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    (src / "manifest.json").write_text(json.dumps({
        "embedder": {"id": "fake"}, "chunks_sha256": sha(src / "chunks.jsonl"),
        "vectors_sha256": sha(src / "vectors.npy")}), encoding="utf-8")
    built = A.build_renamed_index("OB", maps["OB"], kgs["OB"], FakeEmbedder(), cache=tmp_path)
    loaded = load_index("OB", "fake", cache=tmp_path / "neutral")
    assert [c.id for c in loaded.chunks] == [c.id for c in built.chunks]
    assert loaded.manifest["perturbation"]["level"] == "neutral"
    cands = A.renamed_candidates("OB", maps["OB"])
    rk = A.rename_kg(kgs["OB"], maps["OB"])
    b = RAGBackend("OB", embedder=FakeEmbedder(), index=loaded, kg=rk, candidates=cands)
    r = b.call("get_dependencies", {"service": maps["OB"].forward("checkoutservice")})
    assert r.ok and scan(r.lines, rename_tokens(kgs["OB"], "OB")) == []
    assert not b.call("get_dependencies", {"service": "checkoutservice"}).ok


def _l0_fixture(s):
    if s == "OB":
        svc, other = "checkoutservice", "cartservice"
        tmpl = "failed to complete the order: rpc error: hipstershop.CartService/GetCart"
    else:
        svc, other = "ts-order-service", "ts-order-other-service"
        tmpl = "GET /api/v1/orderservice/order/<*> called by ts-order-other-service"
    return {"case_id": "c0123456789", "system": s, "variant": "main",
            "window": {"anchor": 0, "w_a": 600, "w_n": 600},
            "candidates": sorted(CANDIDATES[s]), "sli": svc,
            "entities": {svc: {"kind": "service", "onset": 0}, other: {"kind": "service", "onset": 12}},
            "metrics": {svc: {"series": [{"metric": f"{svc}_cpu", "max_abs_z": 9.1}]}},
            "logs": {svc: {"templates": [{"id": "111edc14", "template": tmpl}]}},
            "traces": {svc: {"edges": [{"src": svc, "dst": other, "p99_ratio": 2.0}]}},
            "g_obs": {"strict": [[svc, other]]},
            "evidence": [{"id": f"m:{svc}:cpu@0", "entity": svc, "modality": "metrics"}],
            "prerank": [{"rank": 1, "service": svc}, {"rank": 2, "service": other}],
            "provenance": {"params": {"error_pattern": "(?i)error|exception"}}}


@pytest.mark.parametrize("s", SYSTEMS)
def test_l0_entry_is_renamed_consistently(s, kgs, maps):
    e = _l0_fixture(s)
    r = A.rename_l0(e, maps[s], kgs[s])
    svc_n = maps[s].forward(e["sli"])
    assert r["sli"] == svc_n and svc_n in r["entities"]
    assert r["evidence"][0]["id"] == f"m:{svc_n}:cpu@0" and r["evidence"][0]["entity"] == svc_n
    assert r["prerank"][0]["service"] == svc_n
    assert r["case_id"] == e["case_id"] and r["window"] == e["window"]
    assert sorted(r["candidates"]) == sorted(A.renamed_candidates(s, maps[s]))
    assert scan(r, rename_tokens(kgs[s], s)) == []


def test_gate_blocks_a_leftover_name(kgs, maps):
    with pytest.raises(AssertionError, match="rename leak"):
        A.gate({"note": "slow checkoutservice"}, kgs["OB"])


def test_prompt_input_is_renamed(kgs, maps):
    out = A.rename_input({"prompt": "Candidates: checkoutservice, cartservice, frontend.",
                          "candidates": sorted(CANDIDATES["OB"])}, maps["OB"], kgs["OB"])
    assert "checkoutservice" not in out["prompt"]


# --- scoring maps back -------------------------------------------------------------------

def _out(ranking, case_id="c1"):
    return {"case_id": case_id, "status": "incident",
            "ranking": [{"service": s, "score": 1.0 - i / 10} for i, s in enumerate(ranking)],
            "rejected": [], "claimed_edges": [], "affected_services": list(ranking),
            "evidence_ids": [], "validation": "confirmed"}


def test_back_map_round_trip_through_scoring(maps):
    m = maps["OB"]
    oc = validate(_out([m.forward("checkoutservice"), m.forward("cartservice")]), "OB", "c1",
                  back_map=m.back_map)
    assert oc.outcome == "scored"
    assert oc.ranking == ("checkoutservice", "cartservice")
    res = score([oc], {"c1": "checkoutservice"})
    assert res["outcomes"]["scored"] == 1
    assert res[next(k for k in res if k.upper().startswith("AC@1"))] == 1.0


def test_unmapped_or_original_name_is_a_format_failure(maps):
    m = maps["OB"]
    assert validate(_out(["svc-99"]), "OB", "c1", back_map=m.back_map).outcome == "format_failure"
    # an original name in a perturbed run is not in the map either
    assert validate(_out(["checkoutservice"]), "OB", "c1",
                    back_map=m.back_map).outcome == "format_failure"


# --- persisted maps -----------------------------------------------------------------------

@pytest.mark.parametrize("s", SYSTEMS)
def test_written_maps_match_the_kg_and_the_manifest(s, maps):
    stored = load_map(s)
    assert stored.to_dict() == maps[s].to_dict(), "rename map out of date: re-run rename_map"


def test_load_map_refuses_a_tampered_file(tmp_path, maps):
    path, _ = write_map(maps["OB"], tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("svc-01", "svc-00", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match"):
        load_map("OB", tmp_path)
