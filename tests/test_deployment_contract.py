from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DeploymentContractTests(unittest.TestCase):
    def test_scheduler_configuration_uses_one_complete_tick_per_minute(self):
        deployment = (ROOT / "docs/DEPLOYMENT.md").read_text(encoding="utf-8")
        app_source = (ROOT / "src/todo_sync/app.py").read_text(encoding="utf-8")

        for expected in (
            '--schedule="* * * * *"',
            '$SERVICE_URL/schedule',
            "每 60 秒",
            "每 30 分钟",
        ):
            self.assertIn(expected, deployment)
        self.assertNotIn("enqueue_delayed_tick", app_source)
        self.assertIn("return execute_tick(now)", app_source)

    def test_deployment_keeps_v2_state_document_and_two_device_paths(self):
        deployment = (ROOT / "docs/DEPLOYMENT.md").read_text(encoding="utf-8")

        self.assertIn("STATE_DOCUMENT=dual-v2", deployment)
        self.assertIn("/Pushed Images/ToDo-List.xth", deployment)
        self.assertIn("/Pushed Images/Weather.xth", deployment)

    def test_cloud_build_context_excludes_local_previews_and_release_outputs(self):
        for name in (".dockerignore", ".gcloudignore"):
            ignore = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("preview-*", ignore)
            self.assertIn("release-*", ignore)
            self.assertIn("*.egg-info", ignore)


if __name__ == "__main__":
    unittest.main()
