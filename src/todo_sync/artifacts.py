from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .render import render_todo_page
from .weather_render import render_weather_page
from .xth import encode_xth, read_header


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _validated_xth(image) -> bytes:
    data = encode_xth(image)
    header = read_header(data)
    actual = (header.width, header.height, header.color_mode, header.compression, header.data_size)
    if actual != (528, 792, 1, 0, 104544):
        raise RuntimeError("生成的 XTH 格式校验失败")
    return data


def render_todo_xth(tasks: list[dict[str, Any]], generated_at: datetime) -> bytes:
    local_time = generated_at.astimezone(SHANGHAI)
    image, _report = render_todo_page(
        tasks,
        generated_at=local_time.strftime("%Y-%m-%d %H:%M"),
        now=local_time,
    )
    return _validated_xth(image)


def render_weather_xth(weather: dict[str, Any], _generated_at: datetime | None) -> bytes:
    image, _report = render_weather_page(weather)
    return _validated_xth(image)
