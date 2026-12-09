"""Offline tests for the Train Ticket (RE2-TT) extensions of the v2 KG (spec 008 RCE-030).

REST contract (Spring MVC mappings), REST client calls, service config files
(Spring YAML, nginx), datastore identity with several instances of one engine,
the validator without a trace part, and the frozen TT artifacts. No Memgraph,
no RCAEval data, no Train Ticket checkout: synthetic fixtures plus the frozen
artifacts in experiments/v2/kg/tt/.

Run: uv run python -m unittest discover -s tests/v2 -t .
"""
from __future__ import annotations

import copy
import json
import tempfile
import textwrap
import unittest
from pathlib import Path

from agent_v2.kg.build import kg_document
from agent_v2.kg.cypher import to_cypher
from agent_v2.kg.model import ProfileError, load_profile, validate_profile
from agent_v2.kg.sources import rest, s1_config
from agent_v2.kg.validator import validate as V
from agent_v2.kg.validator.constraints import run_python_checks

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "config" / "v2" / "profiles" / "tt_v010.yaml"
KG_DIR = ROOT / "experiments" / "v2" / "kg" / "tt"
REPORT = ROOT / "experiments" / "v2" / "kg_validation" / "tt.json"
REFERENCE = ROOT / "agent_v2" / "kg" / "validator" / "reference" / "tt.yaml"
TEMPLATE = ROOT / "agent_v2" / "kg" / "validator" / "reference" / "tt_human_TEMPLATE.yaml"

try:
    import tree_sitter_language_pack as _tslp  # noqa: F401
    HAVE_TS = True
except ImportError:  # pragma: no cover - environment dependent
    HAVE_TS = False


def mini_profile(tmp: Path) -> "object":
    """A 3-service REST profile written to `tmp` (same keys as tt_v010.yaml)."""
    raw = copy.deepcopy(load_profile(PROFILE).raw)
    raw["services"] = [
        {"name": "TsUiDashboard", "k8s": "ts-ui-dashboard", "language": "nginx", "src": "ts-ui-dashboard"},
        {"name": "TsOrderService", "k8s": "ts-order-service", "language": "java", "src": "ts-order-service"},
        {"name": "TsRebookService", "k8s": "ts-rebook-service", "language": "java", "src": "ts-rebook-service"},
        {"name": "TsVoucherService", "k8s": "ts-voucher-service", "language": "python", "src": "ts-voucher-service"},
    ]
    raw["datastores"] = [
        {"name": "TsOrderMongo", "k8s": "ts-order-mongo", "engine": "mongodb"},
        {"name": "TsRebookMongo", "k8s": "ts-rebook-mongo", "engine": "mongodb"},
        {"name": "TsVoucherMysql", "k8s": "ts-voucher-mysql", "engine": "mysql"},
    ]
    p = tmp / "p.yaml"
    import yaml
    p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return load_profile(p)


class RestHelpersTest(unittest.TestCase):
    def test_join_and_ids(self):
        self.assertEqual(rest.join_path("api/v1/x", "/a/{id}"), "/api/v1/x/a/{id}")
        self.assertEqual(rest.join_path("/api/v1/x", ""), "/api/v1/x")
        self.assertEqual(rest.split_method_id("GET /a/{b}"), ("GET", "/a/{b}"))

    def test_parse_url(self):
        H = rest.HOLE
        self.assertEqual(rest.parse_url("http://ts-a:1/p/" + H), ("ts-a", "/p/" + H))
        self.assertEqual(rest.parse_url("http://ts-a:1"), ("ts-a", "/"))
        self.assertIsNone(rest.parse_url(H + "/p"))
        self.assertIsNone(rest.parse_url("http://" + H + ":1/p"))

    def test_match_endpoint(self):
        H = rest.HOLE
        eps = ["GET /api/o/{id}", "GET /api/o/refresh", "POST /api/o", "GET /api/o/{a}/{b}"]
        self.assertEqual(rest.match_endpoint("GET", "/api/o/" + H, eps), ["GET /api/o/{id}"])
        # a literal segment prefers the literal mapping (Spring specificity)
        self.assertEqual(rest.match_endpoint("GET", "/api/o/refresh", eps), ["GET /api/o/refresh"])
        self.assertEqual(rest.match_endpoint("GET", "/api/o/123", eps), ["GET /api/o/{id}"])
        self.assertEqual(rest.match_endpoint("POST", "/api/o/" + H, eps), [])  # wrong verb/shape
        self.assertEqual(rest.match_endpoint("POST", "/api/o/", eps), ["POST /api/o"])  # trailing slash
        self.assertEqual(rest.match_endpoint("GET", "/api/o/x?y=1", eps), ["GET /api/o/{id}"])  # query


