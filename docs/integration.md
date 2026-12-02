# 接到模拟器

本仓库的输出是标准 GPX 1.1。任何能"读 GPX 并按时间播放坐标"的模拟器都能接，区别只在适配层怎么写。
下面给三种接法，从最通用到最具体。

## 1. 只用 GPX（通用）

```bash
t2r plan --network net.osm --waypoints wp.json --distance 3000 --out out --name run1
# out/run1.gpx 即最终产物
```

GPX 里的关键信息：

- `<trkpt lat lon>`：坐标（WGS84）
- `<time>`：1 Hz 时间戳，按目标配速排布
- `<extensions><speed_mps>`：每个点的瞬时速度，部分播放器会读取；不读也不影响按时间播放

若模拟器只认"均匀时间间隔"，直接用 `<time>` 即可；时间戳本身就是非均匀的（对应变速），
播放器按时间轴行走即自然呈现快慢。

## 2. 模拟器控制器 HTTP 接口

有一类实验性控制器（Python 起一个本地 web 服务，通过 ADB 控制设备）暴露了四个动作，
按下面顺序调用即可完成一次导入与播放。不同版本的路由可能变化，用前先确认：

| 动作 | 方法 | 载荷 | 说明 |
| --- | --- | --- | --- |
| 导入路线 | `POST /api/import` | `{"gpx": "<GPX 全文>"}` 或文件 | 返回路线 ID / 摘要 |
| 设为当前 | `POST /api/route` | 路线标识 | 切换播放对象 |
| 设置播放参数 | `POST /api/settings` | 见下 | 速度、抖动、循环、随机种子 |
| 开始播放 | `POST /api/connect` | 设备标识 | 连接设备并开始注入 |

播放参数（典型字段，语义按名字即可推断）：

```json
{
  "speed_kmh": 10.0,
  "interval": 1.0,
  "speed_variation_pct": 10,
  "lateral_variation_m": 1.0,
  "variation_period": 12,
  "loop": false,
  "random_seed": 42
}
```

注意：**如果 GPX 里的路线已经是变速的，就把 `speed_variation_pct` 关小或设 0**，
否则两层抖动叠加会破坏"配速一致"这个约束。

一个最小的 HTTP 客户端骨架（标准库即可）：

```python
import json
import urllib.request

BASE = "http://127.0.0.1:8000"

def post(path, payload):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        BASE + path, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read() or b"{}")

gpx_text = open("out/run1.gpx", encoding="utf-8").read()
post("/api/import", {"gpx": gpx_text})
post("/api/route", {"id": "run1"})
post("/api/settings", {"speed_kmh": 10.0, "interval": 1.0, "speed_variation_pct": 0,
                        "lateral_variation_m": 0.5, "variation_period": 12,
                        "loop": False, "random_seed": 42})
post("/api/connect", {})
```

## 3. 位置注入器（命令行）

部分注入器支持直接吃 GPX 或自己的路线格式，常见参数包括"真实道路模式"与"实验模式"。
它们各自的许可与实现独立于本仓库，请按其文档使用；若其接受 GPX，则本仓库输出可直接喂入。

## 4. 接其它设备

只需实现两件事：

1. **读 GPX**：解析 `trkpt` 与 `time`（本仓库的 `tracks.load_gpx` 可直接复用）。
2. **按时间轴写坐标**：以 `<time>` 为节拍，把当前坐标写到设备的定位接口。

本仓库不提供设备驱动，也不假定任何特定注入通道——这层留给使用者，正是为了让工具本身保持中立。

## 5. 与校验闭环

无论接哪种模拟器，建议在播放前跑一次：

```bash
t2r validate --network net.osm --gpx out/run1.gpx
```

它验证的是"文件本身是否贴路"，不依赖模拟器。
如果播放出来看着偏，先怀疑两件事：坐标系（GCJ-02 vs WGS84）与模拟器的插值（线性还是沿路）。
