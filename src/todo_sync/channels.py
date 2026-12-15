from __future__ import annotations

import copy
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .sync import DIDA_DAILY_LIMIT, content_hash


STATE_SCHEMA_VERSION = 4
XTEINK_DAILY_UPLOAD_LIMIT = 200
WEATHER_FETCH_INTERVAL = timedelta(minutes=30)
WEATHER_RETRY_INTERVAL = timedelta(minutes=5)
PUBLISH_MIN_INTERVAL = timedelta(seconds=60)
TODO_SAVE_PATH = "/Pushed Images/ToDo-List.xth"
WEATHER_SAVE_PATH = "/Pushed Images/Weather.xth"
SHANGHAI = ZoneInfo("Asia/Shanghai")

CHANNEL_PATHS = {"todo": TODO_SAVE_PATH, "weather": WEATHER_SAVE_PATH}
WEATHER_RENDER_CONTRACT = "weather-summary-apparent-first-v2.3.2"


@dataclass(frozen=True)
class MultiChannelResult:
    status: str
    state: dict[str, Any]
    channel_status: dict[str, str]
    published_channel: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class MultiChannelServices:
    fetch_todo: Callable[[], list[dict[str, Any]]]
    fetch_weather: Callable[[], dict[str, Any]]
    render_todo: Callable[[list[dict[str, Any]], datetime], bytes]
    render_weather: Callable[[dict[str, Any], datetime], bytes]
    upload_xth: Callable[[str, bytes, str], str]
    list_device_tasks: Callable[[], list[dict[str, Any]]]
    delete_device_tasks: Callable[[list[str]], dict[str, Any]]
    create_device_task: Callable[[str, str, str, int], dict[str, Any]]
    checkpoint: Callable[[dict[str, Any]], None] = lambda _state: None


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _state_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return _utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _empty_channel() -> dict[str, Any]:
    return {
        "last_published_hash": None,
        "pending_publish_hash": None,
        "pending_publish_since": None,
        "staged_publication": None,
        "active_task_id": None,
        "owned_pending_task_ids": [],
        "last_published_at": None,
        "last_error": None,
    }


def migrate_state(initial: dict[str, Any]) -> dict[str, Any]:
    """Upgrade a v1.x flat Todo state without assigning it to Weather."""
    state = copy.deepcopy(initial)
    channels = state.get("channels") if isinstance(state.get("channels"), dict) else {}
    todo = copy.deepcopy(channels.get("todo")) if isinstance(channels.get("todo"), dict) else _empty_channel()
    weather = copy.deepcopy(channels.get("weather")) if isinstance(channels.get("weather"), dict) else _empty_channel()

    legacy_mapping = {
        "last_published_task_hash": "last_published_hash",
        "pending_publish_hash": "pending_publish_hash",
        "pending_publish_since": "pending_publish_since",
        "staged_publication": "staged_publication",
        "active_task_id": "active_task_id",
        "owned_pending_task_ids": "owned_pending_task_ids",
        "last_published_at": "last_published_at",
    }
    if not isinstance(state.get("channels"), dict):
        for old_key, new_key in legacy_mapping.items():
            if old_key in state:
                todo[new_key] = copy.deepcopy(state[old_key])

    for channel in (todo, weather):
        for key, value in _empty_channel().items():
            channel.setdefault(key, copy.deepcopy(value))
    weather.setdefault("cached_weather", None)
    weather.setdefault("last_success_at", None)
    weather.setdefault("next_fetch_at", None)
    weather.setdefault("retry_at", None)
    weather.setdefault("stale", False)

    for old_key in legacy_mapping:
        state.pop(old_key, None)
    state["schema_version"] = STATE_SCHEMA_VERSION
    state["channels"] = {"todo": todo, "weather": weather}
    state.setdefault("dida_fetches_today", 0)
    state.setdefault("xteink_uploads_today", 0)
    return state


def _prepare_daily_quota(state: dict[str, Any], now: datetime) -> None:
    local_date = now.astimezone(SHANGHAI).date().isoformat()
    if state.get("quota_date") != local_date:
        state["quota_date"] = local_date
        state["dida_fetches_today"] = 0
        state["xteink_uploads_today"] = 0


