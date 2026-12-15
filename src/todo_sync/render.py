from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont


WIDTH = 528
HEIGHT = 792
MARGIN = 48
GROUP_LABELS = ("已过期", "今天", "明天", "后天", "大后天", "接下来7天", "更远")
TITLE_FONT_SIZE = 60
META_FONT_SIZE = 21
GROUP_FONT_SIZE = 21
TASK_FONT_SIZE = 36
FOOTER_FONT_SIZE = 19
BODY_TOP = 141
FOOTER_TOP = HEIGHT - 50
FOOTER_LINE_Y = FOOTER_TOP + 5
GROUP_BAND_HEIGHT = 26
GROUP_GAP = 6
CHECKBOX_SIZE = 20
CHECKBOX_TO_TEXT = 34
INK = 0
SECONDARY_INK = 92
GROUP_INK = 108
RULE_INK = 184
PRIORITY_LUMA = {5: 0, 3: 85, 1: 170, 0: 255}
MODE_CAPACITY = {1: 12, 2: 11, 3: 10, 4: 10, 5: 9, 6: 8, 7: 8}


def _font_candidates(bold: bool) -> list[Path]:
    windows_fonts = Path("C:/Windows/Fonts")
    names = ["msyhbd.ttc", "simhei.ttf", "arialbd.ttf"] if bold else ["msyh.ttc", "simhei.ttf", "arial.ttf"]
    noto_cjk = Path("/usr/share/fonts/opentype/noto")
    noto_name = "NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"
    return [noto_cjk / noto_name, *[windows_fonts / name for name in names]]


def _load_font(size: int, *, bold: bool = False, font_path: str | None = None) -> ImageFont.ImageFont:
    candidates = [Path(font_path)] if font_path else _font_candidates(bold)
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default(size=size)


def _fit_text(draw: ImageDraw.ImageDraw, text: str, face: ImageFont.ImageFont, width: int) -> str:
    if draw.textlength(text, font=face) <= width:
        return text
    suffix = "…"
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        candidate = text[:middle] + suffix
        if draw.textlength(candidate, font=face) <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low] + suffix


def _display_timestamp(value: str) -> str:
    match = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", value.strip())
    return match.group(1) if match else value.strip()


def _task_due_datetime(task: dict[str, Any], now: datetime) -> datetime | None:
    raw_due = task.get("dueDate") or task.get("startDate")
    if not raw_due:
        return None
    try:
        due = datetime.fromisoformat(str(raw_due).replace("Z", "+00:00"))
    except ValueError:
        return None
    timezone_name = str(task.get("timeZone") or "Asia/Shanghai")
    try:
        task_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        task_zone = now.tzinfo or ZoneInfo("Asia/Shanghai")
    if due.tzinfo is None:
        due = due.replace(tzinfo=task_zone)
    return due.astimezone(UTC)


def _task_due_delta(task: dict[str, Any], now: datetime) -> int | None:
    due = _task_due_datetime(task, now)
    if due is None:
        return None
    timezone_name = str(task.get("timeZone") or "Asia/Shanghai")
    try:
        task_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        task_zone = now.tzinfo or ZoneInfo("Asia/Shanghai")
    reference = now if now.tzinfo is not None else now.replace(tzinfo=task_zone)
    return (due.astimezone(task_zone).date() - reference.astimezone(task_zone).date()).days


def _task_display_order(task: dict[str, Any], now: datetime) -> tuple[bool, int, int, float]:
    due = _task_due_datetime(task, now)
    delta = _task_due_delta(task, now)
    if due is None or delta is None:
        return (True, 0, -int(task.get("priority") or 0), float("inf"))
    return (
        False,
        delta,
        -int(task.get("priority") or 0),
        due.timestamp(),
    )


def _priority_luma(task: dict[str, Any]) -> int:
    priority = int(task.get("priority") or 0)
    return PRIORITY_LUMA.get(priority, PRIORITY_LUMA[0])


