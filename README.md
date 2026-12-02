# trace2route

把"跑步 App 里的历史轨迹"变成"可复现、可校验的虚拟跑步路线"的数据层工具链。

纯 Python 标准库实现（Python ≥ 3.11），零第三方依赖，无 GUI、无二进制、不含任何地图数据。
它只做一件事：**输入真实轨迹与一份路图，输出一条严格贴路的 GPX**，并把每一步的中间结果写成可复查的 JSON。

```
真实 GPX ──┐
           ├─► 轨迹清洗/重采样 ─► 共识路网(OSM) ─► 必经点吸附 ─► 顺序推断 ─► 长度扩展 ─► 速度采样 ─► GPX
路图 OSM ──┘                                                    │
                                                                └─► 强制校验（离路 ≤ 0.75 m，点位 ≤ 1.25 m）
```

## 它解决什么问题

把历史运动轨迹当作"证据"来使用，常见于三类需求：

1. **路线复现**：给定一次真实跑步经过的几个地点，生成一条与当时顺序、里程、配速一致的路线。
2. **路网还原**：手里只有几十条零散轨迹，想反推这些轨迹实际走过的道路结构。
3. **结果自证**：生成的东西必须可被程序验证"Yes，每个采样点都在这张路网的边上"，而不是"看起来像"。

这三件事的共性是把"模拟"变成"约束求解"：路线不是画出来的，而是在路网上算出来的；一旦算不出来就失败，而不是退化成一条穿墙的直线。

## 方法概览：区域路网计算 + 点位轨迹模拟

仓库的能力可以拆成两个可独立使用的部分，二者共用同一套坐标模型与路网模型：

- **区域路网计算**（`t2r from-tracks`）：把某片区域里的多条历史轨迹当作"观测证据"，用栅格共识重建它们实际走过的道路结构，再做连通性体检（`t2r check`）与缺口缝合（`t2r bridge`），得到一张可计算、可校验的 OSM 路网。
- **点位轨迹模拟**（`t2r plan`）：给定路网与若干必经点，推断真实经过顺序 → 按目标里程延展成闭环 → 按配速与速度波动逐秒采样 → 用硬阈值证明"每个采样点都在路上、每个点位都被经过"。

中间的每一步都落成可复查的 JSON，不依赖"看起来像"。算法本身（八段管线 P1–P8、复杂度、与常见做法的差别、已知局限）见 [docs/methods.md](docs/methods.md)；端到端数据流与产物清单见 [docs/pipeline.md](docs/pipeline.md)；接口速查见 [docs/api.md](docs/api.md)。

## 快速开始

```bash
# 方式一（免安装）：仓库根目录下
PYTHONPATH=src python -m trace2route.cli demo --out out
# Windows: set PYTHONPATH=src   /   PowerShell: $env:PYTHONPATH="src"

# 方式二（推荐）：安装为命令
python -m pip install -e .
t2r demo --out out
```

`demo` 使用完全虚构的坐标（原点 30.0°N, 120.0°E，两个互不相连的街区）跑通全流程，输出：

- `out/demo_network.osm`：缝合后的单连通路网
- `out/demo_plan_*.gpx`：1 Hz 采样的路线
- `out/demo_plan_*.json`：点位吸附结果、顺序来源、校验报告

无需联网、无需任何外部数据。

## 命令行

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `t2r demo` | 虚构数据跑通全流程 | `--out` `--distance` `--max-gap` |
| `t2r check` | 路网体检：连通分量、断头、负数 ID、建议缝合 | `--network` `--max-gap` |
| `t2r bridge` | 缝合断口，输出新路网 | `--network` `--out` `--keep-ids` |
| `t2r from-tracks` | 多条真实 GPX → 共识路网 | `--tracks` `--min-support` `--cell` `--step` |
| `t2r plan` | 路网 + 必经点 → 路线 GPX | `--network` `--waypoints` `--refs` `--distance` `--pace` `--history` |
| `t2r validate` | 校验任意 GPX 是否贴路 | `--network` `--gpx` `--max-offroad` |
| `t2r stats` | 轨迹清洗后的统计 | `--tracks` |
| `t2r calibrate` | 多次观测聚类出稳定必经点 | `--observations` `--radius` |

所有命令输出 JSON 到 stdout；失败用非零退出码，便于接 CI 或工作流。

## 输入约定

**路网 OSM**：`<way>` + `<nd>` 即可，边权按坐标计算距离。必经点两种写法都支持：

```xml
<node id="1" lat="30.0000" lon="120.0000">
  <tag k="role" v="waypoint"/>
  <tag k="ref" v="A"/>
  <tag k="name" v="南门"/>
</node>
```

或挂在 way 上（`<tag k="role" v="waypoint"/>` + `ref` + `name`），加载时统一成 `ref → {name, node}`。
节点 ID 允许为负数（某些编辑器导出如此），`normalise_ids()` 会安全地重编号并同步点位引用。

**点位文件**（`--waypoints`）：JSON 数组，`ref` 唯一，坐标支持 `lat/lon` 或 `latitude/longitude`。

