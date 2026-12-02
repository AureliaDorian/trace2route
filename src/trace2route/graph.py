"""图算法：最短路、闭环拼接、必经点顺序推断。

顺序推断的两条策略
------------------
1. 精确历史匹配：若当前点位集合与某次历史轨迹的必经点集合完全一致，
   直接沿用那次的实际经过顺序（真实顺序永远优先于任何几何推断）。
2. 最短闭环 + 逆时针先验：没有历史可依时，固定一个最常出现的起点，
   枚举剩余点顺序，取闭环总长最短者；历史上逆时针占多数，因此顺时针
   的解乘一个惩罚系数（默认 1.03），用来打破近似对称的解。
"""

from __future__ import annotations

import collections
import heapq
import itertools
import math
from dataclasses import dataclass, field

from .geo import LocalProjection, haversine
from .osm import Network

__all__ = [
    "OrderResult",
    "dijkstra",
    "build_loop",
    "infer_order",
    "signed_area",
    "extend_to_distance",
]


@dataclass
class OrderResult:
    order: list[str]
    source: str  # exact_history | shortest_cycle_ccw_prior | given
    length_m: float
    counter_clockwise: bool | None = None
    matched: dict | None = None
    alternatives: int = 0


def dijkstra(network: Network, source: str, target: str) -> tuple[float, list[str]]:
    if source == target:
        return 0.0, [source]
    queue: list[tuple[float, str]] = [(0.0, source)]
    distances = {source: 0.0}
    previous: dict[str, str] = {}
    while queue:
        distance, node = heapq.heappop(queue)
        if distance > distances.get(node, math.inf):
            continue
        if node == target:
            break
        for neighbour, weight in network.adjacency.get(node, ()):
            candidate = distance + weight
            if candidate < distances.get(neighbour, math.inf):
                distances[neighbour] = candidate
                previous[neighbour] = node
                heapq.heappush(queue, (candidate, neighbour))
    if target not in distances:
        raise ValueError(f"图不连通：{source} 到 {target} 无路径（先跑 bridge_components）")
    path = [target]
    while path[-1] != source:
        path.append(previous[path[-1]])
    path.reverse()
    return distances[target], path


def signed_area(projection: LocalProjection, coords: list[tuple[float, float]]) -> float:
    """有向面积，>0 表示逆时针。"""
    area = 0.0
    for first, second in zip(coords, coords[1:] + coords[:1]):
        ax, ay = projection.to_xy(*first)
        bx, by = projection.to_xy(*second)
        area += ax * by - bx * ay
    return area / 2.0


def _waypoint_nodes(network: Network, refs: list[str]) -> list[str]:
    missing = [ref for ref in refs if ref not in network.waypoints]
    if missing:
        raise KeyError(f"路网里没有这些必经点：{missing}")
    return [network.waypoints[ref]["node"] for ref in refs]


def build_loop(network: Network, order: list[str]) -> tuple[list[str], float]:
    """按顺序在路网上走一圈回到起点，返回节点序列与总长。"""
    nodes = _waypoint_nodes(network, order)
    sequence = nodes + [nodes[0]]
    path: list[str] = []
    total = 0.0
    for first, second in zip(sequence, sequence[1:]):
        length, segment = dijkstra(network, first, second)
        total += length
        path.extend(segment if not path else segment[1:])
    return path, total


