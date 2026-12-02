import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import unittest

from trace2route.demo import build_demo_history, build_demo_network, demo_waypoints
from trace2route.graph import build_loop, infer_order
from trace2route.planner import plan_route
from trace2route.tracks import Track, clean, resample
from trace2route.validate import ValidationError, validate_route
from trace2route.waypoints import cluster_observations, snap_waypoints


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.network = build_demo_network()
        self.network.bridge_components(max_gap_m=100.0)
        self.specs = demo_waypoints()
        snap_waypoints(self.network, self.specs)
        self.refs = [spec["ref"] for spec in self.specs]

    def test_exact_history_order(self):
        result = infer_order(self.network, self.refs, history=build_demo_history())
        self.assertEqual(result.source, "exact_history")
        self.assertEqual(result.order, ["A", "B", "C", "E", "D"])

    def test_generic_order_is_closed_loop(self):
        result = infer_order(self.network, self.refs)
        self.assertEqual(sorted(result.order), sorted(self.refs))
        self.assertEqual(result.source, "shortest_cycle_ccw_prior")
        self.assertGreater(result.length_m, 0)

    def test_loop_stitching(self):
        nodes, length = build_loop(self.network, ["A", "B", "C", "E", "D"])
        self.assertGreater(length, 1000)
        self.assertEqual(nodes[0], nodes[-1])

    def test_plan_and_validate(self):
        plan, samples = plan_route(
            self.network,
            self.refs,
            target_distance_m=2400.0,
            history=build_demo_history(),
        )
        self.assertEqual(len(samples), plan.duration_s)
        checkpoints = {ref: self.network.waypoints[ref]["node"] for ref in self.refs}
        report = validate_route(plan.route, self.network, checkpoints=checkpoints)
        self.assertTrue(report["passed"])
        self.assertLessEqual(report["max_offroad_m"], 0.75)
        self.assertTrue(all(value <= 1.25 for value in report["checkpoint_offsets_m"].values()))

        total = sum(sample["speed_mps"] for sample in samples)
        self.assertAlmostEqual(total, 2400.0, delta=1.0)

    def test_validate_rejects_offroad(self):
        plan, _ = plan_route(
            self.network, self.refs, target_distance_m=1200.0, history=build_demo_history()
        )
        shifted = [(lat + 0.001, lon) for lat, lon in plan.route]
        with self.assertRaises(ValidationError):
            validate_route(shifted, self.network)

    def test_validate_rejects_missing_checkpoint(self):
        plan, _ = plan_route(
            self.network, self.refs, target_distance_m=1200.0, history=build_demo_history()
        )
        detached = self.network.add_node("detached", 30.5, 120.5)
        checkpoints = {"A": self.network.waypoints["A"]["node"], "ZZ": detached}
        with self.assertRaises(ValidationError):
            validate_route(plan.route, self.network, checkpoints=checkpoints)

    def test_track_clean_and_resample(self):
        track = Track(
            name="synthetic",
            points=[(30.0, 120.0), (30.0, 120.00001), (30.0, 120.0005), (30.0, 120.001)],
        )
        cleaned = clean(track, max_speed_mps=6.0)
        self.assertLess(len(cleaned.points), len(track.points))
        sampled = resample(cleaned, step_m=10.0)
        self.assertGreaterEqual(len(sampled.points), 2)
        self.assertLessEqual(sampled.length_m, cleaned.length_m + 0.01)

    def test_cluster_observations(self):
        observations = [
            {"name": "图书馆", "lat": 30.0, "lon": 120.0},
            {"name": "图书馆", "lat": 30.0001, "lon": 120.0001},
            {"name": "图书馆", "lat": 30.0002, "lon": 120.0},
        ]
        clusters = cluster_observations(observations, radius_m=30.0)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(clusters[0]["count"], 3)
        self.assertLess(clusters[0]["spread_m"], 30.0)


if __name__ == "__main__":
    unittest.main()
