# 变更记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

## [0.1.0] - 2026-12-01

首个可上传版本。

### 新增

- 路网模型与 OSM 读写：无向边图、并查集连通分量、断头检测、负数 ID 归一化。
- 断口缝合：仅在分量断头端点间连线，间距超限抛错而非硬连。
- 多轨迹共识路网：5 m 重采样 + 7 m 网格量化 + 按轨迹数统计边支持度。
- 必经点吸附：近节点绑定，否则投影到最近边并插入节点；超限报错。
- 顺序推断：历史精确匹配优先，否则最短闭环 + 逆时针先验（×1.03）。
- 长度延展：不足循环填充，超出按比例截断，误差 < 1e-3。
- 运动学采样：双正弦速度权重，1 Hz 输出，保证总里程与总时长同时成立。
- 硬校验：离路 ≤ 0.75 m、必经点 ≤ 1.25 m，失败即拒绝产出。
- CLI：`demo` `check` `bridge` `from-tracks` `plan` `validate` `stats` `calibrate`。
- 25 个 unittest 用例，覆盖坐标、路网、管线、共识与打包元数据五组。
- 文档：`docs/methods.md`（八段管线与复杂度）、`docs/api.md`（接口速查）、
  `docs/pipeline.md`、`docs/algorithms.md`、`docs/integration.md`；
  `examples/` 提供点位与历史顺序样例。
- 致谢与边界：`ACKNOWLEDGEMENTS.md`、`THIRD_PARTY_NOTICES.md`、`DISCLAIMER.md`。
- 上传就绪：`MANIFEST.in` 让 sdist 带上 docs / tests / examples；
  `tests/test_packaging.py` 校验 pyproject 元数据、入口可导入、许可证声明一致。
- GitHub Actions：ubuntu + windows，Python 3.11 / 3.12。

### 修复

- `bd09_to_wgs84` 缺少最后一次 GCJ→WGS84 反解，导致约 2.4 m 系统偏移。
- `bridge` 子命令的 `--keep-ids` 开关未生效。
