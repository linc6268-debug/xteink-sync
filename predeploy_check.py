from __future__ import annotations

import argparse
import json
import shutil
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parent
EXPECTED_VERSION = "2.3.6"
REQUIRED_FILES = (
    "Dockerfile",
    "pyproject.toml",
    "VERSION",
    "docs/ARCHITECTURE.md",
    "docs/DEPLOYMENT.md",
    "src/todo_sync/app.py",
    "src/todo_sync/channels.py",
    "src/todo_sync/weather.py",
    "src/todo_sync/weather_render.py",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the local v2.3.6 deployment candidate without changing cloud state")
    parser.add_argument("--cloud-tools", action="store_true", help="also require Docker and gcloud on this machine")
    args = parser.parse_args()

    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deployment = (ROOT / "docs/DEPLOYMENT.md").read_text(encoding="utf-8")
    app_source = (ROOT / "src/todo_sync/app.py").read_text(encoding="utf-8")
    report = {
        "version": {
            "VERSION": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
            "pyproject": metadata["project"]["version"],
        },
        "required_files_missing": [path for path in REQUIRED_FILES if not (ROOT / path).is_file()],
        "weather_assets": len(list((ROOT / "src/todo_sync/weather_assets").glob("*.png"))),
        "credential_files": [
            str(path.relative_to(ROOT))
            for path in ROOT.rglob("*")
            if path.is_file() and path.name in {".env", ".dida_token.json", ".xteink_token.json"}
        ],
        "bytecode_files": len(list(ROOT.rglob("*.pyc"))),
        "deployment_contract": {
            "scheduler_uses_schedule": '$SERVICE_URL/schedule' in deployment,
            "scheduler_is_every_minute": '--schedule="* * * * *"' in deployment,
            "single_tick_schedule": "enqueue_delayed_tick" not in app_source and "return execute_tick(now)" in app_source,
            "weather_is_thirty_minutes": "每 30 分钟" in deployment,
            "new_state_document": "STATE_DOCUMENT=dual-v2" in deployment,
        },
        "cloud_tools": {
            "docker": shutil.which("docker"),
            "gcloud": shutil.which("gcloud"),
        },
    }
    local_ok = (
        set(report["version"].values()) == {EXPECTED_VERSION}
        and not report["required_files_missing"]
        and report["weather_assets"] == 12
        and not report["credential_files"]
        and report["bytecode_files"] == 0
        and all(report["deployment_contract"].values())
    )
    tools_ok = all(report["cloud_tools"].values()) if args.cloud_tools else True
    report["ok"] = local_ok and tools_ok
    report["scope"] = "local-and-cloud-tools" if args.cloud_tools else "local-package"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
