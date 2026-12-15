from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from todo_sync.delayed_tick import delayed_tick_spec


class DelayedTickTests(unittest.TestCase):
    def test_second_tick_is_scheduled_thirty_seconds_later_with_unique_id(self):
        now = datetime(2026, 8, 12, 2, 30, 0, tzinfo=UTC)
        spec = delayed_tick_spec(now)

        self.assertEqual(spec.task_id, "todo-half-minute-20260812023030")
        self.assertEqual(spec.scheduled_at, now + timedelta(seconds=30))


if __name__ == "__main__":
    unittest.main()
