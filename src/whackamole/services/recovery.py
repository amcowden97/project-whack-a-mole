from dataclasses import dataclass
from datetime import datetime, timezone
from whackamole.domain import FeedbackType, InferenceStatus
from whackamole.repositories import Repository
from whackamole.services.health import HealthSnapshot


@dataclass(frozen=True, slots=True)
class Recommendation:
    maintenance_item_id: str
    display_name: str
    estimated_completion_minutes: float
    estimated_home_improvement: float
    improvement_per_minute: float
    personalization_reason: str | None = None


class RecoveryPlanner:
    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    def recommend(self, snapshot: HealthSnapshot, limit: int | None = None, at: datetime | None = None) -> list[Recommendation]:
        at = at or snapshot.calculated_at or datetime.now(timezone.utc)
        profile = self.repository.get_user_profile()
        confirmed = {(x.key, x.value) for x in self.repository.list_inferences() if x.status == InferenceStatus.CONFIRMED}
        negative = {}
        for value in self.repository.list_recommendation_feedback():
            if value.feedback in {FeedbackType.NOT_HELPFUL, FeedbackType.NOT_TODAY}:
                negative[value.maintenance_item_id] = negative.get(value.maintenance_item_id, 0) + 1
        completion_days = [s.occurred_at.weekday() for s in self.repository.list_behavior_signals()
                           if s.signal_type.value == "completed"]
        busy_day = len(completion_days) >= 8 and completion_days.count(at.weekday()) == 0
        areas = {area.identifier: area for area in self.repository.list_areas()}
        items = self.repository.list_items()
        total_area_weight = sum(area.weight for area in areas.values())
        area_item_weights = {area_id: sum(item.weight for item in items if item.area_id == area_id) for area_id in areas}
        recommendations: list[Recommendation] = []
        for item in items:
            current = snapshot.maintenance_health[item.identifier]
            if current >= 100 or not total_area_weight or not area_item_weights[item.area_id]:
                continue
            improvement = (100 - current) * (item.weight / area_item_weights[item.area_id]) * (areas[item.area_id].weight / total_area_weight)
            reasons = []
            score = improvement / item.estimated_completion_minutes
            if item.estimated_completion_minutes <= profile.typical_available_minutes:
                score *= 1.2; reasons.append("fits your usual available time")
            if at.weekday() in profile.preferred_cleaning_days and item.estimated_completion_minutes > profile.typical_available_minutes:
                score *= 1.15; reasons.append("larger work is favored on a preferred cleaning day")
            if ("session_pattern", "short_daily_sessions") in confirmed and item.estimated_completion_minutes <= 15:
                score *= 1.2; reasons.append("matches your confirmed short-session preference")
            if negative.get(item.identifier):
                score *= max(.5, 1 - .1 * negative[item.identifier]); reasons.append("lowered after recent feedback")
            if busy_day and item.estimated_completion_minutes > profile.typical_available_minutes:
                score *= .7; reasons.append("larger work is reduced on a historically busy day")
            recommendations.append(Recommendation(
                item.identifier, item.display_name, item.estimated_completion_minutes,
                round(improvement, 2), round(score, 4), "; ".join(reasons) or None,
            ))
        recommendations.sort(key=lambda value: (-value.improvement_per_minute, -value.estimated_home_improvement, value.maintenance_item_id))
        return recommendations[:limit] if limit is not None else recommendations
