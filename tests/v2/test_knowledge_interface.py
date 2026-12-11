"""Knowledge interface (RDS-040): names, tool specs, none / kg_text / kg backends.

The ``kg`` backend is checked in two ways: offline with a recording executor (argument
handling, formatting, cited query), and, when the OB Memgraph stack answers on 7689,
against answers computed directly from ``experiments/v2/kg/ob/kg.json``.
"""
from __future__ import annotations

import json
import re
import socket
import unittest

from agent_v2.evidence.entities import CANDIDATES
from agent_v2.knowledge.backends import kg as kgb
from agent_v2.knowledge.backends.kg_text import serialise
from agent_v2.knowledge.interface import (TOOL_NAMES, TOOL_SPECS, EntityNames, load_kg,
                                          make_backend)


class Recorder:
    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def run(self, query, params):
        self.calls.append((query, params))
        return self.rows


class TestNames(unittest.TestCase):
    def test_bijection_over_candidates(self):
        for system in ("OB", "TT"):
            with self.subTest(system=system):
                n = EntityNames.from_kg(load_kg(system))
                services = {c for c, k in n.kinds.items() if k == "service"}
                self.assertEqual(services, set(CANDIDATES[system]))
                self.assertEqual(len(n.to_node), len(n.to_canonical))

    def test_datastores_use_the_l0_entity_name(self):
        ob = EntityNames.from_kg(load_kg("OB"))
        self.assertEqual(ob.to_node["redis"], "RedisCart")
        self.assertIsNotNone(ob.check("redis-cart"))      # not canonical
        tt = EntityNames.from_kg(load_kg("TT"))
        self.assertEqual(tt.kinds["ts-order-mongo"], "datastore")

    def test_no_fuzzy_matching(self):
        ob = EntityNames.from_kg(load_kg("OB"))
        for bad in ("CheckoutService", "checkout", "frontendservice", " frontend", 3, None):
            self.assertIsNotNone(ob.check(bad))


class TestToolSpecs(unittest.TestCase):
    def test_specs_name_no_backend_and_no_system(self):
        text = json.dumps(TOOL_SPECS).lower()
        for word in ("graph", "cypher", "memgraph", "kg", "vector", "retriev", "rag",
                     "embedding", "chunk"):
            self.assertNotRegex(text, rf"\b{word}")
        names = set()
        for system in ("OB", "TT"):
            names |= set(EntityNames.from_kg(load_kg(system)).to_node)
        for n in names:
            self.assertNotRegex(text, rf"(?<![a-z0-9-]){re.escape(n)}(?![a-z0-9-])")

    def test_backends_share_or_omit_the_same_specs(self):
        self.assertEqual(make_backend("none", "OB").tool_specs(), [])
        self.assertEqual(make_backend("kg_text", "OB").tool_specs(), [])
        kg = make_backend("kg", "OB", executor=Recorder([]))
        self.assertIs(kg.tool_specs(), TOOL_SPECS)

    def test_rag_needs_an_index(self):
        # The rag backend itself is tested in test_rag_backend.py.
        with self.assertRaises(ValueError):
            make_backend("rag", "OB")


class TestNoneAndText(unittest.TestCase):
    def test_none(self):
        b = make_backend("none", "OB")
        self.assertEqual(b.context(), "")
        r = b.call("get_dependencies", {"service": "frontend"})
        self.assertFalse(r.ok)

    def test_kg_text_is_deterministic_and_canonical(self):
        kg = load_kg("OB")
        t1, t2 = serialise(kg), serialise(json.loads(json.dumps(kg)))
        self.assertEqual(t1, t2)
        self.assertIn("checkoutservice CALLS paymentservice (Charge)", t1)
        self.assertIn("cartservice USES_DB redis", t1)
        self.assertNotIn("CheckoutService", t1)
        self.assertNotIn("OWNS_DB", t1)
        rel = [l for l in t1.splitlines() if " CALLS " in l or " DEPENDS_ON " in l
               or " USES_DB " in l]
        names = EntityNames.from_kg(kg)
        expected = len({(e["src"], e["type"], e["dst"], e.get("method")) for e in kg["edges"]
                        if e["type"] in ("CALLS", "DEPENDS_ON", "USES_DB")
                        and e["src"] in names.to_canonical and e["dst"] in names.to_canonical})
        self.assertEqual(len(rel), expected)

    def test_kg_text_tt_size(self):
        t = make_backend("kg_text", "TT").context()
        self.assertIn("ts-ui-dashboard: service", t)
        self.assertGreater(len(t), 1000)


