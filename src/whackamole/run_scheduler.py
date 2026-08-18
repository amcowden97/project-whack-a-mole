import logging
import signal
import threading
from datetime import datetime, timezone

from whackamole.config import Settings, configure_logging
from whackamole.domain import ServiceHeartbeat
from whackamole.messaging import CoachService, NotificationScheduler, TwilioSMSProvider
from whackamole.repositories import SQLiteRepository


logger = logging.getLogger(__name__)


def main() -> None:
    settings = Settings.from_environment()
    settings.validate("scheduler")
    configure_logging(settings, "scheduler")
    if not settings.twilio_account_sid or not settings.twilio_auth_token or not settings.twilio_from_number:
        raise RuntimeError("TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER are required")
    repository = SQLiteRepository(settings.database_path)
    repository.initialize()
    callback = f"{settings.public_base_url.rstrip('/')}/sms/status" if settings.public_base_url else None
    provider = TwilioSMSProvider(settings.twilio_account_sid, settings.twilio_auth_token, settings.twilio_from_number, callback)
    scheduler = NotificationScheduler(repository, CoachService(repository, provider, brand_name=settings.sms_brand_name))
    stopping = threading.Event()
    started_at = datetime.now(timezone.utc)

    def stop(signum: int, _frame: object) -> None:
        logger.info("scheduler_stop_requested", extra={
            "event": "service.stop_requested", "service": "scheduler", "signal": signum,
        })
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    repository.update_heartbeat(ServiceHeartbeat("scheduler", started_at, started_at, "running"))
    logger.info("scheduler_started", extra={"event": "service.start", "service": "scheduler"})
    try:
        while not stopping.is_set():
            now = datetime.now(timezone.utc)
            try:
                sent = scheduler.run_pending(now)
                repository.update_heartbeat(ServiceHeartbeat("scheduler", started_at, now, "running"))
                logger.debug("scheduler_cycle_completed", extra={
                    "event": "scheduler.cycle", "sent_count": len(sent), "heartbeat_at": now.isoformat(),
                })
                if sent:
                    logger.info("scheduled_messages_sent", extra={
                        "event": "scheduler.sent", "count": len(sent), "notifications": sent,
                    })
            except Exception as exc:
                repository.update_heartbeat(ServiceHeartbeat("scheduler", started_at, now, "degraded", type(exc).__name__))
                logger.exception("scheduler_cycle_failed", extra={"event": "scheduler.error"})
            stopping.wait(settings.scheduler_poll_seconds)
    finally:
        stopped_at = datetime.now(timezone.utc)
        repository.update_heartbeat(ServiceHeartbeat("scheduler", started_at, stopped_at, "stopped"))
        logger.info("scheduler_stopped", extra={"event": "service.stop", "service": "scheduler"})


if __name__ == "__main__":
    main()
