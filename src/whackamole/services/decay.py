from datetime import datetime

from whackamole.domain import DecayModel, MaintenanceItem


def calculate_health(item: MaintenanceItem, last_completed_at: datetime | None, at: datetime) -> float:
    if at.tzinfo is None:
        raise ValueError("at must include timezone information")
    if last_completed_at is None:
        return 0.0
    elapsed = max(0.0, (at - last_completed_at).total_seconds())
    interval = item.expected_interval.total_seconds()
    if item.decay_model is DecayModel.LINEAR:
        return round(max(0.0, min(100.0, 100.0 * (1.0 - elapsed / interval))), 2)
    if item.decay_model is DecayModel.FIXED_SCHEDULE:
        return 100.0 if elapsed < interval else 0.0
    raise ValueError(f"unsupported decay model: {item.decay_model}")

