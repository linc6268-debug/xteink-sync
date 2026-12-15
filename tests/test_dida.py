import unittest
from unittest.mock import patch

from todo_sync.dida import DidaError, fetch_open_tasks, select_open_tasks


class DidaTests(unittest.TestCase):
    def test_selects_open_tasks_in_stable_display_order(self):
        tasks = [
            {"id": "done", "status": 2, "priority": 5},
            {"id": "normal", "status": 0, "priority": 0, "sortOrder": 10, "title": "N"},
            {"id": "high", "status": 0, "priority": 5, "sortOrder": 20, "title": "H"},
        ]

        self.assertEqual([task["id"] for task in select_open_tasks(tasks)], ["high", "normal"])

    @patch("todo_sync.dida.api_post_json")
    def test_cloud_poll_uses_one_filter_request(self, api_post_json):
        api_post_json.return_value = [{"id": "1", "title": "A", "status": 0}]

        tasks = fetch_open_tasks("token")

        api_post_json.assert_called_once_with("token", "task/filter", {"status": [0]})
        self.assertEqual(tasks[0]["id"], "1")

    @patch("todo_sync.dida.api_post_json", return_value={"bad": "shape"})
    def test_rejects_non_list_filter_response(self, _api_post_json):
        with self.assertRaises(DidaError):
            fetch_open_tasks("token")


if __name__ == "__main__":
    unittest.main()
