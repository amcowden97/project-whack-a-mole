from datetime import datetime, timedelta, timezone

import pytest

from whackamole.coaching import (
    ChainedProvider, CoachingContext, CoachingService, GroundingError, UnavailableProvider,
)
from whackamole.domain import Area, Completion, DecayModel, MaintenanceItem


NOW = datetime(2026, 8, 17, 8, tzinfo=timezone.utc)


def seed(repository) -> None:
    repository.add_area(Area("kitchen", "Kitchen", 2))
    repository.add_area(Area("living", "Living room"))
    repository.add_item(MaintenanceItem("sink", "kitchen", "Clean sink", DecayModel.LINEAR, timedelta(days=2), 1, 10))
    repository.add_item(MaintenanceItem("dishes", "kitchen", "Run dishwasher", DecayModel.LINEAR, timedelta(days=1), 1, 5))
    repository.add_item(MaintenanceItem("vacuum", "living", "Vacuum living room", DecayModel.LINEAR, timedelta(days=7), 1, 15))


def test_daily_briefing_is_structured_explainable_and_grounded(repository) -> None:
    seed(repository)
    briefing = CoachingService(repository).daily_briefing(CoachingContext(NOW, daily_minutes=15))
    assert briefing.home_health == 0
    assert briefing.status == "Needs attention"
    assert briefing.estimated_effort_minutes <= 15
    assert briefing.actions
    assert all(action.maintenance_item_id in {"sink", "dishes", "vacuum"} for action in briefing.actions)
    assert all("Home Health" in action.reason and "minutes" in action.reason for action in briefing.actions)


def test_provider_failure_falls_back_to_rules(repository) -> None:
    seed(repository)
    briefing = CoachingService(repository, ChainedProvider(UnavailableProvider())).daily_briefing(CoachingContext(NOW))
    assert briefing.provider == "rules"
    assert briefing.summary


def test_weekly_report_uses_only_recorded_completions(repository) -> None:
    seed(repository)
    repository.add_completion(Completion("sink", NOW - timedelta(days=2), "test"))
    report = CoachingService(repository).weekly_report(CoachingContext(NOW, daily_minutes=30))
    assert report.completed_count == 1
    assert report.estimated_minutes_completed == 10
    assert report.attention_area_id in {"kitchen", "living"}
    assert all(action.maintenance_item_id != "imaginary" for action in report.suggested_focus)


def test_habit_profile_is_transparent_and_gradual(repository) -> None:
    seed(repository)
    service = CoachingService(repository)
    assert service.habit_profile().evidence_count == 0
    repository.add_completion(Completion("dishes", NOW - timedelta(days=2), "test"))
    repository.add_completion(Completion("dishes", NOW - timedelta(days=1), "test"))
    profile = service.habit_profile(at=NOW)
    assert profile.frequent_item_ids[0] == "dishes"
    assert profile.preferred_task_minutes == 5
    assert "2 recorded completions" in profile.explanation


def test_nlu_handles_duration_room_scope_and_uncertainty(repository) -> None:
    seed(repository)
    service = CoachingService(repository)
    assert service.understand_completion("Spent an hour cleaning the sink").item_ids == ("sink",)
    assert service.understand_completion("Spent an hour cleaning the sink").duration_minutes == 60
    scoped = service.understand_completion("The kitchen is finally all done")
    assert set(scoped.item_ids) == {"sink", "dishes"}
    unknown = service.understand_completion("Tidied things up")
    assert unknown.item_ids == () and unknown.follow_up


def test_forecasts_come_from_decay_and_explain_assumption(repository) -> None:
    seed(repository)
    repository.add_completion(Completion("vacuum", NOW, "test"))
    forecasts = CoachingService(repository).forecasts(NOW, 3)
    living = next(item for item in forecasts if item.area_id == "living")
    assert living.current_health == 100
    assert living.forecast_health < 100
    assert "if no completion is recorded" in living.explanation
    assert living.recommended_day == "Saturday"


def test_prompt_library_and_grounding_guard(repository) -> None:
    seed(repository)
    service = CoachingService(repository)
    assert "version: 1" in service.prompt("daily_briefing")
    with pytest.raises(GroundingError):
        service.validate_item_ids(("invented-task",))


def test_coach_api_endpoints(client, repository) -> None:
    seed(repository)
    response = client.get("/coach/daily-briefing", params={"at": NOW.isoformat(), "minutes": 15})
    assert response.status_code == 200
    assert response.json()["actions"]
    assert client.get("/coach/weekly-report", params={"at": NOW.isoformat()}).status_code == 200
    assert client.get("/coach/forecast", params={"at": NOW.isoformat()}).status_code == 200
    understood = client.post("/coach/understand-completion", params={"body": "Kitchen is all done"})
    assert set(understood.json()["item_ids"]) == {"sink", "dishes"}
