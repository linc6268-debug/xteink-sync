from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


PRODUCTION_API_URL = "https://api-prod.xteink.cn"
APP_VERSION = "2.5.1"
DEFAULT_UPLOAD_PREFIX = "uploads/wallpapers/"
XTH_CONTENT_TYPE = "application/octet-stream"
MAX_DEVICE_TASKS_LIMIT = 500


class XteinkError(RuntimeError):
    """A sanitized Xteink API failure."""


def _decode_json(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise XteinkError("Xteink API 返回了无效 JSON") from error
    if not isinstance(value, dict):
        raise XteinkError("Xteink API 返回格式不是对象")
    return value


def _safe_api_message(data: bytes) -> str:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "未提供可解析的错误信息"
    if isinstance(value, dict):
        message = value.get("detail") or value.get("message") or value.get("error")
        if isinstance(message, str):
            return message[:200]
    return "请求被服务器拒绝"


class XteinkClient:
    def __init__(
        self,
        base_url: str = PRODUCTION_API_URL,
        access_token: str | None = None,
        refresh_token: str | None = None,
        timeout: int = 30,
        device_id: str | None = None,
        device_type: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.timeout = timeout
        self.device_id = device_id
        self.device_type = device_type

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_payload: dict[str, Any] | None = None,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        authenticated: bool = False,
        allow_refresh: bool = True,
    ) -> dict[str, Any]:
        request_headers = {
            "Accept": "application/json",
            "Accept-Language": "zh-CN",
            "Request-Source": "Android",
            "device_version": APP_VERSION,
            "User-Agent": "okhttp/4.12.0",
        }
        if self.device_type:
            request_headers["Device-Type"] = self.device_type
        if self.device_id:
            request_headers["Device-Id"] = self.device_id
        if headers:
            request_headers.update(headers)
        if json_payload is not None:
            data = json.dumps(json_payload, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json; charset=UTF-8"
        if authenticated:
            if not self.access_token:
                raise XteinkError("缺少 Xteink access token")
            request_headers["Authorization"] = f"Bearer {self.access_token}"

        request = Request(
            f"{self.base_url}/{path.lstrip('/')}",
            data=data,
            headers=request_headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return _decode_json(response.read())
        except HTTPError as error:
            try:
                body = error.read()
            finally:
                error.close()
            if authenticated and allow_refresh and error.code == 401 and self.refresh_token:
                self.refresh_access_token()
                return self._request(
                    method,
                    path,
                    json_payload=json_payload,
                    data=data,
                    headers=headers,
                    authenticated=True,
                    allow_refresh=False,
                )
            raise XteinkError(
                f"Xteink API 返回 HTTP {error.code}：{_safe_api_message(body)}"
            ) from error
        except URLError as error:
            raise XteinkError(f"无法连接 Xteink API：{error.reason}") from error

    def refresh_access_token(self) -> dict[str, Any]:
        if not self.refresh_token:
            raise XteinkError("缺少 Xteink refresh token，无法自动刷新")
        request = Request(
            f"{self.base_url}/auth/refresh",
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self.refresh_token}",
                "User-Agent": "okhttp/4.12.0",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = _decode_json(response.read())
        except HTTPError as error:
            error.close()
            raise XteinkError(f"Xteink Token 刷新失败：HTTP {error.code}") from error
        except URLError as error:
            raise XteinkError(f"无法连接 Xteink API：{error.reason}") from error

        access_token = result.get("access_token") or result.get("accessToken")
        if result.get("success") is False or not isinstance(access_token, str) or not access_token:
            raise XteinkError("Xteink Token 刷新响应无效")
        self.access_token = access_token
        replacement_refresh = result.get("refresh_token") or result.get("refreshToken")
        if isinstance(replacement_refresh, str) and replacement_refresh:
            self.refresh_token = replacement_refresh
        return result

    @staticmethod
    def _multipart(
        filename: str,
        file_data: bytes,
        fields: dict[str, str],
        content_type: str,
    ) -> tuple[bytes, str]:
        boundary = f"boundary-{uuid.uuid4().hex}"
        parts: list[bytes] = []
        for name, value in fields.items():
            parts.extend(
                [
                    f"--{boundary}".encode(),
                    f'Content-Disposition: form-data; name="{name}"'.encode(),
                    b"",
                    value.encode("utf-8"),
                ]
            )
        parts.extend(
            [
                f"--{boundary}".encode(),
                (
                    f'Content-Disposition: form-data; name="file"; '
                    f'filename="{filename}"'
                ).encode("utf-8"),
                f"Content-Type: {content_type}".encode(),
                b"",
                file_data,
                f"--{boundary}--".encode(),
                b"",
            ]
        )
        return b"\r\n".join(parts), boundary

    def _upload_to_oss(
        self,
        host: str,
        filename: str,
        file_data: bytes,
        content_type: str,
        fields: dict[str, str],
    ) -> None:
        data, boundary = self._multipart(filename, file_data, fields, content_type)
        request = Request(
            host,
            data=data,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "okhttp/4.12.0",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = response.read()
        except HTTPError as error:
            try:
                body = error.read()
            finally:
                error.close()
            raise XteinkError(
                f"Xteink OSS 上传失败：HTTP {error.code}，{_safe_api_message(body)}"
            ) from error
        except URLError as error:
            raise XteinkError(f"无法连接 Xteink OSS：{error.reason}") from error
        if b"<Error>" in body:
            raise XteinkError("Xteink OSS 返回错误响应")

    def upload_bytes(
        self,
        filename: str,
        file_data: bytes,
        prefix: str = DEFAULT_UPLOAD_PREFIX,
    ) -> dict[str, Any]:
        if not filename or PurePosixPath(filename).name != filename:
            raise XteinkError("上传文件名必须是不含路径的文件名")
        if not file_data:
            raise XteinkError("待上传文件不能为空")
        file_md5 = hashlib.md5(file_data).hexdigest()
        signature = self._request(
            "POST",
            "/api/v1/upload/signature",
            json_payload={
                "filename": filename,
                "content_type": XTH_CONTENT_TYPE,
                "file_md5": file_md5,
                "file_size": len(file_data),
                "prefix": prefix,
            },
            authenticated=True,
        )
        if signature.get("success") is False:
            raise XteinkError("XTH 上传签名申请失败")
        download_url = signature.get("download_url")
        if signature.get("instant_upload") is True:
            if not isinstance(download_url, str) or not download_url:
                raise XteinkError("XTH 秒传响应未包含有效 download_url")
            return {
                "success": True,
                "download_url": download_url,
                "filename": filename,
                "oss_key": signature.get("key"),
                "instant_upload": True,
            }

        required = {
            "key": signature.get("key"),
            "policy": signature.get("policy"),
            "OSSAccessKeyId": signature.get("access_key_id"),
            "signature": signature.get("signature"),
            "Content-Type": signature.get("content_type") or XTH_CONTENT_TYPE,
        }
        host = signature.get("host")
        if not isinstance(host, str) or not host:
            raise XteinkError("XTH 上传签名缺少 host")
        if any(not isinstance(value, str) or not value for value in required.values()):
            raise XteinkError("XTH 上传签名字段不完整")
        self._upload_to_oss(
            host,
            filename,
            file_data,
            str(required["Content-Type"]),
            {key: str(value) for key, value in required.items()},
        )
        callback = self._request(
            "POST",
            "/api/v1/upload/callback",
            json_payload={
                "oss_key": str(required["key"]),
                "filename": filename,
                "file_size": len(file_data),
                "file_md5": file_md5,
                "content_type": str(required["Content-Type"]),
            },
            authenticated=True,
        )
        callback_url = callback.get("download_url") or download_url
        if callback.get("success") is False or not isinstance(callback_url, str) or not callback_url:
            raise XteinkError("XTH 上传回调未返回有效 download_url")
        return {
            **callback,
            "success": True,
            "download_url": callback_url,
            "filename": filename,
            "oss_key": str(required["key"]),
            "instant_upload": False,
        }

    def upload_file(
        self,
        file_path: Path | str,
        prefix: str = DEFAULT_UPLOAD_PREFIX,
    ) -> dict[str, Any]:
        path = Path(file_path)
        if not path.is_file():
            raise XteinkError(f"待上传文件不存在：{path}")
        return self.upload_bytes(path.name, path.read_bytes(), prefix)

    def create_device_task(
        self,
        device_id: str,
        file_url: str,
        save_path: str,
        size: int,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        request_task_id = task_id or uuid.uuid4().hex
        filename = PurePosixPath(save_path).name
        self.device_id = device_id
        result = self._request(
            "POST",
            "/api/v1/device/tasks",
            json_payload={
                "task_id": request_task_id,
                "type": "wallpaper",
                "status": "succeeded",
                "result_url": file_url,
                "source_url": file_url,
                "save_path": save_path,
                "metadata": {
                    "filename": filename,
                    "format": "xth",
                    "file_size": size,
                    "localConversion": True,
                },
                "auto_push": True,
                "file_url": file_url,
                "device_id": device_id,
            },
            authenticated=True,
        )
        task = result.get("task")
        response_task_id = result.get("task_id")
        if isinstance(task, dict):
            response_task_id = response_task_id or task.get("task_id")
        if not result.get("success") or not isinstance(response_task_id, str) or not response_task_id:
            raise XteinkError("设备任务创建响应无效")
        return result

    def get_device_tasks(
        self,
        device_id: str,
        status: str = "all",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or limit < 1:
            raise XteinkError("设备任务读取 limit 必须是正整数")
        safe_limit = min(limit, MAX_DEVICE_TASKS_LIMIT)
        query = urlencode({"device_id": device_id, "status": status, "limit": safe_limit})
        result = self._request(
            "GET",
            f"/api/v1/device/tasks?{query}",
            authenticated=True,
        )
        tasks = result.get("tasks")
        if not result.get("success") or not isinstance(tasks, list):
            raise XteinkError("设备任务回读失败")
        return [item for item in tasks if isinstance(item, dict)]

    def batch_delete_device_tasks(self, task_ids: list[str]) -> dict[str, Any]:
        if not task_ids:
            raise XteinkError("待删除的 task_id 列表不能为空")
        if any(not isinstance(task_id, str) or not task_id.strip() for task_id in task_ids):
            raise XteinkError("task_id 必须是非空字符串")
        if len(set(task_ids)) != len(task_ids):
            raise XteinkError("待删除的 task_id 列表包含重复值")
        result = self._request(
            "POST",
            "/api/v1/device/tasks/batch-delete",
            json_payload={"task_ids": task_ids},
            authenticated=True,
        )
        failed_ids = result.get("failed_ids")
        if not result.get("success") or not isinstance(failed_ids, list):
            raise XteinkError("批量删除设备任务失败")
        return result
