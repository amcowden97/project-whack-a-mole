from datetime import datetime, timedelta, timezone

from whackamole.domain import Area, Completion, DecayModel, MaintenanceItem


def test_sqlite_round_trip_and_latest_completion(repository) -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    repository.add_area(Area("pets", "Pets", 2))
    repository.add_item(MaintenanceItem("litter", "pets", "Clean litter", DecayModel.FIXED_SCHEDULE, timedelta(days=1), 3, 4))
    repository.add_completion(Completion("litter", now - timedelta(hours=2), "api", "done"))
    latest = repository.add_completion(Completion("litter", now, "manual"))
    assert repository.get_area("pets") == Area("pets", "Pets", 2)
    assert repository.get_item("litter").decay_model is DecayModel.FIXED_SCHEDULE
    assert latest.identifier is not None
    assert repository.latest_completions(now)["litter"] == latest

