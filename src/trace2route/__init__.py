"""trace2route：从真实轨迹到可复现路线的开源工具链。

模块划分
--------
geo        坐标转换与局部投影
osm        OSM 路网读写、连通性诊断、断口缝补、ID 规整
graph      Dijkstra、闭环搜索、顺序推断
tracks     真实轨迹（GPX）导入与清洗
consensus  多轨迹共识路网
waypoints  必经点聚类标定与吸附
planner    路线规划（回环拼接、按目标距离延伸）
simulate   1 Hz GPS 轨迹合成
validate   离路距离与必经点覆盖的硬校验
gpx_io     GPX 1.1 读写
cli        命令行入口
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
