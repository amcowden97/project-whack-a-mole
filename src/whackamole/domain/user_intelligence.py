from dataclasses import dataclass, field
from datetime import datetime, time
from enum import StrEnum


class DayPeriod(StrEnum):
    MORNING = "morning"
    EVENING = "evening"
    FLEXIBLE = "flexible"


class HouseholdType(StrEnum):
    INDIVIDUAL = "individual"
    COUPLE = "couple"
    FAMILY = "family"


class FeedbackType(StrEnum):
    HELPFUL = "helpful"
    NOT_HELPFUL = "not_helpful"
    ALREADY_DONE = "already_done"
    NOT_TODAY = "not_today"


class SignalType(StrEnum):
    COMPLETED = "completed"
    DEFERRED = "deferred"
    RECOVERY_ACCEPTED = "recovery_accepted"


class InferenceStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class UserProfile:
    preferred_cleaning_days: tuple[int, ...] = (5, 6)
    typical_available_minutes: int = 15
    day_period: DayPeriod = DayPeriod.FLEXIBLE
    notification_windows: tuple[tuple[time, time], ...] = ((time(8), time(9)),)
    cleanliness_target: int = 80
    household_type: HouseholdType = HouseholdType.INDIVIDUAL
    timezone: str = "UTC"
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.preferred_cleaning_days or any(day not in range(7) for day in self.preferred_cleaning_days):
            raise ValueError("preferred_cleaning_days must contain weekdays from 0 through 6")
        if not 1 <= self.typical_available_minutes <= 480:
            raise ValueError("typical_available_minutes must be between 1 and 480")
        if not 0 <= self.cleanliness_target <= 100:
            raise ValueError("cleanliness_target must be between 0 and 100")
        if any(start >= end for start, end in self.notification_windows):
            raise ValueError("notification window start must be before end")


@dataclass(frozen=True, slots=True)
class BehaviorSignal:
    signal_type: SignalType
    occurred_at: datetime
    maintenance_item_id: str | None = None
    duration_minutes: float | None = None
    identifier: int | None = None

    def __post_init__(self) -> None:
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must include timezone information")
        if self.duration_minutes is not None and self.duration_minutes <= 0:
            raise ValueError("duration_minutes must be greater than zero")


@dataclass(frozen=True, slots=True)
class RecommendationFeedback:
    maintenance_item_id: str
    feedback: FeedbackType
    occurred_at: datetime
    identifier: int | None = None

    def __post_init__(self) -> None:
        if not self.maintenance_item_id.strip():
            raise ValueError("maintenance_item_id is required")
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must include timezone information")


@dataclass(frozen=True, slots=True)
class InferredPreference:
    key: str
    value: str
    evidence_count: int
    explanation: str
    status: InferenceStatus = InferenceStatus.PENDING
    identifier: int | None = None

    def __post_init__(self) -> None:
        if not self.key.strip() or not self.value.strip() or self.evidence_count < 1:
            raise ValueError("inferences require a key, value, and positive evidence count")


@dataclass(frozen=True, slots=True)
class HabitInsights:
    easy_areas: tuple[str, ...] = field(default_factory=tuple)
    declining_areas: tuple[str, ...] = field(default_factory=tuple)
    average_weekly_minutes: float = 0
    average_recovery_days: float | None = None
    summary: tuple[str, ...] = field(default_factory=tuple)
