"""OSM 路网：读取、写出、连通性诊断、断口缝补、ID 规整。

设计要点
--------
1. 节点 ID 一律按字符串处理，负数 ID（JOSM 手工编辑的常见产物）不会崩，
   需要时可以一键规整成从 1 开始的正整数。
2. 必经点统一表达为「带 role=waypoint 的节点」，ref 作为对外的唯一点位编号。
3. 提供连通分量诊断与断口缝合，把「多条互不相连的碎片」合成可 Dijkstra 的图。
"""

from __future__ import annotations

import collections
import math
import xml.etree.ElementTree as ET
from pathlib import Path

from .geo import LocalProjection, haversine

__all__ = ["Network", "load_osm", "write_osm"]


class Network:
    """无向路网。边只存一次，邻接表缓存边长（米）。"""

    def __init__(self) -> None:
        self.nodes: dict[str, tuple[float, float]] = {}
        self.edges: list[tuple[str, str]] = []
        self.edge_tags: list[dict[str, str]] = []
        # ref -> {"name": str, "node": node_id}
        self.waypoints: dict[str, dict[str, str]] = {}
        self._adjacency: dict[str, list[tuple[str, float]]] | None = None
        self._incident: dict[str, list[int]] | None = None
        self._edge_set: set[tuple[str, str]] = set()

    # ---------- 构建 ----------

    def add_node(self, node_id: str, lat: float, lon: float) -> str:
        self.nodes[str(node_id)] = (float(lat), float(lon))
        return str(node_id)

    def add_edge(self, first: str, second: str, tags: dict[str, str] | None = None) -> None:
        if first == second:
            return
        key = (first, second) if first < second else (second, first)
        if key in self._edge_set:
            return
        self._edge_set.add(key)
        self.edges.append((first, second))
        self.edge_tags.append(tags or {})
        self._adjacency = None
        self._incident = None

    def new_node_id(self, prefix: str = "n") -> str:
        index = len(self.nodes) + 1
        while f"{prefix}{index}" in self.nodes:
            index += 1
        return f"{prefix}{index}"

    # ---------- 查询 ----------

    def __len__(self) -> int:
        return len(self.nodes)

    def _rebuild(self) -> None:
        adjacency: dict[str, list[tuple[str, float]]] = collections.defaultdict(list)
        incident: dict[str, list[int]] = collections.defaultdict(list)
        for index, (first, second) in enumerate(self.edges):
            length = haversine(self.nodes[first], self.nodes[second])
            adjacency[first].append((second, length))
            adjacency[second].append((first, length))
            incident[first].append(index)
            incident[second].append(index)
        self._adjacency = dict(adjacency)
        self._incident = dict(incident)

    @property
    def adjacency(self) -> dict[str, list[tuple[str, float]]]:
        if self._adjacency is None:
            self._rebuild()
        return self._adjacency  # type: ignore[return-value]

    @property
    def incident(self) -> dict[str, list[int]]:
        if self._incident is None:
            self._rebuild()
        return self._incident  # type: ignore[return-value]

    def degree(self, node_id: str) -> int:
        return len(self.adjacency.get(node_id, ()))

    def edge_length(self, index: int) -> float:
        first, second = self.edges[index]
        return haversine(self.nodes[first], self.nodes[second])

    def projection(self) -> LocalProjection:
        if not self.nodes:
            raise ValueError("网络为空，无法确定投影原点")
        latitudes = [coord[0] for coord in self.nodes.values()]
        return LocalProjection(sum(latitudes) / len(latitudes))

    def bounding_box(self) -> tuple[float, float, float, float]:
        lats = [coord[0] for coord in self.nodes.values()]
        lons = [coord[1] for coord in self.nodes.values()]
        return min(lats), min(lons), max(lats), max(lons)

    def nearest_node(self, point: tuple[float, float]) -> tuple[str, float]:
        best_id, best_distance = "", math.inf
        for node_id, coord in self.nodes.items():
            distance = haversine(point, coord)
            if distance < best_distance:
                best_id, best_distance = node_id, distance
        return best_id, best_distance

    # ---------- 结构操作 ----------

    def components(self) -> list[set[str]]:
        parent: dict[str, str] = {node: node for node in self.nodes}

        def find(node: str) -> str:
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node

        for first, second in self.edges:
            a, b = find(first), find(second)
            if a != b:
                parent[a] = b
        groups: dict[str, set[str]] = collections.defaultdict(set)
        for node in self.nodes:
            groups[find(node)].add(node)
        return sorted(groups.values(), key=len, reverse=True)

    def dangling_nodes(self) -> list[str]:
        return [node for node in self.nodes if self.degree(node) <= 1]

    def insert_node_on_edge(
        self,
        coordinate: tuple[float, float],
        edge_index: int,
        ref: str | None = None,
        name: str = "",
    ) -> str:
        """把点投影到指定边上，插入新节点并把该边一分为二。"""
        first, second = self.edges[edge_index]
        tags = self.edge_tags[edge_index]
        node_id = self.new_node_id("p" if ref is None else f"{ref}_")
        self.nodes[node_id] = (float(coordinate[0]), float(coordinate[1]))
        key = (first, second) if first < second else (second, first)
        self._edge_set.discard(key)
        self.edges.pop(edge_index)
        self.edge_tags.pop(edge_index)
        self._adjacency = None
        self._incident = None
        self.add_edge(first, node_id, tags)
        self.add_edge(node_id, second, tags)
        if ref is not None:
            self.waypoints[ref] = {"name": name, "node": node_id}
        return node_id

    def prune_edges(self, keep) -> int:
        """按谓词保留边，返回被删除的边数。"""
        kept_edges: list[tuple[str, str]] = []
        kept_tags: list[dict[str, str]] = []
        removed = 0
        for index, edge in enumerate(self.edges):
            if keep(edge, self.edge_tags[index]):
                kept_edges.append(edge)
                kept_tags.append(self.edge_tags[index])
            else:
                removed += 1
        self.edges = kept_edges
        self.edge_tags = kept_tags
        self._edge_set = {
            (a, b) if a < b else (b, a) for a, b in kept_edges
        }
        self._adjacency = None
        self._incident = None
        return removed

    def drop_isolated_nodes(self) -> int:
        used = {node for edge in self.edges for node in edge}
        removed = [node for node in self.nodes if node not in used]
        for node in removed:
            del self.nodes[node]
        for ref, info in list(self.waypoints.items()):
            if info["node"] not in self.nodes:
                del self.waypoints[ref]
        return len(removed)

    def normalise_ids(self, start: int = 1) -> dict[str, str]:
        """把任意（含负数）节点 ID 重排成正整数，保持拓扑与必经点映射。"""
        ordered = sorted(self.nodes, key=lambda node: (self.nodes[node][1], self.nodes[node][0]))
        mapping = {old: str(start + index) for index, old in enumerate(ordered)}
        self.nodes = {mapping[old]: coord for old, coord in self.nodes.items()}
        self.edges = [(mapping[a], mapping[b]) for a, b in self.edges]
        self._edge_set = {
            (a, b) if a < b else (b, a) for a, b in self.edges
        }
        for info in self.waypoints.values():
            info["node"] = mapping[info["node"]]
        self._adjacency = None
        self._incident = None
        return mapping

    def bridge_components(self, max_gap_m: float = 100.0) -> list[dict]:
        """把距离最近的连通分量用短边缝合，返回实际缝合的缺口清单。"""
        gaps: list[dict] = []
        while True:
            components = self.components()
            if len(components) <= 1:
                return gaps
            anchors = [self._anchor_nodes(component) for component in components]
            best: tuple[float, str, str, int, int] | None = None
            for i in range(len(components)):
                for j in range(i + 1, len(components)):
                    distance, first, second = self._closest_pair(anchors[i], anchors[j])
                    if best is None or distance < best[0]:
                        best = (distance, first, second, i, j)
            assert best is not None
            distance, first, second, i, j = best
            if distance > max_gap_m:
                remaining = len(components) - 1
                gaps.append(
                    {
                        "status": "stopped",
                        "remaining_components": len(components),
                        "nearest_gap_m": round(distance, 2),
                    }
                )
                raise ValueError(
                    f"最近的缺口 {distance:.1f} m 超过上限 {max_gap_m:.1f} m，"
                    f"仍有 {remaining} 处断连；请提高 max_gap_m 或先补测该段路网"
                )
            self.add_edge(first, second, {"highway": "connector", "source": "trace2route:gap"})
            gaps.append(
                {
                    "status": "bridged",
                    "from": first,
                    "to": second,
                    "gap_m": round(distance, 3),
                    "components": (i, j),
                }
            )

    def _anchor_nodes(self, component: set[str]) -> list[str]:
        endpoints = [node for node in component if self.degree(node) == 1]
        return endpoints if endpoints else list(component)

    def _closest_pair(self, left: list[str], right: list[str]) -> tuple[float, str, str]:
        best = (math.inf, left[0], right[0])
        for first in left:
            lat_a, lon_a = self.nodes[first]
            for second in right:
                lat_b, lon_b = self.nodes[second]
                if abs(lat_a - lat_b) > 0.01 or abs(lon_a - lon_b) > 0.01:
                    continue
                distance = haversine(self.nodes[first], self.nodes[second])
                if distance < best[0]:
                    best = (distance, first, second)
        if best[0] == math.inf:
            for first in left:
                for second in right:
                    distance = haversine(self.nodes[first], self.nodes[second])
                    if distance < best[0]:
                        best = (distance, first, second)
        return best


