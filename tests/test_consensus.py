import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import random
import unittest

from trace2route.consensus import consensus_edges, network_from_edges
from trace2route.tracks import Track


def make_tracks(count=3, jitter_m=2.0):
    rng = random.Random(7)
    base = [(30.0 + 0.0002 * i, 120.0) for i in range(25)]
    tracks = []
    for index in range(count):
        points = []
        for lat, lon in base:
            points.append(
                (
                    lat + rng.uniform(-jitter_m, jitter_m) / 110_574.0,
                    lon + rng.uniform(-jitter_m, jitter_m) / 96_000.0,
                )
            )
        tracks.append(Track(name=f"track{index}", points=points))
    return tracks


class ConsensusTest(unittest.TestCase):
    def test_edges_require_support(self):
        tracks = make_tracks()
        edges = consensus_edges(tracks, cell_m=7.0, step_m=5.0, min_support=2)
        self.assertTrue(edges)
        self.assertTrue(all(edge["support"] >= 2 for edge in edges))
        network = network_from_edges(edges)
        self.assertGreater(len(network.nodes), 0)
        self.assertGreater(len(network.edges), 0)

    def test_single_track_produces_nothing_with_support_two(self):
        edges = consensus_edges(make_tracks(count=1), min_support=2)
        self.assertEqual(edges, [])


if __name__ == "__main__":
    unittest.main()
