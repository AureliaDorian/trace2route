"""多轨迹共识路网。

思路：把每条真实轨迹按固定步长重采样，再量化到固定米数的网格；同一对
相邻网格被多少条轨迹走过，就是这条边的「支持度」。支持度 >= min_support
的边保留，得到一张只包含真实被走过的通道的路网——比随手画 OSM 更稳，
也比纯骨架化更少毛刺。
"""

from __future__ import annotations

import collections
import math

from .geo import haversine
from .osm import Network
from .tracks import Track, resample

__all__ = ["consensus_edges", "network_from_edges"]


def _quantiser(cell_m: float, lat0: float):
    dlat = cell_m / 111_320.0
    dlon = cell_m / (111_320.0 * math.cos(math.radians(lat0)))

    def cell_of(lat: float, lon: float) -> tuple[float, float]:
        return (round(lat / dlat) * dlat, round(lon / dlon) * dlon)

    return cell_of


def consensus_edges(
    tracks: list[Track],
    cell_m: float = 7.0,
    step_m: float = 5.0,
    min_support: int = 2,
) -> list[dict]:
    if not tracks:
        return []
    latitudes = [point[0] for track in tracks for point in track.points]
    cell_of = _quantiser(cell_m, sum(latitudes) / len(latitudes))
    support: dict[frozenset, set[str]] = collections.defaultdict(set)

    for track in tracks:
        samples = resample(track, step_m).points
        cells = [cell_of(*point) for point in samples]
        for first, second in zip(cells, cells[1:]):
            if first == second:
                continue
            support[frozenset((first, second))].add(track.name)

    edges = []
    for key, users in support.items():
        if len(users) < min_support:
            continue
        first, second = tuple(key)
        edges.append(
            {
                "a": first,
                "b": second,
                "support": len(users),
                "length_m": round(haversine(first, second), 2),
            }
        )
    edges.sort(key=lambda item: (-item["support"], item["length_m"]))
    return edges


def network_from_edges(edges: list[dict], name: str = "") -> Network:
    network = Network()
    for edge in edges:
        for point in (edge["a"], edge["b"]):
            node_id = f"{point[0]:.7f},{point[1]:.7f}"
            if node_id not in network.nodes:
                network.add_node(node_id, point[0], point[1])
        first = f"{edge['a'][0]:.7f},{edge['a'][1]:.7f}"
        second = f"{edge['b'][0]:.7f},{edge['b'][1]:.7f}"
        network.add_edge(
            first,
            second,
            {"highway": "footway", "source": "consensus", "support": str(edge["support"])},
        )
    if name:
        network.waypoints.setdefault("__name__", {"name": name, "node": next(iter(network.nodes))})
        del network.waypoints["__name__"]
    return network
