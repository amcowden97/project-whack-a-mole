from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from whackamole.domain import (
    FeedbackType, HabitInsights, InferredPreference, SignalType,
)
from whackamole.repositories import Repository
from whackamole.services.health import HealthSnapshot


class UserIntelligenceService:
    """Builds explainable, local-only observations; inferred values require confirmation."""

    MIN_EVIDENCE = 4

    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    def aggregate(self) -> dict:
        signals = self.repository.list_behavior_signals()
        completed = [s for s in signals if s.signal_type == SignalType.COMPLETED]
        deferred = [s for s in signals if s.signal_type == SignalType.DEFERRED]
        durations = [s.duration_minutes for s in completed if s.duration_minutes is not None]
        return {
            "signal_count": len(signals),
            "typical_completion_minutes": round(sum(durations) / len(durations), 1) if durations else None,
            "frequently_completed": Counter(s.maintenance_item_id for s in completed if s.maintenance_item_id).most_common(),
            "commonly_deferred": Counter(s.maintenance_item_id for s in deferred if s.maintenance_item_id).most_common(),
            "preferred_task_minutes": round(sum(durations) / len(durations), 1) if durations else None,
            "completions_by_weekday": dict(sorted(Counter(s.occurred_at.weekday() for s in completed).items())),
        }

    def refresh_inferences(self) -> list[InferredPreference]:
        completed = [s for s in self.repository.list_behavior_signals() if s.signal_type == SignalType.COMPLETED]
        candidates: list[InferredPreference] = []
        if len(completed) >= self.MIN_EVIDENCE:
            weekdays = Counter(s.occurred_at.weekday() for s in completed)
            weekend = sum(weekdays[d] for d in (5, 6))
            pattern = "weekend_resets" if weekend / len(completed) >= .6 else "short_daily_sessions"
            candidates.append(InferredPreference("session_pattern", pattern, len(completed),
                f"Based on {len(completed)} completed tasks; {weekend} were completed on weekends."))
            favorites = Counter(s.maintenance_item_id for s in completed if s.maintenance_item_id).most_common(1)
            if favorites:
                item, count = favorites[0]
                if count >= self.MIN_EVIDENCE:
                    candidates.append(InferredPreference("favorite_activity", item, count,
                        f"This activity was completed {count} times."))
        feedback = self.repository.list_recommendation_feedback()
        for item, count in Counter(f.maintenance_item_id for f in feedback if f.feedback in {FeedbackType.NOT_HELPFUL, FeedbackType.NOT_TODAY}).items():
            if count >= self.MIN_EVIDENCE:
                candidates.append(InferredPreference("frequently_ignored", item, count,
                    f"This recommendation was declined or deferred {count} times."))
        accepted = [s for s in self.repository.list_behavior_signals() if s.signal_type == SignalType.RECOVERY_ACCEPTED]
        if len(accepted) >= self.MIN_EVIDENCE:
            candidates.append(InferredPreference("accepts_recovery_plans", "true", len(accepted),
                f"Recovery plans were accepted {len(accepted)} times."))
        return [self.repository.save_inference(value) for value in candidates]

    def insights(self, snapshot: HealthSnapshot, at: datetime | None = None) -> HabitInsights:
        at = at or datetime.now(timezone.utc)
        areas = {a.identifier: a.display_name for a in self.repository.list_areas()}
        easy = tuple(areas[key] for key, health in snapshot.area_health.items() if health >= 80)
        declining = tuple(areas[key] for key, health in snapshot.area_health.items() if health < 50)
        recent = [s for s in self.repository.list_behavior_signals()
                  if s.signal_type == SignalType.COMPLETED and s.occurred_at >= at - timedelta(days=28)]
        minutes = sum(s.duration_minutes or 0 for s in recent) / 4
        signals = self.repository.list_behavior_signals()
        recovery_days = []
        for deferred in (s for s in signals if s.signal_type == SignalType.DEFERRED):
            recovered = next((s for s in signals if s.signal_type == SignalType.COMPLETED
                              and s.maintenance_item_id == deferred.maintenance_item_id
                              and s.occurred_at > deferred.occurred_at), None)
            if recovered:
                recovery_days.append((recovered.occurred_at - deferred.occurred_at).total_seconds() / 86400)
        average_recovery = round(sum(recovery_days) / len(recovery_days), 1) if recovery_days else None
        notes = []
        if easy: notes.append(f"{', '.join(easy)} has been consistently easy to maintain.")
        if declining: notes.append(f"{', '.join(declining)} may benefit from a smaller, easier next step.")
        notes.append(f"Average weekly maintenance effort is {round(minutes, 1)} minutes.")
        if average_recovery is not None:
            notes.append(f"After a deferral, maintenance typically resumes in {average_recovery:g} days.")
        return HabitInsights(easy, declining, round(minutes, 1), average_recovery, tuple(notes))
