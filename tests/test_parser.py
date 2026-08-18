from datetime import timedelta

import pytest

from whackamole.domain import DecayModel, MaintenanceItem
from whackamole.messaging import CompletionParser


@pytest.fixture
def items() -> list[MaintenanceItem]:
    return [
        MaintenanceItem("vacuum-living", "living", "Vacuum living room", DecayModel.LINEAR, timedelta(days=7)),
        MaintenanceItem("dishwasher", "kitchen", "Run dishwasher", DecayModel.FIXED_SCHEDULE, timedelta(days=1)),
        MaintenanceItem("water-plants", "living", "Water plants", DecayModel.LINEAR, timedelta(days=3)),
        MaintenanceItem("bathroom", "bath", "Clean bathroom", DecayModel.LINEAR, timedelta(days=7)),
    ]


@pytest.mark.parametrize(("message", "expected"), [
    ("Vacuumed", "vacuum-living"),
    ("Did the dishes", "dishwasher"),
    ("I watered the plants", "water-plants"),
    ("Cleaned the bathroom", "bathroom"),
])
def test_natural_completion_matching(items, message, expected) -> None:
    assert CompletionParser().parse(message, items).item.identifier == expected


def test_unknown_and_no_work(items) -> None:
    assert CompletionParser().parse("Nothing today", items).no_work
    assert CompletionParser().parse("Went for a walk", items).item is None

