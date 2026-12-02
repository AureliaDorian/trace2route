"""真实轨迹：GPX 导入、清洗、重采样。

真实跑步轨迹常见问题：静止漂移、跳点、断点。clean() 用速度与步长两个
阈值把它们去掉；resample() 按固定米数等距取点，供共识路网与统计复用。
"""

from __future__ import annotations

import bisect
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .geo import haversine

__all__ = ["Track", "load_gpx", "clean", "resample", "summarise"]


@dataclass
class Track:
    name: str
    points: list[tuple[float, float]] = field(default_factory=list)
    times: list[datetime | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        while len(self.times) < len(self.points):
            self.times.append(None)

    @property
    def length_m(self) -> float:
        return sum(
            haversine(first, second) for first, second in zip(self.points, self.points[1:])
        )

    @property
    def duration_s(self) -> float | None:
        known = [moment for moment in self.times if moment is not None]
        if len(known) < 2:
            return None
        return (known[-1] - known[0]).total_seconds()


def _parse_time(text: str | None) -> datetime | None:
    if not text:
        return None
    cleaned = text.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError:
        return None


def load_gpx(path: str | Path) -> Track:
    root = ET.parse(str(path)).getroot()
    points: list[tuple[float, float]] = []
    times: list[datetime | None] = []
    for element in root.iter():
        if not element.tag.endswith("trkpt"):
            continue
        if element.get("lat") is None or element.get("lon") is None:
            continue
        lat = float(element.get("lat", "nan"))
        lon = float(element.get("lon", "nan"))
        if math.isnan(lat) or math.isnan(lon) or (lat == 0.0 and lon == 0.0):
            continue
        moment = None
        for child in element:
            if child.tag.endswith("time"):
                moment = _parse_time(child.text)
        points.append((lat, lon))
        times.append(moment)
    return Track(name=Path(path).stem, points=points, times=times)


def clean(
    track: Track,
    max_speed_mps: float = 12.0,
    min_step_m: float = 0.6,
    default_dt_s: float = 1.0,
) -> Track:
    if not track.points:
        return track
    kept_points = [track.points[0]]
    kept_times = [track.times[0]]
    for index in range(1, len(track.points)):
        point = track.points[index]
        previous = kept_points[-1]
        distance = haversine(previous, point)
        moment = track.times[index]
        previous_moment = kept_times[-1]
        if distance < min_step_m:
            continue
        if moment is not None and previous_moment is not None:
            dt = (moment - previous_moment).total_seconds()
            if dt > 0 and distance / dt > max_speed_mps:
                continue
        else:
            if distance / default_dt_s > max_speed_mps:
                continue
        kept_points.append(point)
        kept_times.append(moment)
    return Track(name=track.name, points=kept_points, times=kept_times)


def _cumulative(points: list[tuple[float, float]]) -> list[float]:
    cumulative = [0.0]
    for first, second in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + haversine(first, second))
    return cumulative


def resample(track: Track, step_m: float = 5.0) -> Track:
    if len(track.points) < 2 or step_m <= 0:
        return track
    cumulative = _cumulative(track.points)
    total = cumulative[-1]
    if total <= 0:
        return track
    targets = []
    distance = 0.0
    while distance < total:
        targets.append(distance)
        distance += step_m
    targets.append(total)

    points: list[tuple[float, float]] = []
    times: list[datetime | None] = []
    for target in targets:
        index = bisect.bisect_left(cumulative, target)
        index = min(max(index, 1), len(cumulative) - 1)
        before, after = cumulative[index - 1], cumulative[index]
        ratio = 0.0 if after == before else (target - before) / (after - before)
        first = track.points[index - 1]
        second = track.points[index]
        points.append(
            (
                first[0] + (second[0] - first[0]) * ratio,
                first[1] + (second[1] - first[1]) * ratio,
            )
        )
        start_time = track.times[index - 1]
        end_time = track.times[index]
        if start_time is not None and end_time is not None:
            delta = (end_time - start_time) * ratio
            times.append(start_time + delta)
        else:
            times.append(None)
    return Track(name=track.name, points=points, times=times)


def summarise(track: Track) -> dict:
    duration = track.duration_s
    pace = None
    if duration and track.length_m > 0:
        pace = duration / (track.length_m / 1000.0)
    return {
        "name": track.name,
        "points": len(track.points),
        "length_m": round(track.length_m, 2),
        "duration_s": round(duration, 1) if duration else None,
        "pace_sec_per_km": round(pace, 1) if pace else None,
    }
