from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ServiceHeartbeat:
    service_name: str
    started_at: datetime
    heartbeat_at: datetime
    status: str
    details: str | None = None

