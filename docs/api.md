# 接口速查

所有函数均可在 `import trace2route` 后按模块调用；无全局状态，无隐式 I/O（读写文件需显式给路径）。
坐标一律用 `(lat, lon)` 元组表示，单位「米」沿用 `m` 后缀，`t` 表示线段参数 `t∈[0,1]`。

## geo

```python
LocalProjection(lat0: float, lon0: float)
    .to_xy(lat, lon) -> (x, y)          # 米
    .to_latlon(x, y) -> (lat, lon)

haversine(a: (lat, lon), b: (lat, lon)) -> float            # 米
point_segment_distance(projection, p, a, b) -> (dist, t)    # t∈[0,1]
wgs84_to_gcj02(lat, lon) -> (lat, lon)
gcj02_to_wgs84(lat, lon, iterations=16) -> (lat, lon)
gcj02_to_bd09(lat, lon) -> (lat, lon)
bd09_to_gcj02(lat, lon) -> (lat, lon)
wgs84_to_bd09(lat, lon) -> (lat, lon)
bd09_to_wgs84(lat, lon, iterations=16) -> (lat, lon)
```

## osm

```python
Network()
    .add_node(node_id, lat, lon) -> node_id
    .add_edge(a, b, tags=None)
    .new_node_id(prefix="n") -> node_id
    .nearest_node(point: (lat, lon)) -> (node_id, distance_m)
    .insert_node_on_edge(coordinate: (lat, lon), edge_index, ref=None, name="") -> node_id
    .components() -> list[set[node_id]]          # 按规模降序
    .dangling_nodes() -> list[node_id]           # degree <= 1
    .bridge_components(max_gap_m=100.0) -> list[dict]
    .prune_edges(keep: Callable[[edge, tags], bool]) -> removed_count
    .drop_isolated_nodes() -> removed_count
    .normalise_ids(start=1) -> dict[old_id, new_id]
    .projection() -> LocalProjection
    .bounding_box() -> (min_lat, min_lon, max_lat, max_lon)
    .degree(node_id) -> int
    .edge_length(edge_index) -> float

load_osm(path) -> Network                 # 节点 ID 原样保留，含负 ID
write_osm(network, path, chain=True) -> Path
```

`bridge_components` 每项为
`{"status": "bridged", "from": node_id, "to": node_id, "gap_m": float, "components": (i, j)}`：
`i`、`j` 是被缝起来的两块连通分量的序号。缝合边带
`{"highway": "connector", "source": "trace2route:gap"}` 标记，便于事后分辨真实道路与推断补线。
缺口超过 `max_gap_m` 时抛 `ValueError`，消息里带最近缺口距离。

锚点存在 `network.waypoints` 中：`ref -> {"name": str, "node": node_id}`。

## graph

```python
dijkstra(network, source, target) -> (distance_m, [node_id, ...])
build_loop(network, order: list[str]) -> (node_path, total_m)
infer_order(network, refs, history=None, ccw_penalty=1.03,
            max_exact_permutations=8) -> OrderResult
extend_to_distance(network, node_path, target_distance) -> (route, loop_length)
signed_area(projection, coords) -> float      # >0 逆时针
```

`OrderResult` 字段：`order`、`source`（`exact_history` / `shortest_cycle_ccw_prior`）、
`length_m`、`counter_clockwise`、`matched`、`alternatives`。

## tracks

```python
Track(name: str, points: list[(lat, lon)] = [], times: list[datetime | None] = [])
    .length_m -> float
    .duration_s -> float | None      # 时间戳不足两个时为 None

load_gpx(path) -> Track
clean(track, max_speed_mps=12.0, min_step_m=0.6, default_dt_s=1.0) -> Track
resample(track, step_m=5.0) -> Track
summarise(track) -> dict
```

## consensus

```python
consensus_edges(tracks, cell_m=7.0, step_m=5.0, min_support=2) -> list[dict]
network_from_edges(edges, name="") -> Network
```

每条边：`{"a": (lat, lon), "b": (lat, lon), "support": int, "length_m": float}`。
`support` 是走过这条边（栅格单元对）的独立轨迹条数。

## waypoints

```python
cluster_observations(observations, radius_m=30.0) -> list[dict]
nearest_edge(network, point: (lat, lon)) -> (edge_index, distance_m, t)
snap_waypoints(network, specs, node_snap_m=8.0, max_offset_m=40.0) -> list[dict]
```

