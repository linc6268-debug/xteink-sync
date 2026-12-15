from __future__ import annotations

import copy
import unittest
from datetime import UTC, datetime, timedelta

from todo_sync.channels import (
    TODO_SAVE_PATH,
    WEATHER_SAVE_PATH,
    MultiChannelServices,
    migrate_state,
    run_channels_tick,
    weather_content_hash,
)


NOW = datetime(2026, 8, 12, 7, 15, tzinfo=UTC)


def weather_payload(updated_at: str = "2026-08-12T15:15:00+08:00") -> dict:
    return {
        "source": "Open-Meteo",
        "location": {"name": "北京", "name_en": "Beijing", "timezone": "Asia/Shanghai"},
        "updated_at": updated_at,
        "current": {
            "temperature_c": 37.0,
            "apparent_temperature_c": 41.0,
            "weather_code": 3,
            "condition": "阴",
            "icon": "cloud",
            "is_day": True,
        },
        "today": {"max_c": 37.0, "min_c": 28.0},
        "hours": [
            {
                "time": f"2026-08-{12 if index < 8 else 13:02d}T{(16 + index) % 24:02d}:00:00+08:00",
                "temperature_c": 36.0 - index / 2,
                "weather_code": 3,
                "condition": "阴",
                "icon": "cloud",
                "precipitation_probability": 0,
            }
            for index in range(23)
        ],
        "astronomy_events": [
            {"time": "2026-08-12T19:02:00+08:00", "kind": "sunset", "label": "日落"},
            {"time": "2026-08-13T06:02:00+08:00", "kind": "sunrise", "label": "日出"},
        ],
    }


class Backend:
    def __init__(self) -> None:
        self.tasks = [{"title": "A"}]
        self.weather = weather_payload()
        self.todo_fetches = 0
        self.weather_fetches = 0
        self.uploads: list[str] = []
        self.creates: list[dict] = []
        self.deletes: list[list[str]] = []
        self.device_tasks: list[dict] = []
        self.todo_failure = False

    def services(self) -> MultiChannelServices:
        return MultiChannelServices(
            fetch_todo=self.fetch_todo,
            fetch_weather=self.fetch_weather,
            render_todo=lambda value, _now: ("todo:" + repr(value)).encode(),
            render_weather=lambda value, _now: ("weather:" + repr(value)).encode(),
            upload_xth=self.upload,
            list_device_tasks=lambda: copy.deepcopy(self.device_tasks),
            delete_device_tasks=self.delete,
            create_device_task=self.create,
        )

    def fetch_todo(self):
        self.todo_fetches += 1
        if self.todo_failure:
            raise RuntimeError("controlled todo failure")
        return copy.deepcopy(self.tasks)

    def fetch_weather(self):
        self.weather_fetches += 1
        return copy.deepcopy(self.weather)

    def upload(self, channel, data, content_hash):
        self.uploads.append(channel)
        return f"https://example.invalid/{channel}-{content_hash}.xth"

    def delete(self, ids):
        self.deletes.append(list(ids))
        self.device_tasks = [row for row in self.device_tasks if row.get("task_id") not in ids]
        return {"success": True, "deleted_count": len(ids), "failed_ids": []}

    def create(self, task_id, file_url, save_path, size):
        row = {"task_id": task_id, "status": "pending", "save_path": save_path, "file_url": file_url}
        self.device_tasks.append(row)
        self.creates.append(row)
        return {"success": True, "task_id": task_id, "task": row}


