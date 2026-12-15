from __future__ import annotations

import os
from dataclasses import dataclass


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少环境变量 {name}")
    return value


@dataclass(frozen=True)
class Settings:
    dida_access_token: str
    xteink_access_token: str
    xteink_refresh_token: str | None
    xteink_device_id: str
    xteink_device_type: str | None
    state_collection: str
    state_document: str
    cloud_tasks_project: str | None
    cloud_tasks_location: str
    cloud_tasks_queue: str
    cloud_tasks_tick_url: str | None
    cloud_tasks_invoker_service_account: str | None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            dida_access_token=_required("DIDA_ACCESS_TOKEN"),
            xteink_access_token=_required("XTEINK_ACCESS_TOKEN"),
            xteink_refresh_token=os.environ.get("XTEINK_REFRESH_TOKEN", "").strip() or None,
            xteink_device_id=_required("XTEINK_DEVICE_ID"),
            xteink_device_type=os.environ.get("XTEINK_DEVICE_TYPE", "").strip() or None,
            state_collection=os.environ.get("STATE_COLLECTION", "xteink_sync").strip()
            or "xteink_sync",
            state_document=os.environ.get("STATE_DOCUMENT", "dual-v2").strip() or "dual-v2",
            cloud_tasks_project=os.environ.get("CLOUD_TASKS_PROJECT", "").strip() or None,
            cloud_tasks_location=os.environ.get("CLOUD_TASKS_LOCATION", "asia-east1").strip()
            or "asia-east1",
            cloud_tasks_queue=os.environ.get("CLOUD_TASKS_QUEUE", "xteink-todo-half-minute").strip()
            or "xteink-todo-half-minute",
            cloud_tasks_tick_url=os.environ.get("CLOUD_TASKS_TICK_URL", "").strip() or None,
            cloud_tasks_invoker_service_account=os.environ.get(
                "CLOUD_TASKS_INVOKER_SERVICE_ACCOUNT", ""
            ).strip()
            or None,
        )
