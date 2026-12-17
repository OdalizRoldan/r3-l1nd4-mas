"""L3 consistency check (spec 007 plan §7, RDS-051)."""
import unittest

from agent_v2.validation.consistency import (CONFIRMED, INCONCLUSIVE, REJECTED, a8b_ranking,
                                             check, check_cached)

# fe -> co -> pay ; fe -> cart -> redis-like untraced; fe -> cur
EDGES = [("fe", "co"), ("co", "pay"), ("fe", "cart"), ("fe", "cur")]


def _cache():
    return {"entities": {"fe": {"onset": 30}, "co": {"onset": None}, "pay": {"onset": 0},
                         "cur": {"onset": 0}, "cart": {"onset": None}},
            "anomalous_candidates": ["cur", "fe", "pay"], "sli": "fe",
            "g_obs": {"strict": [list(e) for e in EDGES], "extended": [list(e) for e in EDGES]},
            "prerank": [{"service": s} for s in ("cur", "pay", "fe", "co", "cart")]}


class ConsistencyTest(unittest.TestCase):
    def test_no_anomaly_on_h_is_rejected(self):
        v = check("pay", ["fe"], {"fe": 30, "pay": None}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == REJECTED)
        self.assertTrue(v.reason == "no anomaly on h")


    def test_s7_like_partial_failure_confirmed_with_silent_caller(self):
        # pay fails; co is silent, fe (transitive caller) shows the symptom later.
        v = check("pay", ["pay", "fe"], {"pay": 0, "fe": 30}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == CONFIRMED)
        self.assertTrue(v.unexplained == ())


    def test_earlier_unrelated_anomaly_rejects(self):
        # cur is neither caller nor callee of pay and starts well before it.
        v = check("pay", ["pay", "fe", "cur"], {"pay": 120, "fe": 130, "cur": 0}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == REJECTED)
        self.assertTrue("cur" in v.reason)


    def test_unrelated_anomaly_within_tol_is_only_unexplained(self):
        v = check("pay", ["pay", "fe", "cur"], {"pay": 120, "fe": 130, "cur": 110}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == CONFIRMED)
        self.assertTrue(v.unexplained == ("cur",))


    def test_callee_earlier_than_h_is_unexplained(self):
        # co's callee pay starts before co: not explained by co, and earlier than tol -> reject co.
        v = check("co", ["co", "pay", "fe"], {"co": 100, "pay": 0, "fe": 110}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == REJECTED)
        self.assertTrue("pay" in v.reason)


    def test_callee_after_h_is_explained(self):
        v = check("co", ["co", "pay", "fe"], {"co": 0, "pay": 10, "fe": 20}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == CONFIRMED)


    def test_untraced_dependency_never_rejects(self):
        # db has no spans and starts first: it cannot reject h; it is reported.
        v = check("cart", ["cart", "fe", "db"], {"cart": 60, "fe": 70, "db": 0}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == CONFIRMED)
        self.assertTrue(v.no_spans == ("db",))


    def test_h_without_spans_is_inconclusive(self):
        v = check("db", ["db", "fe"], {"db": 0, "fe": 10}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == INCONCLUSIVE)


    def test_not_reachable_from_symptomatic_entry_is_inconclusive(self):
        # The only anomalous entry would be fe, but fe is quiet: no symptomatic entry reaches pay.
        v = check("pay", ["pay"], {"pay": 0}, EDGES, "fe", tol=15)
        self.assertEqual((v.status, v.reason), (INCONCLUSIVE, "no symptomatic entry service"))
        # cur is anomalous and an entry only in a graph where nothing calls it; it does not reach pay.
        v = check("pay", ["pay", "x"], {"pay": 0, "x": 5}, EDGES + [("x", "cur")], "fe", tol=15)
        self.assertEqual((v.status, v.reason), (INCONCLUSIVE, "h not reachable in observed topology"))


    def test_entry_service_needs_no_path(self):
        v = check("fe", ["fe"], {"fe": 0}, EDGES, "fe", tol=15)
        self.assertTrue(v.status == CONFIRMED)


    def test_node_without_incoming_edges_is_an_entry(self):
        edges = EDGES + [("loadgen", "co")]
        v = check("loadgen", ["loadgen"], {"loadgen": 0}, edges, "fe", tol=15)
        self.assertTrue(v.status == CONFIRMED)

    def test_check_cached_and_a8b_drop_rejected(self):
        c = _cache()
        # cur ties pay's onset, so it is unexplained but not earlier.
        self.assertEqual(check_cached("pay", c, tol=15).status, CONFIRMED)
        # fe is rejected: its callees cur and pay start 30 s before it. co and cart have no
        # anomaly and are rejected too; A8b keeps the A8 order of the rest.
        self.assertEqual(check_cached("fe", c, tol=15).status, REJECTED)
        self.assertEqual(a8b_ranking(c, tol=15), ["cur", "pay"])


if __name__ == "__main__":
    unittest.main()
