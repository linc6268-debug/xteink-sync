from __future__ import annotations

import unittest
from datetime import UTC, datetime
from pathlib import Path

from todo_sync.channels import xth_upload_filename


class UploadNamingTests(unittest.TestCase):
    def test_upload_filename_uses_tick_start_time_in_shanghai(self):
        tick_started_at = datetime(2026, 8, 11, 20, 53, 7, tzinfo=UTC)

        self.assertEqual(
            xth_upload_filename("todo", tick_started_at),
            "ToDo-List-2026.08.12-045307.xth",
        )
        self.assertEqual(
            xth_upload_filename("weather", tick_started_at),
            "Weather-2026.08.12-045307.xth",
        )

    def test_upload_layer_uses_tick_start_time_filename(self):
        app_source = (
            Path(__file__).resolve().parents[1] / "src" / "todo_sync" / "app.py"
        ).read_text(encoding="utf-8")

        self.assertIn(
            "client.upload_bytes(xth_upload_filename(channel, now), data)",
            app_source,
        )


if __name__ == "__main__":
    unittest.main()
