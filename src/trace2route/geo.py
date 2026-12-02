"""坐标转换与局部平面投影。

只依赖标准库。中国大陆常用的 GCJ-02（火星坐标）与 BD-09（百度坐标）
与 WGS-84 之间的换算放在这里，供轨迹导入与点位标定复用。
"""

from __future__ import annotations

import math

METERS_PER_DEG_LAT = 110_574.0
METERS_PER_DEG_LON_EQ = 111_320.0

__all__ = [
    "LocalProjection",
    "haversine",
    "point_segment_distance",
    "out_of_china",
    "wgs84_to_gcj02",
    "gcj02_to_wgs84",
    "gcj02_to_bd09",
    "bd09_to_gcj02",
    "wgs84_to_bd09",
    "bd09_to_wgs84",
]


class LocalProjection:
    """以 (lat0, lon0) 为原点的等距圆柱近似。

    几公里尺度（校园、街区）内误差在厘米到分米级，足够做路网图权重与
    离路校验；跨城市使用时请按目标区域重新选原点。
    """

    __slots__ = ("lat0", "lon0", "kx", "ky")

    def __init__(self, lat0: float, lon0: float = 0.0) -> None:
        self.lat0 = float(lat0)
        self.lon0 = float(lon0)
        self.kx = METERS_PER_DEG_LON_EQ * math.cos(math.radians(self.lat0))
        self.ky = METERS_PER_DEG_LAT

    def to_xy(self, lat: float, lon: float) -> tuple[float, float]:
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)

    def to_latlon(self, x: float, y: float) -> tuple[float, float]:
        return (self.lat0 + y / self.ky, self.lon0 + x / self.kx)


def haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    """两点球面距离（米）。a、b 为 (lat, lon)。"""
    radius = 6_378_137.0
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlat = lat2 - lat1
    dlon = math.radians(b[1] - a[1])
    h = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    )
    return 2.0 * radius * math.asin(min(1.0, math.sqrt(h)))


def point_segment_distance(
    proj: LocalProjection,
    point: tuple[float, float],
    first: tuple[float, float],
    second: tuple[float, float],
) -> tuple[float, float]:
    """点到线段的距离（米）与投影参数 t（0..1）。"""
    px, py = proj.to_xy(*point)
    ax, ay = proj.to_xy(*first)
    bx, by = proj.to_xy(*second)
    dx, dy = bx - ax, by - ay
    denominator = dx * dx + dy * dy
    if denominator == 0.0:
        return math.hypot(px - ax, py - ay), 0.0
    t = ((px - ax) * dx + (py - ay) * dy) / denominator
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)), t


def out_of_china(lat: float, lon: float) -> bool:
    return not (72.004 <= lon <= 137.8347 and 0.8293 <= lat <= 55.8271)


_PI = math.pi
_A = 6_378_245.0
_EE = 0.00669342162296594323


def _transform_lat(x: float, y: float) -> float:
    result = (
        -100.0
        + 2.0 * x
        + 3.0 * y
        + 0.2 * y * y
        + 0.1 * x * y
        + 0.2 * math.sqrt(abs(x))
    )
    result += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    result += (20.0 * math.sin(y * _PI) + 40.0 * math.sin(y / 3.0 * _PI)) * 2.0 / 3.0
    result += (160.0 * math.sin(y / 12.0 * _PI) + 320.0 * math.sin(y * _PI / 30.0)) * 2.0 / 3.0
    return result


def _transform_lon(x: float, y: float) -> float:
    result = (
        300.0
        + x
        + 2.0 * y
        + 0.1 * x * x
        + 0.1 * x * y
        + 0.1 * math.sqrt(abs(x))
    )
    result += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    result += (20.0 * math.sin(x * _PI) + 40.0 * math.sin(x / 3.0 * _PI)) * 2.0 / 3.0
    result += (150.0 * math.sin(x / 12.0 * _PI) + 300.0 * math.sin(x / 30.0 * _PI)) * 2.0 / 3.0
    return result


def wgs84_to_gcj02(lat: float, lon: float) -> tuple[float, float]:
    if out_of_china(lat, lon):
        return lat, lon
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radial = math.radians(lat)
    magic = 1.0 - _EE * math.sin(radial) ** 2
    sqrt_magic = math.sqrt(magic)
    dlat = dlat * 180.0 / ((_A * (1.0 - _EE)) / (magic * sqrt_magic) * _PI)
    dlon = dlon * 180.0 / (_A / sqrt_magic * math.cos(radial) * _PI)
    return lat + dlat, lon + dlon


def gcj02_to_wgs84(lat: float, lon: float, iterations: int = 16) -> tuple[float, float]:
    """迭代反解，16 次后残差小于 1e-9 度。"""
    if out_of_china(lat, lon):
        return lat, lon
    y, x = lat, lon
    for _ in range(iterations):
        g_lat, g_lon = wgs84_to_gcj02(y, x)
        y += lat - g_lat
        x += lon - g_lon
    return y, x


def gcj02_to_bd09(lat: float, lon: float) -> tuple[float, float]:
    xpi = _PI * 3000.0 / 180.0
    z = math.sqrt(lat * lat + lon * lon) + 0.00002 * math.sin(lat * xpi)
    theta = math.atan2(lat, lon) + 0.000003 * math.cos(lon * xpi)
    return z * math.sin(theta) + 0.006, z * math.cos(theta) + 0.0065


def bd09_to_gcj02(lat: float, lon: float) -> tuple[float, float]:
    xpi = _PI * 3000.0 / 180.0
    x = lon - 0.0065
    y = lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * xpi)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * xpi)
    return z * math.sin(theta), z * math.cos(theta)


def wgs84_to_bd09(lat: float, lon: float) -> tuple[float, float]:
    return gcj02_to_bd09(*wgs84_to_gcj02(lat, lon))


def bd09_to_wgs84(lat: float, lon: float, iterations: int = 16) -> tuple[float, float]:
    if out_of_china(lat, lon):
        return lat, lon
    y, x = bd09_to_gcj02(lat, lon)
    for _ in range(iterations):
        b_lat, b_lon = gcj02_to_bd09(y, x)
        y += lat - b_lat
        x += lon - b_lon
    return gcj02_to_wgs84(y, x)
