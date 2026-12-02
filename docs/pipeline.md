# 端到端数据流

## 输入

| 输入 | 必备 | 说明 |
| --- | --- | --- |
| 路网 OSM | 是 | 只使用 `<way><nd/></way>` 的几何；`role=waypoint` 的标签作为必经点 |
| 必经点 JSON | 是（`plan`） | `ref` 唯一，坐标 WGS84 |
| 历史顺序 JSON | 否 | 有则优先还原真实经过顺序；无则求最短闭环 |
| 真实轨迹 GPX | 否 | 供 `from-tracks` 反推路网、`stats` 统计 |
| 目标里程 / 配速 | 否 | 默认 2500 m / 由配速推算时长 |

## 阶段

```
1. 轨迹清洗        clean()      去重、按速度上限剔除跳点、时间单调化
2. 重采样          resample()   按累计距离等距插值（默认 5 m）
3. 共识路网        consensus_edges()  网格量化 → 逐边统计支持轨迹数 → network_from_edges()
4. 路网缝合        bridge_components()  跨分量最近点对，只认断头端点，超限拒绝
5. 点位吸附        snap_waypoints()  够近绑节点，否则投影到最近边并插入节点
6. 顺序推断        infer_order()  历史精确匹配优先，否则最短闭环（逆时针偏好）
7. 闭环与扩展      build_loop() / extend_to_distance()  不足循环填充，超出按比例截断
8. 速度采样        speed_weights() / sample_route()  1 Hz，非均匀步长保证走完全程
9. 强制校验        validate_route()  离路阈值 + 点位阈值
10. 落盘           write_gpx() / save_plan()
```

## 一次完整流程

```bash
# 1) 体检现有路网
t2r check --network my_network.osm --max-gap 100

# 2) 若分量 > 1，缝合（-o 输出新文件，原文件不动）
t2r bridge --network my_network.osm --out my_network_connected.osm --max-gap 100

# 3) 规划：4 个必经点，目标 3 km，配速 6:10/km
t2r plan \
  --network my_network_connected.osm \
  --waypoints examples/waypoints.example.json \
  --history examples/history.example.json \
  --distance 3000 --pace 370 \
  --out out --name run1

# 4) 复验（对任何 GPX 都可用）
t2r validate --network my_network_connected.osm --gpx out/run1.gpx
```

## 产物

`plan` 写出两个文件：

```
out/run1.gpx          1 Hz 采样，<trkpt> 带 <time> 与 <extensions><speed_mps>
out/run1.json         order / order_source / base_loop_m / repeated_loop_m /
                      target_distance_m / duration_s / pace_sec_per_km /
                      snapping / validation
```

`order_source` 有三种取值，直接说明这条路线是怎么来的：

- `exact_history`：与某次历史记录的经过点集合完全一致，按历史顺序走。
- `shortest_cycle_ccw_prior`：没有历史可用，选了最短闭环（逆时针偏好）。
- `shortest_cycle`：同上但结果本身是顺时针。

## 常见故障与处置

| 现象 | 原因 | 处置 |
| --- | --- | --- |
| `check` 返回 2，分量 > 1 | 路网不连通（缺桥、缺人行道） | `bridge` 缝合，或补画缺失路段 |
| `bridge` 抛 `ValueError: 最近的分量间距 ... 超过` | 缺口太大，缝合会造出假路 | 降低 `--max-gap` 后手工补路，或换数据源 |
| `snap_waypoints` 抛 `ValueError` | 点位离路超过 `--max-offset`（默认 40 m） | 修正点位坐标，或确认该点确实不在路网上 |
| `validate` 失败，离路 40+ m | 生成的轨迹离开了路网（常见于坐标抓错、路图过期） | 先 `check` 路网，再核对点位坐标系（GCJ-02 还是 WGS84） |
| 点数远少于预期 | 目标里程小于闭环长度，按比例截断 | 提高 `--distance` 或减少必经点 |
| 顺序与记忆不符 | 无历史时用最短闭环 | 提供 `--history` 指定真实顺序 |

## 坐标系陷阱

中国境内手机 App 常见三种坐标：WGS84（GPS 原始）、GCJ-02（国测局偏移）、BD-09（百度）。
三者混用会产生 **约 50–500 m 的系统性偏移**，表现为"明明在路上，校验却说离路 300 m"。
本仓库提供 `wgs84_to_gcj02` / `gcj02_to_wgs84` / `wgs84_to_bd09` / `bd09_to_wgs84`，
统一在导入前转换到 WGS84。
