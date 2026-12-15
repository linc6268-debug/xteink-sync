from __future__ import annotations

import copy
import unittest
from datetime import UTC, datetime, timedelta

from todo_sync.sync import TODO_SAVE_PATH, SyncServices, content_hash, run_tick, run_with_lease


NOW = datetime(2026, 8, 12, 2, 30, tzinfo=UTC)


class FakeBackend:
    def __init__(self, tasks: list[dict], device_tasks: list[dict] | None = None) -> None:
        self.tasks = tasks
        self.device_tasks = list(device_tasks or [])
        self.fetch_calls = 0
        self.render_calls = 0
        self.upload_calls = 0
        self.list_calls = 0
        self.delete_calls: list[list[str]] = []
        self.create_calls: list[dict] = []
        self.failed_delete_ids: list[str] = []
        self.create_failures = 0
        self.server_generated_task_id: str | None = None

    def services(self) -> SyncServices:
        return SyncServices(
            fetch_tasks=self.fetch_tasks,
            render_xth=self.render_xth,
            upload_xth=self.upload_xth,
            list_device_tasks=self.list_device_tasks,
            delete_device_tasks=self.delete_device_tasks,
            create_device_task=self.create_device_task,
        )

    def fetch_tasks(self):
        self.fetch_calls += 1
        return copy.deepcopy(self.tasks)

    def render_xth(self, tasks, generated_at):
        self.render_calls += 1
        return (str(generated_at.timestamp()) + repr(tasks)).encode()

    def upload_xth(self, data, task_hash):
        self.upload_calls += 1
        return f"https://example.invalid/{task_hash}.xth"

    def list_device_tasks(self):
        self.list_calls += 1
        return copy.deepcopy(self.device_tasks)

    def delete_device_tasks(self, task_ids):
        self.delete_calls.append(list(task_ids))
        failed = [task_id for task_id in task_ids if task_id in self.failed_delete_ids]
        deleted = [task_id for task_id in task_ids if task_id not in failed]
        self.device_tasks = [
            task for task in self.device_tasks if task.get("task_id") not in deleted
        ]
        return {"success": not failed, "deleted_count": len(deleted), "failed_ids": failed}

    def create_device_task(self, task_id, file_url, save_path, size):
        self.create_calls.append(
            {"task_id": task_id, "file_url": file_url, "save_path": save_path, "size": size}
        )
        if self.create_failures:
            self.create_failures -= 1
            raise RuntimeError("controlled create failure")
        actual_task_id = self.server_generated_task_id or task_id
        self.device_tasks.append(
            {
                "task_id": actual_task_id,
                "status": "pending",
                "save_path": save_path,
                "file_url": file_url,
            }
        )
        return {
            "success": True,
            "task_id": actual_task_id,
            "task": {"task_id": actual_task_id, "status": "pending"},
        }


