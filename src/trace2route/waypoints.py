"""必经点：观测聚类标定与吸附到路网。

真实数据里同一个必经点在多次跑步中的坐标会漂 5-30 m（不同定位精度、
不同设备）。这里先按名字 + 距离阈值聚类求质心，再把质心吸附到路网：
足够近就直接用最近节点，不够近就投影到最近边上插入新节点——这样
「点位坐标」和「图节点」永远一一对应，后续规划不会因为浮点误差穿墙。
"""

from __future__ import annotations

import math

from .geo import haversine, point_segment_distance
from .osm import Network

__all__ = ["cluster_observations", "snap_waypoints", "nearest_edge"]


def cluster_observations(
    observations: list[dict],
    radius_m: float = 30.0,
) -> list[dict]:
    """observations: [{name, lat, lon, source?}] -> 聚类质心。"""
    clusters: list[dict] = []
    for item in observations:
        point = (float(item["lat"]), float(item["lon"]))
        placed = False
        for cluster in clusters:
            if cluster["name"] != item.get("name"):
                continue
            if haversine(cluster["centroid"], point) <= radius_m:
                cluster["points"].append(point)
                latitude = sum(p[0] for p in cluster["points"]) / len(cluster["points"])
                longitude = sum(p[1] for p in cluster["points"]) / len(cluster["points"])
                cluster["centroid"] = (latitude, longitude)
                placed = True
                break
        if not placed:
            clusters.append(
                {
                    "name": item.get("name", ""),
                    "centroid": point,
                    "points": [point],
                    "sources": [item.get("source", "")],
                }
            )
    result = []
    for cluster in clusters:
        spread = max(
            (haversine(cluster["centroid"], point) for point in cluster["points"]),
            default=0.0,
        )
        result.append(
            {
                "name": cluster["name"],
                "lat": round(cluster["centroid"][0], 8),
                "lon": round(cluster["centroid"][1], 8),
                "count": len(cluster["points"]),
                "spread_m": round(spread, 2),
                "sources": cluster["sources"],
            }
        )
    result.sort(key=lambda item: (-item["count"], item["name"]))
    return result


def nearest_edge(
    network: Network,
    point: tuple[float, float],
) -> tuple[int, float, float]:
    """返回 (边序号, 距离 m, 投影参数 t)。"""
    projection = network.projection()
    best = (0, math.inf, 0.0)
    for index, (first, second) in enumerate(network.edges):
        distance, t = point_segment_distance(
            projection, point, network.nodes[first], network.nodes[second]
        )
        if distance < best[1]:
            best = (index, distance, t)
    return best


def snap_waypoints(
    network: Network,
    specs: list[dict],
    node_snap_m: float = 8.0,
    max_offset_m: float = 40.0,
) -> list[dict]:
    """把 [{ref, name, lat, lon}] 绑定到路网节点，必要时在边上插入节点。"""
    projection = network.projection()
    report = []
    for spec in specs:
        ref = str(spec["ref"])
        point = (float(spec["lat"]), float(spec["lon"]))
        node_id, node_distance = network.nearest_node(point)
        if node_distance <= node_snap_m:
            network.waypoints[ref] = {"name": spec.get("name", ""), "node": node_id}
            report.append({"ref": ref, "node": node_id, "offset_m": round(node_distance, 3), "action": "snap_node"})
            continue
        index, distance, t = nearest_edge(network, point)
        if distance > max_offset_m:
            raise ValueError(
                f"必经点 {ref} 距离最近路网 {distance:.1f} m，超过上限 {max_offset_m:.1f} m；"
                "请检查点位坐标或先补全该段路网"
            )
        first, second = network.edges[index]
        a = network.nodes[first]
        b = network.nodes[second]
        snapped = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        node = network.insert_node_on_edge(snapped, index, ref=ref, name=spec.get("name", ""))
        report.append({"ref": ref, "node": node, "offset_m": round(distance, 3), "action": "insert_on_edge"})
    return report
