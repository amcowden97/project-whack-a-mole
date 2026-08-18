from datetime import datetime, timedelta, timezone

from whackamole.domain import DecayModel, MaintenanceItem
from whackamole.services.decay import calculate_health


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def item(model: DecayModel) -> MaintenanceItem:
    return MaintenanceItem("vacuum", "living", "Vacuum", model, timedelta(days=10))


def test_linear_decay_and_bounds() -> None:
    assert calculate_health(item(DecayModel.LINEAR), NOW - timedelta(days=5), NOW) == 50
    assert calculate_health(item(DecayModel.LINEAR), NOW - timedelta(days=20), NOW) == 0
    assert calculate_health(item(DecayModel.LINEAR), NOW + timedelta(days=1), NOW) == 100
    assert calculate_health(item(DecayModel.LINEAR), None, NOW) == 0


def test_fixed_schedule_decay() -> None:
    assert calculate_health(item(DecayModel.FIXED_SCHEDULE), NOW - timedelta(days=9), NOW) == 100
    assert calculate_health(item(DecayModel.FIXED_SCHEDULE), NOW - timedelta(days=10), NOW) == 0

