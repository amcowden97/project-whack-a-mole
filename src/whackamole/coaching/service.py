import logging
import re
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from whackamole.coaching.models import (
    CoachingContext, DailyBriefing, Forecast, GroundedAction, HabitProfile, NLUResult, WeeklyReport,
)
from whackamole.coaching.providers import AIProvider, ChainedProvider, RuleBasedProvider
from whackamole.messaging.parser import CompletionParser, tokens
from whackamole.repositories import Repository
from whackamole.services import HealthService, RecoveryPlanner

logger = logging.getLogger(__name__)
PROMPT_DIR = Path(__file__).with_name("prompts")


def health_label(value: float) -> str:
    if value >= 90:
        return "Excellent"
    if value >= 75:
        return "Comfortable"
    if value >= 50:
        return "Recovering"
    return "Needs attention"


class GroundingError(ValueError):
    pass


class CoachingService:
    """Grounded interpretation of health/recovery data with optional AI wording."""

    def __init__(self, repository: Repository, provider: AIProvider | None = None) -> None:
        self.repository = repository
        self.provider = provider or ChainedProvider(RuleBasedProvider())

    @staticmethod
    def prompt(name: str) -> str:
        path = PROMPT_DIR / f"{name}.md"
        if not path.is_file():
            raise ValueError(f"unknown prompt: {name}")
        return path.read_text(encoding="utf-8")

    def habit_profile(self, phone_number: str | None = None, at: datetime | None = None) -> HabitProfile:
        at = at or datetime.now(timezone.utc)
        items = {item.identifier: item for item in self.repository.list_items()}
        completions = [c for c in self.repository.list_completions(limit=500) if c.completed_at <= at and c.maintenance_item_id in items]
        if not completions:
            return HabitProfile()
        counts = Counter(c.maintenance_item_id for c in completions)
        frequent = tuple(item_id for item_id, _ in counts.most_common(3))
        local_zone = ZoneInfo((self.repository.get_preferences(phone_number).timezone
                               if phone_number and self.repository.get_preferences(phone_number) else "UTC"))
        hour = round(median(c.completed_at.astimezone(local_zone).hour for c in completions))
        preferred_minutes = median(items[c.maintenance_item_id].estimated_completion_minutes for c in completions)
        # Repeatedly due items with comparatively few completions are weak postponement evidence.
        maximum = max(counts.values())
        postponed = tuple(sorted(item_id for item_id in items if counts[item_id] <= max(0, maximum // 3)))[:3]
        order = tuple(dict.fromkeys(c.maintenance_item_id for c in reversed(completions)))[:5]
        return HabitProfile(
            round(preferred_minutes, 1), frequent, postponed, hour, order, len(completions),
            f"Based on {len(completions)} recorded completion{'s' if len(completions) != 1 else ''}; preferences change gradually as more are recorded.",
        )

    def _actions(self, at: datetime, minutes: int, profile: HabitProfile, limit: int = 3) -> tuple[GroundedAction, ...]:
        snapshot = HealthService(self.repository).snapshot(at)
        item_map = {item.identifier: item for item in self.repository.list_items()}
        candidates = RecoveryPlanner(self.repository).recommend(snapshot)
        # A small history bonus adapts ordering without overriding health impact.
        frequent = set(profile.frequent_item_ids)
        candidates.sort(key=lambda a: (-(a.improvement_per_minute * (1.08 if a.maintenance_item_id in frequent else 1)), a.maintenance_item_id))
        remaining = float(minutes)
        selected = []
        for candidate in candidates:
            if len(selected) >= limit or candidate.estimated_completion_minutes > remaining:
                continue
            item = item_map[candidate.maintenance_item_id]
            selected.append(GroundedAction(
                item.identifier, item.display_name, item.area_id,
                item.estimated_completion_minutes, candidate.estimated_home_improvement,
                f"Recommended because it can improve overall Home Health by about {candidate.estimated_home_improvement:g} points in approximately {item.estimated_completion_minutes:g} minutes.",
            ))
            remaining -= item.estimated_completion_minutes
        return tuple(selected)

    def _generate(self, name: str, payload: dict) -> tuple[dict, str]:
        try:
            result = self.provider.generate(name, self.prompt(name), payload)
            if not isinstance(result, dict):
                raise TypeError("provider output must be an object")
            if set(result) - {"summary", "_provider"}:
                raise GroundingError("provider returned fields outside the prompt schema")
            return result, str(result.get("_provider", getattr(self.provider, "name", "unknown")))
        except Exception as exc:
            logger.warning("coach_provider_fallback", extra={"event": "coach.fallback", "prompt": name, "reason": str(exc)})
            fallback = RuleBasedProvider().generate(name, self.prompt(name), payload)
            return fallback, "rules"

    def daily_briefing(self, context: CoachingContext) -> DailyBriefing:
        snapshot = HealthService(self.repository).snapshot(context.now)
        local_now = context.now.astimezone(ZoneInfo(context.timezone))
        profile = self.habit_profile(context.phone_number, context.now)
        actions = self._actions(context.now, context.daily_minutes, profile)
        observations = []
        areas = {a.identifier: a for a in self.repository.list_areas()}
        healthy = sorted(snapshot.area_health, key=lambda key: (-snapshot.area_health[key], key))
        if healthy:
            observations.append(f"{areas[healthy[0]].display_name} is currently your healthiest area at {snapshot.area_health[healthy[0]]:g}%.")
        recent = [c for c in self.repository.list_completions(limit=500) if context.now - timedelta(days=7) <= c.completed_at <= context.now]
        if recent:
            observations.append(f"You recorded {len(recent)} maintenance completion{'s' if len(recent) != 1 else ''} in the last 7 days.")
        payload = {
            "home_health": snapshot.home_health, "status": health_label(snapshot.home_health),
            "allowed_actions": [asdict(a) for a in actions], "positive_observations": observations,
            "context": {"weekday": local_now.strftime("%A"), "hour": local_now.hour,
                        "daily_minutes": context.daily_minutes,
                        "quiet_hours_start": context.quiet_hours_start,
                        "quiet_hours_end": context.quiet_hours_end,
                        "extensions": context.extensions},
        }
        generated, provider = self._generate("daily_briefing", payload)
        summary = generated.get("summary")
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 400:
            summary = RuleBasedProvider().generate("daily_briefing", "", payload)["summary"]
            provider = "rules"
        return DailyBriefing(context.now, snapshot.home_health, health_label(snapshot.home_health), actions,
                             sum(a.estimated_minutes for a in actions), tuple(observations), summary.strip(), provider)

    def weekly_report(self, context: CoachingContext) -> WeeklyReport:
        start = context.now - timedelta(days=7)
        before = HealthService(self.repository).snapshot(start)
        after = HealthService(self.repository).snapshot(context.now)
        areas = {a.identifier: a for a in self.repository.list_areas()}
        changes = {area_id: after.area_health[area_id] - before.area_health[area_id] for area_id in after.area_health}
        improved = max(changes, key=lambda key: (changes[key], key)) if changes else None
        attention = min(after.area_health, key=lambda key: (after.area_health[key], key)) if after.area_health else None
        item_map = {i.identifier: i for i in self.repository.list_items()}
        completed = [c for c in self.repository.list_completions(limit=500) if start <= c.completed_at <= context.now and c.maintenance_item_id in item_map]
        focus = self._actions(context.now, context.daily_minutes, self.habit_profile(context.phone_number, context.now))
        recovered = max(0.0, after.home_health - before.home_health)
        payload = {"starting_home_health": before.home_health, "current_home_health": after.home_health,
                   "health_change": round(after.home_health - before.home_health, 2), "area_changes": changes,
                   "completed_count": len(completed), "estimated_minutes_completed": sum(item_map[c.maintenance_item_id].estimated_completion_minutes for c in completed),
                   "allowed_focus_actions": [asdict(a) for a in focus]}
        generated, provider = self._generate("weekly_report", payload)
        summary = generated.get("summary")
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 500:
            summary = RuleBasedProvider().generate("weekly_report", "", payload)["summary"]
            provider = "rules"
        return WeeklyReport(context.now, after.home_health, before.home_health, round(after.home_health - before.home_health, 2),
                            improved, attention, len(completed), round(payload["estimated_minutes_completed"], 1),
                            round(recovered, 2), focus, summary.strip(), provider)

    def forecasts(self, at: datetime, horizon_days: int = 3) -> tuple[Forecast, ...]:
        current = HealthService(self.repository).snapshot(at)
        future = HealthService(self.repository).snapshot(at + timedelta(days=horizon_days))
        areas = {a.identifier: a for a in self.repository.list_areas()}
        history = [c for c in self.repository.list_completions(limit=500) if c.completed_at <= at]
        weekdays = Counter(c.completed_at.weekday() for c in history)
        best_weekday = max(weekdays, key=lambda day: (weekdays[day], -day)) if len(history) >= 3 else 5
        recommended_day = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[best_weekday]
        timing_basis = (f"your recorded completions most often occur on {recommended_day}s"
                        if len(history) >= 3 else "there is not enough history yet, so Saturday is used as a low-pressure default")
        results = []
        for area_id, health in current.area_health.items():
            decline = health - future.area_health[area_id]
            if decline > 0:
                results.append(Forecast(area_id, areas[area_id].display_name, health, future.area_health[area_id], horizon_days,
                    f"Existing decay schedules project a {decline:g}-point decline over {horizon_days} days if no completion is recorded; {timing_basis}.",
                    recommended_day))
        return tuple(sorted(results, key=lambda f: (f.forecast_health - f.current_health, f.area_id)))

    def understand_completion(self, message: str) -> NLUResult:
        items = self.repository.list_items()
        normalized = " ".join(message.lower().split())
        duration = None
        match = re.search(
            r"\b(?:spent\s+)?(?:(\d+(?:\.\d+)?)|(an?))\s*(hour|hours|hr|hrs|minute|minutes|min|mins)\b",
            normalized,
        )
        if match:
            amount = float(match.group(1)) if match.group(1) else 1.0
            duration = amount * (60 if match.group(3).startswith(("hour", "hr")) else 1)
        area_matches = [a for a in self.repository.list_areas() if tokens(a.display_name) & tokens(normalized) or tokens(a.identifier) & tokens(normalized)]
        broad = any(word in normalized for word in ("everything", "all ", "downstairs", "upstairs", "finally done"))
        if broad and len(area_matches) == 1:
            ids = tuple(i.identifier for i in items if i.area_id == area_matches[0].identifier)
            return NLUResult(ids, 0.9, duration_minutes=duration, scope=area_matches[0].identifier)
        parsed = CompletionParser().parse(message, items)
        if parsed.no_work:
            return NLUResult(confidence=1.0, duration_minutes=duration, scope="no_work")
        if parsed.item:
            return NLUResult((parsed.item.identifier,), 0.9, duration_minutes=duration)
        question = "Which room or maintenance task did you complete?" if not parsed.ambiguous else "Which of those maintenance tasks did you mean?"
        return NLUResult(confidence=0.35 if parsed.ambiguous else 0.0, follow_up=question, duration_minutes=duration)

    def validate_item_ids(self, item_ids: tuple[str, ...]) -> None:
        allowed = {item.identifier for item in self.repository.list_items()}
        unknown = set(item_ids) - allowed
        if unknown:
            raise GroundingError(f"unknown maintenance item IDs: {', '.join(sorted(unknown))}")
