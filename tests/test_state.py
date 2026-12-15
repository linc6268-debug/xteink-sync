import unittest
from datetime import UTC, datetime, timedelta

from todo_sync.state import prepare_lease_state


NOW = datetime(2026, 8, 12, 2, 30, tzinfo=UTC)


class StateTests(unittest.TestCase):
    def test_new_state_starts_at_schema_v4(self):
        state = prepare_lease_state({}, "worker", NOW, timedelta(minutes=4))

        self.assertEqual(state["schema_version"], 4)
        self.assertEqual(state["lease_owner"], "worker")

    def test_acquiring_lease_upgrades_legacy_schema_to_v4(self):
        state = prepare_lease_state(
            {"schema_version": 1, "last_published_task_hash": "HASH"},
            "worker",
            NOW,
            timedelta(minutes=4),
        )

        self.assertEqual(state["schema_version"], 4)
        self.assertEqual(state["last_published_task_hash"], "HASH")

    def test_acquiring_lease_preserves_existing_publication_state(self):
        original = {
            "schema_version": 2,
            "last_published_task_hash": "HASH",
            "staged_publication": {"task_id": "abc"},
        }

        state = prepare_lease_state(original, "worker", NOW, timedelta(minutes=4))

        self.assertEqual(state["last_published_task_hash"], "HASH")
        self.assertEqual(state["staged_publication"], {"task_id": "abc"})
        self.assertEqual(original.get("lease_owner"), None)

    def test_unexpired_foreign_lease_is_busy(self):
        state = {
            "schema_version": 2,
            "lease_owner": "other",
            "lease_until": NOW + timedelta(minutes=1),
        }

        self.assertIsNone(prepare_lease_state(state, "worker", NOW, timedelta(minutes=4)))


if __name__ == "__main__":
    unittest.main()
