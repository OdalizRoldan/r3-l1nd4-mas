"""Offline tests for the Sock Shop (RE2-SS) extensions of the v2 KG (spec 008 RCE-040).

REST routes of gorilla/mux and Spring Data REST, prefix routes, Node.js REST clients
(cross-file `require`, `util.format`, options objects), Spring `.properties` config files,
the k8s selector label, poly-repo source pins, the structural validation without a
reference, and the frozen SS artifacts. No Memgraph, no RCAEval data, no Sock Shop
checkout: synthetic fixtures plus the frozen artifacts in experiments/v2/kg/ss/.

Run: uv run pytest tests/v2/test_kg_v2_ss.py
"""
from __future__ import annotations

import copy
import json
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

from agent_v2.kg.build import kg_document
from agent_v2.kg.cypher import to_cypher
from agent_v2.kg.model import ProfileError, load_profile, validate_profile
from agent_v2.kg.sources import rest, s1_config
from agent_v2.kg.validator import validate as V
from agent_v2.kg.validator.constraints import run_python_checks

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "config" / "v2" / "profiles" / "ss_upstream.yaml"
CURATED = ROOT / "config" / "v2" / "profiles" / "ss_upstream.curated.yaml"
KG_DIR = ROOT / "experiments" / "v2" / "kg" / "ss"
STRUCTURAL = ROOT / "experiments" / "v2" / "kg_validation" / "ss_structural.json"
REF_DIR = ROOT / "agent_v2" / "kg" / "validator" / "reference"
TEMPLATE = REF_DIR / "ss_human_TEMPLATE.yaml"
GUIDE = REF_DIR / "ANNOTATION_GUIDE_SS.md"

try:
    import tree_sitter_language_pack as _tslp  # noqa: F401
    HAVE_TS = True
except ImportError:  # pragma: no cover - environment dependent
    HAVE_TS = False

H = rest.HOLE


class PrefixRouteTest(unittest.TestCase):
    def test_regex_variables_are_named_only(self):
        self.assertEqual(rest.join_path("/carts/{customerId:.*}/items", "{itemId:.*}"),
                         "/carts/{customerId}/items/{itemId}")
        self.assertEqual(rest.prefix_path("/customers"), "/customers/**")
        self.assertEqual(rest.prefix_path("/"), "/**")

    def test_prefix_matching_and_tie_break(self):
        eps = ["GET /customers/**", "GET /customers/{id}", "POST /customers", "DELETE /**", "GET /login"]
        # exact template beats prefix at equal literal count
        self.assertEqual(rest.match_endpoint("GET", "/customers/" + H, eps), ["GET /customers/{id}"])
        self.assertEqual(rest.match_endpoint("GET", "/customers/" + H + "/cards", eps), ["GET /customers/**"])
        self.assertEqual(rest.match_endpoint("GET", "/customers", eps), ["GET /customers/**"])
        self.assertEqual(rest.match_endpoint("DELETE", "/cards/" + H, eps), ["DELETE /**"])
        self.assertEqual(rest.match_endpoint("GET", "/other", eps), [])


