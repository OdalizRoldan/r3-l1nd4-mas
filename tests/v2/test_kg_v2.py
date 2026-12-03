"""Offline tests for the v2 multi-source KG builder and validator (spec 007 M3).

No Memgraph, no API keys, no RCAEval data: synthetic fixtures plus the frozen
artifacts in experiments/v2/kg/ob/. tree-sitter tests are skipped when the
optional package is absent.

Run: uv run python -m unittest discover -s tests/v2
"""
from __future__ import annotations

import copy
import json
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

from agent_v2.kg import fusion
from agent_v2.kg.build import candidates_from_json, kg_document
from agent_v2.kg.cypher import statements, to_cypher
from agent_v2.kg.load import LoadRefused, guard_graph
from agent_v2.kg.model import Candidate, Evidence, ProfileError, check_bolt_uri, load_profile, validate_profile
from agent_v2.kg.sources import s1_config, s4_traces, s5_curated
from agent_v2.kg.validator import validate as V
from agent_v2.kg.validator.constraints import run_python_checks

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "config" / "v2" / "profiles" / "ob_upstream.yaml"
KG_DIR = ROOT / "experiments" / "v2" / "kg" / "ob"
REPORT = ROOT / "experiments" / "v2" / "kg_validation" / "ob.json"
REFERENCE = ROOT / "agent_v2" / "kg" / "validator" / "reference" / "ob.yaml"


def ev(src="S2", kind="stub_call", ref="f.go:1"):
    return Evidence(src, kind, ref, "d")


class ProfileTest(unittest.TestCase):
    def test_real_profile_loads(self):
        p = load_profile(PROFILE)
        self.assertEqual(p.system, "RE2-OB")
        self.assertEqual(p.bolt_uri, "bolt://localhost:7689")
        self.assertEqual(p.by_trace_name()["frontendservice"], "Frontend")

    def test_forbidden_ports(self):
        for port in (7687, 7688):
            with self.assertRaises(ProfileError):
                check_bolt_uri(f"bolt://localhost:{port}")
        check_bolt_uri("bolt://localhost:7689")
        with self.assertRaises(ProfileError):
            check_bolt_uri("bolt://localhost")

    def test_invariants(self):
        raw = load_profile(PROFILE).raw
        bad = copy.deepcopy(raw)
        bad["services"][0]["name"] = "frontend"
        with self.assertRaises(ProfileError):
            validate_profile(bad)
        bad = copy.deepcopy(raw)
        bad["memgraph"]["bolt_uri"] = "bolt://localhost:7687"
        with self.assertRaises(ProfileError):
            validate_profile(bad)
        bad = copy.deepcopy(raw)
        bad["services"][1]["proto_service"] = bad["services"][2]["proto_service"]
        with self.assertRaises(ProfileError):
            validate_profile(bad)


