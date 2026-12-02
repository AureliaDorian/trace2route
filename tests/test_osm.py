import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import unittest
from pathlib import Path

from trace2route.demo import build_demo_network
from trace2route.osm import Network, load_osm, write_osm


class OsmTest(unittest.TestCase):
    def test_components_and_bridge(self):
        network = build_demo_network(gap_m=80.0)
        components = network.components()
        self.assertEqual(len(components), 2)
        gaps = network.bridge_components(max_gap_m=100.0)
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["gap_m"], 80.0, delta=1.0)
        self.assertEqual(len(network.components()), 1)

    def test_bridge_refuses_large_gap(self):
        network = build_demo_network(gap_m=300.0)
        with self.assertRaises(ValueError):
            network.bridge_components(max_gap_m=100.0)

    def test_normalise_negative_ids(self):
        network = Network()
        network.add_node("-1", 30.0, 120.0)
        network.add_node("-2", 30.001, 120.0)
        network.add_edge("-1", "-2")
        network.waypoints["X"] = {"name": "测试点", "node": "-1"}
        mapping = network.normalise_ids()
        self.assertEqual(sorted(network.nodes, key=int), ["1", "2"])
        self.assertIn(mapping["-1"], network.nodes)
        self.assertEqual(network.waypoints["X"]["node"], mapping["-1"])

    def test_write_and_load_roundtrip(self):
        network = build_demo_network(gap_m=80.0)
        network.bridge_components(max_gap_m=100.0)
        network.normalise_ids()
        network.waypoints["A"] = {"name": "南门", "node": next(iter(network.nodes))}
        directory = Path(__file__).resolve().parents[1] / "build"
        directory.mkdir(exist_ok=True)
        path = directory / "test_roundtrip.osm"
        try:
            write_osm(network, path)
            loaded = load_osm(path)
        finally:
            path.unlink(missing_ok=True)
        self.assertEqual(len(loaded.nodes), len(network.nodes))
        self.assertEqual(len(loaded.edges), len(network.edges))
        self.assertIn("A", loaded.waypoints)
        self.assertEqual(len(loaded.components()), 1)

    def test_prune_and_drop(self):
        network = build_demo_network(gap_m=80.0)
        before = len(network.edges)
        removed = network.prune_edges(lambda edge, tags: False)
        self.assertEqual(removed, before)
        self.assertEqual(len(network.edges), 0)
        self.assertEqual(len(network.components()), len(network.nodes))


if __name__ == "__main__":
    unittest.main()
