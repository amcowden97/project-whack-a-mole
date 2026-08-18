from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ConsentEventType(StrEnum):
    OPT_IN_REQUESTED = "opt_in_requested"
    CONSENT_CONFIRMED = "consent_confirmed"
    OPTED_OUT = "opted_out"


class ConsentStatus(StrEnum):
    NONE = "none"
    PENDING = "pending"
    ACTIVE = "active"
    OPTED_OUT = "opted_out"


@dataclass(frozen=True, slots=True)
class ConsentEvent:
    phone_number: str
    event_type: ConsentEventType
    occurred_at: datetime
    method: str
    disclosure_version: str
    source_ip: str | None = None
    user_agent: str | None = None
    identifier: int | None = None

    def __post_init__(self) -> None:
        if not self.phone_number.strip() or not self.method.strip() or not self.disclosure_version.strip():
            raise ValueError("phone_number, method, and disclosure_version are required")
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must include timezone information")


@dataclass(frozen=True, slots=True)
class ConsentSummary:
    phone_number: str
    status: ConsentStatus
    opt_in_requested_at: datetime | None = None
    confirmed_at: datetime | None = None
    opted_out_at: datetime | None = None
    method: str | None = None
    disclosure_version: str | None = None

