from __future__ import annotations

import copy
import hashlib
import json
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Callable, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


TODO_SAVE_PATH = "/Pushed Images/ToDo-List.xth"
LEASE_TTL = timedelta(minutes=4)
PENDING_STATUS = "pending"
STATE_SCHEMA_VERSION = 4
TODO_RENDER_CONTRACT = "strict-earlier-groups-first-date-ascending-priority-time-grayscale-v2.3.6"
DIDA_DAILY_LIMIT = 3000
XTEINK_DAILY_UPLOAD_LIMIT = 200
PUBLISH_DEBOUNCE = timedelta(seconds=30)
PUBLISH_MIN_INTERVAL = timedelta(seconds=60)
SHANGHAI = ZoneInfo("Asia/Shanghai")


@dataclass(frozen=True)
class TickResult:
    status: str
    state: dict[str, Any]
    reason: str | None = None


@dataclass(frozen=True)
class SyncServices:
    fetch_tasks: Callable[[], list[dict[str, Any]]]
    render_xth: Callable[[list[dict[str, Any]], datetime], bytes]
    upload_xth: Callable[[bytes, str], str]
    list_device_tasks: Callable[[], list[dict[str, Any]]]
    delete_device_tasks: Callable[[list[str]], dict[str, Any]]
    create_device_task: Callable[[str, str, str, int], dict[str, Any]]
    checkpoint: Callable[[dict[str, Any]], None] = lambda _state: None


class LeaseStore(Protocol):
    def acquire_lease(
        self,
        owner: str,
        now: datetime,
        ttl: timedelta,
    ) -> dict[str, Any] | None: ...

    def save(self, state: dict[str, Any], owner: str) -> None: ...

    def release_lease(self, owner: str) -> None: ...


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def xth_upload_filename(fetched_at: datetime) -> str:
    local_time = _utc(fetched_at).astimezone(SHANGHAI)
    return f"ToDo-List-{local_time.strftime('%Y.%m.%d-%H%M%S')}.xth"


def _state_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return _utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _prepare_daily_quota(state: dict[str, Any], now: datetime) -> bool:
    local_date = now.astimezone(SHANGHAI).date().isoformat()
    if state.get("quota_date") == local_date:
        return False
    state["quota_date"] = local_date
    state["dida_fetches_today"] = 0
    state["xteink_uploads_today"] = 0
    return True


def _task_id(task: dict[str, Any]) -> str | None:
    value = task.get("task_id") or task.get("taskId")
    return str(value) if value else None


def _task_status(task: dict[str, Any]) -> str:
    return str(task.get("status") or "").strip().lower()


def _task_save_path(task: dict[str, Any]) -> str:
    return str(task.get("save_path") or task.get("savePath") or "")


def _task_file_url(task: dict[str, Any]) -> str:
    return str(
        task.get("file_url")
        or task.get("fileUrl")
        or task.get("source_url")
        or task.get("sourceUrl")
        or task.get("result_url")
        or task.get("resultUrl")
        or ""
    )


