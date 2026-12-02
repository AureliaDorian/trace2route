"""自包含演示：两个互不相连的街区 + 5 个必经点，全部使用虚构坐标。

跑通它就能看到整条链路：断口诊断 -> 缝合 -> 点位吸附 -> 顺序推断 ->
闭环规划 -> 1 Hz 采样 -> 硬校验 -> GPX。演示数据不涉及任何真实地点。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from .geo import LocalProjection
from .osm import Network, load_osm

__all__ = ["build_demo_network", "demo_waypoints", "build_demo_history"]

ORIGIN = (30.0, 120.0)  # 虚构坐标，仅用于演示


def _add_rectangle(
    network: Network,
    projection: LocalProjection,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    step_m: float = 20.0,
) -> None:
    def node_at(x: float, y: float) -> str:
        lat, lon = projection.to_latlon(x, y)
        node_id = f"{x:.0f},{y:.0f}"
        if node_id not in network.nodes:
            network.add_node(node_id, lat, lon)
        return node_id

    edges = []
    x = x0
    while x < x1:
        edges.append(((x, y0), (x + step_m, y0)))
        x += step_m
    y = y0
    while y < y1:
        edges.append(((x1, y), (x1, y + step_m)))
        y += step_m
    x = x1
    while x > x0:
        edges.append(((x, y1), (x - step_m, y1)))
        x -= step_m
    y = y1
    while y > y0:
        edges.append(((x0, y), (x0, y - step_m)))
        y -= step_m

    for start, end in edges:
        network.add_edge(
            node_at(*start), node_at(*end), {"highway": "footway", "source": "demo"}
        )


def build_demo_network(gap_m: float = 80.0) -> Network:
    """南街区 (0,0)-(240,160)，北街区 (0,160+gap)-(240,320+gap)，两者不相连。"""
    projection = LocalProjection(ORIGIN[0], ORIGIN[1])
    network = Network()
    _add_rectangle(network, projection, 0.0, 0.0, 240.0, 160.0)
    _add_rectangle(network, projection, 0.0, 160.0 + gap_m, 240.0, 320.0 + gap_m)
    return network


def demo_waypoints() -> list[dict]:
    projection = LocalProjection(ORIGIN[0], ORIGIN[1])
    specs = [
        ("A", "南门", (0.0, 0.0)),
        ("B", "南侧实验楼", (240.0, 80.0)),
        ("C", "北区图书馆", (120.0, 160.0 + 80.0)),
        ("D", "北区操场", (0.0, 320.0 + 80.0)),
        ("E", "北区公寓", (240.0, 320.0 + 80.0)),
    ]
    result = []
    for ref, name, (x, y) in specs:
        lat, lon = projection.to_latlon(x, y)
        result.append({"ref": ref, "name": name, "lat": lat, "lon": lon})
    return result


def build_demo_history() -> list[dict]:
    """两次历史跑步：顺序 A->B->C->E->D（逆时针），配速约 6 分 10 秒。"""
    return [
        {
            "refs": ["A", "B", "C", "E", "D"],
            "date": "2025-05-01",
            "pace_sec_per_km": 370.0,
        },
        {
            "refs": ["A", "B", "C", "E", "D"],
            "date": "2025-05-08",
            "pace_sec_per_km": 365.0,
        },
    ]


def write_demo_network(path: str | Path) -> Path:
    from .osm import write_osm

    network = build_demo_network()
    return write_osm(network, path)
