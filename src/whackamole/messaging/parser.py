import re
from dataclasses import dataclass

from whackamole.domain import MaintenanceItem


IGNORED = {"a", "an", "and", "did", "do", "done", "finished", "i", "my", "the", "today"}
CONCEPTS = {
    "vacuum": {"vacuum", "vacuumed", "hoovered"},
    "dish": {"dish", "dishes", "dishwasher"},
    "plant": {"plant", "plants", "water", "watered"},
    "laundry": {"laundry", "clothes", "washing"},
    "trash": {"trash", "garbage", "rubbish"},
    "bathroom": {"bathroom", "bath", "toilet"},
    "clean": {"clean", "cleaned", "wiped", "washed"},
}


def tokens(value: str) -> set[str]:
    raw = set(re.findall(r"[a-z0-9]+", value.lower())) - IGNORED
    normalized: set[str] = set()
    for token in raw:
        normalized.add(next((concept for concept, forms in CONCEPTS.items() if token in forms), token.rstrip("s")))
    return normalized


@dataclass(frozen=True, slots=True)
class ParseResult:
    item: MaintenanceItem | None
    ambiguous: bool = False
    no_work: bool = False


class CompletionParser:
    NO_WORK = ("nothing", "nothing today", "none", "didn't get to anything", "did not do anything")

    def parse(self, body: str, items: list[MaintenanceItem]) -> ParseResult:
        normalized = " ".join(body.lower().strip().split())
        if normalized in self.NO_WORK:
            return ParseResult(None, no_work=True)
        incoming = tokens(normalized)
        if not incoming:
            return ParseResult(None)
        scored: list[tuple[float, MaintenanceItem]] = []
        for item in items:
            item_tokens = tokens(f"{item.identifier} {item.area_id} {item.display_name}")
            overlap = incoming & item_tokens
            if overlap:
                score = len(overlap) / len(item_tokens) + len(overlap) / len(incoming)
                scored.append((score, item))
        scored.sort(key=lambda value: (-value[0], value[1].identifier))
        if not scored:
            return ParseResult(None)
        ambiguous = len(scored) > 1 and abs(scored[0][0] - scored[1][0]) < 0.15
        return ParseResult(None if ambiguous else scored[0][1], ambiguous=ambiguous)
