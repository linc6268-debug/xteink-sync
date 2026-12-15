from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from todo_sync.render import GROUP_LABELS, _group_tasks, render_todo_page
from todo_sync.xth import decode_xth, encode_xth, read_header


def main() -> None:
    root = Path(__file__).resolve().parent
    output = root / "preview-v2.3.6-todo"
    output.mkdir(exist_ok=True)
    now = datetime(2026, 8, 12, 18, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    tasks = [
        {"title": "逾期同日早高", "priority": 5, "dueDate": "2026-08-11T09:00:00+08:00"},
        {"title": "逾期同日晚低", "priority": 0, "dueDate": "2026-08-11T18:00:00+08:00"},
        {"title": "逾期更早高", "priority": 5, "dueDate": "2026-08-10T09:00:00+08:00"},
        {"title": "七天内同日晚高", "priority": 5, "dueDate": "2026-08-16T18:00:00+08:00"},
        {"title": "七天内同日早低", "priority": 0, "dueDate": "2026-08-16T09:00:00+08:00"},
        {"title": "七天内次日高", "priority": 5, "dueDate": "2026-08-17T09:00:00+08:00"},
        {"title": "更远较近高", "priority": 5, "dueDate": "2026-08-20T18:00:00+08:00"},
        {"title": "更远较近低", "priority": 0, "dueDate": "2026-08-20T09:00:00+08:00"},
        {"title": "更远较晚高", "priority": 5, "dueDate": "2026-08-21T09:00:00+08:00"},
        {"title": "无日期高", "priority": 5},
    ]

    image, report = render_todo_page(
        tasks,
        generated_at="2026-08-12 18:30 +0800",
        now=now,
    )
    groups = _group_tasks(tasks, now)
    report["ordered_titles"] = {
        label: [task["title"] for task in groups[label]] for label in GROUP_LABELS
    }
    png_path = output / "ToDo-List.png"
    xth_path = output / "ToDo-List.xth"
    decoded_path = output / "ToDo-List.decoded.png"
    report_path = output / "build-report.json"
    image.save(png_path)
    xth = encode_xth(image)
    xth_path.write_bytes(xth)
    decoded = decode_xth(xth)
    decoded.save(decoded_path)
    header = read_header(xth)
    report["xth"] = {
        "width": header.width,
        "height": header.height,
        "bytes": len(xth),
        "decode_reencode_stable": encode_xth(decoded) == xth,
    }

    strict_tasks = [
        *[
            {"title": title, "dueDate": "2026-08-12T00:00:00+08:00"}
            for title in ["今天 1", "今天 2", "今天 3", "今天 4", "今天 5", "整理书架"]
        ],
        *[
            {"title": f"明天 {index + 1}", "dueDate": "2026-08-13T00:00:00+08:00"}
            for index in range(2)
        ],
        {"title": "后天", "dueDate": "2026-08-14T00:00:00+08:00"},
        {"title": "七天内", "dueDate": "2026-08-16T00:00:00+08:00"},
        *[{"title": f"更远 {index + 1}"} for index in range(19)],
    ]
    strict_image, strict_report = render_todo_page(
        strict_tasks,
        generated_at="2026-08-12 18:30 +0800",
        now=now,
    )
    strict_groups = _group_tasks(strict_tasks, now)
    strict_report["visible_titles"] = {
        label: [task["title"] for task in strict_groups[label][:count]]
        for label, count in strict_report["visible_group_task_counts"].items()
    }
    strict_image.save(output / "Strict-Earlier-Groups-First.png")
    report["strict_earlier_groups_first"] = strict_report
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
