from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from todo_sync.sync import SyncServices, run_tick


NOW = datetime(2026, 8, 12, 2, 30, tzinfo=UTC)


class Backend:
    def __init__(self):
        self.fetches = 0
        self.renders = 0

    def services(self):
        return SyncServices(
            fetch_tasks=self.fetch,
            render_xth=self.render,
            upload_xth=lambda _data, _hash: "https://example.invalid/new.xth",
            list_device_tasks=lambda: [],
            delete_device_tasks=lambda _ids: {"success": True, "failed_ids": []},
            create_device_task=lambda _id, _url, _path, _size: {"success": True, "task_id": "server"},
        )

    def fetch(self):
        self.fetches += 1
        return [{"title": "changed"}]

    def render(self, _tasks, _now):
        self.renders += 1
        return b"xth"


class PollingPolicyTests(unittest.TestCase):
    def test_change_waits_thirty_seconds_before_publish(self):
        backend = Backend()
        first = run_tick(
            {"last_published_task_hash": "OLD"},
            backend.services(),
            now=NOW,
            defer_new_publication=True,
        )
        second = run_tick(first.state, backend.services(), now=NOW + timedelta(seconds=30))

        self.assertEqual(first.status, "debounced")
        self.assertEqual(backend.renders, 1)
        self.assertEqual(second.status, "published")

    def test_daily_dida_cap_stops_fetch_before_network_call(self):
        backend = Backend()
        result = run_tick(
            {"quota_date": "2026-08-12", "dida_fetches_today": 3000},
            backend.services(),
            now=NOW,
        )

        self.assertEqual((result.status, result.reason), ("quota_deferred", "dida_daily_limit"))
        self.assertEqual(backend.fetches, 0)


if __name__ == "__main__":
    unittest.main()