def _parse_tags(element) -> dict[str, str]:
    return {tag.get("k", ""): tag.get("v", "") for tag in element.findall("tag")}


def load_osm(path: str | Path) -> Network:
    """读取 .osm/.xml，节点 ID 保留原样（含负数）。"""
    root = ET.parse(str(path)).getroot()
    network = Network()
    for element in root.findall("node"):
        node_id = element.get("id", "")
        network.add_node(node_id, float(element.get("lat", 0)), float(element.get("lon", 0)))
        tags = _parse_tags(element)
        if tags.get("role") == "waypoint":
            ref = tags.get("ref") or node_id
            network.waypoints[ref] = {"name": tags.get("name", ""), "node": node_id}

    for element in root.findall("way"):
        refs = [node.get("ref", "") for node in element.findall("nd")]
        tags = _parse_tags(element)
        for first, second in zip(refs, refs[1:]):
            if first in network.nodes and second in network.nodes:
                network.add_edge(first, second, tags)
        if tags.get("role") == "waypoint" and refs:
            ref = tags.get("ref") or refs[0]
            network.waypoints[ref] = {"name": tags.get("name", ""), "node": refs[0]}
    return network


def _chain_ways(network: Network) -> list[list[str]]:
    """把无向边串成尽量长的折线，写出的 OSM 更接近人类编辑习惯。"""
    used = [False] * len(network.edges)
    incident = network.incident

    def other_edge(node: str) -> int | None:
        candidates = [index for index in incident.get(node, ()) if not used[index]]
        return candidates[0] if len(candidates) == 1 else None

    def other_end(edge_index: int, node: str) -> str:
        first, second = network.edges[edge_index]
        return second if first == node else first

    ways: list[list[str]] = []
    for start in range(len(network.edges)):
        if used[start]:
            continue
        used[start] = True
        path = [network.edges[start][0], network.edges[start][1]]
        while True:
            tail = path[-1]
            if len(path) > 2 and tail == path[0]:
                break
            if network.degree(tail) != 2:
                break
            edge_index = other_edge(tail)
            if edge_index is None:
                break
            used[edge_index] = True
            path.append(other_end(edge_index, tail))
            if path[-1] == path[0]:
                break
        while True:
            head = path[0]
            if len(path) > 2 and head == path[-1]:
                break
            if network.degree(head) != 2:
                break
            edge_index = other_edge(head)
            if edge_index is None:
                break
            used[edge_index] = True
            path.insert(0, other_end(edge_index, head))
            if path[0] == path[-1]:
                break
        ways.append(path)
    return ways


