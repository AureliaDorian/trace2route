"""命令行入口：t2r。

常用链路
--------
t2r demo                                   # 自包含演示，一条命令看全流程
t2r check    --network net.osm             # 连通性 / 断口 / 必备点报告
t2r bridge   --network net.osm --max-gap 100 -o fixed.osm
t2r plan     --network net.osm --waypoints wp.json --refs A,B,C --distance 2500 --out out/
t2r validate --network net.osm --gpx out/plan.gpx
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .consensus import consensus_edges, network_from_edges
from .demo import build_demo_history, build_demo_network, demo_waypoints
from .graph import build_loop, infer_order
from .gpx_io import write_gpx
from .osm import load_osm, write_osm
from .planner import load_waypoint_specs, plan_route, save_plan
from .tracks import clean, load_gpx, summarise
from .validate import ValidationError, validate_route
from .waypoints import cluster_observations, snap_waypoints

CHINA_TZ = timezone(timedelta(hours=8))


def _print(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_demo(args: argparse.Namespace) -> int:
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    network = build_demo_network()
    print("演示路网：2 个街区，初始连通分量 2 个")

    components = network.components()
    gaps = network.bridge_components(max_gap_m=args.max_gap)
    report = {
        "components_before": len(components),
        "components_sizes_before": [len(component) for component in components],
        "bridged": gaps,
        "components_after": len(network.components()),
        "nodes": len(network.nodes),
        "edges": len(network.edges),
    }
    _print(report)
    if report["components_after"] != 1:
        print("缝合失败：仍有多个连通分量", file=sys.stderr)
        return 1

    specs = demo_waypoints()
    snapped = snap_waypoints(network, specs)
    network.normalise_ids()

    plan, samples = plan_route(
        network,
        [spec["ref"] for spec in specs],
        target_distance_m=args.distance,
        history=build_demo_history(),
        network_name=str(output / "demo_network.osm"),
    )
    checkpoints = {ref: network.waypoints[ref]["node"] for ref in network.waypoints}
    validation = validate_route(
        plan.route,
        network,
        max_offroad_m=args.max_offroad,
        checkpoints=checkpoints,
        max_checkpoint_offset_m=args.max_checkpoint,
    )
    saved = save_plan(plan, samples, output, name="demo_plan")
    saved["data"]["validation"] = validation
    saved["data"]["snapping"] = snapped
    saved["data"]["components_before"] = len(components)
    Path(saved["summary"]).write_text(
        json.dumps(saved["data"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_osm(network, output / "demo_network.osm")
    _print({"gpx": saved["gpx"], "summary": saved["summary"], "validation": validation})
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    network = load_osm(args.network)
    components = network.components()
    dangling = network.dangling_nodes()
    gaps = []
    if len(components) > 1:
        probe = load_osm(args.network)
        try:
            gaps = probe.bridge_components(max_gap_m=args.max_gap)
        except ValueError as error:
            gaps = [{"error": str(error)}]
    _print(
        {
            "network": str(args.network),
            "nodes": len(network.nodes),
            "edges": len(network.edges),
            "waypoints": len(network.waypoints),
            "components": len(components),
            "component_sizes": [len(component) for component in components[:10]],
            "dangling_nodes": len(dangling),
            "negative_ids": sum(1 for node in network.nodes if node.startswith("-")),
            "suggested_gaps": gaps,
        }
    )
    return 0 if len(components) == 1 else 2


def cmd_bridge(args: argparse.Namespace) -> int:
    network = load_osm(args.network)
    gaps = network.bridge_components(max_gap_m=args.max_gap)
    if not args.keep_ids:
        network.normalise_ids()
    target = write_osm(network, args.out)
    _print({"output": str(target), "gaps": gaps, "components": len(network.components())})
    return 0


def cmd_from_tracks(args: argparse.Namespace) -> int:
    tracks = [clean(load_gpx(path)) for path in args.tracks]
    edges = consensus_edges(
        tracks, cell_m=args.cell, step_m=args.step, min_support=args.min_support
    )
    network = network_from_edges(edges)
    components = network.components()
    if len(components) > 1:
        network.bridge_components(max_gap_m=args.max_gap)
    network.normalise_ids()
    target = write_osm(network, args.out)
    _print(
        {
            "tracks": len(tracks),
            "consensus_edges": len(edges),
            "output": str(target),
            "nodes": len(network.nodes),
            "edges": len(network.edges),
            "components": len(network.components()),
        }
    )
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    network = load_osm(args.network)
    if len(network.components()) > 1:
        network.bridge_components(max_gap_m=args.max_gap)
    specs = load_waypoint_specs(args.waypoints)
    if args.refs:
        wanted = [ref.strip() for ref in args.refs.split(",") if ref.strip()]
        specs = [spec for spec in specs if spec["ref"] in wanted]
        missing = set(wanted) - {spec["ref"] for spec in specs}
        if missing:
            raise SystemExit(f"点位文件里找不到：{sorted(missing)}")
    snapped = snap_waypoints(network, specs, max_offset_m=args.max_offset)

    history = []
    if args.history:
        history = json.loads(Path(args.history).read_text(encoding="utf-8-sig"))

    plan, samples = plan_route(
        network,
        [spec["ref"] for spec in specs],
        target_distance_m=args.distance,
        pace_sec_per_km=args.pace,
        history=history,
        seed=args.seed,
        network_name=str(args.network),
    )
    checkpoints = {spec["ref"]: network.waypoints[spec["ref"]]["node"] for spec in specs}
    validation = validate_route(
        plan.route,
        network,
        max_offroad_m=args.max_offroad,
        checkpoints=checkpoints,
        max_checkpoint_offset_m=args.max_checkpoint,
    )
    saved = save_plan(plan, samples, args.out, name=args.name)
    saved["data"]["validation"] = validation
    saved["data"]["snapping"] = snapped
    Path(saved["summary"]).write_text(
        json.dumps(saved["data"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _print(
        {
            "gpx": saved["gpx"],
            "summary": saved["summary"],
            "order": saved["data"]["order"],
            "order_source": saved["data"]["order_source"],
            "distance_m": saved["data"]["target_distance_m"],
            "validation": validation,
        }
    )
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    network = load_osm(args.network)
    track = clean(load_gpx(args.gpx))
    try:
        report = validate_route(
            track.points,
            network,
            max_offroad_m=args.max_offroad,
        )
    except ValidationError as error:
        print(f"校验失败：{error}", file=sys.stderr)
        return 1
    _print({"gpx": str(args.gpx), **report})
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    _print([summarise(clean(load_gpx(path))) for path in args.tracks])
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    observations = json.loads(Path(args.observations).read_text(encoding="utf-8-sig"))
    clusters = cluster_observations(observations, radius_m=args.radius)
    if args.out:
        Path(args.out).write_text(
            json.dumps(clusters, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    _print(clusters)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="t2r", description="从真实轨迹到可复现路线")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="自包含演示（虚构坐标）")
    demo.add_argument("--out", default="out")
    demo.add_argument("--distance", type=float, default=2400.0)
    demo.add_argument("--max-gap", type=float, default=120.0)
    demo.add_argument("--max-offroad", type=float, default=0.75)
    demo.add_argument("--max-checkpoint", type=float, default=1.25)
    demo.set_defaults(func=cmd_demo)

    check = sub.add_parser("check", help="路网连通性诊断")
    check.add_argument("--network", required=True)
    check.add_argument("--max-gap", type=float, default=100.0)
    check.set_defaults(func=cmd_check)

    bridge = sub.add_parser("bridge", help="缝合断口并输出新路网")
    bridge.add_argument("--network", required=True)
    bridge.add_argument("--max-gap", type=float, default=100.0)
    bridge.add_argument("--out", required=True)
    bridge.add_argument("--keep-ids", action="store_true", help="保留原 ID（含负数）")
    bridge.set_defaults(func=cmd_bridge)

    from_tracks = sub.add_parser("from-tracks", help="由多条真实 GPX 生成共识路网")
    from_tracks.add_argument("--tracks", nargs="+", required=True)
    from_tracks.add_argument("--min-support", type=int, default=2)
    from_tracks.add_argument("--cell", type=float, default=7.0)
    from_tracks.add_argument("--step", type=float, default=5.0)
    from_tracks.add_argument("--max-gap", type=float, default=100.0)
    from_tracks.add_argument("--out", required=True)
    from_tracks.set_defaults(func=cmd_from_tracks)

    plan = sub.add_parser("plan", help="规划路线并输出 GPX")
    plan.add_argument("--network", required=True)
    plan.add_argument("--waypoints", required=True)
    plan.add_argument("--refs", default="")
    plan.add_argument("--distance", type=float, default=2500.0)
    plan.add_argument("--pace", type=float, default=None, help="秒/公里")
    plan.add_argument("--history", default="", help="历史顺序 JSON")
    plan.add_argument("--out", default="out")
    plan.add_argument("--name", default="plan")
    plan.add_argument("--seed", type=int, default=42)
    plan.add_argument("--max-gap", type=float, default=100.0)
    plan.add_argument("--max-offset", type=float, default=40.0)
    plan.add_argument("--max-offroad", type=float, default=0.75)
    plan.add_argument("--max-checkpoint", type=float, default=1.25)
    plan.set_defaults(func=cmd_plan)

    validate = sub.add_parser("validate", help="校验轨迹是否贴合路网")
    validate.add_argument("--network", required=True)
    validate.add_argument("--gpx", required=True)
    validate.add_argument("--max-offroad", type=float, default=0.75)
    validate.set_defaults(func=cmd_validate)

    stats = sub.add_parser("stats", help="轨迹统计")
    stats.add_argument("--tracks", nargs="+", required=True)
    stats.set_defaults(func=cmd_stats)

    calibrate = sub.add_parser("calibrate", help="必经点观测聚类")
    calibrate.add_argument("--observations", required=True)
    calibrate.add_argument("--radius", type=float, default=30.0)
    calibrate.add_argument("--out", default="")
    calibrate.set_defaults(func=cmd_calibrate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
