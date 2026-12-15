"""Large-type 528×792 renderer for Xteink hourly weather."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFont


WIDTH, HEIGHT = 528, 792
INK, MID, LIGHT, WHITE = 0, 65, 160, 255
ASSET_DIR = Path(__file__).resolve().parent / "weather_assets"


def _font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        (Path("C:/Windows/Fonts/msyhbd.ttc"), Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
        if bold
        else (Path("C:/Windows/Fonts/msyh.ttc"), Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    )
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=32)
def _icon(name: str, size: int) -> Image.Image:
    path = ASSET_DIR / f"{name if name in {'sun', 'moon', 'cloud', 'partly', 'rain', 'drizzle', 'fog', 'snow', 'storm'} else 'cloud'}.png"
    with Image.open(path) as source:
        return source.convert("L").resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=4)
def _event_icon(name: str, size: int) -> Image.Image:
    with Image.open(ASSET_DIR / f"{name}.png") as source:
        return source.convert("L").resize((size, size), Image.Resampling.LANCZOS)


def _paste_icon(image: Image.Image, icon: Image.Image, x: int, y: int) -> None:
    """Overlay black line art while treating each PNG's white canvas as transparent."""
    layer = Image.new("L", image.size, WHITE)
    layer.paste(icon, (x, y))
    image.paste(ImageChops.multiply(image, layer))


def _time(value: str) -> str:
    return datetime.fromisoformat(value).strftime("%H:%M")


def _chinese_date(value: str) -> str:
    stamp = datetime.fromisoformat(value)
    weekdays = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
    return f"{stamp.year}年{stamp.month}月{stamp.day}日 {weekdays[stamp.weekday()]}"


def _updated_text(value: str) -> str:
    stamp = datetime.fromisoformat(value)
    return f"更新于：{stamp.strftime('%Y.%m.%d %H:%M')}"


def _temperature(value: float) -> str:
    return f"{round(value):.0f}°"


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    center_x: int,
    y: int,
    font: ImageFont.ImageFont,
    fill: int = INK,
) -> None:
    """Draw text by measured bounds so weather-label length never shifts its center."""
    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    draw.text((round(center_x - width / 2 - box[0]), y), text, font=font, fill=fill)


def _draw_right_aligned_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    right_x: int,
    y: int,
    font: ImageFont.ImageFont,
    fill: int = INK,
) -> None:
    box = draw.textbbox((0, 0), text, font=font)
    draw.text((round(right_x - (box[2] - box[0]) - box[0]), y), text, font=font, fill=fill)


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    preferred_size: int,
    minimum_size: int,
    maximum_width: int,
    bold: bool = False,
) -> ImageFont.ImageFont:
    """Choose the largest local font that keeps dynamic text inside its layout cell."""
    for size in range(preferred_size, minimum_size - 1, -1):
        font = _font(size, bold=bold)
        box = draw.textbbox((0, 0), text, font=font)
        if box[2] - box[0] <= maximum_width:
            return font
    return _font(minimum_size, bold=bold)


