from __future__ import annotations

import os
from pathlib import Path
import tomllib
import unittest
from unittest.mock import patch

from todo_sync import __version__
from todo_sync.config import Settings


ROOT = Path(__file__).resolve().parents[1]


class ReleaseContractTests(unittest.TestCase):
    def test_package_version_is_v2_3_6(self):
        self.assertEqual(__version__, "2.3.6")

    def test_settings_require_only_server_runtime_values(self):
        values = {
            "DIDA_ACCESS_TOKEN": "dida-token",
            "XTEINK_ACCESS_TOKEN": "xteink-token",
            "XTEINK_REFRESH_TOKEN": "refresh-token",
            "XTEINK_DEVICE_ID": "device-id",
            "XTEINK_DEVICE_TYPE": "ESP32C3_X3",
        }
        with patch.dict(os.environ, values, clear=True):
            settings = Settings.from_env()

        self.assertEqual(settings.dida_access_token, "dida-token")
        self.assertEqual(settings.xteink_device_id, "device-id")
        self.assertEqual(settings.state_collection, "xteink_sync")
        self.assertEqual(settings.state_document, "dual-v2")

    def test_missing_required_value_fails_without_echoing_other_secrets(self):
        values = {
            "DIDA_ACCESS_TOKEN": "private-dida-token",
            "XTEINK_ACCESS_TOKEN": "private-xteink-token",
        }
        with patch.dict(os.environ, values, clear=True):
            with self.assertRaisesRegex(RuntimeError, "XTEINK_DEVICE_ID") as captured:
                Settings.from_env()

        self.assertNotIn("private-dida-token", str(captured.exception))
        self.assertNotIn("private-xteink-token", str(captured.exception))

    def test_release_metadata_and_server_files_are_complete(self):
        metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(metadata["project"]["version"], "2.3.6")
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), "2.3.6")
        for relative in (
            "README.md",
            "Dockerfile",
            ".dockerignore",
            ".gcloudignore",
            ".gitignore",
            "docs/ARCHITECTURE.md",
            "docs/DEPLOYMENT.md",
            "src/todo_sync/app.py",
            "src/todo_sync/artifacts.py",
            "src/todo_sync/channels.py",
            "src/todo_sync/weather.py",
            "src/todo_sync/weather_render.py",
            "fixtures/weather-example.json",
            "predeploy_check.py",
        ):
            self.assertTrue((ROOT / relative).is_file(), relative)

    def test_docker_contract_uses_cloud_entrypoint_and_cjk_fonts(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("fonts-noto-cjk", dockerfile)
        self.assertIn("tzdata", dockerfile)
        self.assertIn("todo_sync.app:app", dockerfile)
        self.assertIn("pip install", dockerfile)

    def test_release_tree_excludes_local_credentials_and_generated_outputs(self):
        forbidden_names = {
            ".env",
            ".dida_token.json",
            ".xteink_token.json",
            "output",
            "__pycache__",
            "preview-layouts",
            "preview-layouts-fixed-48",
            "preview-layouts-micro-adjusted",
            "preview-layouts-optical-alignment",
            "preview-layouts-polished",
            "preview-layouts-tight-gap",
        }
        offenders = [
            str(path.relative_to(ROOT))
            for path in ROOT.rglob("*")
            if path.name in forbidden_names and (path.is_file() or any(path.rglob("*")))
        ]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