def _group_tasks(tasks: list[dict[str, Any]], now: datetime) -> dict[str, list[dict[str, Any]]]:
    groups = {label: [] for label in GROUP_LABELS}
    for task in tasks:
        delta = _task_due_delta(task, now)
        if delta is not None and delta < 0:
            label = "已过期"
        elif delta == 0:
            label = "今天"
        elif delta == 1:
            label = "明天"
        elif delta == 2:
            label = "后天"
        elif delta == 3:
            label = "大后天"
        elif delta is not None and 4 <= delta <= 7:
            label = "接下来7天"
        else:
            label = "更远"
        groups[label].append(task)
    for label, group in groups.items():
        group.sort(
            key=lambda task: _task_display_order(task, now)
        )
    return groups


def _row_heights(group_count: int, task_count: int) -> list[int]:
    if task_count <= 0:
        return []
    available = FOOTER_TOP - BODY_TOP
    group_space = GROUP_BAND_HEIGHT * group_count + GROUP_GAP * (group_count - 1)
    row_space = max(0, available - group_space)
    base, remainder = divmod(row_space, task_count)
    return [base + (index < remainder) for index in range(task_count)]


def _optical_text_y(draw: ImageDraw.ImageDraw, text: str, face: ImageFont.ImageFont, top: int, height: int) -> float:
    _left, glyph_top, _right, glyph_bottom = draw.textbbox((0, 0), text, font=face)
    return top + (height - (glyph_bottom - glyph_top)) / 2 - glyph_top


def _plan_visible_groups(
    groups: dict[str, list[dict[str, Any]]],
    *,
    available_height: int,
    group_height: int,
    row_height: int,
) -> tuple[list[tuple[str, list[dict[str, Any]]]], str | None]:
    del available_height, group_height, row_height
    non_empty = [label for label in GROUP_LABELS if groups[label]]
    planned: list[tuple[str, list[dict[str, Any]]]] = []
    for label in non_empty:
        proposed_group_count = len(planned) + 1
        proposed_capacity = MODE_CAPACITY.get(proposed_group_count, 10)
        earlier_task_count = sum(len(tasks) for _, tasks in planned)
        if earlier_task_count >= proposed_capacity:
            break
        visible = groups[label][: proposed_capacity - earlier_task_count]
        planned.append((label, visible))
        if len(visible) < len(groups[label]):
            break
    visible_counts = {label: len(tasks) for label, tasks in planned}
    truncated_group = next(
        (label for label in GROUP_LABELS if visible_counts.get(label, 0) < len(groups[label])),
        None,
    )
    return planned, truncated_group