def weather_content_hash(
    weather: dict[str, Any],
    *,
    render_contract: str = WEATHER_RENDER_CONTRACT,
) -> str:
    payload = json.dumps(
        {"render_contract": render_contract, "weather": weather},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def xth_upload_filename(channel: str, now: datetime) -> str:
    if channel not in CHANNEL_PATHS:
        raise ValueError(f"未知频道：{channel}")
    prefix = "ToDo-List" if channel == "todo" else "Weather"
    stamp = _utc(now).astimezone(SHANGHAI).strftime("%Y.%m.%d-%H%M%S")
    return f"{prefix}-{stamp}.xth"


def _task_id(task: dict[str, Any]) -> str | None:
    value = task.get("task_id") or task.get("taskId")
    return str(value) if value else None


def _task_status(task: dict[str, Any]) -> str:
    return str(task.get("status") or "").strip().lower()


def _task_path(task: dict[str, Any]) -> str:
    return str(task.get("save_path") or task.get("savePath") or "")


def _task_url(task: dict[str, Any]) -> str:
    return str(task.get("file_url") or task.get("fileUrl") or task.get("source_url") or task.get("sourceUrl") or "")


def _checkpoint(state: dict[str, Any], services: MultiChannelServices) -> None:
    services.checkpoint(copy.deepcopy(state))


def _publish_staged(
    state: dict[str, Any],
    channel_name: str,
    services: MultiChannelServices,
    now: datetime,
) -> tuple[bool, str | None]:
    channel = state["channels"][channel_name]
    staged = channel.get("staged_publication")
    if not isinstance(staged, dict):
        return False, "invalid_stage"
    save_path = CHANNEL_PATHS[channel_name]
    task_hash = str(staged.get("content_hash") or "")
    download_url = str(staged.get("download_url") or "")
    file_size = staged.get("file_size")
    if not task_hash or not download_url or not isinstance(file_size, int) or file_size <= 0:
        return False, "invalid_stage"

    task_id = str(staged.get("task_id") or "").strip().lower()
    if len(task_id) != 32 or any(character not in "0123456789abcdef" for character in task_id):
        task_id = uuid.uuid4().hex
        staged["task_id"] = task_id
        _checkpoint(state, services)

    current = services.list_device_tasks()
    current_by_id = {value: row for row in current if (value := _task_id(row))}
    owned = [str(value) for value in channel.get("owned_pending_task_ids", []) if value]
    deletable = [
        value for value in owned
        if value in current_by_id
        and _task_status(current_by_id[value]) == "pending"
        and _task_path(current_by_id[value]) == save_path
    ]
    if deletable:
        try:
            deleted = services.delete_device_tasks(deletable)
        except Exception:
            return False, "delete_failed"
        if not deleted.get("success") or deleted.get("failed_ids"):
            return False, "delete_not_confirmed"
        current = services.list_device_tasks()
        remaining = {
            value for row in current
            if (value := _task_id(row)) and _task_status(row) == "pending" and _task_path(row) == save_path
        }
        if any(value in remaining for value in deletable):
            return False, "delete_not_confirmed"

    existing = next((row for row in current if _task_id(row) == task_id), None)
    if existing is None:
        existing = next((row for row in current if _task_path(row) == save_path and _task_url(row) == download_url), None)
    if existing is not None:
        if _task_path(existing) != save_path:
            return False, "task_id_conflict"
        actual_id = _task_id(existing)
        if not actual_id:
            return False, "invalid_existing_task"
    else:
        try:
            response = services.create_device_task(task_id, download_url, save_path, file_size)
        except Exception:
            return False, "create_failed"
        response_task = response.get("task") if isinstance(response.get("task"), dict) else {}
        actual_id = response.get("task_id") or response_task.get("task_id")
        if not response.get("success") or not actual_id:
            return False, "invalid_create_response"
        actual_id = str(actual_id)

    channel["last_published_hash"] = task_hash
    channel["active_task_id"] = actual_id
    channel["owned_pending_task_ids"] = [actual_id]
    channel["staged_publication"] = None
    channel["pending_publish_hash"] = None
    channel["pending_publish_since"] = None
    channel["last_published_at"] = now.isoformat()
    channel["last_error"] = None
    _checkpoint(state, services)
    return True, None


def run_channels_tick(
    initial_state: dict[str, Any],
    services: MultiChannelServices,
    *,
    now: datetime,
    defer_new_publication: bool = False,
) -> MultiChannelResult:
    now = _utc(now)
    state = migrate_state(initial_state)
    _prepare_daily_quota(state, now)
    status = {"todo": "not_checked", "weather": "not_due"}
    sources: dict[str, Any] = {}
    hashes: dict[str, str] = {}

    if int(state.get("dida_fetches_today") or 0) < DIDA_DAILY_LIMIT:
        state["dida_fetches_today"] = int(state.get("dida_fetches_today") or 0) + 1
        try:
            sources["todo"] = services.fetch_todo()
            hashes["todo"] = content_hash(sources["todo"], now)
            status["todo"] = "changed" if hashes["todo"] != state["channels"]["todo"].get("last_published_hash") else "unchanged"
        except Exception as error:
            status["todo"] = "fetch_failed"
            state["channels"]["todo"]["last_error"] = type(error).__name__
    else:
        status["todo"] = "quota_deferred"

    weather_channel = state["channels"]["weather"]
    next_fetch = _state_datetime(weather_channel.get("next_fetch_at"))
    retry_at = _state_datetime(weather_channel.get("retry_at"))
    weather_due = (retry_at is not None and now >= retry_at) or (retry_at is None and (next_fetch is None or now >= next_fetch))
    if weather_due:
        try:
            cached = services.fetch_weather()
            cached["fetched_at"] = now.astimezone(SHANGHAI).isoformat()
            weather_channel["cached_weather"] = cached
            weather_channel["last_success_at"] = now.isoformat()
            weather_channel["next_fetch_at"] = (now + WEATHER_FETCH_INTERVAL).isoformat()
            weather_channel["retry_at"] = None
            weather_channel["stale"] = False
            weather_channel["last_error"] = None
            status["weather"] = "fetched"
        except Exception as error:
            weather_channel["retry_at"] = (now + WEATHER_RETRY_INTERVAL).isoformat()
            weather_channel["stale"] = True
            weather_channel["last_error"] = type(error).__name__
            status["weather"] = "fetch_failed"

    if isinstance(weather_channel.get("cached_weather"), dict):
        sources["weather"] = weather_channel["cached_weather"]
        hashes["weather"] = weather_content_hash(sources["weather"])
        if hashes["weather"] != weather_channel.get("last_published_hash") and status["weather"] != "fetch_failed":
            status["weather"] = "changed"
        elif hashes["weather"] == weather_channel.get("last_published_hash") and status["weather"] == "fetched":
            status["weather"] = "unchanged"

    for name, value in hashes.items():
        channel = state["channels"][name]
        staged = channel.get("staged_publication")
        if isinstance(staged, dict) and staged.get("content_hash") != value:
            staged_id = str(staged.get("task_id") or "")
            if staged_id and staged_id not in channel["owned_pending_task_ids"]:
                channel["owned_pending_task_ids"].append(staged_id)
            channel["staged_publication"] = None
        if value != channel.get("last_published_hash"):
            if channel.get("pending_publish_hash") != value:
                channel["pending_publish_hash"] = value
                channel["pending_publish_since"] = now.isoformat()
        else:
            channel["pending_publish_hash"] = None
            channel["pending_publish_since"] = None

    candidates = [name for name in ("todo", "weather") if isinstance(state["channels"][name].get("staged_publication"), dict)]
    if not candidates:
        candidates = [
            name for name in ("todo", "weather")
            if state["channels"][name].get("pending_publish_hash")
            and name in sources
        ]
    if not candidates:
        _checkpoint(state, services)
        return MultiChannelResult("unchanged", state, status)

    selected = min(
        candidates,
        key=lambda name: (
            _state_datetime(state["channels"][name].get("pending_publish_since")) or now,
            0 if name == "todo" else 1,
        ),
    )
    selected_channel = state["channels"][selected]
    if not isinstance(selected_channel.get("staged_publication"), dict):
        if defer_new_publication:
            _checkpoint(state, services)
            return MultiChannelResult("debounced", state, status, reason="publish_debounce")
        last_upload = _state_datetime(state.get("last_upload_at"))
        if last_upload is not None and now - last_upload < PUBLISH_MIN_INTERVAL:
            _checkpoint(state, services)
            return MultiChannelResult("throttled", state, status, reason="publish_interval")
        if int(state.get("xteink_uploads_today") or 0) >= XTEINK_DAILY_UPLOAD_LIMIT:
            _checkpoint(state, services)
            return MultiChannelResult("quota_deferred", state, status, reason="xteink_daily_upload_limit")
        renderer = services.render_todo if selected == "todo" else services.render_weather
        try:
            data = renderer(sources[selected], now)
            if not isinstance(data, bytes) or not data:
                raise ValueError("empty xth")
            content = str(selected_channel["pending_publish_hash"])
            state["xteink_uploads_today"] = int(state.get("xteink_uploads_today") or 0) + 1
            state["last_upload_at"] = now.isoformat()
            _checkpoint(state, services)
            url = services.upload_xth(selected, data, content)
            if not isinstance(url, str) or not url:
                raise ValueError("invalid upload response")
            selected_channel["staged_publication"] = {
                "content_hash": content,
                "task_id": uuid.uuid4().hex,
                "xth_sha256": hashlib.sha256(data).hexdigest().upper(),
                "download_url": url,
                "file_size": len(data),
                "staged_at": now.isoformat(),
            }
            _checkpoint(state, services)
        except Exception as error:
            selected_channel["last_error"] = type(error).__name__
            _checkpoint(state, services)
            return MultiChannelResult("publish_deferred", state, status, reason="upload_failed")

    published, reason = _publish_staged(state, selected, services, now)
    if not published:
        selected_channel["last_error"] = reason
        _checkpoint(state, services)
        return MultiChannelResult("publish_deferred", state, status, reason=reason)
    status[selected] = "published"
    return MultiChannelResult("published", state, status, published_channel=selected)