def _effective_due(task: dict[str, Any]) -> tuple[str | None, str | None]:
    raw_due = task.get("dueDate") or task.get("startDate")
    if not raw_due:
        return None, None
    timezone_name = str(task.get("timeZone") or "Asia/Shanghai")
    try:
        task_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        task_zone = SHANGHAI
        timezone_name = "Asia/Shanghai"
    try:
        due = datetime.fromisoformat(str(raw_due).replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if due.tzinfo is None:
        due = due.replace(tzinfo=task_zone)
    return due.astimezone(UTC).isoformat(), timezone_name


def _reduced_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reduced: list[dict[str, Any]] = []
    for task in tasks:
        effective_due, timezone_name = _effective_due(task)
        title = unicodedata.normalize("NFC", str(task.get("title") or "（无标题）"))
        reduced.append(
            {
                "title": title,
                "effective_due": effective_due,
                "time_zone": timezone_name,
                "priority": int(task.get("priority") or 0),
                # A recurring task can change its next occurrence or rule while
                # keeping the same visible title/date. Keep the rule in the
                # publication fingerprint so that the server cannot retain a
                # stale XTH after a recurrence update.
                "repeat_flag": str(task.get("repeatFlag") or ""),
            }
        )
    return reduced


def content_hash(
    tasks: list[dict[str, Any]],
    now: datetime | None = None,
    *,
    render_contract: str = TODO_RENDER_CONTRACT,
) -> str:
    render_date = _utc(now or datetime.now(UTC)).astimezone(SHANGHAI).date().isoformat()
    payload = json.dumps(
        {
            "render_contract": render_contract,
            "render_date": render_date,
            "tasks": _reduced_tasks(tasks),
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def _checkpoint(state: dict[str, Any], services: SyncServices) -> None:
    services.checkpoint(copy.deepcopy(state))


def _delete_pending_ids(
    services: SyncServices,
    candidate_ids: list[str],
) -> tuple[list[dict[str, Any]], list[str], str | None]:
    current_tasks = services.list_device_tasks()
    current_by_id = {
        task_id: task
        for task in current_tasks
        if (task_id := _task_id(task)) is not None
    }
    delete_ids = [
        task_id
        for task_id in candidate_ids
        if task_id in current_by_id and _task_status(current_by_id[task_id]) == PENDING_STATUS
    ]
    if not delete_ids:
        return current_tasks, [], None

    try:
        delete_result = services.delete_device_tasks(delete_ids)
    except Exception:
        return current_tasks, delete_ids, "delete_failed"

    confirmed_tasks = services.list_device_tasks()
    confirmed_pending_ids = {
        task_id
        for task in confirmed_tasks
        if (task_id := _task_id(task)) is not None and _task_status(task) == PENDING_STATUS
    }
    remaining_ids = [task_id for task_id in delete_ids if task_id in confirmed_pending_ids]
    failed_ids = delete_result.get("failed_ids")
    if (
        not delete_result.get("success")
        or not isinstance(failed_ids, list)
        or failed_ids
        or remaining_ids
    ):
        return confirmed_tasks, remaining_ids or delete_ids, "delete_not_confirmed"
    return confirmed_tasks, [], None


def _publish_staged(
    state: dict[str, Any], services: SyncServices, now: datetime
) -> TickResult:
    staged = state.get("staged_publication")
    if not isinstance(staged, dict):
        raise ValueError("staged_publication 必须是对象")
    task_hash = str(staged.get("task_hash") or "")
    download_url = str(staged.get("download_url") or "")
    file_size = staged.get("file_size")
    if not task_hash or not download_url or not isinstance(file_size, int) or file_size <= 0:
        return TickResult("publish_deferred", state, "invalid_stage")

    staged_task_id = str(staged.get("task_id") or "").strip().lower()
    if len(staged_task_id) != 32 or any(
        character not in "0123456789abcdef" for character in staged_task_id
    ):
        staged_task_id = uuid.uuid4().hex
        staged["task_id"] = staged_task_id
        _checkpoint(state, services)

    owned_ids = [
        str(task_id)
        for task_id in state.get("owned_pending_task_ids", [])
        if isinstance(task_id, str) and task_id
    ]
    current_tasks, remaining_ids, delete_reason = _delete_pending_ids(services, owned_ids)
    if state.get("owned_pending_task_ids") != remaining_ids:
        state["owned_pending_task_ids"] = remaining_ids
        _checkpoint(state, services)
    if delete_reason:
        return TickResult("publish_deferred", state, delete_reason)

    request_task_id = staged_task_id
    existing = next(
        (task for task in current_tasks if _task_id(task) == request_task_id),
        None,
    )
    if existing is None:
        existing = next(
            (
                task
                for task in current_tasks
                if _task_save_path(task) == TODO_SAVE_PATH
                and _task_file_url(task) == download_url
            ),
            None,
        )
    if existing is not None:
        if _task_save_path(existing) != TODO_SAVE_PATH:
            return TickResult("publish_deferred", state, "task_id_conflict")
        actual_task_id = _task_id(existing)
        if not actual_task_id:
            return TickResult("publish_deferred", state, "invalid_existing_task")
    else:
        try:
            response = services.create_device_task(
                request_task_id,
                download_url,
                TODO_SAVE_PATH,
                file_size,
            )
        except Exception:
            return TickResult("publish_deferred", state, "create_failed")
        response_task = response.get("task") if isinstance(response.get("task"), dict) else {}
        response_task_id = response.get("task_id") or response_task.get("task_id")
        if not response.get("success") or not response_task_id:
            return TickResult("publish_deferred", state, "invalid_create_response")
        actual_task_id = str(response_task_id)

    state["last_published_task_hash"] = task_hash
    state["active_task_id"] = actual_task_id
    state["owned_pending_task_ids"] = [actual_task_id]
    state["staged_publication"] = None
    state["pending_publish_hash"] = None
    state["pending_publish_since"] = None
    state["last_published_at"] = now.isoformat()
    _checkpoint(state, services)
    return TickResult("published", state)


def run_tick(
    initial_state: dict[str, Any],
    services: SyncServices,
    *,
    now: datetime,
    defer_new_publication: bool = False,
) -> TickResult:
    state = copy.deepcopy(initial_state)
    migration_changed = state.get("schema_version") != STATE_SCHEMA_VERSION
    state["schema_version"] = STATE_SCHEMA_VERSION
    state.setdefault("owned_pending_task_ids", [])
    now = _utc(now)
    quota_changed = _prepare_daily_quota(state, now)
    for legacy_key in ("active_task_status", "last_handled_task_id", "last_source_check_at"):
        if legacy_key in state:
            del state[legacy_key]
            migration_changed = True

    if int(state.get("dida_fetches_today") or 0) >= DIDA_DAILY_LIMIT:
        if migration_changed or quota_changed:
            _checkpoint(state, services)
        return TickResult("quota_deferred", state, "dida_daily_limit")
    state["dida_fetches_today"] = int(state.get("dida_fetches_today") or 0) + 1
    _checkpoint(state, services)
    tasks = services.fetch_tasks()
    task_hash = content_hash(tasks, now)
    staged = state.get("staged_publication")
    if isinstance(staged, dict) and staged.get("task_hash") != task_hash:
        staged_task_id = str(staged.get("task_id") or "")
        if task_hash == state.get("last_published_task_hash"):
            _current, remaining, delete_reason = _delete_pending_ids(
                services,
                [staged_task_id] if staged_task_id else [],
            )
            if delete_reason:
                return TickResult("publish_deferred", state, delete_reason)
            if remaining:
                return TickResult("publish_deferred", state, "delete_not_confirmed")
            state["staged_publication"] = None
            if staged_task_id in state["owned_pending_task_ids"]:
                state["owned_pending_task_ids"].remove(staged_task_id)
            _checkpoint(state, services)
            return TickResult("unchanged", state)

        if staged_task_id and staged_task_id not in state["owned_pending_task_ids"]:
            state["owned_pending_task_ids"].append(staged_task_id)
        state["staged_publication"] = None
        _checkpoint(state, services)
        staged = None

    if migration_changed or quota_changed:
        _checkpoint(state, services)

    if isinstance(staged, dict):
        return _publish_staged(state, services, now)

    if task_hash == state.get("last_published_task_hash"):
        if state.get("pending_publish_hash") or state.get("pending_publish_since"):
            state["pending_publish_hash"] = None
            state["pending_publish_since"] = None
            _checkpoint(state, services)
        return TickResult("unchanged", state)

    if state.get("pending_publish_hash") != task_hash:
        if not defer_new_publication:
            state["pending_publish_hash"] = None
            state["pending_publish_since"] = None
        else:
            state["pending_publish_hash"] = task_hash
            state["pending_publish_since"] = now.isoformat()
            _checkpoint(state, services)
            return TickResult("debounced", state, "publish_debounce")
    if state.get("pending_publish_hash") == task_hash:
        pending_since = _state_datetime(state.get("pending_publish_since"))
        if pending_since is None or now - pending_since < PUBLISH_DEBOUNCE:
            return TickResult("debounced", state, "publish_debounce")
    last_published_at = _state_datetime(state.get("last_published_at"))
    if last_published_at is not None and now - last_published_at < PUBLISH_MIN_INTERVAL:
        return TickResult("throttled", state, "publish_interval")
    if int(state.get("xteink_uploads_today") or 0) >= XTEINK_DAILY_UPLOAD_LIMIT:
        return TickResult("quota_deferred", state, "xteink_daily_upload_limit")

    xth_data = services.render_xth(tasks, now)
    if not isinstance(xth_data, bytes) or not xth_data:
        return TickResult("publish_deferred", state, "invalid_xth")
    state["xteink_uploads_today"] = int(state.get("xteink_uploads_today") or 0) + 1
    _checkpoint(state, services)
    try:
        download_url = services.upload_xth(xth_data, task_hash)
    except Exception:
        return TickResult("publish_deferred", state, "upload_failed")
    if not isinstance(download_url, str) or not download_url:
        return TickResult("publish_deferred", state, "invalid_upload_response")

    state["staged_publication"] = {
        "task_hash": task_hash,
        "task_id": uuid.uuid4().hex,
        "xth_sha256": hashlib.sha256(xth_data).hexdigest().upper(),
        "download_url": download_url,
        "file_size": len(xth_data),
    }
    _checkpoint(state, services)
    return _publish_staged(state, services, now)


def run_with_lease(
    store: LeaseStore,
    owner: str,
    now: datetime,
    work: Callable[[dict[str, Any], Callable[[dict[str, Any]], None]], TickResult],
) -> TickResult:
    state = store.acquire_lease(owner, _utc(now), LEASE_TTL)
    if state is None:
        return TickResult("skipped", {}, "lease_occupied")

    checkpoint = lambda current_state: store.save(copy.deepcopy(current_state), owner)
    try:
        return work(state, checkpoint)
    finally:
        store.release_lease(owner)