class TestKGOffline(unittest.TestCase):
    def test_argument_errors_do_not_query(self):
        rec = Recorder([])
        b = make_backend("kg", "OB", executor=rec)
        for tool, args in (("get_dependencies", {"service": "CheckoutService"}),
                           ("get_dependencies", {}),
                           ("get_dependencies", {"service": "frontend", "x": 1}),
                           ("get_paths", {"source": "frontend", "target": "redis",
                                          "max_hops": 9}),
                           ("get_paths", {"source": "frontend", "target": "redis",
                                          "max_hops": True}),
                           ("drop_everything", {})):
            with self.subTest(tool=tool, args=args):
                self.assertFalse(b.call(tool, args).ok)
        self.assertEqual(rec.calls, [])

    def test_formatting_and_cited_query(self):
        rec = Recorder([{"rel": "CALLS", "other": "PaymentService", "method": "Charge"},
                        {"rel": "CALLS", "other": "CartService", "method": "GetCart"},
                        {"rel": "CALLS", "other": "CartService", "method": "EmptyCart"}])
        b = make_backend("kg", "OB", executor=rec)
        r = b.call("get_dependencies", {"service": "checkoutservice"})
        self.assertTrue(r.ok)
        self.assertEqual(r.lines, ["checkoutservice CALLS cartservice (EmptyCart; GetCart)",
                                   "checkoutservice CALLS paymentservice (Charge)"])
        self.assertEqual(r.refs, [kgb.Q_DEPENDENCIES])
        q, params = rec.calls[0]
        self.assertEqual(params, {"system": "RE2-OB", "name": "CheckoutService"})

    def test_paths_dedup_and_hop_bound(self):
        rec = Recorder([{"path": ["Frontend", "CheckoutService", "CartService"]},
                        {"path": ["Frontend", "CheckoutService", "CartService"]},
                        {"path": ["Frontend", "CartService"]}])
        b = make_backend("kg", "OB", executor=rec)
        r = b.call("get_paths", {"source": "frontend", "target": "cartservice"})
        self.assertEqual(r.lines, ["frontend -> cartservice",
                                   "frontend -> checkoutservice -> cartservice"])
        self.assertIn("*1..3]", rec.calls[0][0])
        self.assertEqual(r.args["max_hops"], 3)


def _memgraph_up(port=7689) -> bool:
    try:
        with socket.create_connection(("localhost", port), timeout=1):
            return True
    except OSError:
        return False


@unittest.skipUnless(_memgraph_up(), "OB Memgraph stack (7689) not running")
class TestKGAgainstMemgraph(unittest.TestCase):
    """Every tool answer equals the one computed from the KG export."""

    @classmethod
    def setUpClass(cls):
        cls.kg = load_kg("OB")
        cls.b = make_backend("kg", "OB")
        cls.names = cls.b.names
        cls.edges = [e for e in cls.kg["edges"] if e["type"] in ("CALLS", "DEPENDS_ON", "USES_DB")]

    def _expected(self, me, outgoing):
        node = self.names.to_node[me]
        c = self.names.to_canonical
        grouped = {}
        for e in self.edges:
            if (e["src"] if outgoing else e["dst"]) != node:
                continue
            if e["src"] not in c or e["dst"] not in c:
                continue
            other = c[e["dst"] if outgoing else e["src"]]
            grouped.setdefault((e["type"], other), set())
            if e.get("method"):
                grouped[(e["type"], other)].add(e["method"])
        lines = []
        for (rel, other), ms in sorted(grouped.items()):
            src, dst = (me, other) if outgoing else (other, me)
            lines.append(f"{src} {rel} {dst}" + (f" ({'; '.join(sorted(ms))})" if ms else ""))
        return lines or ["(none)"]

    def test_dependencies_and_dependents(self):
        for ent in sorted(self.names.to_node):
            with self.subTest(entity=ent):
                self.assertEqual(self.b.call("get_dependencies", {"service": ent}).lines,
                                 self._expected(ent, True))
                self.assertEqual(self.b.call("get_dependents", {"service": ent}).lines,
                                 self._expected(ent, False))

    def test_datastores_and_describe(self):
        r = self.b.call("get_datastores", {"service": "cartservice"})
        self.assertEqual(r.lines, ["cartservice USES_DB redis"])
        d = self.b.call("describe_service", {"service": "checkoutservice"})
        self.assertEqual(d.lines[0], "checkoutservice: kind service, language go")
        self.assertIn("PlaceOrder", d.lines[1])

    def test_paths(self):
        r = self.b.call("get_paths", {"source": "frontend", "target": "redis", "max_hops": 3})
        self.assertIn("frontend -> cartservice -> redis", r.lines)
        self.assertTrue(all(len(l.split(" -> ")) <= 4 for l in r.lines))


if __name__ == "__main__":
    unittest.main()