def infer_order(
    network: Network,
    refs: list[str],
    history: list[dict] | None = None,
    ccw_penalty: float = 1.03,
    max_exact_permutations: int = 8,
) -> OrderResult:
    refs = list(dict.fromkeys(refs))
    if len(refs) < 2:
        raise ValueError("至少需要 2 个必经点才能构成闭环")
    history = history or []

    selected = set(refs)
    exact = [
        item
        for item in history
        if item.get("refs") and set(item["refs"]) == selected
    ]
    if exact:
        exact.sort(key=lambda item: str(item.get("date", "")), reverse=True)
        best = exact[0]
        order = list(best["refs"])
        if set(order) == selected and order[0] in selected:
            nodes = _waypoint_nodes(network, order)
            sequence = nodes + [nodes[0]]
            length = sum(
                dijkstra(network, a, b)[0] for a, b in zip(sequence, sequence[1:])
            )
            return OrderResult(
                order=order,
                source="exact_history",
                length_m=length,
                matched=best,
                alternatives=len(exact),
            )

    if len(refs) > max_exact_permutations:
        raise ValueError(
            f"没有历史顺序可依且点位数 {len(refs)} 超过枚举上限 {max_exact_permutations}；"
            "请提供历史轨迹，或提高 max_exact_permutations"
        )

    first_counts: collections.Counter[str] = collections.Counter()
    for item in history:
        ordered = item.get("refs") or []
        if ordered and ordered[0] in selected:
            first_counts[ordered[0]] += 1
    if first_counts:
        start = max(refs, key=lambda ref: (first_counts.get(ref, 0), ref))
    else:
        start = refs[0]
    remaining = [ref for ref in refs if ref != start]

    nodes = _waypoint_nodes(network, refs)
    pairs: dict[tuple[str, str], float] = {}
    for first, second in itertools.permutations(nodes, 2):
        pairs[(first, second)] = dijkstra(network, first, second)[0]

    projection = network.projection()
    coords = {ref: network.nodes[network.waypoints[ref]["node"]] for ref in refs}
    best: tuple[float, list[str], float, bool] | None = None
    for tail in itertools.permutations(remaining):
        candidate = [start, *tail]
        sequence = candidate + [candidate[0]]
        length = sum(
            pairs[(network.waypoints[a]["node"], network.waypoints[b]["node"])]
            for a, b in zip(sequence, sequence[1:])
        )
        ccw = signed_area(projection, [coords[ref] for ref in candidate]) > 0
        score = length * (1.0 if ccw else ccw_penalty)
        if best is None or score < best[0]:
            best = (score, candidate, length, ccw)
    assert best is not None
    return OrderResult(
        order=best[1],
        source="shortest_cycle_ccw_prior",
        length_m=best[2],
        counter_clockwise=best[3],
        alternatives=math.factorial(len(remaining)),
    )


def extend_to_distance(
    network: Network,
    node_path: list[str],
    target_distance: float,
) -> tuple[list[tuple[float, float]], float]:
    """把一圈的坐标按目标距离截断或循环填充。"""
    loop_coords = [network.nodes[node] for node in node_path]
    loop_length = sum(
        haversine(first, second) for first, second in zip(loop_coords, loop_coords[1:])
    )
    if loop_length <= 0.0:
        raise ValueError("基础闭环长度为 0，无法按目标距离延伸")
    if target_distance <= loop_length:
        route: list[tuple[float, float]] = [loop_coords[0]]
        travelled = 0.0
        for first, second in zip(loop_coords, loop_coords[1:]):
            segment = haversine(first, second)
            if travelled + segment >= target_distance:
                fraction = (target_distance - travelled) / segment
                route.append(
                    (
                        first[0] + (second[0] - first[0]) * fraction,
                        first[1] + (second[1] - first[1]) * fraction,
                    )
                )
                break
            route.append(second)
            travelled += segment
        return route, loop_length

    route = []
    travelled = 0.0
    while travelled < target_distance:
        progressed = False
        for first, second in zip(loop_coords, loop_coords[1:]):
            segment = haversine(first, second)
            if travelled + segment >= target_distance:
                fraction = (target_distance - travelled) / segment
                route.append(first)
                route.append(
                    (
                        first[0] + (second[0] - first[0]) * fraction,
                        first[1] + (second[1] - first[1]) * fraction,
                    )
                )
                travelled = target_distance
                progressed = True
                break
            route.append(first)
            travelled += segment
            progressed = True
        if not progressed:
            break
    unique: list[tuple[float, float]] = []
    for point in route:
        if not unique or point != unique[-1]:
            unique.append(point)
    return unique, loop_length