`observations`：`[{"name": str, "lat": float, "lon": float, "source": str?}, ...]`；
聚类结果每项为 `name`、`lat`、`lon`、`count`、`spread_m`、`sources`，按 `count` 降序。

`specs`：`[{"ref": str, "lat": float, "lon": float, "name": str?}, ...]`；
结果每项为 `ref`、`node`、`offset_m`、`action`（`snap_node` / `split_edge`）。
偏移超过 `max_offset_m` 时抛 `ValueError`，避免把远点硬拽到路上。

`nearest_edge` 是模块级函数（`Network` 上只有 `nearest_node`），内部遍历所有边，
复杂度 `O(E)`，适合一次性吸附；成批校验请改用 `validate.OffroadIndex` 的空间索引。

## simulate

```python
speed_weights(duration_s, seed=42, slow_amplitude=0.055, slow_cycles=7.0,
              fast_amplitude=0.025, fast_cycles=23.0, noise=0.0,
              min_factor=0.82) -> list[float]
sample_route(route, target_distance_m, duration_s, start_time,
             seed=42, lateral_jitter_m=0.0, noise=0.0) -> list[dict]
```

`start_time` 必填（`datetime`，建议带时区）。每个采样点：
`{"t": int, "lat", "lon", "speed_mps", "time": datetime}`，`t` 为相对起点第几秒。

## validate

```python
OffroadIndex(network, cell_m=50.0)
    .distance(point: (lat, lon)) -> (distance_m, edge_index)

validate_route(route, network, max_offroad_m=0.75,
               checkpoints: dict[ref, node_id] | None = None,
               max_checkpoint_offset_m=1.25,
               index: OffroadIndex | None = None) -> dict
```

返回：`passed`、`max_offroad_m`、`max_offroad_at`、`checkpoint_offsets_m`、
`thresholds`、`route_points`。失败抛 `ValidationError`，消息含数值与坐标。
批量校验同一路网时把 `index` 传进来可复用索引，避免重复建格。

## planner

```python
plan_route(network, refs, target_distance_m=2600.0, pace_sec_per_km=None,
           history=None, start_time=None, seed=42,
           network_name="network.osm") -> (Plan, samples)

save_plan(plan, samples, output_dir, name="plan")
    -> {"gpx": str, "summary": str, "data": dict}
load_waypoint_specs(path) -> list[dict]
```

`Plan` 字段：`network_name`、`network_nodes`、`network_edges`、`order`、
`order_source`、`order_length_m`（必经点顺序决定的一圈长度）、`base_loop_m`、
`repeated_loop_m`（实际走的闭环长度）、`target_distance_m`、`duration_s`、
`pace_sec_per_km`、`start_time`、`route`、`waypoints`、`order_meta`。

`Plan.to_dict()` 是对外产物：把上面的字段序列化，键名为
`network`、`network_nodes`、`network_edges`、`order`、`order_source`、
`order_length_m`、`order_meta`、`waypoints`、`base_loop_length_m`、
`repeated_loop_length_m`、`target_distance_m`、`duration_s`、`pace_sec_per_km`、
`start_time`、`route_points`。`save_plan` 会再补上 `gpx`、`gpx_points` 两个字段。

## cli

```bash
t2r demo        --out out
t2r from-tracks --tracks a.gpx b.gpx c.gpx --min-support 2 --out net.osm
t2r check       --network net.osm --max-gap 100
t2r bridge      --network net.osm --max-gap 100 --keep-ids --out bridged.osm
t2r plan        --network bridged.osm --waypoints w.json --refs A,B,C \
                --distance 2500 --pace 360 --out out
t2r validate    --network bridged.osm --gpx out/plan_20260501_063000.gpx
```

退出码：`0` 通过，`1` 校验失败或输入不合法（失败必须响，不静默降级）。

## 最小示例

```python
from datetime import datetime, timezone

from trace2route.osm import load_osm
from trace2route.planner import plan_route, save_plan
from trace2route.validate import validate_route

network = load_osm("net.osm")
network.bridge_components(max_gap_m=100.0)

plan, samples = plan_route(
    network, ["A", "B", "C"],
    target_distance_m=2500.0,
    pace_sec_per_km=360.0,
    start_time=datetime(2026, 5, 1, 6, 30, tzinfo=timezone.utc),
)
checkpoints = {ref: network.waypoints[ref]["node"] for ref in ["A", "B", "C"]}
report = validate_route(plan.route, network, checkpoints=checkpoints)
assert report["passed"]
save_plan(plan, samples, "out", name="run1")
```