@unittest.skipUnless(HAVE_TS, "tree-sitter-language-pack not installed")
class RestTreeSitterTest(unittest.TestCase):
    def setUp(self):
        import tree_sitter_language_pack as tslp
        self.gp = tslp.get_parser

    def test_spring_endpoints(self):
        src = textwrap.dedent('''
            @RestController
            @RequestMapping("api/v1/orderservice")
            public class OrderController {
                @GetMapping(path = "/order/{orderId}") public X a() { return null; }
                @PostMapping public X b() { return null; }
                @GetMapping({"/x", "/y"}) public X c() { return null; }
                @RequestMapping(value = "/z", method = RequestMethod.PUT) public X d() { return null; }
                public X helper() { return null; }
            }
            class NotAController { @GetMapping("/no") public X e() { return null; } }
        ''').encode()
        eps, unres = rest.spring_endpoints(self.gp("java").parse(src).root_node)
        got = sorted((e["verb"], e["path"]) for e in eps)
        self.assertEqual(got, [("GET", "/api/v1/orderservice/order/{orderId}"), ("GET", "/api/v1/orderservice/x"),
                               ("GET", "/api/v1/orderservice/y"), ("POST", "/api/v1/orderservice"),
                               ("PUT", "/api/v1/orderservice/z")])
        self.assertEqual(unres, [])

    def test_java_url_evaluation(self):
        H = rest.HOLE
        src = textwrap.dedent('''
            class S {
                private static final String BASE = "http://ts-user-service:12342/api/v1/users";
                String a(String id) { return restTemplate.exchange(BASE + "/" + id, HttpMethod.DELETE, e, X.class); }
                String b(String tripId) {
                    String url = "";
                    if (tripId.charAt(0) == 'G') { url = "http://ts-travel-service:1/t/" + tripId; }
                    else { url = "http://ts-travel2-service:2/t/" + tripId; }
                    return restTemplate.exchange(url, HttpMethod.GET, e, X.class);
                }
                String c() { return restTemplate.getForObject("http://ts-x:1/greet", Boolean.class); }
                String d() { return other.exchange("http://ts-x:1/no", HttpMethod.GET, e, X.class); }
            }
        ''').encode()
        spec = {"receiver": r"(?i)^(this\.)?resttemplate$", "verb_arg": 1,
                "methods": {"exchange": "arg", "getForObject": "GET"}}
        sites = list(rest.java_rest_calls(self.gp("java").parse(src).root_node, spec))
        self.assertEqual(len(sites), 3)
        self.assertEqual((sites[0]["verb"], sites[0]["urls"]),
                         ("DELETE", ["http://ts-user-service:12342/api/v1/users/" + H]))
        self.assertEqual(sites[1]["verb"], "GET")
        self.assertEqual(sorted(sites[1]["urls"]), ["http://ts-travel-service:1/t/" + H,
                                                    "http://ts-travel2-service:2/t/" + H])
        self.assertEqual((sites[2]["verb"], sites[2]["urls"]), ("GET", ["http://ts-x:1/greet"]))

    def test_python_url_evaluation(self):
        H = rest.HOLE
        src = textwrap.dedent('''
            def q(orderId, type):
                if type == 0:
                    url = 'http://ts-order-other-service:12032/api/o/' + orderId
                else:
                    url = 'http://ts-order-service:12031/api/o/' + orderId
                req = urllib.request.Request(url=url, headers=h)
        ''').encode()
        spec = {"url_keyword": "url", "functions": {"urllib.request.Request": "GET"}}
        sites = list(rest.python_rest_calls(self.gp("python").parse(src).root_node, spec))
        self.assertEqual(len(sites), 1)
        self.assertEqual(sorted(sites[0]["urls"]), ["http://ts-order-other-service:12032/api/o/" + H,
                                                    "http://ts-order-service:12031/api/o/" + H])

    def test_s1_s2_s3_on_fixture(self):
        from agent_v2.kg.build import extract_all
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            prof = mini_profile(root)
            (root / "deployment/kubernetes-manifests/quickstart-k8s").mkdir(parents=True)
            (root / "deployment/kubernetes-manifests/quickstart-k8s/m.yml").write_text(textwrap.dedent('''
                apiVersion: apps/v1
                kind: Deployment
                metadata: {name: ts-order-service}
                spec: {template: {spec: {containers: [{name: c}]}}}
            '''), encoding="utf-8")
            o = root / "ts-order-service/src/main/java/order"
            (o / "controller").mkdir(parents=True)
            (o / "repository").mkdir(parents=True)
            (o / "controller/OrderController.java").write_text(textwrap.dedent('''
                @RestController
                @RequestMapping("/api/v1/orderservice")
                public class OrderController {
                    @GetMapping(path = "/order/{orderId}") public X g() { return null; }
                    @DeleteMapping(path = "/order/{orderId}") public X del() { return null; }
                }
            '''), encoding="utf-8")
            (o / "repository/OrderRepository.java").write_text(
                "public interface OrderRepository extends MongoRepository<Order, String> {}\n", encoding="utf-8")
            res = root / "ts-order-service/src/main/resources"
            res.mkdir(parents=True)
            (res / "application.yml").write_text(
                "spring:\n  data:\n    mongodb:\n      host: ts-order-mongo\n#      host: ts-rebook-mongo\n",
                encoding="utf-8")
            r = root / "ts-rebook-service/src/main/java/rebook"
            r.mkdir(parents=True)
            (r / "RebookServiceImpl.java").write_text(textwrap.dedent('''
                class RebookServiceImpl {
                    X a(String id) { return restTemplate.exchange("http://ts-order-service:12031/api/v1/orderservice/order/" + id, HttpMethod.GET, e, X.class); }
                    X b(String id) { return restTemplate.exchange("http://ts-order-service:12031/api/v1/orderservice/order/" + id, HttpMethod.POST, e, X.class); }
                    X c() { return restTemplate.getForObject("http://rest-service-external:16100/greet", Boolean.class); }
                }
            '''), encoding="utf-8")
            (root / "ts-rebook-service/src/test/java").mkdir(parents=True)
            (root / "ts-rebook-service/src/test/java/T.java").write_text(
                'class T { X t() { return restTemplate.exchange("http://ts-order-service:1/api/v1/orderservice/order/1", HttpMethod.DELETE, e, X.class); } }\n',
                encoding="utf-8")
            v = root / "ts-voucher-service"
            v.mkdir(parents=True)
            (v / "server.py").write_text(textwrap.dedent('''
                def f():
                    config = {'host': 'ts-voucher-mysql', 'port': 3306}
                    conn = pymysql.connect(**config)
                    sql = "CREATE TABLE if not exists voucherservice.voucher (id int)"
            '''), encoding="utf-8")
            ui = root / "ts-ui-dashboard"
            ui.mkdir(parents=True)
            (ui / "nginx.conf").write_text(textwrap.dedent('''
                http { server {
                  location /api/v1/orderservice/order/refresh {
                    proxy_pass   http://ts-order-service:12031;
                  }
                  # location /x { proxy_pass http://ts-rebook-service:1; }
                  location /ext { proxy_pass http://external-host:80; }
                } }
            '''), encoding="utf-8")
            (ui / "static").mkdir()
            (ui / "static/app.js").write_text("fetch('http://ts-order-service:1/x');\n", encoding="utf-8")
            doc = extract_all(prof, root, None, self.gp)
        keys = {(c["source"], c["type"], c["src"], c["dst"], c["method"] or "") for c in doc["candidates"]}
        self.assertEqual(keys, {
            ("S1", "USES_DB", "TsOrderService", "TsOrderMongo", ""),
            ("S1", "DEPENDS_ON", "TsUiDashboard", "TsOrderService", ""),
            ("S2", "CALLS", "TsRebookService", "TsOrderService", "GET /api/v1/orderservice/order/{orderId}"),
            ("S2", "DEPENDS_ON", "TsRebookService", "TsOrderService", ""),        # POST: no endpoint
            ("S2", "USES_DB", "TsOrderService", "TsOrderMongo", ""),             # identity from S1 config
            ("S2", "USES_DB", "TsVoucherService", "TsVoucherMysql", ""),
            ("S2", "OWNS_DB", "TsVoucherService", "TsVoucherMysql", ""),          # DDL next to the driver
            ("S3", "EXPOSES", "TsOrderService", "TsOrderService.GET /api/v1/orderservice/order/{orderId}",
             "GET /api/v1/orderservice/order/{orderId}"),
            ("S3", "EXPOSES", "TsOrderService", "TsOrderService.DELETE /api/v1/orderservice/order/{orderId}",
             "DELETE /api/v1/orderservice/order/{orderId}"),
        })
        self.assertIsNone(doc["s4_input"])
        reasons = sorted(u["reason"] for u in doc["s2"]["unresolved"])
        self.assertEqual(reasons, ["host is not a deployed workload", "no endpoint of the callee matches"])
        self.assertEqual([u["value"] for u in doc["s1"]["unresolved_env"]], ["http://external-host:80"])
        drv = next(c for c in doc["candidates"] if c["kind"] == "driver" and c["src"] == "TsOrderService")
        self.assertIn("own configuration (S1)", drv["detail"])
        kg = kg_document(prof, doc)
        self.assertEqual(kg["edge_counts"], {"CALLS": 1, "DEPENDS_ON": 1, "EXPOSES": 2, "OWNS_DB": 1, "USES_DB": 2})
        self.assertEqual(run_python_checks(kg)[2]["passed"], True)


