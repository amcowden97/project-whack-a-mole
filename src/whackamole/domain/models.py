from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum


class DecayModel(StrEnum):
    LINEAR = "linear"
    FIXED_SCHEDULE = "fixed_schedule"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True, slots=True)
class Area:
    identifier: str
    display_name: str
    weight: float = 1.0

    def __post_init__(self) -> None:
        if not self.identifier.strip() or not self.display_name.strip():
            raise ValueError("identifier and display_name are required")
        if self.weight <= 0:
            raise ValueError("weight must be greater than zero")


@dataclass(frozen=True, slots=True)
class MaintenanceItem:
    identifier: str
    area_id: str
    display_name: str
    decay_model: DecayModel
    expected_interval: timedelta
    weight: float = 1.0
    estimated_completion_minutes: float = 1.0

    def __post_init__(self) -> None:
        if not self.identifier.strip() or not self.area_id.strip() or not self.display_name.strip():
            raise ValueError("identifier, area_id, and display_name are required")
        if self.expected_interval.total_seconds() <= 0:
            raise ValueError("expected_interval must be greater than zero")
        if self.weight <= 0 or self.estimated_completion_minutes <= 0:
            raise ValueError("weight and estimated_completion_minutes must be greater than zero")


@dataclass(frozen=True, slots=True)
class Completion:
    maintenance_item_id: str
    completed_at: datetime
    method: str | None = None
    notes: str | None = None
    identifier: int | None = None

    def __post_init__(self) -> None:
        if self.completed_at.tzinfo is None:
            raise ValueError("completed_at must include timezone information")