def _build_timeline(weather: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the earliest 14 hourly/event entries after the current observation."""
    hours = weather["hours"]
    events = weather.get("astronomy_events")
    if len(hours) != 23 or not isinstance(events, list) or len(events) != 2:
        raise ValueError("时间线需要 23 条整点预报和 2 条未来天文事件")
    timeline = [
        *[{"timeline_type": "weather", **hour} for hour in hours],
        *[{"timeline_type": "event", **event} for event in events],
    ]
    timeline.sort(key=lambda row: row["time"])
    timeline = timeline[:14]
    if len(timeline) != 14:
        raise ValueError("未来逐小时时间线不足 14 条")
    parsed_times = [datetime.fromisoformat(str(row["time"])) for row in timeline]
    if parsed_times != sorted(parsed_times):
        raise ValueError("时间线时间必须按时间递增")
    identity_keys = [(row["time"], row.get("kind", row.get("timeline_type"))) for row in timeline]
    if len(identity_keys) != len(set(identity_keys)):
        raise ValueError("时间线中同类型条目重复")
    return timeline


def render_weather_page(weather: dict[str, Any]) -> tuple[Image.Image, dict[str, Any]]:
    """Render 14 large hourly/event rows in two aligned columns."""
    timeline = _build_timeline(weather)
    image = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(image)
    date_font = _font(18, bold=True)
    title_font = _font(25, bold=True)
    meta_font = _font(22)
    condition_font = _font(24, bold=True)
    main_font = _font(90, bold=True)
    summary_meta_font_size = 24
    summary_meta_font = _font(summary_meta_font_size)
    update_font_size = 18
    update_font = _font(update_font_size)
    header_font = _font(18, bold=True)
    row_font = _font(20)
    event_font = _font(18, bold=True)
    temp_font = _font(21, bold=True)

    margin = 24
    date_text = _chinese_date(weather["updated_at"])
    draw.text((margin, 18), date_text, font=date_font, fill=INK)
    place_text = f"{weather['location']['name']} {weather['location']['name_en']}"
    place_font = _fit_font(draw, place_text, preferred_size=18, minimum_size=13, maximum_width=220)
    _draw_right_aligned_text(draw, place_text, right_x=WIDTH - margin, y=19, font=place_font)
    draw.line((margin, 52, WIDTH - margin, 52), fill=INK, width=2)

    summary_center_x = 96
    _paste_icon(image, _icon(weather["current"]["icon"], 122), summary_center_x - 61, 60)
    condition_text = str(weather["current"]["condition"])
    condition_font = _fit_font(draw, condition_text, preferred_size=24, minimum_size=17, maximum_width=150, bold=True)
    _draw_centered_text(draw, condition_text, center_x=summary_center_x, y=181, font=condition_font)
    current_text = _temperature(weather["current"]["temperature_c"])
    main_font = _fit_font(draw, current_text, preferred_size=90, minimum_size=68, maximum_width=172, bold=True)
    _draw_centered_text(draw, current_text, center_x=WIDTH // 2, y=57, font=main_font)
    summary_temperature_range = (
        f"{round(weather['today']['min_c']):.0f}~{round(weather['today']['max_c']):.0f}°"
    )
    summary_humidity = f"湿度 {weather['current']['relative_humidity_percent']}%"
    summary_apparent_temperature = (
        f"体感 {_temperature(weather['current']['apparent_temperature_c'])}"
    )
    summary_meta_left_x = 368
    summary_apparent_y = 101
    summary_humidity_y = 157
    _draw_centered_text(
        draw,
        summary_temperature_range,
        center_x=WIDTH // 2,
        y=175,
        font=meta_font,
        fill=MID,
    )
    range_center_x = 421
    draw.text(
        (summary_meta_left_x, summary_humidity_y),
        summary_humidity,
        font=summary_meta_font,
        fill=INK,
    )
    draw.text(
        (summary_meta_left_x, summary_apparent_y),
        summary_apparent_temperature,
        font=summary_meta_font,
        fill=INK,
    )
    fetched_at = str(weather.get("fetched_at") or weather["updated_at"])
    updated_at_text = _updated_text(fetched_at)
    draw.line((margin, 228, WIDTH - margin, 228), fill=INK, width=2)

    section_title = "未来逐小时"
    draw.text((margin, 243), section_title, font=title_font, fill=INK)
    updated_at_right_x = WIDTH - margin
    updated_at_y = 248
    _draw_right_aligned_text(
        draw,
        updated_at_text,
        right_x=updated_at_right_x,
        y=updated_at_y,
        font=update_font,
        fill=MID,
    )
    left_x, right_x, col_width = margin, 279, 225
    time_center = 25
    weather_center = 106
    event_center = 138
    temperature_right = 214
    precipitation_x = 130
    precipitation_font_size = 14
    for x in (left_x, right_x):
        _draw_centered_text(draw, "时间", center_x=x + time_center, y=290, font=header_font)
        _draw_centered_text(draw, "天气", center_x=x + weather_center, y=290, font=header_font)
        _draw_right_aligned_text(draw, "温度", right_x=x + temperature_right, y=290, font=header_font)
        draw.line((x, 319, x + col_width, 319), fill=MID, width=1)
    row_top, row_height, rows_per_column = 329, 65, 7
    row_separator_offset = 54
    table_bottom = row_top + (rows_per_column - 1) * row_height + row_separator_offset
    draw.line((264, 280, 264, table_bottom), fill=LIGHT, width=1)
    for index, row_data in enumerate(timeline):
        x = left_x if index < rows_per_column else right_x
        y = row_top + (index % rows_per_column) * row_height
        _draw_centered_text(draw, _time(row_data["time"]), center_x=x + time_center, y=y + 10, font=row_font)
        if row_data.get("timeline_type") == "event":
            event_name = row_data["label"]
            event_group_width = 36 + 7 + round(draw.textlength(event_name, font=event_font))
            event_left = round(x + event_center - event_group_width / 2)
            _paste_icon(image, _event_icon(row_data["kind"], 36), event_left, y + 3)
            draw.text((event_left + 43, y + 12), event_name, font=event_font, fill=INK)
        else:
            _paste_icon(image, _icon(row_data["icon"], 42), x + weather_center - 21, y + 1)
            probability = row_data["precipitation_probability"]
            if probability is not None and probability >= 40:
                draw.text(
                    (x + precipitation_x, y + 14),
                    f"{probability}%",
                    font=_font(precipitation_font_size),
                    fill=MID,
                )
            temp = _temperature(row_data["temperature_c"])
            temp_width = draw.textlength(temp, font=temp_font)
            _draw_right_aligned_text(draw, temp, right_x=x + temperature_right, y=y + 9, font=temp_font)
        draw.line((x, y + row_separator_offset, x + col_width, y + row_separator_offset), fill=LIGHT, width=1)

    report = {
        "width": WIDTH,
        "height": HEIGHT,
        "hours_rendered": sum(row.get("timeline_type") == "weather" for row in timeline),
        "timeline_rows_rendered": len(timeline),
        "astronomy_events_rendered": sum(row.get("timeline_type") == "event" for row in timeline),
        "layout": "weather-hourly-14-row-v2.3.2",
        "icon_assets": "epaper-bold-line-art-v2.2.2",
        "source_attribution_rendered": False,
        "date_format": "YYYY年M月D日 星期X",
        "table_bottom": table_bottom,
        "bottom_margin": HEIGHT - table_bottom,
        "center_divider_matches_last_separator": table_bottom == row_top + (rows_per_column - 1) * row_height + row_separator_offset,
        "row_height": row_height,
        "relative_hour_labels": False,
        "apparent_temperature_font_size": summary_meta_font_size,
        "summary_temperature_range": summary_temperature_range,
        "summary_humidity": summary_humidity,
        "summary_apparent_temperature": summary_apparent_temperature,
        "summary_meta_left_x": summary_meta_left_x,
        "summary_meta_font_size": summary_meta_font_size,
        "summary_humidity_y": summary_humidity_y,
        "summary_apparent_y": summary_apparent_y,
        "updated_at_text": updated_at_text,
        "update_font_size": update_font_size,
        "updated_at_right_x": updated_at_right_x,
        "updated_at_y": updated_at_y,
        "section_title": section_title,
        "range_center_x": range_center_x,
        "temperature_right": temperature_right,
        "precipitation_x": precipitation_x,
        "precipitation_font_size": precipitation_font_size,
        "time_center": time_center,
        "weather_center": weather_center,
        "event_center_x": event_center,
    }
    return image, report