class ConfigFileTest(unittest.TestCase):
    def test_nginx_tokens(self):
        conf = "location /a {\n proxy_pass http://ts-a:1; # c\n}\n# location /b { proxy_pass http://ts-b:1; }\n" \
               "location /c { proxy_pass  http://ts-c:2/x ; }\n"
        self.assertEqual(s1_config._nginx_proxies(conf),
                         [(2, "/a", "http://ts-a:1"), (5, "/c", "http://ts-c:2/x")])


class ProfileTtTest(unittest.TestCase):
    def test_real_profile(self):
        p = load_profile(PROFILE)
        self.assertEqual(p.system, "RE2-TT")
        self.assertEqual(p.bolt_uri, "bolt://localhost:7690")
        self.assertEqual(p.contract_kind, "spring_mvc")
        self.assertNotIn("trace", p.raw)
        self.assertEqual(len(p.services), 42)
        self.assertEqual(len(p.datastores), 22)
        # node name = PascalCase of the k8s name; lowercase normalises to the k8s name
        for s in p.services + p.datastores:
            self.assertEqual(s["name"].lower(), s["k8s"].replace("-", ""))
        self.assertEqual(p.by_contract_unit()["ts-order-service"], "TsOrderService")

    def test_unknown_contract_kind_rejected(self):
        raw = copy.deepcopy(load_profile(PROFILE).raw)
        raw["contract"] = {"kind": "graphql"}
        with self.assertRaises(ProfileError):
            validate_profile(raw)


