import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from whackamole.repositories import Repository
from whackamole.services.decay import calculate_health


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HealthSnapshot:
    calculated_at: datetime
    home_health: float
    area_health: dict[str, float]
    maintenance_health: dict[str, float]


class HealthService:
    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    def snapshot(self, at: datetime | None = None) -> HealthSnapshot:
        at = at or datetime.now(timezone.utc)
        areas = self.repository.list_areas()
        items = self.repository.list_items()
        completions = self.repository.latest_completions(at)
        item_health = {
            item.identifier: calculate_health(item, completions.get(item.identifier).completed_at if item.identifier in completions else None, at)
            for item in items
        }
        area_health: dict[str, float] = {}
        for area in areas:
            children = [item for item in items if item.area_id == area.identifier]
            total_weight = sum(item.weight for item in children)
            area_health[area.identifier] = round(
                sum(item_health[item.identifier] * item.weight for item in children) / total_weight, 2
            ) if total_weight else 100.0
        total_area_weight = sum(area.weight for area in areas)
        home = round(sum(area_health[area.identifier] * area.weight for area in areas) / total_area_weight, 2) if total_area_weight else 100.0
        snapshot = HealthSnapshot(at, home, area_health, item_health)
        logger.debug("health_calculated", extra={
            "event": "health.calculated", "calculated_at": at.isoformat(),
            "home_health": home, "area_count": len(areas), "item_count": len(items),
        })
        return snapshot