class S1Test(unittest.TestCase):
    def test_env_targets_and_owner(self):
        prof = load_profile(PROFILE)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "kubernetes-manifests").mkdir()
            (root / "helm-chart").mkdir()
            (root / "kubernetes-manifests" / "a.yaml").write_text(textwrap.dedent("""
                apiVersion: apps/v1
                kind: Deployment
                metadata: {name: cartservice}
                spec:
                  template:
                    spec:
                      containers:
                      - name: server
                        env:
                        - {name: REDIS_ADDR, value: "redis-cart:6379"}
                        - {name: PORT, value: "7070"}
                ---
                apiVersion: apps/v1
                kind: Deployment
                metadata: {name: frontend}
                spec:
                  template:
                    spec:
                      containers:
                      - name: server
                        env:
                        - {name: CART_SERVICE_ADDR, value: "cartservice:7070"}
                        - {name: X, value: "cartservice"}
                        - {name: EXT, value: "http://example.com:80"}
                ---
                apiVersion: v1
                kind: Service
                metadata: {name: cartservice}
                spec: {selector: {app: cartservice}}
                ---
                apiVersion: v1
                kind: Service
                metadata: {name: redis-cart}
                spec: {selector: {app: redis-cart}}
                ---
                apiVersion: apps/v1
                kind: Deployment
                metadata: {name: redis-cart}
                spec: {template: {spec: {containers: [{name: redis}]}}}
                """), encoding="utf-8")
            (root / "helm-chart" / "values.yaml").write_text(
                "cartDatabase:\n  inClusterRedis:\n    create: true\n    name: redis-cart\n", encoding="utf-8")
            out = s1_config.extract(root, prof)
        keys = {c.key() for c in out["candidates"]}
        self.assertIn(("USES_DB", "CartService", "RedisCart", ""), keys)
        self.assertIn(("DEPENDS_ON", "Frontend", "CartService", ""), keys)
        self.assertIn(("OWNS_DB", "CartService", "RedisCart", ""), keys)
        self.assertEqual(len(keys), 3)  # bare "cartservice" is not an address
        self.assertEqual([u["env"] for u in out["unresolved_env"]], ["EXT"])
        self.assertEqual(out["workloads"], ["cartservice", "frontend", "redis-cart"])


class S4Test(unittest.TestCase):
    def test_observe_case_normal_window_only(self):
        prof = load_profile(PROFILE)
        inject = 1000
        rows = [
            # traceID, spanID, parentSpanID, serviceName, operationName, startTimeMillis
            ("t1", "a", "", "frontendservice", "frontend", 999_000),
            ("t1", "b", "a", "frontendservice", "hipstershop.CurrencyService/Convert", 999_001),
            ("t1", "c", "b", "currencyservice", "grpc.hipstershop.CurrencyService/Convert", 999_002),
            ("t1", "d", "a", "frontendservice", "hipstershop.CartService/GetCart", 999_003),
            ("t1", "e", "", "productcatalogservice", "hipstershop.ProductCatalogService/GetProduct", 999_004),
            ("t1", "f", "", "frontendservice", "grpc.health.v1.Health/Check", 999_005),
            # after injection: must be ignored
            ("t2", "g", "", "frontendservice", "hipstershop.AdService/GetAds", 1_000_000),
        ]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "traces.csv"
            hdr = "time,traceID,spanID,serviceName,methodName,operationName,startTimeMillis,startTime,duration,statusCode,parentSpanID\n"
            f.write_text(hdr + "".join(
                f"00:00,{t},{s},{svc},,{op},{ms},0,1,0.0,{p}\n" for t, s, p, svc, op, ms in rows), encoding="utf-8")
            obs = s4_traces.observe_case(f, inject, prof)
        self.assertEqual(set(obs["client"]), {"Frontend|CurrencyService|Convert", "Frontend|CartService|GetCart"})
        self.assertEqual(set(obs["parent_child"]), {"Frontend|CurrencyService|Convert"})
        self.assertEqual(obs["unmapped_services"], [])

    def test_aggregate_and_candidates(self):
        a = {"spans_normal": 1, "client": {"A|B|m": 2}, "parent_child": {"A|C|": 1},
             "unmapped_services": [], "datastore_ops": 0}
        b = {"spans_normal": 1, "client": {"A|B|m": 3}, "parent_child": {},
             "unmapped_services": ["x"], "datastore_ops": 0}
        agg = s4_traces.aggregate([a, b])
        self.assertEqual(agg["n_cases"], 2)
        self.assertEqual(agg["client"][0]["cases_observed"], 2)
        self.assertEqual(agg["client"][0]["spans"], 5)
        self.assertEqual(agg["client_distinct_edge_sets"], 1)
        self.assertEqual(agg["parent_child_distinct_edge_sets"], 2)
        cands = s4_traces.candidates(agg, "ch")
        self.assertEqual({c.key() for c in cands}, {("CALLS", "A", "B", "m"), ("DEPENDS_ON", "A", "C", "")})

    def test_frozen_observations_have_no_case_names(self):
        for split in ("dev", "all"):
            txt = (KG_DIR / f"s4_observed_{split}.json").read_text(encoding="utf-8")
            for fault in ("_cpu", "_mem", "_disk", "_delay", "_loss", "_socket"):
                self.assertNotIn(fault, txt)


