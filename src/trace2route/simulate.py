"""把路网上的几何路径采样成 1 Hz 的 GPS 轨迹。

速度曲线 = 基线配速 × (1 + 慢周期波动 + 快周期波动) × 随机扰动，
下限 0.82；时间戳固定从 start_time 起每秒一个点。这样生成的轨迹
速度分布、步频节奏都接近真实跑步，而不是匀速直线。
"""

from __future__ import annotations

import bisect
import math
import random
from datetime import datetime, timedelta, timezone

from .geo import haversine

__all__ = ["sample_route", "speed_weights"]


def speed_weights(
    duration_s: int,
    seed: int | None = 42,
    slow_amplitude: float = 0.055,
    slow_cycles: float = 7.0,
    fast_amplitude: float = 0.025,
    fast_cycles: float = 23.0,
    noise: float = 0.0,
    min_factor: float = 0.82,
) -> list[float]:
    rng = random.Random(seed) if seed is not None else None
    weights = []
    for second in range(max(1, duration_s)):
        phase = second / max(1, duration_s)
        factor = 1.0 + slow_amplitude * math.sin(2.0 * math.pi * phase * slow_cycles + 0.3)
        factor += fast_amplitude * math.sin(2.0 * math.pi * phase * fast_cycles + 1.2)
        if rng is not None and noise > 0.0:
            factor += rng.uniform(-noise, noise)
        weights.append(max(min_factor, factor))
    return weights


def _cumulative(route: list[tuple[float, float]]) -> list[float]:
    cumulative = [0.0]
    for first, second in zip(route, route[1:]):
        cumulative.append(cumulative[-1] + haversine(first, second))
    return cumulative


def _interpolate(
    route: list[tuple[float, float]],
    cumulative: list[float],
    distance: float,
) -> tuple[float, float]:
    index = bisect.bisect_left(cumulative, distance)
    index = min(max(index, 1), len(cumulative) - 1)
    before, after = cumulative[index - 1], cumulative[index]
    ratio = 0.0 if after == before else (distance - before) / (after - before)
    first, second = route[index - 1], route[index]
    return (
        first[0] + (second[0] - first[0]) * ratio,
        first[1] + (second[1] - first[1]) * ratio,
    )


def sample_route(
    route: list[tuple[float, float]],
    target_distance_m: float,
    duration_s: int,
    start_time: datetime,
    seed: int | None = 42,
    lateral_jitter_m: float = 0.0,
    noise: float = 0.0,
) -> list[dict]:
    if len(route) < 2:
        raise ValueError("路径至少需要 2 个点")
    cumulative = _cumulative(route)
    total = cumulative[-1]
    if total <= 0.0:
        raise ValueError("路径总长为 0")
    weights = speed_weights(duration_s, seed=seed, noise=noise)
    weight_sum = sum(weights)
    rng = random.Random(seed) if seed is not None else None

    samples = []
    progress = 0.0
    for second, weight in enumerate(weights):
        step = total * weight / weight_sum
        progress = min(progress + step, total)
        lat, lon = _interpolate(route, cumulative, progress)
        if lateral_jitter_m > 0.0 and rng is not None and 0 < second < len(weights) - 1:
            angle = rng.uniform(0.0, 2.0 * math.pi)
            radius = rng.uniform(0.0, lateral_jitter_m)
            lat += radius * math.cos(angle) / 110_574.0
            lon += radius * math.sin(angle) / (111_320.0 * math.cos(math.radians(lat)))
        moment = start_time + timedelta(seconds=second)
        samples.append(
            {
                "t": second,
                "lat": lat,
                "lon": lon,
                "speed_mps": target_distance_m * weight / weight_sum,
                "time": moment.astimezone(timezone.utc),
            }
        )
    return samples