def render_todo_page(
    tasks: list[dict[str, Any]],
    *,
    generated_at: str | None = None,
    now: datetime | None = None,
    font_path: str | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    image = Image.new("L", (WIDTH, HEIGHT), 255)
    draw = ImageDraw.Draw(image)
    title_font = _load_font(TITLE_FONT_SIZE, bold=True, font_path=font_path)
    meta_font = _load_font(META_FONT_SIZE, font_path=font_path)
    group_font = _load_font(GROUP_FONT_SIZE, font_path=font_path)
    task_font = _load_font(TASK_FONT_SIZE, font_path=font_path)
    footer_font = _load_font(FOOTER_FONT_SIZE, font_path=font_path)
    page_now = now or datetime.now().astimezone()
    timestamp = _display_timestamp(generated_at or page_now.strftime("%Y-%m-%d %H:%M"))
    groups = _group_tasks(tasks, page_now)

    draw.text((MARGIN, 12), "待办事项", fill=INK, font=title_font)
    count_text = f"{len(tasks)} 项未完成"
    count_width = draw.textlength(count_text, font=meta_font)
    draw.text((WIDTH - MARGIN - count_width, 58), count_text, fill=SECONDARY_INK, font=meta_font)
    draw.text((MARGIN, 94), f"更新：{timestamp}", fill=SECONDARY_INK, font=meta_font)
    draw.line((MARGIN, 128, WIDTH - MARGIN, 128), fill=RULE_INK, width=1)

    planned_groups, truncated_group = _plan_visible_groups(
        groups,
        available_height=FOOTER_TOP - BODY_TOP,
        group_height=GROUP_BAND_HEIGHT,
        row_height=48,
    )
    capacity = MODE_CAPACITY.get(len(planned_groups), 10)
    row_heights = _row_heights(len(planned_groups), capacity)
    y = BODY_TOP
    row_index = 0
    task_text_width = WIDTH - MARGIN * 2 - CHECKBOX_TO_TEXT
    for group_index, (label, visible_tasks) in enumerate(planned_groups):
        draw.text((MARGIN, _optical_text_y(draw, label, group_font, y, GROUP_BAND_HEIGHT)), label, fill=GROUP_INK, font=group_font)
        y += GROUP_BAND_HEIGHT
        for task in visible_tasks:
            row_height = row_heights[row_index]
            title = str(task.get("title") or "（无标题）")
            fitted = _fit_text(draw, title, task_font, task_text_width)
            text_box = draw.textbbox((0, 0), fitted, font=task_font)
            text_y = y + (row_height - (text_box[3] - text_box[1])) / 2 - text_box[1]
            checkbox_y = y + (row_height - CHECKBOX_SIZE) // 2
            draw.rectangle(
                (MARGIN, checkbox_y, MARGIN + CHECKBOX_SIZE, checkbox_y + CHECKBOX_SIZE),
                fill=_priority_luma(task),
                outline=INK,
                width=2,
            )
            draw.text((MARGIN + CHECKBOX_TO_TEXT, text_y), fitted, fill=INK, font=task_font)
            y += row_height
            row_index += 1
        if group_index < len(planned_groups) - 1:
            y += GROUP_GAP

    rendered_group_labels = [label for label, _ in planned_groups]
    visible_group_task_counts = {label: len(visible_tasks) for label, visible_tasks in planned_groups}
    rendered = sum(visible_group_task_counts.values())
    omitted = len(tasks) - rendered
    draw.line((MARGIN, FOOTER_LINE_Y, WIDTH - MARGIN, FOOTER_LINE_Y), fill=RULE_INK, width=1)
    footer = f"显示 {rendered}/{len(tasks)}"
    if omitted:
        footer += f" · 另有 {omitted} 项"
    draw.text((MARGIN, FOOTER_TOP + 13), footer, fill=SECONDARY_INK, font=footer_font)
    report = {
        "width": WIDTH,
        "height": HEIGHT,
        "title": "待办事项",
        "generated_at": timestamp,
        "total_tasks": len(tasks),
        "rendered_tasks": rendered,
        "omitted_tasks": omitted,
        "group_counts": {label: len(groups[label]) for label in GROUP_LABELS},
        "rendered_group_labels": rendered_group_labels,
        "visible_group_count": len(planned_groups),
        "visible_group_task_counts": visible_group_task_counts,
        "truncated_group": truncated_group,
        "layout_policy": "strict-earlier-groups-first-date-ascending-priority-time-optical-center",
        "task_due_labels_rendered": False,
        "layout": "grouped-strict-earlier-first-date-ascending-priority-time-list-v2.3.6",
        "row_height": 48,
        "row_heights": row_heights,
        "group_band_height": GROUP_BAND_HEIGHT,
        "group_gap": GROUP_GAP,
        "footer_line_y": FOOTER_LINE_Y,
        "margin": MARGIN,
        "checkbox_size": CHECKBOX_SIZE,
        "priority_luma": {"high": 0, "medium": 85, "low": 170, "none": 255},
        "font_sizes": {
            "title": TITLE_FONT_SIZE,
            "meta": META_FONT_SIZE,
            "group": GROUP_FONT_SIZE,
            "task": TASK_FONT_SIZE,
            "footer": FOOTER_FONT_SIZE,
        },
    }
    return image, report