@unittest.skipUnless(HAVE_TS, "tree-sitter-language-pack not installed")
class RouteParsersTest(unittest.TestCase):
    def setUp(self):
        import tree_sitter_language_pack as tslp
        self.gp = tslp.get_parser

    def test_gorilla_mux(self):
        src = textwrap.dedent('''
            package x
            func MakeHTTPHandler() http.Handler {
                r := mux.NewRouter().StrictSlash(false)
                r.Methods("GET").Path("/catalogue/{id}").Handler(a)
                r.Methods("GET").PathPrefix("/customers").Handler(b)
                r.Methods("DELETE").PathPrefix("/").Handler(c)
                r.Methods("POST").Path("/paymentAuth").Handler(d)
                r.Handle("/metrics", promhttp.Handler())
                return r
            }
        ''').encode()
        eps, unres = rest.gorilla_mux_endpoints(self.gp("go").parse(src).root_node)
        self.assertEqual(sorted((e["verb"], e["path"]) for e in eps),
                         [("DELETE", "/**"), ("GET", "/catalogue/{id}"), ("GET", "/customers/**"),
                          ("POST", "/paymentAuth")])
        self.assertEqual([u["reason"] for u in unres], ["route without Methods: no verb"])

    def test_spring_data_rest(self):
        src = textwrap.dedent('''
            @RepositoryRestResource(path = "orders", itemResourceRel = "order")
            public interface CustomerOrderRepository extends MongoRepository<CustomerOrder, String> {
                @RestResource(path = "customerId")
                List<CustomerOrder> findByCustomerId(@Param("custId") String id);
            }
            @RepositoryRestResource
            public interface ItemRepository extends MongoRepository<Item, String> { }
            @RepositoryRestResource(exported = false)
            public interface CartRepository extends MongoRepository<Cart, String> {
                List<Cart> findByCustomerId(@Param("custId") String id);
            }
        ''').encode()
        eps, unres = rest.spring_data_rest_endpoints(self.gp("java").parse(src).root_node)
        got = {f"{e['verb']} {e['path']}" for e in eps}
        self.assertIn("GET /orders/search/customerId", got)
        self.assertIn("GET /orders/{id}", got)
        self.assertIn("POST /items", got)
        self.assertFalse(any("cart" in g for g in got))
        self.assertEqual(len(got), 2 * 6 + 2)
        self.assertEqual(unres, [])

    def test_js_rest_calls_follow_require_and_util_format(self):
        from agent_v2.kg.sources import rest_js
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "api" / "cart").mkdir(parents=True)
            (root / "api" / "endpoints.js").write_text(textwrap.dedent('''
                (function (){
                  var util = require('util');
                  var domain = "";
                  process.argv.forEach(function (val) { var arg = val.split("="); domain = "." + arg[1]; });
                  module.exports = { cartsUrl: util.format("http://carts%s/carts", domain) };
                }());
            '''), encoding="utf-8")
            f = root / "api" / "cart" / "index.js"
            f.write_text(textwrap.dedent('''
                (function (){
                  var request = require("request"), endpoints = require("../endpoints");
                  app.delete("/cart", function (req, res, next) {
                    var custId = req.session.customerId;
                    var options = { uri: endpoints.cartsUrl + "/" + custId, method: 'DELETE' };
                    request(options, function (e, r, b) {});
                    request(endpoints.cartsUrl + "/" + custId + "/items", function (e, r, b) {});
                    request.get(req.body.link, function () {});
                  });
                }());
            '''), encoding="utf-8")
            parser = self.gp("javascript")
            spec = {"functions": {"request": "GET", "request.get": "GET"}}
            sites = list(rest_js.js_rest_calls(parser.parse(f.read_bytes()).root_node, spec, f, parser))
        got = [(s["verb"], s["urls"]) for s in sites]
        self.assertEqual(got, [("DELETE", ["http://carts/carts/" + H]),
                               ("GET", ["http://carts/carts/" + H + "/items"]),
                               ("GET", [H])])

    def test_js_driver_new_expression(self):
        from agent_v2.kg.sources import s2_code
        src = b'var RedisStore = require("connect-redis")(s); var x = { store: new RedisStore({host: "session-db"}) };'
        root = self.gp("javascript").parse(src).root_node
        hits = list(s2_code._drivers(root, "javascript", [{"kind": "type", "name": "RedisStore", "engine": "redis"}]))
        self.assertEqual(len(hits), 1)


