"""Offline tests for L0 evidence (RCE-004) on small synthetic cases with hand-checked values."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from agent_v2.data.rcaeval import discover_cases
from agent_v2.evidence import cache as C
from agent_v2.evidence import logs as L
from agent_v2.evidence import metrics as M
from agent_v2.evidence import traces as T
from agent_v2.evidence.entities import CANDIDATES, kind

T_INJ = 1_700_000_000


def metrics_frame(entities_steps: dict[str, tuple[float, float, int]], extra_cols=()) -> pd.DataFrame:
    """1 s samples from -720 to +719; each entity's cpu column is ``base`` before ``t_step``
    (relative) and ``base + jump`` from it on, plus a tiny deterministic ripple."""
    t = np.arange(-720, 720)
    cols = {"time": (T_INJ + t).astype(float)}
    ripple = 0.01 * np.sin(t)
    for ent, (base, jump, t_step) in entities_steps.items():
        cols[f"{ent}_container-cpu-usage-seconds-total"] = base + ripple + np.where(t >= t_step, jump, 0.0)
    for c in extra_cols:
        cols[c] = np.zeros(len(t))
    return pd.DataFrame(cols)


class MetricsTest(unittest.TestCase):
    def test_step_gives_onset_and_magnitude(self):
        df = metrics_frame({"checkoutservice": (1.0, 5.0, 120), "cartservice": (1.0, 0.0, 0)})
        out = M.analyse(df, "OB", T_INJ, 600, 600)
        self.assertEqual(out["checkoutservice"]["onset"], 120)
        self.assertGreater(out["checkoutservice"]["prerank_mag"], 3)
        self.assertIsNone(out["cartservice"]["onset"])

    def test_flat_normal_window_uses_floor_and_flags_appearance(self):
        df = metrics_frame({}, extra_cols=["frontend_istio-error-total"])
        df.loc[df["time"] >= T_INJ + 50, "frontend_istio-error-total"] = 2.0
        s = M.analyse(df, "OB", T_INJ, 600, 600)["frontend"]["series"][0]
        self.assertTrue(s["appeared"])
        self.assertEqual(s["first_crossing"], 50)
        self.assertEqual(s["max_abs_z"], 100.0)  # capped

    def test_short_spike_does_not_cross(self):
        df = metrics_frame({"checkoutservice": (1.0, 0.0, 0)})
        col = "checkoutservice_container-cpu-usage-seconds-total"
        df.loc[(df["time"] >= T_INJ + 10) & (df["time"] < T_INJ + 15), col] = 50.0  # 5 s < 10 s
        self.assertIsNone(M.analyse(df, "OB", T_INJ, 600, 600)["checkoutservice"]["onset"])

    def test_infrastructure_and_nodes_are_dropped(self):
        self.assertIsNone(kind("OB", "loadgenerator"))
        self.assertIsNone(kind("TT", "ts"))
        self.assertEqual(kind("TT", "ts-order-mongo"), "datastore")
        self.assertEqual(kind("SS", "carts-db"), "datastore")
        self.assertEqual(len(CANDIDATES["TT"]), 42)


def log_frame(rows: list[tuple[float, str, str]]) -> pd.DataFrame:
    return pd.DataFrame({"timestamp": [int((T_INJ + r) * 1e9) for r, _, _ in rows],
                         "container_name": [c for _, c, _ in rows], "message": [m for _, _, m in rows]})


class LogsTest(unittest.TestCase):
    def rows(self):
        rows = [(t + 0.5, "cartservice", f"GET /cart user {t % 7} ok") for t in range(-600, 600, 3)]
        rows += [(t + 0.25, "cartservice", f"connection to redis failed after {t} ms")
                 for t in range(60, 600, 2)]
        return rows

    def test_new_error_template_is_detected_with_onset(self):
        out = L.analyse(log_frame(self.rows()), "OB", T_INJ, 600, 600)["cartservice"]
        new = [t for t in out["templates"] if t["new"]]
        self.assertEqual(len(new), 1)
        self.assertTrue(new[0]["error_keyword"])
        self.assertEqual(new[0]["first_crossing"], 60)
        self.assertEqual(out["onset"], 60)
        steady = [t for t in out["templates"] if not t["new"]][0]
        self.assertIsNone(steady["first_crossing"])
        self.assertEqual(steady["id"], L.template_id(steady["template"]))

    def test_input_order_does_not_change_the_result(self):
        rows = self.rows()
        a = L.analyse(log_frame(rows), "OB", T_INJ, 600, 600)
        b = L.analyse(log_frame(list(reversed(rows))), "OB", T_INJ, 600, 600)
        self.assertEqual(C.dumps(a), C.dumps(b))


def trace_frame(spans: list[tuple]) -> pd.DataFrame:
    cols = ["spanID", "parentSpanID", "serviceName", "operationName", "startTime", "duration", "statusCode"]
    return pd.DataFrame([dict(zip(cols, s)) for s in spans]).astype({"serviceName": "category"})


class TracesTest(unittest.TestCase):
    def spans(self):
        out = []
        for k, t in enumerate(range(-600, 600, 2)):
            st = int((T_INJ + t) * 1e6)
            slow = t >= 90
            out.append((f"f{k}", "", "frontendservice", "frontend", st, 5000 if not slow else 90000, ""))
            out.append((f"c{k}", f"f{k}", "frontendservice", "hipstershop.CheckoutService/PlaceOrder",
                        st + 10, 4000, "0.0"))
            out.append((f"s{k}", f"c{k}", "checkoutservice", "grpc.hipstershop.CheckoutService/PlaceOrder",
                        st + 20, 3000 if not slow else 80000, "0.0"))
            if t < 0:  # email disappears after the injection
                out.append((f"e{k}", f"s{k}", "emailservice", "grpc.hipstershop.EmailService/Send",
                            st + 30, 100, "0.0"))
        return out

    def test_topology_latency_onset_and_disappearing_edge(self):
        per, g, av = T.analyse(trace_frame(self.spans()), "OB", T_INJ, 600, 600)
        self.assertEqual(g["strict"], [["checkoutservice", "emailservice"], ["frontend", "checkoutservice"]])
        self.assertIn(["frontend", "checkoutservice"], g["extended"])
        self.assertTrue(av["error_rate"])
        self.assertEqual(per["checkoutservice"]["onset"], 90)
        email = [e for e in per["emailservice"]["edges"] if e["dst"] == "emailservice"][0]
        self.assertTrue(email["disappeared"])


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name) / "RE2-OB" / "checkoutservice_cpu" / "1"
        d.mkdir(parents=True)
        (d / "inject_time.txt").write_text(str(T_INJ))
        metrics_frame({"checkoutservice": (1.0, 5.0, 120), "cartservice": (1.0, 0.0, 0),
                       "frontend": (2.0, 0.0, 0)}).to_csv(d / "metrics.csv", index=False)
        # cartservice logs a new error template from +60 s; checkoutservice is the true cause
        # (metrics from +120 s, traces from +90 s). Each tops one modality, so the score
        # ties at 1.0 and the earlier onset wins: a property of the fixed rule (max over
        # modalities), pinned here on purpose.
        log_frame(LogsTest().rows()).to_csv(d / "logs.csv", index=False)
        trace_frame(TracesTest().spans()).to_csv(d / "traces.csv", index=False)
        self.case = discover_cases(Path(self.tmp.name))[0]

    def tearDown(self):
        self.tmp.cleanup()

    def test_cache_is_deterministic_leak_free_and_ranked(self):
        a, b = C.dumps(C.build(self.case)), C.dumps(C.build(self.case))
        self.assertEqual(a, b)
        d = json.loads(a)
        self.assertNotIn("checkoutservice_cpu/1", a)
        self.assertNotIn(self.tmp.name.replace("\\", "/"), a.replace("\\\\", "/"))
        self.assertEqual([r["service"] for r in d["prerank"][:2]], ["cartservice", "checkoutservice"])
        self.assertEqual(d["prerank"][0]["score"], d["prerank"][1]["score"])
        self.assertEqual(sorted(d["candidates"]), sorted(CANDIDATES["OB"]))
        ids = [e["id"] for e in d["evidence"]]
        self.assertIn("on:checkoutservice", ids)
        self.assertTrue(any(i.startswith("m:checkoutservice:container-cpu") for i in ids))
        self.assertTrue(any(i.startswith("log:cartservice:") for i in ids))
        self.assertIn("tr:checkoutservice->emailservice:disappeared", ids)

    def test_control_variant_sees_no_injection(self):
        d = C.build(self.case, "control360")
        self.assertEqual(d["window"]["anchor"], -360)
        self.assertNotIn("checkoutservice", d["anomalous_candidates"])

    def test_rank_normalise_ties_and_zeros(self):
        self.assertEqual(C.rank_normalise({"a": 0.0, "b": 2.0, "c": 2.0, "d": 5.0}),
                         {"a": 0.0, "b": 0.5, "c": 0.5, "d": 1.0})


if __name__ == "__main__":
    unittest.main()
