import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from todo_sync.xteink import XteinkClient, XteinkError


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class XteinkTests(unittest.TestCase):
    @patch("todo_sync.xteink.urlopen")
    def test_upload_uses_signature_oss_and_callback(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(
                {
                    "success": True,
                    "key": "uploads/wallpapers/todo.xth",
                    "policy": "policy",
                    "access_key_id": "key",
                    "signature": "signature",
                    "content_type": "application/octet-stream",
                    "host": "https://oss.example.test",
                    "download_url": "https://cdn.example.test/todo.xth",
                    "instant_upload": False,
                }
            ),
            FakeResponse({}),
            FakeResponse({"success": True, "download_url": "https://cdn.example.test/todo.xth"}),
        ]
        client = XteinkClient(access_token="access")
        with tempfile.TemporaryDirectory() as temporary_dir:
            path = Path(temporary_dir) / "ToDo-List.xth"
            path.write_bytes(b"XTH\0payload")
            result = client.upload_file(path)

        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(
            urlopen.call_args_list[0].args[0].full_url,
            "https://api-prod.xteink.cn/api/v1/upload/signature",
        )
        self.assertIn(b'filename="ToDo-List.xth"', urlopen.call_args_list[1].args[0].data)
        self.assertEqual(result["download_url"], "https://cdn.example.test/todo.xth")

    @patch("todo_sync.xteink.urlopen")
    def test_create_uses_fixed_file_contract(self, urlopen):
        urlopen.return_value = FakeResponse({"success": True, "task_id": "task-1"})
        client = XteinkClient(access_token="access")

        client.create_device_task(
            device_id="device-1",
            file_url="https://cdn.example.test/todo.xth",
            save_path="/Pushed Images/ToDo-List.xth",
            size=104566,
            task_id="task-1",
        )

        payload = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["task_id"], "task-1")
        self.assertEqual(payload["save_path"], "/Pushed Images/ToDo-List.xth")
        self.assertEqual(payload["metadata"]["filename"], "ToDo-List.xth")
        self.assertEqual(payload["metadata"]["file_size"], 104566)

    @patch("todo_sync.xteink.urlopen")
    def test_lists_and_deletes_exact_task_ids(self, urlopen):
        urlopen.side_effect = [
            FakeResponse({"success": True, "tasks": [{"task_id": "owned", "status": "pending"}]}),
            FakeResponse({"success": True, "deleted_count": 1, "failed_ids": []}),
        ]
        client = XteinkClient(access_token="access", device_id="device-1")

        tasks = client.get_device_tasks("device-1", status="all", limit=1000)
        result = client.batch_delete_device_tasks(["owned"])

        self.assertEqual(tasks[0]["task_id"], "owned")
        self.assertEqual(result["deleted_count"], 1)
        self.assertEqual(json.loads(urlopen.call_args.args[0].data), {"task_ids": ["owned"]})

    @patch("todo_sync.xteink.urlopen")
    def test_task_list_limit_is_clamped_to_verified_api_maximum(self, urlopen):
        urlopen.return_value = FakeResponse({"success": True, "tasks": []})
        client = XteinkClient(access_token="access", device_id="device-1")

        client.get_device_tasks("device-1", status="all", limit=1000)

        request = urlopen.call_args.args[0]
        self.assertIn("limit=500", request.full_url)
        self.assertNotIn("limit=1000", request.full_url)

    def test_delete_rejects_empty_and_duplicate_ids(self):
        client = XteinkClient(access_token="access")
        with self.assertRaisesRegex(XteinkError, "不能为空"):
            client.batch_delete_device_tasks([])
        with self.assertRaisesRegex(XteinkError, "重复"):
            client.batch_delete_device_tasks(["same", "same"])

    @patch("todo_sync.xteink.urlopen")
    def test_authenticated_request_refreshes_only_once(self, urlopen):
        def unauthorized():
            return HTTPError(
                "https://api-prod.xteink.cn/api/v1/device/tasks",
                401,
                "Unauthorized",
                {},
                BytesIO(b'{"detail":"expired"}'),
            )

        urlopen.side_effect = [
            unauthorized(),
            FakeResponse({"access_token": "new-access"}),
            unauthorized(),
        ]
        client = XteinkClient(access_token="old", refresh_token="refresh")

        with self.assertRaisesRegex(XteinkError, "HTTP 401"):
            client.get_device_tasks("device-1")

        self.assertEqual(urlopen.call_count, 3)


if __name__ == "__main__":
    unittest.main()
