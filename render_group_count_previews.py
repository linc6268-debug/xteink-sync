from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from todo_sync.render import GROUP_LABELS, MODE_CAPACITY, render_todo_page


NOW = datetime(2026, 8, 12, 18, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
LABEL_DELTAS = {
    "已过期": -1,
    "今天": 0,
    "明天": 1,
    "后天": 2,
    "大后天": 3,
    "接下来7天": 5,
    "更远": 10,
}
PRIORITIES = (5, 3, 1, 0)


def _task(label: str, index: int) -> dict[str, object]:
    due = (NOW + timedelta(days=LABEL_DELTAS[label])).replace(
        hour=min(23, 9 + index),
        minute=0,
        second=0,
        microsecond=0,
    )
    return {
        "title": f"{label}｜示例任务 {index + 1}",
        "priority": PRIORITIES[index % len(PRIORITIES)],
        "dueDate": due.isoformat(),
        "timeZone": "Asia/Shanghai",
    }


def _tasks_for(group_count: int) -> list[dict[str, object]]:
    labels = ["今天"] if group_count == 1 else list(GROUP_LABELS[:group_count])
    capacity = MODE_CAPACITY[group_count]
    counts = {label: 1 for label in labels}
    remaining = capacity - group_count
    index = 0
    while remaining:
        counts[labels[index % group_count]] += 1
        index += 1
        remaining -= 1
    return [
        _task(label, task_index)
        for label in labels
        for task_index in range(counts[label])
    ]


def main() -> None:
    root = Path(__file__).resolve().parent
    output = root / "preview-v2.3.6-group-counts"
    output.mkdir(exist_ok=True)
    summary: dict[str, object] = {}
    for group_count in range(1, 8):
        tasks = _tasks_for(group_count)
        image, report = render_todo_page(
            tasks,
            generated_at="2026-08-12 18:30 +0800",
            now=NOW,
        )
        filename = f"Todo-{group_count}-groups.png"
        image.save(output / filename)
        summary[str(group_count)] = {
            "file": filename,
            "capacity": MODE_CAPACITY[group_count],
            "rendered_tasks": report["rendered_tasks"],
            "omitted_tasks": report["omitted_tasks"],
            "rendered_group_labels": report["rendered_group_labels"],
            "visible_group_task_counts": report["visible_group_task_counts"],
            "row_heights": report["row_heights"],
            "font_sizes": report["font_sizes"],
            "footer_line_y": report["footer_line_y"],
        }
    (output / "build-report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
