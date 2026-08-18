from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field

from whackamole.domain import DecayModel, DayPeriod, FeedbackType, HouseholdType, SignalType


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AreaInput(StrictModel):
    identifier: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    weight: float = Field(default=1, gt=0)


class ItemInput(StrictModel):
    identifier: str = Field(min_length=1)
    area_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    decay_model: DecayModel
    expected_interval_hours: float = Field(gt=0)
    weight: float = Field(default=1, gt=0)
    estimated_completion_minutes: float = Field(default=1, gt=0)


class CompletionInput(StrictModel):
    completed_at: datetime | None = None
    method: str | None = None
    notes: str | None = None


class PreferencesInput(StrictModel):
    channel: str = "sms"
    morning_enabled: bool = True
    evening_enabled: bool = False
    morning_time: time = time(8, 0)
    evening_time: time = time(19, 0)
    timezone: str = "UTC"
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None
    daily_minutes: int = Field(default=15, ge=1, le=240)


class UserProfileInput(StrictModel):
    preferred_cleaning_days: tuple[int, ...] = (5, 6)
    typical_available_minutes: int = Field(default=15, ge=1, le=480)
    day_period: DayPeriod = DayPeriod.FLEXIBLE
    notification_windows: tuple[tuple[time, time], ...] = ((time(8), time(9)),)
    cleanliness_target: int = Field(default=80, ge=0, le=100)
    household_type: HouseholdType = HouseholdType.INDIVIDUAL
    timezone: str = "UTC"


class BehaviorSignalInput(StrictModel):
    signal_type: SignalType
    occurred_at: datetime | None = None
    maintenance_item_id: str | None = None
    duration_minutes: float | None = Field(default=None, gt=0)


class FeedbackInput(StrictModel):
    feedback: FeedbackType
    occurred_at: datetime | None = None


class InferenceDecisionInput(StrictModel):
    confirmed: bool