class FusionTest(unittest.TestCase):
    def setUp(self):
        self.prof = load_profile(PROFILE)

    def test_rules_and_confidence(self):
        c = [
            Candidate("EXPOSES", "CartService", "CartService.GetCart", "GetCart", ev("S3", "proto_rpc")),
            Candidate("CALLS", "Frontend", "CartService", "GetCart", ev("S2")),
            Candidate("CALLS", "Frontend", "CartService", "GetCart", ev("S4", "client_span", "traces")),
            Candidate("CALLS", "Frontend", "CartService", "Nope", ev("S2")),
            Candidate("DEPENDS_ON", "Frontend", "CartService", None, ev("S1", "env_var")),
            Candidate("DEPENDS_ON", "LoadGenerator", "Frontend", None, ev("S1", "env_var")),
            Candidate("USES_DB", "CartService", "RedisCart", None, ev("S1", "env_var")),
        ]
        kg = fusion.fuse(c, self.prof)
        by = {e.key(): e for e in kg["edges"]}
        call = by[("CALLS", "Frontend", "CartService", "GetCart")]
        self.assertEqual((call.rule, call.sources, call.confidence), ("R-CALL-M", ["S2", "S4"], "high"))
        self.assertEqual(call.pair_sources, ["S1", "S2", "S4"])
        self.assertIn("method_not_in_contract", by[("CALLS", "Frontend", "CartService", "Nope")].flags)
        # DEPENDS_ON only where no method evidence exists
        self.assertNotIn(("DEPENDS_ON", "Frontend", "CartService", ""), by)
        self.assertEqual(by[("DEPENDS_ON", "LoadGenerator", "Frontend", "")].rule, "R-DEP")
        # OWNS_DB is never derived from USES_DB
        self.assertFalse(any(e.type == "OWNS_DB" for e in kg["edges"]))
        self.assertIn("owner_unknown", by[("USES_DB", "CartService", "RedisCart", "")].flags)
        # excluding S4 lowers confidence
        kg2 = fusion.fuse(c, self.prof, exclude=["S4"])
        self.assertEqual({e.key(): e for e in kg2["edges"]}[("CALLS", "Frontend", "CartService", "GetCart")].confidence,
                         "medium")

    def test_ambiguous_owner(self):
        c = [Candidate("OWNS_DB", "CartService", "RedisCart", None, ev("S1", "chart_owner")),
             Candidate("OWNS_DB", "Frontend", "RedisCart", None, ev("S2", "ddl")),
             Candidate("USES_DB", "CartService", "RedisCart", None, ev("S1", "env_var"))]
        kg = fusion.fuse(c, self.prof)
        self.assertFalse(any(e.type == "OWNS_DB" for e in kg["edges"]))
        self.assertEqual(kg["owner_ambiguous"], ["RedisCart"])
        self.assertIn("owner_ambiguous", [e for e in kg["edges"] if e.type == "USES_DB"][0].flags)

    def test_curated_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.yaml"
            p.write_text("edges:\n- {type: DEPENDS_ON, src: AdService, dst: Frontend, justification: j, "
                         "reference: r, author: a}\n", encoding="utf-8")
            cands = s5_curated.load(p, self.prof.node_names())["candidates"]
            p.write_text("edges:\n- {type: DEPENDS_ON, src: AdService, dst: Frontend, reference: r, author: a}\n",
                         encoding="utf-8")
            with self.assertRaises(ProfileError):
                s5_curated.load(p, self.prof.node_names())
        e = fusion.fuse(cands, self.prof)["edges"][0]
        self.assertEqual((e.rule, e.confidence), ("R-CUR", "curated"))