class ChannelTests(unittest.TestCase):
    def test_weather_hash_changes_when_render_contract_changes(self):
        weather = weather_payload()

        self.assertNotEqual(
            weather_content_hash(weather, render_contract="weather-hourly-14-row-v2.2.0"),
            weather_content_hash(weather),
        )

    def test_successful_weather_fetch_records_exact_local_fetch_minute(self):
        backend = Backend()

        result = run_channels_tick({}, backend.services(), now=NOW)

        cached = result.state["channels"]["weather"]["cached_weather"]
        self.assertEqual(cached["updated_at"], "2026-08-12T15:15:00+08:00")
        self.assertEqual(cached["fetched_at"], "2026-08-12T15:15:00+08:00")

    def test_v3_flat_todo_state_migrates_without_becoming_weather_state(self):
        state = migrate_state({
            "schema_version": 3,
            "last_published_task_hash": "TODO-HASH",
            "active_task_id": "todo-id",
            "owned_pending_task_ids": ["todo-id"],
        })

        self.assertEqual(state["schema_version"], 4)
        self.assertEqual(state["channels"]["todo"]["last_published_hash"], "TODO-HASH")
        self.assertEqual(state["channels"]["todo"]["owned_pending_task_ids"], ["todo-id"])
        self.assertIsNone(state["channels"]["weather"].get("last_published_hash"))

    def test_weather_fetch_is_throttled_for_thirty_minutes(self):
        backend = Backend()
        first = run_channels_tick({}, backend.services(), now=NOW)
        second = run_channels_tick(first.state, backend.services(), now=NOW + timedelta(minutes=29))

        self.assertEqual(backend.weather_fetches, 1)
        self.assertEqual(second.published_channel, "weather")

    def test_simultaneous_changes_publish_only_one_channel_then_the_other(self):
        backend = Backend()
        first = run_channels_tick({}, backend.services(), now=NOW)
        second = run_channels_tick(first.state, backend.services(), now=NOW + timedelta(minutes=1))

        self.assertEqual(first.published_channel, "todo")
        self.assertEqual(second.published_channel, "weather")
        self.assertEqual(backend.uploads, ["todo", "weather"])
        self.assertEqual([row["save_path"] for row in backend.creates], [TODO_SAVE_PATH, WEATHER_SAVE_PATH])

    def test_global_two_hundred_upload_quota_is_first_come_first_served(self):
        backend = Backend()
        state = {"quota_date": "2026-08-12", "xteink_uploads_today": 199}
        first = run_channels_tick(state, backend.services(), now=NOW)
        second = run_channels_tick(first.state, backend.services(), now=NOW + timedelta(minutes=1))

        self.assertEqual(first.published_channel, "todo")
        self.assertEqual(first.state["xteink_uploads_today"], 200)
        self.assertIsNone(second.published_channel)
        self.assertEqual(second.reason, "xteink_daily_upload_limit")

    def test_channel_never_deletes_an_owned_id_from_the_other_path(self):
        backend = Backend()
        backend.device_tasks = [
            {"task_id": "weather-id", "status": "pending", "save_path": WEATHER_SAVE_PATH}
        ]
        state = migrate_state({})
        state["channels"]["todo"]["owned_pending_task_ids"] = ["weather-id"]

        result = run_channels_tick(state, backend.services(), now=NOW)

        self.assertEqual(result.published_channel, "todo")
        self.assertEqual(backend.deletes, [])
        self.assertIn("weather-id", [row["task_id"] for row in backend.device_tasks])

    def test_todo_failure_does_not_block_due_weather(self):
        backend = Backend()
        backend.todo_failure = True

        result = run_channels_tick({}, backend.services(), now=NOW)

        self.assertEqual(result.channel_status["todo"], "fetch_failed")
        self.assertEqual(result.published_channel, "weather")

    def test_new_todo_source_supersedes_an_older_staged_upload(self):
        backend = Backend()
        stale_id = "b" * 32
        backend.device_tasks = [
            {"task_id": stale_id, "status": "pending", "save_path": TODO_SAVE_PATH}
        ]
        state = migrate_state({})
        state["channels"]["todo"]["staged_publication"] = {
            "content_hash": "STALE",
            "task_id": stale_id,
            "download_url": "https://example.invalid/stale.xth",
            "file_size": 104566,
        }

        result = run_channels_tick(state, backend.services(), now=NOW)

        self.assertEqual(result.published_channel, "todo")
        self.assertEqual(backend.uploads, ["todo"])
        self.assertEqual(backend.deletes, [[stale_id]])
        self.assertNotEqual(backend.creates[0]["file_url"], "https://example.invalid/stale.xth")


if __name__ == "__main__":
    unittest.main()