class ValidatorWithoutTracesTest(unittest.TestCase):
    def test_reference_is_manual_only(self):
        ref = {"calls": [{"src": "A", "dst": "B", "method": "GET /x"}],
               "dependencies": [{"src": "U", "dst": "B"}],
               "datastores": [{"type": "USES_DB", "src": "B", "dst": "D"}]}
        r = V.build_reference(ref, None)
        self.assertEqual(r["final"]["service_pair"], {("A", "B"), ("U", "B")})
        self.assertEqual(r["final"]["method"], {("A", "B", "GET /x")})
        self.assertEqual(r["disagreements"], {lvl: [] for lvl in V.LEVELS})
        self.assertEqual(r["missing_adjudication"], [])


class FrozenTtArtifactTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prof = load_profile(PROFILE)
        cls.cand = json.loads((KG_DIR / "candidates.json").read_text(encoding="utf-8"))
        cls.kg = json.loads((KG_DIR / "kg.json").read_text(encoding="utf-8"))

    def test_rebuild_is_identical(self):
        self.assertEqual(kg_document(self.prof, self.cand), self.kg)
        self.assertEqual(to_cypher(self.kg), (KG_DIR / "kg.cypher").read_text(encoding="utf-8"))

    def test_profile_hash_matches(self):
        self.assertEqual(self.cand["profile_sha256"], self.prof.sha256())

    def test_no_s4_and_constraints(self):
        self.assertIsNone(self.cand["s4_input"])
        self.assertFalse(any(c["source"] == "S4" for c in self.cand["candidates"]))
        self.assertTrue(all(c["passed"] for c in run_python_checks(self.kg)))

    def test_report_numbers_reproduce(self):
        rep = json.loads(REPORT.read_text(encoding="utf-8"))
        res = V.validate(self.prof, KG_DIR, REFERENCE, None)
        for v in ("fused", "fused_without_S4", "S1", "S2", "S3"):
            for lvl in V.LEVELS:
                self.assertEqual(res["prf"][v][lvl]["f1"], rep["prf"][v][lvl]["f1"], (v, lvl))
        self.assertIsNone(rep["drift"])
        self.assertIsNone(rep["source_pin"])

    def test_template_holds_no_answers(self):
        import yaml
        t = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(t["system"], "RE2-TT")
        for k in ("calls", "dependencies", "datastores", "excluded"):
            self.assertEqual(t[k], [])


