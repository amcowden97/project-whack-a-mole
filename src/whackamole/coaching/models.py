from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class HabitProfile:
    preferred_task_minutes: float | None = None
    frequent_item_ids: tuple[str, ...] = ()
    postponed_item_ids: tuple[str, ...] = ()
    typical_completion_hour: int | None = None
    preferred_order: tuple[str, ...] = ()
    evidence_count: int = 0
    explanation: str = "Not enough history to personalize yet."


@dataclass(frozen=True, slots=True)
class GroundedAction:
    maintenance_item_id: str
    display_name: str
    area_id: str
    estimated_minutes: float
    estimated_home_improvement: float
    reason: str


@dataclass(frozen=True, slots=True)
class Forecast:
    area_id: str
    area_name: str
    current_health: float
    forecast_health: float
    horizon_days: int
    explanation: str
    recommended_day: str


@dataclass(frozen=True, slots=True)
class DailyBriefing:
    generated_at: datetime
    home_health: float
    status: str
    actions: tuple[GroundedAction, ...]
    estimated_effort_minutes: float
    positive_observations: tuple[str, ...]
    summary: str
    provider: str = "rules"


@dataclass(frozen=True, slots=True)
class WeeklyReport:
    generated_at: datetime
    current_home_health: float
    starting_home_health: float
    health_change: float
    most_improved_area_id: str | None
    attention_area_id: str | None
    completed_count: int
    estimated_minutes_completed: float
    recovery_progress: float
    suggested_focus: tuple[GroundedAction, ...]
    summary: str
    provider: str = "rules"


@dataclass(frozen=True, slots=True)
class NLUResult:
    item_ids: tuple[str, ...] = ()
    confidence: float = 0.0
    follow_up: str | None = None
    duration_minutes: float | None = None
    scope: str | None = None


@dataclass(frozen=True, slots=True)
class CoachingContext:
    now: datetime
    phone_number: str | None = None
    timezone: str = "UTC"
    daily_minutes: int = 15
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    extensions: dict[str, object] = field(default_factory=dict)
