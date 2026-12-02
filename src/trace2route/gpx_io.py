"""GPX 1.1 读写。

写出的轨迹带 <extensions><speed_mps>，兼容常见运动分析脚本；时间戳统一
为 UTC，保证跨时区导入不漂移。
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["write_gpx"]

_NAMESPACE = "http://www.topografix.com/GPX/1/1"


def write_gpx(
    path: str | Path,
    samples: list[dict],
    name: str,
    start_time: datetime | None = None,
) -> Path:
    root = ET.Element(
        "gpx",
        {"version": "1.1", "creator": "trace2route", "xmlns": _NAMESPACE},
    )
    metadata = ET.SubElement(root, "metadata")
    ET.SubElement(metadata, "name").text = name
    ET.SubElement(metadata, "time").text = (
        start_time or datetime.now(timezone.utc)
    ).astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    track = ET.SubElement(root, "trk")
    ET.SubElement(track, "name").text = name
    ET.SubElement(track, "type").text = "running"
    segment = ET.SubElement(track, "trkseg")

    for sample in samples:
        point = ET.SubElement(
            segment,
            "trkpt",
            {"lat": f"{sample['lat']:.8f}", "lon": f"{sample['lon']:.8f}"},
        )
        moment = sample.get("time")
        if moment is not None:
            ET.SubElement(point, "time").text = (
                moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            )
        extensions = ET.SubElement(point, "extensions")
        ET.SubElement(extensions, "speed_mps").text = f"{sample.get('speed_mps', 0.0):.4f}"

    ET.indent(root, space="  ")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    return target