if __name__ == "__main__":
    unittest.main()


class AnnotatorAdjudicationTest(unittest.TestCase):
    """Inter-annotator adjudication corrects the reference `final` set."""

    def test_exclude_and_include(self):
        import tempfile
        from agent_v2.kg.validator.validate import apply_annotator_adjudication
        ref = {"final": {"service_pair": {("A", "B"), ("A", "C")}, "method": set(), "datastore": set()}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "adj.yaml"
            p.write_text("adjudication:\n"
                         "  - {level: service_pair, edge: [A, B], decision: exclude, corrects: A1}\n"
                         "  - {level: service_pair, edge: [A, D], decision: include, corrects: A2}\n"
                         "  - {level: service_pair, edge: [X, Y], decision: exclude, corrects: A1}\n",
                         encoding="utf-8")
            applied = apply_annotator_adjudication(ref, p)
        self.assertEqual(ref["final"]["service_pair"], {("A", "C"), ("A", "D")})
        self.assertEqual([x["edge"] for x in applied], [["A", "B"], ["A", "D"]])

    def test_missing_file_is_a_no_op(self):
        from agent_v2.kg.validator.validate import apply_annotator_adjudication
        ref = {"final": {"service_pair": {("A", "B")}, "method": set(), "datastore": set()}}
        self.assertEqual(apply_annotator_adjudication(ref, Path("does/not/exist.yaml")), [])
        self.assertEqual(ref["final"]["service_pair"], {("A", "B")})
