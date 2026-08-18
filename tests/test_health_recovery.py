from datetime import datetime, timedelta, timezone

from whackamole.domain import Area, Completion, DecayModel, MaintenanceItem
from whackamole.services import HealthService, RecoveryPlanner


def test_weighted_health_and_recovery_order(repository) -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    repository.add_area(Area("kitchen", "Kitchen", 2))
    repository.add_area(Area("bath", "Bathroom", 1))
    repository.add_item(MaintenanceItem("sink", "kitchen", "Clean sink", DecayModel.LINEAR, timedelta(days=10), 3, 5))
    repository.add_item(MaintenanceItem("floor", "kitchen", "Clean floor", DecayModel.LINEAR, timedelta(days=10), 1, 20))
    repository.add_completion(Completion("sink", now - timedelta(days=5)))
    snapshot = HealthService(repository).snapshot(now)
    assert snapshot.maintenance_health == {"floor": 0, "sink": 50}
    assert snapshot.area_health == {"bath": 100, "kitchen": 37.5}
    assert snapshot.home_health == 58.33
    actions = RecoveryPlanner(repository).recommend(snapshot)
    assert [action.maintenance_item_id for action in actions] == ["sink", "floor"]
    assert actions[0].estimated_home_improvement == 25

