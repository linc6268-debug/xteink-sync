from __future__ import annotations

from google.api_core.exceptions import AlreadyExists
from google.cloud import tasks_v2
from google.protobuf.timestamp_pb2 import Timestamp

from .config import Settings
from .delayed_tick import delayed_tick_spec


def enqueue_delayed_tick(settings: Settings, now) -> bool:
    if not settings.cloud_tasks_project or not settings.cloud_tasks_tick_url:
        raise RuntimeError("缺少 Cloud Tasks 项目或 Tick URL 配置")
    if not settings.cloud_tasks_invoker_service_account:
        raise RuntimeError("缺少 Cloud Tasks OIDC 服务账号配置")
    spec = delayed_tick_spec(now)
    client = tasks_v2.CloudTasksClient()
    parent = client.queue_path(
        settings.cloud_tasks_project,
        settings.cloud_tasks_location,
        settings.cloud_tasks_queue,
    )
    task_name = client.task_path(
        settings.cloud_tasks_project,
        settings.cloud_tasks_location,
        settings.cloud_tasks_queue,
        spec.task_id,
    )
    schedule_time = Timestamp(seconds=int(spec.scheduled_at.timestamp()))
    task = tasks_v2.Task(
        name=task_name,
        schedule_time=schedule_time,
        http_request=tasks_v2.HttpRequest(
            http_method=tasks_v2.HttpMethod.POST,
            url=f"{settings.cloud_tasks_tick_url.rstrip('/')}/tick",
            headers={"Content-Type": "application/json"},
            oidc_token=tasks_v2.OidcToken(
                service_account_email=settings.cloud_tasks_invoker_service_account,
                audience=settings.cloud_tasks_tick_url,
            ),
        ),
    )
    try:
        client.create_task(parent=parent, task=task)
    except AlreadyExists:
        return False
    return True
