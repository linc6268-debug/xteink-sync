from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any, Callable

from flask import Flask, jsonify

from . import __version__
from .artifacts import render_todo_xth, render_weather_xth
from .channels import MultiChannelServices, MultiChannelResult, run_channels_tick, xth_upload_filename
from .config import Settings
from .dida import fetch_open_tasks
from .state import FirestoreStateStore
from .sync import run_with_lease
from .weather import DEFAULT_LOCATION, fetch_weather_raw, normalize_weather
from .xteink import XteinkClient


def fetch_configured_weather() -> dict[str, Any]:
    return normalize_weather(fetch_weather_raw(DEFAULT_LOCATION), DEFAULT_LOCATION)


def build_work(settings: Settings, now: datetime, *, defer_new_publication: bool = False):
    def work(
        state: dict[str, Any],
        lease_checkpoint: Callable[[dict[str, Any]], None],
    ) -> MultiChannelResult:
        client = XteinkClient(
            access_token=str(state.get("xteink_access_token") or settings.xteink_access_token),
            refresh_token=(
                str(state.get("xteink_refresh_token"))
                if state.get("xteink_refresh_token")
                else settings.xteink_refresh_token
            ),
            timeout=30,
            device_id=settings.xteink_device_id,
            device_type=settings.xteink_device_type,
        )

        def checkpoint(current_state: dict[str, Any]) -> None:
            current_state["xteink_access_token"] = client.access_token
            current_state["xteink_refresh_token"] = client.refresh_token
            lease_checkpoint(current_state)

        def upload_xth(channel: str, data: bytes, _content_hash: str) -> str:
            response = client.upload_bytes(xth_upload_filename(channel, now), data)
            download_url = response.get("download_url")
            if not isinstance(download_url, str) or not download_url:
                raise RuntimeError("阅星瞳上传响应缺少 download_url")
            return download_url

        def create_task(task_id: str, file_url: str, save_path: str, size: int) -> dict[str, Any]:
            return client.create_device_task(
                device_id=settings.xteink_device_id,
                file_url=file_url,
                save_path=save_path,
                size=size,
                task_id=task_id,
            )

        services = MultiChannelServices(
            fetch_todo=lambda: fetch_open_tasks(settings.dida_access_token),
            fetch_weather=fetch_configured_weather,
            render_todo=render_todo_xth,
            render_weather=render_weather_xth,
            upload_xth=upload_xth,
            list_device_tasks=lambda: client.get_device_tasks(
                settings.xteink_device_id,
                status="all",
                limit=500,
            ),
            delete_device_tasks=client.batch_delete_device_tasks,
            create_device_task=create_task,
            checkpoint=checkpoint,
        )
        result = run_channels_tick(
            state,
            services,
            now=now,
            defer_new_publication=defer_new_publication,
        )
        token_changed = (
            result.state.get("xteink_access_token") != client.access_token
            or result.state.get("xteink_refresh_token") != client.refresh_token
        )
        if token_changed:
            checkpoint(result.state)
        return result

    return work


def _default_store(settings: Settings) -> FirestoreStateStore:
    from google.cloud import firestore

    client = firestore.Client()
    return FirestoreStateStore(
        client,
        settings.state_collection,
        settings.state_document,
        firestore.transactional,
    )


def create_app(
    *,
    settings_factory: Callable[[], Settings] = Settings.from_env,
    store_factory: Callable[[Settings], Any] = _default_store,
    now_factory: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Flask:
    application = Flask(__name__)

    @application.get("/health")
    def health():
        return jsonify({"ok": True, "version": __version__})

    def execute_tick(now: datetime, *, defer_new_publication: bool = False):
        owner = uuid.uuid4().hex
        try:
            settings = settings_factory()
            store = store_factory(settings)
            result = run_with_lease(
                store,
                owner,
                now,
                build_work(settings, now, defer_new_publication=defer_new_publication),
            )
            response = {
                "ok": True,
                "status": result.status,
                "reason": result.reason,
                "published_channel": getattr(result, "published_channel", None),
                "channels": getattr(result, "channel_status", {}),
            }
            status_code = 200
        except Exception as error:
            status_code = 500
            response = {"ok": False, "status": "failed", "error_type": type(error).__name__}
        print(json.dumps(response, ensure_ascii=False), flush=True)
        return jsonify(response), status_code

    @application.post("/tick")
    def tick():
        return execute_tick(now_factory().replace(microsecond=0))

    @application.post("/schedule")
    def schedule():
        now = now_factory().replace(microsecond=0)
        return execute_tick(now)

    return application


app = create_app()
