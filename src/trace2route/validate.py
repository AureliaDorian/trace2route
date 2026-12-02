"""硬校验：任何一个点离路超过阈值、任何一个必经点没被经过，都直接失败。

这类校验比「看起来对」重要得多：一旦放行，模拟出来的轨迹在路网之外，
后续所有统计（里程、配速、覆盖）都是假的。因此策略是默认拒绝：
- 逐点检查到最近路网边的距离，阈值默认 0.75 m；
- 检查每个必经点是否真的落在轨迹上，阈值默认 1.25 m。

为了在几千点的路网上还能跑得动，边按 50 m 网格建了空间索引。
"""

from __future__ import annotations

import math

from .geo import point_segment_distance
from .osm import Network

__all__ = ["ValidationError", "OffroadIndex", "validate_route"]


class ValidationError(RuntimeError):
    """校验不通过。异常消息里带具体数值，便于定位。"""


class OffroadIndex:
    def __init__(self, network: Network, cell_m: float = 50.0) -> None:
        self.network = network
        self.projection = network.projection()
        self.cell_m = cell_m
        self.buckets: dict[tuple[int, int], list[int]] = {}
        for index, (first, second) in enumerate(network.edges):
            a = self.projection.to_xy(*network.nodes[first])
            b = self.projection.to_xy(*network.nodes[second])
            for cell in self._cells_for_box(a, b):
                self.buckets.setdefault(cell, []).append(index)

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return (math.floor(x / self.cell_m), math.floor(y / self.cell_m))

    def _cells_for_box(self, a: tuple[float, float], b: tuple[float, float]):
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        cells = set()
        for cx in range(math.floor(x0 / self.cell_m), math.floor(x1 / self.cell_m) + 1):
            for cy in range(math.floor(y0 / self.cell_m), math.floor(y1 / self.cell_m) + 1):
                cells.add((cx, cy))
        return cells

    def candidates(self, point: tuple[float, float]) -> list[int]:
        x, y = self.projection.to_xy(*point)
        cx, cy = self._cell(x, y)
        found: set[int] = set()
        radius = 1
        while not found and radius <= 8:
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    found.update(self.buckets.get((cx + dx, cy + dy), ()))
            radius += 1
        if not found:
            return list(range(len(self.network.edges)))
        return sorted(found)

    def distance(self, point: tuple[float, float]) -> tuple[float, int]:
        best = (math.inf, -1)
        for index in self.candidates(point):
            first, second = self.network.edges[index]
            distance, _ = point_segment_distance(
                self.projection, point, self.network.nodes[first], self.network.nodes[second]
            )
            if distance < best[0]:
                best = (distance, index)
            if distance < 1e-6:
                break
        return best


def validate_route(
    route: list[tuple[float, float]],
    network: Network,
    max_offroad_m: float = 0.75,
    checkpoints: dict[str, str] | None = None,
    max_checkpoint_offset_m: float = 1.25,
    index: OffroadIndex | None = None,
) -> dict:
    if not route:
        raise ValidationError("路径为空")
    index = index or OffroadIndex(network)

    worst = (-1.0, None, -1)
    for point in route:
        distance, edge_index = index.distance(point)
        if distance > worst[0]:
            worst = (distance, point, edge_index)
    if worst[0] > max_offroad_m:
        latitude, longitude = worst[1]  # type: ignore[misc]
        raise ValidationError(
            f"离路校验失败：最大偏离 {worst[0]:.3f} m，阈值 {max_offroad_m:.2f} m，"
            f"位置 ({latitude:.7f}, {longitude:.7f})"
        )

    offsets: dict[str, float] = {}
    if checkpoints:
        projection = network.projection()
        for ref, node in checkpoints.items():
            coordinate = network.nodes[node]
            # 用局部平面近似换算成米
            x, y = projection.to_xy(coordinate[0], coordinate[1])
            offset = min(
                math.hypot(
                    projection.to_xy(*route_point)[0] - x,
                    projection.to_xy(*route_point)[1] - y,
                )
                for route_point in route
            )
            offsets[ref] = offset
        missing = {ref: value for ref, value in offsets.items() if value > max_checkpoint_offset_m}
        if missing:
            detail = "、".join(f"{ref}={value:.2f} m" for ref, value in sorted(missing.items()))
            raise ValidationError(f"必经点覆盖校验失败：{detail}（阈值 {max_checkpoint_offset_m:.2f} m）")

    return {
        "passed": True,
        "max_offroad_m": round(worst[0], 4),
        "max_offroad_at": [round(worst[1][0], 8), round(worst[1][1], 8)] if worst[1] else None,
        "checkpoint_offsets_m": {ref: round(value, 4) for ref, value in offsets.items()},
        "thresholds": {
            "max_offroad_m": max_offroad_m,
            "max_checkpoint_offset_m": max_checkpoint_offset_m,
        },
        "route_points": len(route),
    }
