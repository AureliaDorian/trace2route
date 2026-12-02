# 致谢

本仓库的成形，受益于下面两个前置项目。它们各自解决了一段本仓库刻意不碰的问题：
一个负责"把坐标送到设备上"，一个负责"在电脑上可控地产生定位"。本仓库只补中间那段数据层。

需要说明的是：**本仓库不包含、不链接、不分发这两个项目的任何代码或二进制**，
致谢表示方法上的启发与工程上的配合，**不表示它们对本仓库背书，也不表示本仓库隶属于它们**。

## NekoSportsWorldTool

- 作者：**YanamiNeko**（GitHub: [@YanamiNeko](https://github.com/YanamiNeko)）
- 项目：<https://github.com/YanamiNeko/NekoSportsWorldTool>
- 许可：**CC BY-NC 4.0**（署名 + 禁止商业使用）

感谢作者把"打卡点拟合 + 自然速度曲线 + 点位吸附"这套轨迹生成思路做成了可运行的工具，
并明确标注了非商业许可。本仓库的"路网约束 + 速度波动"思路受其启发，但为独立实现：

- 不复制其轨迹生成器代码，不内置其二进制；
- 不实现任何协议层、签名、加密或账号自动化逻辑；
- 若使用者希望使用该项目，请**自行前往其仓库**获取，并遵守 CC BY-NC 4.0（商用需另行授权）。

## Route Studio / ios_location_controller

- 项目：**Route Studio**（包名 `ios_location_controller`），本地 iOS / Android 路线编辑与模拟定位测试工具，
  Web 服务仅监听本机回环地址，支持 GPX 导入、沿路线播放、速度与波动参数、随机种子与循环开关。
- 致谢其作者：本项目在本地部署环境中作为"模拟器控制端"与 Route Studio 配合使用，其
  `/api/import`、`/api/route`、`/api/settings`、`/api/connect` 的交互方式为
  [docs/integration.md](docs/integration.md) 的接口约定提供了参照。
- 该项目未附带开源许可文件，**默认保留全部权利**；因此本仓库不分发其代码，也不对其可用性作任何保证。

## 其他

- 坐标转换（WGS84 / GCJ-02 / BD-09）与 Dijkstra、并查集、栅格索引均为公开通用算法，本仓库独立实现。
- 感谢所有愿意把"轨迹数据"当作可验证证据而非黑盒结果来对待的人。
