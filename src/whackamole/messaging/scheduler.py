from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from whackamole.domain import ConsentStatus, MessagingPreferences
from whackamole.messaging.coach import CoachService
from whackamole.repositories import Repository


def in_quiet_hours(value: time, start: time | None, end: time | None) -> bool:
    if start is None or end is None:
        return False
    if start <= end:
        return start <= value < end
    return value >= start or value < end


class NotificationScheduler:
    def __init__(self, repository: Repository, coach: CoachService, tolerance_minutes: int = 5) -> None:
        self.repository = repository
        self.coach = coach
        self.tolerance_minutes = tolerance_minutes

    def _due(self, preferences: MessagingPreferences, kind: str, now: datetime) -> bool:
        local = now.astimezone(ZoneInfo(preferences.timezone))
        desired = preferences.morning_time if kind == "morning" else preferences.evening_time
        elapsed = (local.hour * 60 + local.minute) - (desired.hour * 60 + desired.minute)
        return (
            0 <= elapsed < self.tolerance_minutes
            and not in_quiet_hours(local.time().replace(tzinfo=None), preferences.quiet_hours_start, preferences.quiet_hours_end)
            and not self.repository.has_outbound_kind_on_local_date(
                preferences.phone_number, kind, local.date().isoformat(), preferences.timezone
            )
        )

    def run_pending(self, now: datetime | None = None) -> list[str]:
        now = now or datetime.now(timezone.utc)
        sent: list[str] = []
        for preferences in self.repository.list_preferences():
            if self.repository.consent_summary(preferences.phone_number).status is not ConsentStatus.ACTIVE:
                continue
            if preferences.morning_enabled and self._due(preferences, "morning", now):
                self.coach.send_morning(preferences.phone_number, now, preferences.daily_minutes)
                sent.append(f"{preferences.phone_number}:morning")
            if preferences.evening_enabled and self._due(preferences, "evening", now):
                self.coach.send_evening(preferences.phone_number, now)
                sent.append(f"{preferences.phone_number}:evening")
        return sent
