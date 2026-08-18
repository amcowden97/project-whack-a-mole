from datetime import datetime, timedelta, timezone

from whackamole.domain import (
    Area, BehaviorSignal, DayPeriod, DecayModel, FeedbackType, HouseholdType,
    MaintenanceItem, RecommendationFeedback, SignalType, UserProfile,
)
from whackamole.services import HealthService, RecoveryPlanner, UserIntelligenceService


def seed(repository) -> None:
    repository.add_area(Area("kitchen", "Kitchen"))
    repository.add_item(MaintenanceItem("quick", "kitchen", "Quick tidy", DecayModel.LINEAR,
                                        timedelta(days=1), 1, 5))
    repository.add_item(MaintenanceItem("deep", "kitchen", "Deep clean", DecayModel.LINEAR,
                                        timedelta(days=1), 1, 30))


def test_preference_storage_defaults_and_update(repository) -> None:
    assert repository.get_user_profile().typical_available_minutes == 15
    profile = UserProfile((1, 3), 25, DayPeriod.EVENING, cleanliness_target=90,
                          household_type=HouseholdType.FAMILY, timezone="America/Los_Angeles")
    saved = repository.save_user_profile(profile)
    assert saved.updated_at is not None
    assert repository.get_user_profile().preferred_cleaning_days == (1, 3)
    assert repository.get_user_profile().household_type == HouseholdType.FAMILY


def test_behavior_aggregation_and_gradual_inference(repository) -> None:
    seed(repository)
    service = UserIntelligenceService(repository)
    saturday = datetime(2026, 8, 1, 10, tzinfo=timezone.utc)
    for offset in range(3):
        repository.add_behavior_signal(BehaviorSignal(SignalType.COMPLETED, saturday + timedelta(days=7 * offset), "quick", 6))
    assert service.refresh_inferences() == []
    repository.add_behavior_signal(BehaviorSignal(SignalType.COMPLETED, saturday + timedelta(days=21), "quick", 8))
    inferred = service.refresh_inferences()
    assert {value.key for value in inferred} == {"session_pattern", "favorite_activity"}
    assert all(value.status.value == "pending" for value in inferred)
    summary = service.aggregate()
    assert summary["typical_completion_minutes"] == 6.5
    assert summary["completions_by_weekday"] == {5: 4}


def test_recommendations_adapt_and_explain(repository) -> None:
    seed(repository)
    now = datetime(2026, 8, 3, tzinfo=timezone.utc)
    repository.save_user_profile(UserProfile((5, 6), 10))
    repository.add_recommendation_feedback(RecommendationFeedback("quick", FeedbackType.NOT_HELPFUL, now))
    snapshot = HealthService(repository).snapshot(now)
    actions = RecoveryPlanner(repository).recommend(snapshot, at=now)
    quick = next(action for action in actions if action.maintenance_item_id == "quick")
    assert "fits your usual available time" in quick.personalization_reason
    assert "lowered after recent feedback" in quick.personalization_reason


def test_feedback_processing_and_privacy_controls(client) -> None:
    client.post("/areas", json={"identifier": "kitchen", "display_name": "Kitchen"})
    client.post("/maintenance-items", json={"identifier": "quick", "area_id": "kitchen",
        "display_name": "Quick tidy", "decay_model": "linear", "expected_interval_hours": 24,
        "estimated_completion_minutes": 5})
    response = client.post("/recommendations/quick/feedback", json={"feedback": "not_today"})
    assert response.status_code == 201
    exported = client.get("/user/data-export").json()
    assert exported["feedback"][0]["feedback"] == "not_today"
    assert exported["behavior_signals"][0]["signal_type"] == "deferred"
    assert client.delete("/user/data").status_code == 204
    cleared = client.get("/user/data-export").json()
    assert cleared["feedback"] == []
    assert cleared["behavior_signals"] == []


def test_completion_automatically_records_anonymous_signal(client) -> None:
    client.post("/areas", json={"identifier": "kitchen", "display_name": "Kitchen"})
    client.post("/maintenance-items", json={"identifier": "quick", "area_id": "kitchen",
        "display_name": "Quick tidy", "decay_model": "linear", "expected_interval_hours": 24,
        "estimated_completion_minutes": 5})
    client.post("/maintenance-items/quick/completions", json={"completed_at": "2026-08-01T10:00:00Z"})
    summary = client.get("/user/behavior/summary").json()
    assert summary["signal_count"] == 1
    assert summary["preferred_task_minutes"] == 5
