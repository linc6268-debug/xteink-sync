from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


DELAY_SECONDS = 30


@dataclass(frozen=True)
class DelayedTickSpec:
    task_id: str
    scheduled_at: datetime


def delayed_tick_spec(now: datetime) -> DelayedTickSpec:
    utc_now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    scheduled_at = utc_now.replace(microsecond=0) + timedelta(seconds=DELAY_SECONDS)
    return DelayedTickSpec(
        task_id=f"todo-half-minute-{scheduled_at.strftime('%Y%m%d%H%M%S')}",
        scheduled_at=scheduled_at,
    )
