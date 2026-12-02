import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import math
import unittest

from trace2route.geo import (
    LocalProjection,
    bd09_to_wgs84,
    gcj02_to_wgs84,
    haversine,
    point_segment_distance,
    wgs84_to_bd09,
    wgs84_to_gcj02,
)


class GeoTest(unittest.TestCase):
    def test_projection_roundtrip(self):
        projection = LocalProjection(30.0, 120.0)
        lat, lon = projection.to_latlon(123.4, -56.7)
        x, y = projection.to_xy(lat, lon)
        self.assertAlmostEqual(x, 123.4, places=6)
        self.assertAlmostEqual(y, -56.7, places=6)

    def test_projection_scale(self):
        projection = LocalProjection(30.0, 120.0)
        a = projection.to_latlon(0.0, 0.0)
        b = projection.to_latlon(100.0, 0.0)
        self.assertAlmostEqual(haversine(a, b), 100.0, delta=0.05)

    def test_gcj_roundtrip(self):
        lat, lon = 30.0, 120.0
        g_lat, g_lon = wgs84_to_gcj02(lat, lon)
        self.assertGreater(abs(g_lat - lat) + abs(g_lon - lon), 1e-4)
        back = gcj02_to_wgs84(g_lat, g_lon)
        self.assertAlmostEqual(back[0], lat, places=8)
        self.assertAlmostEqual(back[1], lon, places=8)

    def test_bd09_roundtrip(self):
        lat, lon = 43.8979, 125.3
        b_lat, b_lon = wgs84_to_bd09(lat, lon)
        back = bd09_to_wgs84(b_lat, b_lon)
        self.assertAlmostEqual(back[0], lat, places=7)
        self.assertAlmostEqual(back[1], lon, places=7)

    def test_point_segment_distance(self):
        projection = LocalProjection(30.0, 120.0)
        origin = projection.to_latlon(0.0, 0.0)
        end = projection.to_latlon(100.0, 0.0)
        point = projection.to_latlon(50.0, 30.0)
        distance, t = point_segment_distance(projection, point, origin, end)
        self.assertAlmostEqual(distance, 30.0, delta=0.05)
        self.assertAlmostEqual(t, 0.5, places=3)

        beyond, t_out = point_segment_distance(
            projection, projection.to_latlon(150.0, 0.0), origin, end
        )
        self.assertAlmostEqual(beyond, 50.0, delta=0.05)
        self.assertAlmostEqual(t_out, 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
