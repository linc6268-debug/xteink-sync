import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from todo_sync.render import _font_candidates, _group_tasks, render_todo_page


NOW = datetime(2026, 8, 12, 1, 8, tzinfo=ZoneInfo("Asia/Shanghai"))


class RenderTests(unittest.TestCase):
    def test_font_candidates_include_cloud_noto_cjk(self):
        regular = [str(path).replace("\\", "/") for path in _font_candidates(False)]
        bold = [str(path).replace("\\", "/") for path in _font_candidates(True)]

        self.assertIn("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", regular)
        self.assertIn("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", bold)

    def test_groups_due_dates_and_strips_timezone_from_timestamp(self):
        tasks = [
            {"title": "逾期", "dueDate": "2026-08-10T16:00:00.000+0000"},
            {"title": "今天", "dueDate": "2026-08-11T16:00:00.000+0000"},
            {"title": "明天", "dueDate": "2026-08-12T16:00:00.000+0000"},
            {"title": "第七天", "dueDate": "2026-08-18T16:00:00.000+0000"},
            {"title": "第八天", "dueDate": "2026-08-19T16:00:00.000+0000"},
            {"title": "无日期"},
        ]

        image, report = render_todo_page(
            tasks,
            generated_at="2026-08-12 01:08 +0800",
            now=NOW,
        )

        self.assertEqual(image.size, (528, 792))
        self.assertEqual(report["generated_at"], "2026-08-12 01:08")
        self.assertEqual(
            report["group_counts"],
            {"已过期": 1, "今天": 1, "明天": 1, "后天": 0, "大后天": 0, "接下来7天": 1, "更远": 2},
        )
        self.assertEqual(report["rendered_group_labels"], ["已过期", "今天", "明天", "接下来7天", "更远"])
        self.assertEqual(report["layout"], "grouped-strict-earlier-first-date-ascending-priority-time-list-v2.3.6")
        self.assertEqual(report["rendered_tasks"], 6)
        self.assertFalse(report["task_due_labels_rendered"])

    def test_overdue_tasks_are_separate_from_today(self):
        tasks = [
            {"title": "更早", "dueDate": "2026-08-09T16:00:00Z"},
            {"title": "昨天", "dueDate": "2026-08-10T16:00:00Z"},
            {"title": "今天", "dueDate": "2026-08-11T16:00:00Z"},
        ]

        groups = _group_tasks(tasks, NOW)

        self.assertEqual([task["title"] for task in groups["已过期"]], ["更早", "昨天"])
        self.assertEqual([task["title"] for task in groups["今天"]], ["今天"])

    def test_overdue_tasks_sort_from_oldest_to_nearest(self):
        tasks = [
            {"title": "三天前", "dueDate": "2026-08-08T16:00:00Z"},
            {"title": "昨天", "dueDate": "2026-08-10T16:00:00Z"},
            {"title": "两天前", "dueDate": "2026-08-09T16:00:00Z"},
        ]

        groups = _group_tasks(tasks, NOW)

        self.assertEqual([task["title"] for task in groups["已过期"]], ["三天前", "两天前", "昨天"])

    def test_later_group_is_hidden_when_adding_its_band_would_displace_earlier_tasks(self):
        tasks = [
            *[
                {"title": f"已过期 {index}", "dueDate": "2026-08-10T16:00:00Z"}
                for index in range(9)
            ],
            {"title": "今天", "dueDate": "2026-08-11T16:00:00Z"},
            {"title": "明天", "dueDate": "2026-08-12T16:00:00Z"},
        ]

        _, report = render_todo_page(tasks, now=NOW)

        self.assertEqual(report["rendered_group_labels"], ["已过期", "今天"])
        self.assertEqual(report["visible_group_task_counts"], {"已过期": 9, "今天": 1})

    def test_named_day_buckets_are_disjoint(self):
        tasks = [
            {"title": "后天", "dueDate": "2026-08-13T16:00:00Z"},
            {"title": "大后天", "dueDate": "2026-08-14T16:00:00Z"},
            {"title": "第四天", "dueDate": "2026-08-15T16:00:00Z"},
            {"title": "第七天", "dueDate": "2026-08-18T16:00:00Z"},
            {"title": "第八天", "dueDate": "2026-08-19T16:00:00Z"},
        ]

        groups = _group_tasks(tasks, NOW)

        self.assertEqual([task["title"] for task in groups["后天"]], ["后天"])
        self.assertEqual([task["title"] for task in groups["大后天"]], ["大后天"])
        self.assertEqual([task["title"] for task in groups["接下来7天"]], ["第四天", "第七天"])
        self.assertEqual([task["title"] for task in groups["更远"]], ["第八天"])

    def test_seven_groups_reduce_capacity_instead_of_body_text(self):
        tasks = [
            {"title": "已过期", "dueDate": "2026-08-10T16:00:00Z"},
            {"title": "今天", "dueDate": "2026-08-11T16:00:00Z"},
            {"title": "明天", "dueDate": "2026-08-12T16:00:00Z"},
            {"title": "后天", "dueDate": "2026-08-13T16:00:00Z"},
            {"title": "大后天", "dueDate": "2026-08-14T16:00:00Z"},
            {"title": "七天内", "dueDate": "2026-08-15T16:00:00Z"},
            *[{"title": f"更远 {index}"} for index in range(2)],
        ]

        _, report = render_todo_page(tasks, now=NOW)

        self.assertEqual(report["visible_group_count"], 7)
        self.assertEqual(report["rendered_tasks"], 8)
        self.assertEqual(report["font_sizes"]["task"], 36)
        self.assertGreaterEqual(min(report["row_heights"]), 47)

    def test_each_group_sorts_by_date_then_priority(self):
        tasks = [
            {
                "title": "第七天高优先级",
                "priority": 5,
                "dueDate": "2026-08-18T16:00:00Z",
            },
            {
                "title": "第三天低优先级",
                "priority": 0,
                "dueDate": "2026-08-14T16:00:00Z",
            },
            {
                "title": "第三天高优先级",
                "priority": 5,
                "dueDate": "2026-08-14T16:00:00Z",
            },
            {
                "title": "更远高优先级",
                "priority": 5,
                "dueDate": "2026-09-01T16:00:00Z",
            },
            {
                "title": "更近低优先级",
                "priority": 0,
                "dueDate": "2026-08-20T16:00:00Z",
            },
            {"title": "无日期高优先级", "priority": 5},
        ]

        groups = _group_tasks(tasks, NOW)

        self.assertEqual(
            [task["title"] for task in groups["大后天"]],
            ["第三天高优先级", "第三天低优先级"],
        )
        self.assertEqual(
            [task["title"] for task in groups["接下来7天"]],
            ["第七天高优先级"],
        )
        self.assertEqual(
            [task["title"] for task in groups["更远"]],
            ["更近低优先级", "更远高优先级", "无日期高优先级"],
        )

    def test_mixed_date_groups_sort_by_date_then_priority_then_clock(self):
        tasks = [
            {"title": "逾期同日早高", "priority": 5, "dueDate": "2026-08-11T09:00:00+08:00"},
            {"title": "逾期同日晚低", "priority": 0, "dueDate": "2026-08-11T18:00:00+08:00"},
            {"title": "逾期更早高", "priority": 5, "dueDate": "2026-08-10T09:00:00+08:00"},
            {"title": "七天内同日早低", "priority": 0, "dueDate": "2026-08-16T09:00:00+08:00"},
            {"title": "七天内同日晚高", "priority": 5, "dueDate": "2026-08-16T18:00:00+08:00"},
            {"title": "七天内次日高", "priority": 5, "dueDate": "2026-08-17T09:00:00+08:00"},
            {"title": "更远较近低", "priority": 0, "dueDate": "2026-08-20T09:00:00+08:00"},
            {"title": "更远较近高", "priority": 5, "dueDate": "2026-08-20T18:00:00+08:00"},
            {"title": "更远较晚高", "priority": 5, "dueDate": "2026-08-21T09:00:00+08:00"},
            {"title": "无日期低", "priority": 0},
            {"title": "无日期高", "priority": 5},
        ]

        groups = _group_tasks(tasks, NOW)

        self.assertEqual(
            [task["title"] for task in groups["已过期"]],
            ["逾期更早高", "逾期同日早高", "逾期同日晚低"],
        )
        self.assertEqual(
            [task["title"] for task in groups["接下来7天"]],
            ["七天内同日晚高", "七天内同日早低", "七天内次日高"],
        )
        self.assertEqual(
            [task["title"] for task in groups["更远"]],
            ["更远较近高", "更远较近低", "更远较晚高", "无日期高", "无日期低"],
        )

    def test_large_font_layout_fits_ten_tasks(self):
        four_groups = [
            *[{"title": f"今天 {i}", "dueDate": "2026-08-11T16:00:00Z"} for i in range(2)],
            *[{"title": f"明天 {i}", "dueDate": "2026-08-12T16:00:00Z"} for i in range(2)],
            {"title": "七天内", "dueDate": "2026-08-13T16:00:00Z"},
            *[{"title": f"更远 {i}"} for i in range(13)],
        ]
        three_groups = [
            *[{"title": f"今天 {i}", "dueDate": "2026-08-11T16:00:00Z"} for i in range(2)],
            *[{"title": f"明天 {i}", "dueDate": "2026-08-12T16:00:00Z"} for i in range(2)],
            *[{"title": f"七天内 {i}", "dueDate": "2026-08-13T16:00:00Z"} for i in range(10)],
        ]

        _, four_report = render_todo_page(four_groups, now=NOW)
        _, three_report = render_todo_page(three_groups, now=NOW)

        self.assertEqual((four_report["visible_group_count"], four_report["rendered_tasks"]), (4, 10))
        self.assertEqual((three_report["visible_group_count"], three_report["rendered_tasks"]), (3, 10))

    def test_capacity_prioritizes_earlier_groups_instead_of_balancing(self):
        tasks = [
            {"title": "今天", "dueDate": "2026-08-11T16:00:00Z"},
            *[{"title": f"明天 {i}", "dueDate": "2026-08-12T16:00:00Z"} for i in range(5)],
            {"title": "七天内", "dueDate": "2026-08-13T16:00:00Z"},
            *[{"title": f"更远 {i}"} for i in range(5)],
        ]
        _, report = render_todo_page(tasks, now=NOW)

        self.assertEqual(report["visible_group_task_counts"], {
            "今天": 1,
            "明天": 5,
            "后天": 1,
            "更远": 3,
        })
        self.assertEqual(report["omitted_tasks"], 2)

    def test_page_capacity_is_consumed_by_earlier_groups_before_later_groups(self):
        tasks = [
            *[
                {"title": title, "dueDate": "2026-08-11T16:00:00Z"}
                for title in ["今天 1", "今天 2", "今天 3", "今天 4", "今天 5", "整理书架"]
            ],
            *[
                {"title": f"明天 {index}", "dueDate": "2026-08-12T16:00:00Z"}
                for index in range(2)
            ],
            {"title": "后天", "dueDate": "2026-08-13T16:00:00Z"},
            {"title": "七天内", "dueDate": "2026-08-15T16:00:00Z"},
            *[{"title": f"更远 {index}"} for index in range(19)],
        ]

        _, report = render_todo_page(tasks, now=NOW)

        self.assertEqual(
            report["visible_group_task_counts"],
            {"今天": 6, "明天": 2, "后天": 1, "接下来7天": 1},
        )
        self.assertEqual(report["rendered_group_labels"], ["今天", "明天", "后天", "接下来7天"])
        self.assertEqual(report["rendered_tasks"], 10)

    def test_truncated_earlier_group_hides_all_later_groups(self):
        tasks = [
            *[
                {"title": f"今天 {index}", "dueDate": "2026-08-11T16:00:00Z"}
                for index in range(100)
            ],
            *[
                {"title": f"明天 {index}", "dueDate": "2026-08-12T16:00:00Z"}
                for index in range(5)
            ],
        ]

        _, report = render_todo_page(tasks, now=NOW)

        self.assertEqual(report["visible_group_task_counts"], {"今天": 12})
        self.assertEqual(report["rendered_group_labels"], ["今天"])
        self.assertEqual(report["omitted_tasks"], 93)

    def test_priority_checkbox_uses_four_exact_grayscale_levels(self):
        tasks = [
            {"title": "高", "priority": 5, "dueDate": "2026-08-11T16:00:00Z"},
            {"title": "中", "priority": 3, "dueDate": "2026-08-11T16:00:00Z"},
            {"title": "低", "priority": 1, "dueDate": "2026-08-11T16:00:00Z"},
            {"title": "无", "priority": 0, "dueDate": "2026-08-11T16:00:00Z"},
        ]

        image, _ = render_todo_page(tasks, now=NOW)

        self.assertEqual(
            [image.getpixel((58, y)) for y in (191, 239, 287, 335)],
            [0, 85, 170, 255],
        )
        self.assertEqual(
            [image.getpixel((48, y)) for y in (191, 239, 287, 335)],
            [0, 0, 0, 0],
        )

    def test_footer_rule_is_below_content_boundary(self):
        image, report = render_todo_page(
            [{"title": "整理书架"}],
            now=NOW,
        )

        self.assertEqual(report["footer_line_y"], 747)
        self.assertEqual(image.getpixel((200, 747)), 184)
        self.assertEqual(image.getpixel((200, 742)), 255)


if __name__ == "__main__":
    unittest.main()