class ConfigAndProfileTest(unittest.TestCase):
    def test_properties_placeholders_and_comments(self):
        text = "server.port=${port:8081}\n# spring.rabbitmq.host=old\nspring.data.mongodb.uri=mongodb://${db:carts-db}:27017/data\n"
        self.assertEqual(s1_config._properties(text),
                         [(1, "server.port", "8081"), (3, "spring.data.mongodb.uri", "mongodb://carts-db:27017/data")])

    def test_s1_selector_label_and_properties(self):
        raw = copy.deepcopy(load_profile(PROFILE).raw)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = root / raw["source"]["manifests_dir"]
            m.mkdir(parents=True)
            (m / "a.yaml").write_text(textwrap.dedent('''
                apiVersion: apps/v1
                kind: Deployment
                metadata: {name: user}
                spec: {template: {spec: {containers: [{name: user, env: [{name: mongo, value: "user-db:27017"}]}]}}}
                ---
                apiVersion: v1
                kind: Service
                metadata: {name: user-db}
                spec: {selector: {name: user-db}}
            '''), encoding="utf-8")
            props = root / "carts" / "src" / "main" / "resources"
            props.mkdir(parents=True)
            (props / "application.properties").write_text(
                "spring.data.mongodb.uri=mongodb://${db:carts-db}:27017/data\n"
                "spring.zipkin.baseUrl=http://${zipkin:zipkin}:9411/\n", encoding="utf-8")
            p = root / "p.yaml"
            p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
            out = s1_config.extract(root, load_profile(p))
        got = sorted((c.type, c.src, c.dst) for c in out["candidates"])
        self.assertEqual(got, [("USES_DB", "Carts", "CartsDb"), ("USES_DB", "User", "UserDb")])
        self.assertEqual([u["value"] for u in out["unresolved_env"]], ["http://zipkin:9411/"])

    def test_profile_rest_contract_and_service_repos(self):
        raw = load_profile(PROFILE).raw
        self.assertEqual(raw["contract"]["kind"], "rest")
        bad = copy.deepcopy(raw)
        bad["contract"]["parsers"] = ["graphql"]
        with self.assertRaises(ProfileError):
            validate_profile(bad)
        bad = copy.deepcopy(raw)
        bad["source"]["service_repos"][0]["commit"] = "0.3.12"
        with self.assertRaises(ProfileError):
            validate_profile(bad)
        self.assertEqual(raw["memgraph"]["bolt_uri"], "bolt://localhost:7690")
        self.assertEqual(len(raw["source"]["service_repos"]), 8)

    def test_profile_matches_l0_entities(self):
        from agent_v2.evidence.entities import CANDIDATES, kind
        prof = load_profile(PROFILE)
        self.assertEqual({s["k8s"] for s in prof.services}, set(CANDIDATES["SS"]))
        for d in prof.datastores:
            self.assertEqual(kind("SS", d["metric_entity"]), "datastore", d)

    def test_deployment_conformance_declared_extras(self):
        prof = load_profile(PROFILE)
        with tempfile.TemporaryDirectory() as d:
            case = Path(d) / "RE2-SS" / "carts_cpu" / "1"
            case.mkdir(parents=True)
            (case / "inject_time.txt").write_text("1")
            (case / "pod-node-1.csv").write_text(
                "POD,NODE_NAME\ncarts-7d648bc7b8-q2xtl,n\nloadgenerator-564d55cfcb-zq9zm,n\n")
            c = V.deployment_conformance(Path(d), prof, ["carts"])
        self.assertEqual(c["n_cases"], 1)
        self.assertFalse(c["match"])
        self.assertTrue(c["match_with_declared_extras"])


class FrozenSsArtifactTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prof = load_profile(PROFILE)
        cls.cand = json.loads((KG_DIR / "candidates.json").read_text(encoding="utf-8"))
        cls.kg = json.loads((KG_DIR / "kg.json").read_text(encoding="utf-8"))

    def test_rebuild_is_identical(self):
        self.assertEqual(kg_document(self.prof, self.cand), self.kg)
        self.assertEqual(to_cypher(self.kg), (KG_DIR / "kg.cypher").read_text(encoding="utf-8"))

    def test_profile_hash_and_pins(self):
        self.assertEqual(self.cand["profile_sha256"], self.prof.sha256())
        self.assertEqual(len(self.cand["source"]["service_repos"]), 8)

    def test_counts_no_s4_and_constraints(self):
        self.assertEqual((self.kg["n_nodes"], self.kg["n_edges"]), (61, 79))
        self.assertEqual(self.kg["edge_counts"], {"CALLS": 25, "EXPOSES": 47, "USES_DB": 7})
        self.assertIsNone(self.cand["s4_input"])
        self.assertFalse(any(c["source"] == "S4" for c in self.cand["candidates"]))
        self.assertTrue(all(c["passed"] for c in run_python_checks(self.kg)))
        names = {n["name"] for n in self.kg["nodes"]}
        self.assertNotIn("LoadGenerator", names)

    def test_curated_edges_are_approved(self):
        cur = yaml.safe_load(CURATED.read_text(encoding="utf-8"))["edges"]
        self.assertTrue(cur)
        self.assertTrue(all("approved by the author 2026-12-23" in e["author"] for e in cur))
        s5 = [e for e in self.kg["edges"] if "S5" in e["sources"]]
        self.assertEqual(len(s5), len(cur))
        self.assertTrue(all(e["confidence"] == "curated" and e["rule"] == "R-CUR" for e in s5))
        # without S5 the KG still validates (K4: no node left dangling)
        no_s5 = kg_document(self.prof, self.cand, exclude=["S5"])
        self.assertEqual(no_s5["n_edges"], self.kg["n_edges"] - len(cur))
        self.assertTrue(all(c["passed"] for c in run_python_checks(no_s5)))

    def test_structural_report_reproduces(self):
        rep = json.loads(STRUCTURAL.read_text(encoding="utf-8"))
        res = V.structural(self.prof, KG_DIR)
        self.assertEqual(res["kg"], rep["kg"])
        self.assertEqual(res["edge_set_sizes"], rep["edge_set_sizes"])
        self.assertTrue(all(c["passed"] for c in rep["constraints"]))
        self.assertTrue(rep["deployment_conformance"]["match_with_declared_extras"])

    def test_validate_with_a_reference_works(self):
        """Once the author's ss_human.yaml exists the normal validator runs on it."""
        with tempfile.TemporaryDirectory() as d:
            ref = Path(d) / "ss_x.yaml"
            ref.write_text(yaml.safe_dump({
                "system": "RE2-SS", "annotator": "synthetic",
                "calls": [{"src": "FrontEnd", "dst": "Carts", "method": "GET /carts/{customerId}/items"}],
                "dependencies": [], "excluded": [],
                "datastores": [{"service": "User", "datastore": "UserDb", "relation": "USES_DB"}]}),
                encoding="utf-8")
            res = V.validate(self.prof, KG_DIR, ref, None)
        self.assertEqual(res["prf"]["fused"]["method"]["recall"], 1.0)
        self.assertEqual(res["prf"]["fused"]["datastore"]["tp"], 1)

    def test_template_and_guide_hold_no_answers(self):
        t = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(t["system"], "RE2-SS")
        self.assertEqual(t["source_commit"], self.prof.raw["source"]["commit"])
        self.assertEqual(t["service_commits"], {r["dir"]: r["commit"] for r in self.prof.raw["source"]["service_repos"]})
        for k in ("calls", "dependencies", "datastores", "excluded"):
            self.assertEqual(t[k], [])
        guide = GUIDE.read_text(encoding="utf-8")
        # the guide names no KG edge: no "<Service> -> <Service>" between two real nodes
        nodes = [n["name"] for n in self.kg["nodes"] if n["kind"] in ("service", "datastore")]
        for a in nodes:
            for b in nodes:
                self.assertNotIn(f"{a} -> {b}", guide)


if __name__ == "__main__":
    unittest.main()