def write_osm(network: Network, path: str | Path, chain: bool = True) -> Path:
    root = ET.Element("osm", {"version": "0.6", "generator": "trace2route"})
    waypoint_nodes = {info["node"]: (ref, info) for ref, info in network.waypoints.items()}
    for node_id, (lat, lon) in network.nodes.items():
        element = ET.SubElement(
            root, "node", {"id": node_id, "lat": f"{lat:.8f}", "lon": f"{lon:.8f}", "version": "1"}
        )
        if node_id in waypoint_nodes:
            ref, info = waypoint_nodes[node_id]
            ET.SubElement(element, "tag", {"k": "role", "v": "waypoint"})
            ET.SubElement(element, "tag", {"k": "ref", "v": ref})
            if info.get("name"):
                ET.SubElement(element, "tag", {"k": "name", "v": info["name"]})

    ways = _chain_ways(network) if chain else [list(edge) for edge in network.edges]
    for index, refs in enumerate(ways, start=1):
        element = ET.SubElement(root, "way", {"id": str(index), "version": "1"})
        for ref in refs:
            ET.SubElement(element, "nd", {"ref": ref})
        tags = {
            "highway": "footway",
            "source": "trace2route",
        }
        for key, value in tags.items():
            ET.SubElement(element, "tag", {"k": key, "v": value})
    ET.indent(root, space="  ")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    return target
