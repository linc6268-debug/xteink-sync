from __future__ import annotations

import importlib.util
import os
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def _load_render_module():
    candidate = os.environ.get("TODO_RENDER_MODULE_PATH")
    if not candidate:
        from todo_sync import render

        return render
    spec = importlib.util.spec_from_file_location("candidate_render", Path(candidate))
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载候选渲染器")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RenderFontScaleTests(unittest.TestCase):
    def test_all_visible_text_roles_are_larger_with_36_by_48_task_rows(self):
        render = _load_render_module()
        now = datetime(2026, 8, 12, 1, 8, tzinfo=ZoneInfo("Asia/Shanghai"))
        tasks = [
            *[{"title": f"今天 {i}", "dueDate": "2026-08-11T16:00:00Z"} for i in range(2)],
            *[{"title": f"明天 {i}", "dueDate": "2026-08-12T16:00:00Z"} for i in range(2)],
            {"title": "七天内", "dueDate": "2026-08-13T16:00:00Z"},
            *[{"title": f"更远 {i}"} for i in range(13)],
        ]

        image, report = render.render_todo_page(tasks, now=now)

        self.assertEqual(image.size, (528, 792))
        self.assertEqual(report["rendered_tasks"], 10)
        self.assertEqual(report["visible_group_count"], 4)
        self.assertEqual(report["row_height"], 48)
        self.assertGreaterEqual(report["font_sizes"]["title"], 60)
        self.assertEqual(report["font_sizes"]["task"], 36)
        self.assertEqual(report["font_sizes"]["group"], 21)
        self.assertGreaterEqual(report["font_sizes"]["meta"], 21)
        self.assertGreaterEqual(report["font_sizes"]["footer"], 19)

        # 第一项任务位于 y=155..202；复选框与文字的可见像素中心应水平对齐。
        checkbox_pixels = [
            y
            for y in range(167, 215)
            for x in range(48, 69)
            if image.getpixel((x, y)) < 128
        ]
        text_pixels = [
            y
            for y in range(167, 215)
            for x in range(82, 220)
            if image.getpixel((x, y)) < 128
        ]
        checkbox_center = (min(checkbox_pixels) + max(checkbox_pixels)) / 2
        text_center = (min(text_pixels) + max(text_pixels)) / 2
        self.assertLessEqual(abs(checkbox_center - text_center), 1)


if __name__ == "__main__":
    unittest.main()