```json
[{ "ref": "A", "name": "南门", "lat": 30.0, "lon": 120.0 }]
```

**历史顺序**（`--history`，可选）：用于还原真实经过顺序。

```json
[{ "date": "2026-03-01", "refs": ["A", "C", "B"] }]
```

点位集合与本次完全一致的历史记录会被优先采用；否则用它统计"最常出现的起点"。

## 校验语义

`plan` 结束前一定会校验，任一不满足直接抛错、不产出 GPX：

- **贴路**：整条路线上任意采样点到最近路网边的最短距离 ≤ `0.75 m`（`--max-offroad`）。
- **过点**：每个必经点到路线的最短距离 ≤ `1.25 m`（`--max-checkpoint`）。

这两个阈值不是装饰：它们把"生成的路线"与"路网上真实存在的路径"钉死在一起，
任何绕路、抄近道、穿墙都会立刻暴露。`t2r validate` 可以对任意第三方 GPX 复跑同一套判定。

## 项目结构

```
trace2route/
├── pyproject.toml
├── MANIFEST.in                # sdist 需带上 docs / tests / examples
├── README.md
├── LICENSE                    # MIT，仅覆盖本仓库代码
├── ACKNOWLEDGEMENTS.md        # 对两个前置项目的致谢与边界
├── THIRD_PARTY_NOTICES.md     # 与上游项目的边界说明
├── CHANGELOG.md
├── CONTRIBUTING.md
├── DISCLAIMER.md
├── examples/                  # 点位 / 历史顺序样例
├── docs/
│   ├── methods.md             # 方法：T2R 八段管线（P1–P8）
│   ├── api.md                 # 接口速查
│   ├── pipeline.md            # 端到端数据流与产物
│   ├── algorithms.md          # 每个算法为什么这么写
│   └── integration.md         # 如何接模拟器（GPX / HTTP / 命令行）
├── src/trace2route/
│   ├── geo.py                 # 局部投影、球面距离、WGS84/GCJ-02/BD-09
│   ├── osm.py                 # 路网模型、连通分量、缝合、读写
│   ├── graph.py               # Dijkstra、顺序推断、闭环拼接、长度扩展
│   ├── tracks.py              # GPX 读取、清洗、重采样
│   ├── consensus.py           # 多轨迹 → 共识路网
│   ├── waypoints.py           # 观测聚类、点位吸附
│   ├── simulate.py            # 配速与速度波动采样
│   ├── validate.py            # 贴路 / 过点校验
│   ├── planner.py             # 编排 + 产物落盘
│   ├── gpx_io.py              # GPX 1.1 写出（含 speed 扩展）
│   ├── demo.py                # 虚构演示数据
│   └── cli.py                 # t2r
└── tests/                     # unittest，无需 pytest
```

## 与上游项目的关系

本仓库是从两个独立项目之间"抠出来"的中间层，**不包含也不分发它们的代码或二进制**：

- 位置注入端：负责把坐标喂给设备（本文档称"注入器"）。
- 模拟器控制端：负责在电脑上跑一个可控的定位设备（本文档称"控制器"）。

本仓库只负责它们之间的数据契约：**GPX 进，GPX 出**。仓库内不含任何真实校园/单位路图，
路网一律由使用者自行提供（或由 `from-tracks` 从自己的轨迹生成）。
细节见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 致谢

本仓库的方法与验收标准，是在下面两个前置项目的真实使用与对接中逐步磨出来的：

- **[NekoSportsWorldTool](https://github.com/YanamiNeko/NekoSportsWorldTool)**（作者 [YanamiNeko](https://github.com/YanamiNeko)）：提供了"以道路模式跑出路线"的模拟器与道路模式设计。"路线必须是真实可通行道路，而不是若干点的连线"这条验收前提，来自与它的对接实践；里程延展、闭环回到起点等约束也与它的用法相互印证。该项目以 CC BY-NC 4.0 发布，**本仓库不再分发其代码或二进制**，也与其作者无从属关系。
- **Route Studio / ios_location_controller**：提供了"把 GPX 灌进可控定位设备的图形工作台"。本仓库的 GPX 契约（1 Hz 采样、含速度扩展、`lat/lon/time` 三元组）与工作流顺序（先算路线并校验 → 再导入 → 再启动模拟器）来自与它的对接实践。其原始发布未附带开源许可（默认保留全部权利），因此这里只致谢项目本身，不复制其代码。

若你是这两个项目的作者，认为署名方式或边界说明需要调整，欢迎按 [CONTRIBUTING.md](CONTRIBUTING.md) 提 issue。完整说明见 [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)。

## 适用与不适用

适用：自有轨迹的路线复现、路网结构反推、生成结果的可验证性要求、离线/内网环境。

不适用：绕过他人设备的风控与合规审查、伪造他人运动记录、任何需要"骗过平台"的场景。
作者立场见 [DISCLAIMER.md](DISCLAIMER.md)。

## 开发

```bash
python -m unittest discover -s tests      # 25 个测试，约 0.05 s
```

无 pytest、无 mock 框架、无网络依赖；测试里的所有坐标都是虚构的。