class SyncTests(unittest.TestCase):
    def test_unchanged_source_does_not_touch_xteink(self):
        tasks = [{"title": "same", "status": 0}]
        backend = FakeBackend(tasks)

        result = run_tick(
            {"last_published_task_hash": content_hash(tasks, NOW)},
            backend.services(),
            now=NOW,
        )

        self.assertEqual(result.status, "unchanged")
        self.assertEqual(backend.fetch_calls, 1)
        self.assertEqual(backend.list_calls, 0)
        self.assertEqual(backend.render_calls, 0)
        self.assertEqual(backend.upload_calls, 0)

    def test_hash_ignores_hidden_metadata_but_changes_each_local_day(self):
        first = [{"id": "1", "title": "A", "projectName": "P1", "modifiedTime": "x"}]
        second = [{"id": "2", "title": "A", "projectName": "P2", "modifiedTime": "y"}]

        self.assertEqual(content_hash(first, NOW), content_hash(second, NOW))
        self.assertNotEqual(content_hash(first, NOW), content_hash(second, NOW + timedelta(days=1)))

    def test_hash_changes_when_due_time_can_change_display_order(self):
        morning = [
            {
                "title": "A",
                "dueDate": "2026-08-13T08:00:00+08:00",
                "timeZone": "Asia/Shanghai",
            }
        ]
        evening = [
            {
                "title": "A",
                "dueDate": "2026-08-13T22:00:00+08:00",
                "timeZone": "Asia/Shanghai",
            }
        ]

        self.assertNotEqual(content_hash(morning, NOW), content_hash(evening, NOW))

    def test_hash_changes_when_priority_can_change_display_order(self):
        low = [{"title": "A", "priority": 0, "dueDate": "2026-08-13T08:00:00+08:00"}]
        high = [{**low[0], "priority": 5}]

        self.assertNotEqual(content_hash(low, NOW), content_hash(high, NOW))

    def test_hash_changes_when_render_contract_changes(self):
        tasks = [{"title": "A"}]

        self.assertNotEqual(
            content_hash(tasks, NOW, render_contract="old-priority-first"),
            content_hash(tasks, NOW),
        )

    def test_hash_changes_when_recurrence_rule_changes(self):
        daily = [
            {
                "title": "整理书架",
                "dueDate": "2026-08-13T00:00:00+08:00",
                "timeZone": "Asia/Shanghai",
                "repeatFlag": "RRULE:FREQ=DAILY;INTERVAL=1",
            }
        ]
        every_three_days = [
            {
                **daily[0],
                "repeatFlag": "RRULE:FREQ=DAILY;INTERVAL=3",
            }
        ]

        self.assertNotEqual(content_hash(daily, NOW), content_hash(every_three_days, NOW))

    def test_changed_source_deletes_only_owned_pending_before_fixed_path_create(self):
        backend = FakeBackend(
            [{"title": "new", "status": 0}],
            [
                {"task_id": "owned-old", "status": "pending", "save_path": TODO_SAVE_PATH},
                {"task_id": "user-same-name", "status": "pending", "save_path": TODO_SAVE_PATH},
            ],
        )

        result = run_tick(
            {"last_published_task_hash": "OLD", "owned_pending_task_ids": ["owned-old"]},
            backend.services(),
            now=NOW,
        )

        self.assertEqual(result.status, "published")
        self.assertEqual(backend.delete_calls, [["owned-old"]])
        self.assertEqual(backend.create_calls[0]["save_path"], TODO_SAVE_PATH)
        self.assertIn("user-same-name", [task["task_id"] for task in backend.device_tasks])

    def test_delete_failure_keeps_stage_and_prevents_create(self):
        backend = FakeBackend(
            [{"title": "new", "status": 0}],
            [{"task_id": "owned-old", "status": "pending", "save_path": TODO_SAVE_PATH}],
        )
        backend.failed_delete_ids = ["owned-old"]

        result = run_tick(
            {"last_published_task_hash": "OLD", "owned_pending_task_ids": ["owned-old"]},
            backend.services(),
            now=NOW,
        )

        self.assertEqual((result.status, result.reason), ("publish_deferred", "delete_not_confirmed"))
        self.assertEqual(backend.create_calls, [])
        self.assertIsInstance(result.state["staged_publication"], dict)

    def test_create_retry_reuses_upload_and_task_id(self):
        backend = FakeBackend([{"title": "new", "status": 0}])
        backend.create_failures = 1

        first = run_tick({"last_published_task_hash": "OLD"}, backend.services(), now=NOW)
        second = run_tick(first.state, backend.services(), now=NOW + timedelta(minutes=1))

        self.assertEqual(first.reason, "create_failed")
        self.assertEqual(second.status, "published")
        self.assertEqual(backend.upload_calls, 1)
        self.assertEqual(backend.create_calls[0]["task_id"], backend.create_calls[1]["task_id"])

    def test_accepts_server_generated_task_id_and_records_it_as_owned(self):
        backend = FakeBackend([{"title": "new", "status": 0}])
        backend.server_generated_task_id = "server-generated-id"

        result = run_tick(
            {"last_published_task_hash": "OLD"},
            backend.services(),
            now=NOW,
        )

        self.assertEqual(result.status, "published")
        self.assertEqual(result.state["active_task_id"], "server-generated-id")
        self.assertEqual(result.state["owned_pending_task_ids"], ["server-generated-id"])

    def test_staged_retry_adopts_existing_task_by_exact_url_and_path(self):
        request_id = "a" * 32
        staged_url = "https://example.invalid/staged.xth"
        backend = FakeBackend(
            [{"title": "new", "status": 0}],
            [
                {
                    "task_id": "server-generated-id",
                    "status": "pending",
                    "save_path": TODO_SAVE_PATH,
                    "file_url": staged_url,
                }
            ],
        )
        state = {
            "last_published_task_hash": "OLD",
            "staged_publication": {
                "task_hash": content_hash(backend.tasks, NOW),
                "task_id": request_id,
                "download_url": staged_url,
                "file_size": 104566,
            },
        }

        result = run_tick(state, backend.services(), now=NOW)

        self.assertEqual(result.status, "published")
        self.assertEqual(backend.create_calls, [])
        self.assertEqual(result.state["active_task_id"], "server-generated-id")
        self.assertEqual(result.state["owned_pending_task_ids"], ["server-generated-id"])

    def test_new_source_supersedes_older_staged_version(self):
        staged_id = "b" * 32
        backend = FakeBackend(
            [{"title": "newest", "status": 0}],
            [{"task_id": staged_id, "status": "pending", "save_path": TODO_SAVE_PATH}],
        )
        state = {
            "last_published_task_hash": "OLD",
            "staged_publication": {
                "task_hash": "STALE",
                "task_id": staged_id,
                "download_url": "https://example.invalid/stale.xth",
                "file_size": 104566,
            },
        }

        result = run_tick(state, backend.services(), now=NOW)

        self.assertEqual(result.status, "published")
        self.assertEqual(backend.delete_calls, [[staged_id]])
        self.assertEqual(backend.upload_calls, 1)
        self.assertNotEqual(backend.create_calls[0]["task_id"], staged_id)

    def test_busy_lease_skips_work(self):
        class BusyStore:
            def acquire_lease(self, owner, now, ttl):
                return None

            def save(self, state, owner):
                raise AssertionError

            def release_lease(self, owner):
                raise AssertionError

        called = False

        def work(state, checkpoint):
            nonlocal called
            called = True

        result = run_with_lease(BusyStore(), "worker", NOW, work)

        self.assertEqual(result.status, "skipped")
        self.assertFalse(called)


if __name__ == "__main__":
    unittest.main()