class FrozenArtifactTest(unittest.TestCase):
    """The committed KG is reproducible from the committed candidates."""

    def setUp(self):
        self.prof = load_profile(PROFILE)
        self.cand = json.loads((KG_DIR / "candidates.json").read_text(encoding="utf-8"))

    def test_rebuild_is_identical(self):
        kg = kg_document(self.prof, self.cand)
        frozen = json.loads((KG_DIR / "kg.json").read_text(encoding="utf-8"))
        self.assertEqual(kg, frozen)
        self.assertEqual(to_cypher(kg), (KG_DIR / "kg.cypher").read_text(encoding="utf-8"))
        self.assertEqual((kg["n_nodes"], kg["n_edges"]), (27, 38))

    def test_profile_hash_matches(self):
        self.assertEqual(self.cand["profile_sha256"], self.prof.sha256(),
                         "profile changed after the build: rerun cli.py build")

    def test_every_edge_has_provenance(self):
        kg = kg_document(self.prof, self.cand)
        for e in kg["edges"]:
            self.assertTrue(e["sources"] and e["rule"] and e["confidence"] and e["evidence"], e)
        self.assertTrue(all(c["passed"] for c in run_python_checks(kg)))

    def test_cypher_statements_autonomous(self):
        kg = kg_document(self.prof, self.cand)
        for st in statements(kg):
            self.assertTrue(st.endswith(";"))
            self.assertEqual(st.count(";"), 1)
            self.assertNotIn(":Service ", st)
            self.assertNotIn("//", st.split('"')[0])

    def test_report_numbers_reproduce(self):
        res = V.validate(self.prof, KG_DIR, REFERENCE, KG_DIR / "s4_observed_all.json")
        frozen = json.loads(REPORT.read_text(encoding="utf-8"))
        self.assertEqual(res["prf"], frozen["prf"])
        self.assertEqual(res["reference"]["sizes"], frozen["reference"]["sizes"])
        self.assertEqual(res["drift"], frozen["drift"])


class ConstraintTest(unittest.TestCase):
    def setUp(self):
        prof = load_profile(PROFILE)
        cand = json.loads((KG_DIR / "candidates.json").read_text(encoding="utf-8"))
        self.kg = kg_document(prof, cand)

    def failed(self, kg):
        return {c["id"] for c in run_python_checks(kg) if not c["passed"]}

    def test_clean(self):
        self.assertEqual(self.failed(self.kg), set())

    def test_violations_detected(self):
        kg = copy.deepcopy(self.kg)
        kg["edges"][0]["sources"] = []
        kg["edges"].append({**[e for e in kg["edges"] if e["type"] == "OWNS_DB"][0], "src": "Frontend"})
        kg["nodes"].append({"label": "Service", "name": "Orphan", "kind": "service"})
        call = next(e for e in kg["edges"] if e["type"] == "CALLS")
        kg["edges"].append({**call, "method": "Missing"})
        kg["edges"].append({**call, "dst": call["src"]})
        kg["edges"].append({**call, "dst": "RedisCart"})
        owner = next(e for e in kg["edges"] if e["type"] == "OWNS_DB")
        owner["evidence"] = [{"source": "S1", "kind": "env_var", "ref": "x", "detail": "d"}]
        self.assertEqual(self.failed(kg), {"K1", "K3", "K4", "K5", "K6", "K7", "K8", "K9"})


