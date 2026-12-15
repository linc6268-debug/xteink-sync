from __future__ import annotations

import copy
from datetime import datetime, timedelta
from typing import Any, Callable

from .sync import STATE_SCHEMA_VERSION


def prepare_lease_state(
    current: dict[str, Any],
    owner: str,
    now: datetime,
    ttl: timedelta,
) -> dict[str, Any] | None:
    state = copy.deepcopy(current)
    lease_owner = state.get("lease_owner")
    lease_until = state.get("lease_until")
    if (
        lease_owner
        and lease_owner != owner
        and isinstance(lease_until, datetime)
        and lease_until > now
    ):
        return None
    state["schema_version"] = STATE_SCHEMA_VERSION
    state["lease_owner"] = owner
    state["lease_until"] = now + ttl
    return state


class FirestoreStateStore:
    def __init__(
        self,
        client: Any,
        collection: str,
        document: str,
        transactional: Callable[[Callable[..., Any]], Callable[..., Any]],
    ) -> None:
        self.client = client
        self.reference = client.collection(collection).document(document)
        self.transactional = transactional

    def acquire_lease(
        self,
        owner: str,
        now: datetime,
        ttl: timedelta,
    ) -> dict[str, Any] | None:
        transaction = self.client.transaction()

        @self.transactional
        def acquire(current_transaction):
            snapshot = self.reference.get(transaction=current_transaction)
            current = snapshot.to_dict() if snapshot.exists else {}
            state = prepare_lease_state(
                current if isinstance(current, dict) else {},
                owner,
                now,
                ttl,
            )
            if state is None:
                return None
            current_transaction.set(self.reference, state)
            return copy.deepcopy(state)

        return acquire(transaction)

    def save(self, state: dict[str, Any], owner: str) -> None:
        transaction = self.client.transaction()

        @self.transactional
        def save_owned(current_transaction):
            snapshot = self.reference.get(transaction=current_transaction)
            current = snapshot.to_dict() if snapshot.exists else {}
            if not isinstance(current, dict) or current.get("lease_owner") != owner:
                raise RuntimeError("同步租约已丢失，拒绝覆盖状态")
            candidate = copy.deepcopy(state)
            candidate["lease_owner"] = owner
            candidate["lease_until"] = current.get("lease_until")
            current_transaction.set(self.reference, candidate)

        save_owned(transaction)

    def release_lease(self, owner: str) -> None:
        transaction = self.client.transaction()

        @self.transactional
        def release_owned(current_transaction):
            snapshot = self.reference.get(transaction=current_transaction)
            current = snapshot.to_dict() if snapshot.exists else {}
            if isinstance(current, dict) and current.get("lease_owner") == owner:
                current_transaction.update(
                    self.reference,
                    {"lease_owner": None, "lease_until": None},
                )

        release_owned(transaction)
