from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_BASE_URL = "https://api.dida365.com/open/v1"


class DidaError(RuntimeError):
    """A sanitized Dida365 API failure."""


def _decode_json_response(response: Any) -> Any:
    charset = response.headers.get_content_charset() or "utf-8"
    body = response.read().decode(charset)
    return json.loads(body) if body else None


def _safe_urlopen(request: Request, timeout: float = 30.0) -> Any:
    try:
        return urlopen(request, timeout=timeout)
    except HTTPError as error:
        error.close()
        raise DidaError(f"Dida365 returned HTTP {error.code}") from None
    except URLError as error:
        raise DidaError(f"Could not reach Dida365: {error.reason}") from None


def api_post_json(access_token: str, path: str, payload: dict[str, Any]) -> Any:
    request = Request(
        f"{API_BASE_URL}/{path.lstrip('/')}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with _safe_urlopen(request) as response:
        return _decode_json_response(response)


def select_open_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    open_tasks = [task for task in tasks if task.get("status", 0) != 2]
    return sorted(
        open_tasks,
        key=lambda task: (
            -int(task.get("priority") or 0),
            int(task.get("sortOrder") or 0),
            str(task.get("title") or ""),
        ),
    )


def fetch_open_tasks(access_token: str) -> list[dict[str, Any]]:
    filtered_tasks = api_post_json(access_token, "task/filter", {"status": [0]})
    if not isinstance(filtered_tasks, list):
        raise DidaError("Task filter response was not a list")
    return select_open_tasks(
        [dict(task) for task in filtered_tasks if isinstance(task, dict)]
    )
