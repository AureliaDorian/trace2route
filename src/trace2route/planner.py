"""路线规划：顺序推断 -> 路网闭环 -> 按目标距离延伸 -> 采样成 GPX。

产出物是「可复现」的：同样的路网、点位、目标距离和随机种子，输出完全一致；
plan 的 summary 里记录每一步的中间量（顺序来源、基础环长、重复段长度），
便于复盘为什么这样走。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .graph import OrderResult, build_loop, extend_to_distance, infer_order
from .osm import Network
from .simulate import sample_route

DEFAULT_PACE_SEC_PER_KM = 360.0

__all__ = ["Plan", "plan_route", "load_waypoint_specs", "save_plan"]


@dataclass
class Plan:
    network_name: str
    network_nodes: int
    network_edges: int
    order: list[str]
    order_source: str
    order_length_m: float
    base_loop_m: float
    repeated_loop_m: float
    target_distance_m: float
    duration_s: int
    pace_sec_per_km: float
    start_time: datetime
    route: list[tuple[float, float]] = field(default_factory=list)
    waypoints: dict[str, dict] = field(default_factory=dict)
    order_meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "network": self.network_name,
            "network_nodes": self.network_nodes,
            "network_edges": self.network_edges,
            "order": self.order,
            "order_source": self.order_source,
            "order_length_m": round(self.order_length_m, 2),
            "order_meta": self.order_meta,
            "waypoints": self.waypoints,
            "base_loop_length_m": round(self.base_loop_m, 2),
            "repeated_loop_length_m": round(self.repeated_loop_m, 2),
            "target_distance_m": self.target_distance_m,
            "duration_s": self.duration_s,
            "pace_sec_per_km": round(self.pace_sec_per_km, 2),
            "start_time": self.start_time.isoformat(),
            "route_points": len(self.route),
        }


def load_waypoint_specs(path: str | Path) -> list[dict]:
    """点位文件：JSON 数组，元素至少含 ref/lat/lon，可选 name。"""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("waypoints", [])
    specs = []
    for item in data:
        specs.append(
            {
                "ref": str(item.get("ref", item.get("id", ""))),
                "name": str(item.get("name", "")),
                "lat": float(item["lat"] if "lat" in item else item["latitude"]),
                "lon": float(item["lon"] if "lon" in item else item["longitude"]),
            }
        )
    duplicates = {spec["ref"] for spec in specs if [s["ref"] for s in specs].count(spec["ref"]) > 1}
    if duplicates:
        raise ValueError(f"点位的 ref 重复：{sorted(duplicates)}")
    return specs


def plan_route(
    network: Network,
    refs: list[str],
    target_distance_m: float = 2600.0,
    pace_sec_per_km: float | None = None,
    history: list[dict] | None = None,
    start_time: datetime | None = None,
    seed: int | None = 42,
    network_name: str = "network.osm",
) -> tuple[Plan, list[dict]]:
    if target_distance_m <= 0:
        raise ValueError("目标距离必须为正数")
    for ref in refs:
        if ref not in network.waypoints:
            raise KeyError(f"点位 {ref} 未绑定到路网节点")

    order: OrderResult = infer_order(network, refs, history=history)
    node_path, base_length = build_loop(network, order.order)
    route, loop_length = extend_to_distance(network, node_path, target_distance_m)

    pace = pace_sec_per_km or _pace_from_history(history, refs) or DEFAULT_PACE_SEC_PER_KM
    duration = max(1, round(target_distance_m / 1000.0 * pace))
    plan = Plan(
        network_name=network_name,
        network_nodes=len(network.nodes),
        network_edges=len(network.edges),
        order=order.order,
        order_source=order.source,
        order_length_m=order.length_m,
        base_loop_m=base_length,
        repeated_loop_m=loop_length,
        target_distance_m=target_distance_m,
        duration_s=duration,
        pace_sec_per_km=pace,
        start_time=start_time or datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0),
        route=route,
        waypoints={
            ref: {
                "name": network.waypoints[ref]["name"],
                "lat": round(network.nodes[network.waypoints[ref]["node"]][0], 8),
                "lon": round(network.nodes[network.waypoints[ref]["node"]][1], 8),
            }
            for ref in refs
        },
        order_meta={
            "counter_clockwise": order.counter_clockwise,
            "matched_history": order.matched,
            "alternatives_considered": order.alternatives,
        },
    )
    samples = sample_route(
        route=route,
        target_distance_m=target_distance_m,
        duration_s=duration,
        start_time=plan.start_time,
        seed=seed,
    )
    plan.samples = samples  # type: ignore[attr-defined]
    return plan, samples


def _pace_from_history(history: list[dict] | None, refs: list[str]) -> float | None:
    if not history:
        return None
    selected = set(refs)
    paces = [
        float(item["pace_sec_per_km"])
        for item in history
        if item.get("pace_sec_per_km") and set(item.get("refs", [])) == selected
    ]
    if not paces:
        paces = [float(item["pace_sec_per_km"]) for item in history if item.get("pace_sec_per_km")]
    return sum(paces) / len(paces) if paces else None


def save_plan(plan: Plan, samples: list[dict], output_dir: str | Path, name: str = "plan") -> dict:
    from .gpx_io import write_gpx

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = plan.start_time.strftime("%Y%m%d_%H%M%S")
    gpx_path = directory / f"{name}_{stamp}.gpx"
    write_gpx(gpx_path, samples, name=f"{name} {stamp}", start_time=plan.start_time)
    summary = plan.to_dict()
    summary["gpx"] = str(gpx_path)
    summary["gpx_points"] = len(samples)
    summary_path = directory / f"{name}_{stamp}.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"gpx": str(gpx_path), "summary": str(summary_path), "data": summary}