class ValidatorTest(unittest.TestCase):
    def test_prf(self):
        m = V.prf({(1,), (2,), (3,)}, {(2,), (3,), (4,), (5,)})
        self.assertEqual((m["tp"], m["fp"], m["fn"]), (2, 1, 2))
        self.assertAlmostEqual(m["precision"], 2 / 3)
        self.assertAlmostEqual(m["recall"], 0.5)
        self.assertAlmostEqual(m["f1"], 2 * (2 / 3) * 0.5 / (2 / 3 + 0.5))
        self.assertIsNone(V.prf(set(), {(1,)})["precision"])

    def test_kappa(self):
        u = set(range(10))
        k = V.cohen_kappa({0, 1, 2}, {0, 1, 3}, u)
        # po = 8/10, pe = .3*.3 + .7*.7 = .58 -> kappa = .22/.42
        self.assertAlmostEqual(k["kappa"], 0.22 / 0.42)
        self.assertAlmostEqual(V.cohen_kappa({1}, {1}, u)["kappa"], 1.0)

    def test_reference_adjudication(self):
        observed = {"client": [{"src": "A", "dst": "B", "method": "m"}], "parent_child": []}
        ref = {"calls": [{"src": "A", "dst": "B", "method": "m"}, {"src": "A", "dst": "B", "method": "n"}],
               "dependencies": [{"src": "L", "dst": "A"}],
               "adjudication": [{"level": "method", "edge": ["A", "B", "n"], "decision": "exclude",
                                 "rationale": "r"}]}
        r = V.build_reference(ref, observed)
        self.assertEqual(r["final"]["method"], {("A", "B", "m")})
        self.assertEqual(r["missing_adjudication"], [{"level": "service_pair", "edge": ["L", "A"]}])


class InterAnnotatorTest(unittest.TestCase):
    """Inter-annotator agreement (FR9.1): discovery, schemas, kappa, per-annotator P/R/F1."""

    def setUp(self):
        self.prof = load_profile(PROFILE)
        self.cand = json.loads((KG_DIR / "candidates.json").read_text(encoding="utf-8"))
        self.contract = self.cand["s3"]["contract"]

    def _write(self, d: Path, name: str, doc) -> Path:
        p = d / name
        p.write_text(yaml.safe_dump(doc), encoding="utf-8")
        return p

    def test_datastore_schemas_are_equivalent(self):
        a = V.manual_reference({"datastores": [{"type": "USES_DB", "src": "S", "dst": "D"}]})
        b = V.manual_reference({"datastores": [{"relation": "USES_DB", "service": "S", "datastore": "D"}]})
        self.assertEqual(a["datastore"], b["datastore"])
        self.assertEqual(V.manual_reference({"calls": [], "dependencies": None})["method"], set())

    def test_discovery_picks_new_files_and_skips_template(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            ref = self._write(d, "ob.yaml", {"annotator": "A1", "calls": []})
            self._write(d, "ob_a2.yaml", {"annotator": "A2", "calls": []})
            self._write(d, "ob_human_TEMPLATE.yaml", {"annotator": "H (author)", "calls": []})
            self._write(d, "ob_annotator_adjudication.yaml", {"adjudication": []})
            self.assertEqual([p.name for p in V.discover_annotations(ref)], ["ob.yaml", "ob_a2.yaml"])
            self._write(d, "ob_human.yaml", {"annotator": "H (author)", "calls": []})
            self.assertEqual([p.name for p in V.discover_annotations(ref)],
                             ["ob.yaml", "ob_a2.yaml", "ob_human.yaml"])
            self.assertEqual(V.discover_annotations(ref, [d / "ob_a2.yaml"]), [d / "ob_a2.yaml"])

    def test_kappa_disagreements_and_adjudication(self):
        call = {"src": "Frontend", "dst": "CartService", "method": "GetCart"}
        extra = {"src": "Frontend", "dst": "CartService", "method": "AddItem"}
        ds = {"type": "USES_DB", "src": "CartService", "dst": "RedisCart"}
        var = {v: {"service_pair": {("Frontend", "CartService")}, "method": {("Frontend", "CartService", "GetCart")},
                   "datastore": {("USES_DB", "CartService", "RedisCart")}} for v in ("fused", "fused_without_S4")}
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            a = self._write(d, "x.yaml", {"annotator": "A1 (x)", "calls": [call], "datastores": [ds]})
            b = self._write(d, "x_b.yaml", {"annotator": "H (author)", "calls": [call, extra],
                                            "datastores": [{"relation": "USES_DB", "service": "CartService",
                                                            "datastore": "RedisCart"}]})
            adj = self._write(d, "adj.yaml", {"adjudication": [
                {"level": "method", "edge": ["Frontend", "CartService", "AddItem"], "decision": "include",
                 "corrects": "A1", "rationale": "r"},
                {"level": "method", "edge": ["X", "Y", "Z"], "decision": "exclude", "rationale": "stale"}]})
            r = V.inter_annotator(self.prof, self.contract, var, [a, b], adj)
        self.assertEqual([x["label"] for x in r["annotators"]], ["A1", "H"])
        lv = r["pairs"][0]["levels"]
        self.assertAlmostEqual(lv["service_pair"]["kappa"], 1.0)
        self.assertAlmostEqual(lv["datastore"]["kappa"], 1.0)
        self.assertEqual(lv["datastore"]["n"], 2 * len(self.prof.services) * len(self.prof.datastores))
        m = lv["method"]
        self.assertEqual((m["both"], m["only_a"], m["only_b"]), (1, 0, 1))
        n = m["n"]
        po, pe = (n - 1) / n, (1 / n) * (2 / n) + (1 - 1 / n) * (1 - 2 / n)
        self.assertAlmostEqual(m["kappa"], (po - pe) / (1 - pe))
        self.assertEqual(m["disagreements"], [{"edge": ["Frontend", "CartService", "AddItem"], "present_in": "H",
                                               "absent_in": "A1", "decision": "include", "rationale": "r"}])
        self.assertEqual(r["missing_adjudication"], [])
        self.assertEqual(r["stale_adjudication"], [{"level": "method", "edge": ["X", "Y", "Z"]}])
        self.assertEqual(r["prf_vs_annotator"]["A1"]["fused"]["method"]["f1"], 1.0)
        self.assertAlmostEqual(r["prf_vs_annotator"]["H"]["fused"]["method"]["recall"], 0.5)

    def test_frozen_report_inter_annotator_reproduces(self):
        res = V.validate(self.prof, KG_DIR, REFERENCE, KG_DIR / "s4_observed_all.json")
        frozen = json.loads(REPORT.read_text(encoding="utf-8"))["inter_annotator"]
        ia = res["inter_annotator"]
        self.assertEqual(ia["pairs"], frozen["pairs"])
        self.assertEqual(ia["prf_vs_annotator"], frozen["prf_vs_annotator"])
        self.assertEqual(ia["missing_adjudication"], [])
        labels = [x["label"] for x in ia["annotators"]]
        self.assertEqual(labels[:2], ["A1", "A2"])

    def test_template_holds_no_answers(self):
        ref_dir = REFERENCE.parent
        tpl = yaml.safe_load((ref_dir / "ob_human_TEMPLATE.yaml").read_text(encoding="utf-8"))
        self.assertEqual(tpl["annotator"], "H (author)")
        for k in ("calls", "dependencies", "datastores", "excluded"):
            self.assertEqual(tpl[k], [], k)
        a2 = yaml.safe_load((ref_dir / "ob_a2.yaml").read_text(encoding="utf-8"))
        self.assertEqual(set(tpl), set(a2))
        text = (ref_dir / "ob_human_TEMPLATE.yaml").read_text(encoding="utf-8") \
            + (ref_dir / "ANNOTATION_GUIDE.md").read_text(encoding="utf-8")
        for c in a2["calls"]:
            self.assertNotIn(c["evidence"], text)


class LoaderGuardTest(unittest.TestCase):
    class _S:
        def __init__(self, total, foreign):
            self.vals = [total, foreign]

        def run(self, *_a, **_k):
            v = self.vals.pop(0)

            class R:
                def single(self_inner):
                    return {"c": v}
            return R()

    def test_refuses_foreign_graph(self):
        with self.assertRaises(LoadRefused):
            guard_graph(self._S(73, 73), "RE2-OB")
        self.assertEqual(guard_graph(self._S(27, 0), "RE2-OB"), 27)


def _tree_sitter():
    try:
        import tree_sitter_language_pack as t
        t.get_parser("go")
        return t.get_parser
    except Exception:
        return None


@unittest.skipUnless(_tree_sitter(), "tree-sitter-language-pack not available (optional; run with uv --with)")
class TreeSitterTest(unittest.TestCase):
    def test_s2_and_s3_on_fixture(self):
        from agent_v2.kg.sources import s2_code, s3_contract
        prof = load_profile(PROFILE)
        gp = _tree_sitter()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "protos").mkdir()
            (root / "protos" / "demo.proto").write_text(
                'syntax = "proto3"; package hipstershop;\n'
                "service CartService { rpc GetCart(A) returns (B) {} rpc EmptyCart(A) returns (B) {} }\n"
                "service ProductCatalogService { rpc ListProducts(A) returns (B) {} }\n"
                "service RecommendationService { rpc ListRecommendations(A) returns (B) {} }\n", encoding="utf-8")
            fe = root / "src" / "frontend"
            fe.mkdir(parents=True)
            (fe / "rpc.go").write_text(textwrap.dedent("""
                package main
                func f() {
                    r, err := pb.NewCartServiceClient(fe.c).
                        GetCart(ctx, nil)
                    cl := pb.NewCartServiceClient(fe.c)
                    cl.EmptyCart(ctx, nil)
                    h := healthpb.NewHealthClient(fe.c)
                    h.Check(ctx, nil)
                }
                """), encoding="utf-8")
            (fe / "rpc_test.go").write_text("package main\nfunc g(){ pb.NewCartServiceClient(c).GetCart(x) }\n",
                                            encoding="utf-8")
            rec = root / "src" / "recommendationservice"
            rec.mkdir(parents=True)
            (rec / "server.py").write_text(
                "stub = demo_pb2_grpc.ProductCatalogServiceStub(ch)\n"
                "def f():\n    return stub.ListProducts(x)\n", encoding="utf-8")
            (rec / "client.py").write_text(
                "s = demo_pb2_grpc.RecommendationServiceStub(ch)\ns.ListRecommendations(r)\n", encoding="utf-8")
            cart = root / "src" / "cartservice"
            cart.mkdir(parents=True)
            (cart / "Startup.cs").write_text(
                "class S { void C(IServiceCollection services) { services.AddStackExchangeRedisCache(o => {}); "
                "using SpannerConnection c = new(x); } }\n", encoding="utf-8")
            prof.raw["source"]["proto_files"] = ["protos/demo.proto"]
            s3 = s3_contract.extract(root, prof, gp)
            s2 = s2_code.extract(root, prof, s3["contract"], gp)
        self.assertEqual(s3["contract"]["CartService"], ["GetCart", "EmptyCart"])
        self.assertEqual(len(s3["candidates"]), 4)
        keys = {c.key() for c in s2["candidates"]}
        self.assertEqual(keys, {
            ("CALLS", "Frontend", "CartService", "GetCart"),
            ("CALLS", "Frontend", "CartService", "EmptyCart"),
            ("CALLS", "RecommendationService", "ProductCatalogService", "ListProducts"),
            ("USES_DB", "CartService", "RedisCart", ""),
        })
        self.assertEqual({x["reason"].split(" ")[0] for x in s2["dropped"]}, {"self", "driver"})
        self.assertEqual(s2["files_scanned"]["Frontend"], 1)  # *_test.go excluded


if __name__ == "__main__":
    unittest.main()
