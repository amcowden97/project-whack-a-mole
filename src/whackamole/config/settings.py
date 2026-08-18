import os
import re
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlparse


def _time(value: str, name: str) -> time:
    try:
        parsed = time.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{name} must use HH:MM or HH:MM:SS format") from exc
    if parsed.tzinfo is not None:
        raise ValueError(f"{name} must be a local time without a UTC offset")
    return parsed


def _optional_time(value: str | None, name: str) -> time | None:
    return _time(value, name) if value else None


def _integer(value: str, name: str, minimum: int = 1) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if parsed < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return parsed


@dataclass(frozen=True, slots=True)
class Settings:
    environment: str = "development"
    database_path: str = "whackamole.db"
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from_number: str | None = None
    public_base_url: str | None = None
    validate_twilio_signatures: bool = True
    sms_brand_name: str = "Project Whack-a-Mole"
    sms_message_frequency: str = "Up to 2 messages/day; frequency varies."
    sms_support_email: str = "support@example.com"
    sms_privacy_url: str = "https://example.com/privacy.html"
    sms_terms_url: str = "https://example.com/terms.html"
    sms_disclosure_version: str = "2026-08-16"
    timezone: str = "UTC"
    default_morning_time: time = time(8, 0)
    default_evening_time: time = time(19, 0)
    default_quiet_hours_start: time | None = None
    default_quiet_hours_end: time | None = None
    default_daily_minutes: int = 15
    scheduler_poll_seconds: int = 60
    scheduler_stale_seconds: int = 180
    log_level: str = "INFO"
    log_format: str = "json"
    log_file: str | None = None
    log_max_bytes: int = 10_485_760
    log_backup_count: int = 5
    backup_directory: str = "backups"
    backup_interval_hours: int = 24
    backup_retention_days: int = 30

    def validate_sms_compliance(self) -> None:
        invalid = (
            not self.sms_support_email or "@" not in self.sms_support_email or "example.com" in self.sms_support_email
            or not self.sms_privacy_url.startswith("https://") or "example.com" in self.sms_privacy_url
            or not self.sms_terms_url.startswith("https://") or "example.com" in self.sms_terms_url
        )
        if invalid:
            raise ValueError(
                "Production SMS requires a real SMS_SUPPORT_EMAIL and public HTTPS SMS_PRIVACY_URL/SMS_TERMS_URL"
            )

    def validate(self, role: str = "api") -> None:
        if self.environment not in {"development", "test", "production"}:
            raise ValueError("WHACKAMOLE_ENV must be development, test, or production")
        if not self.database_path.strip():
            raise ValueError("WHACKAMOLE_DATABASE is required")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("WHACKAMOLE_TIMEZONE must be a valid IANA time zone") from exc
        if (self.default_quiet_hours_start is None) != (self.default_quiet_hours_end is None):
            raise ValueError("DEFAULT_QUIET_HOURS_START and DEFAULT_QUIET_HOURS_END must both be set or both omitted")
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        if self.log_format not in {"json", "text"}:
            raise ValueError("LOG_FORMAT must be json or text")
        if not 1 <= self.default_daily_minutes <= 240:
            raise ValueError("DEFAULT_DAILY_MINUTES must be between 1 and 240")
        if self.scheduler_stale_seconds <= self.scheduler_poll_seconds:
            raise ValueError("SCHEDULER_STALE_SECONDS must be greater than SCHEDULER_POLL_SECONDS")
        if role not in {"api", "scheduler", "backup"}:
            raise ValueError("role must be api, scheduler, or backup")
        if self.environment == "production":
            missing = [name for name, value in (
                ("TWILIO_ACCOUNT_SID", self.twilio_account_sid),
                ("TWILIO_AUTH_TOKEN", self.twilio_auth_token),
                ("TWILIO_FROM_NUMBER", self.twilio_from_number),
                ("WHACKAMOLE_PUBLIC_BASE_URL", self.public_base_url),
            ) if not value]
            if missing:
                raise ValueError(f"Production configuration is missing: {', '.join(missing)}")
            if not self.public_base_url.startswith("https://"):
                raise ValueError("WHACKAMOLE_PUBLIC_BASE_URL must use HTTPS in production")
            public_url = urlparse(self.public_base_url)
            if not public_url.netloc or public_url.path not in {"", "/"} or public_url.query or public_url.fragment:
                raise ValueError("WHACKAMOLE_PUBLIC_BASE_URL must be an HTTPS origin without a path, query, or fragment")
            if not self.validate_twilio_signatures:
                raise ValueError("TWILIO_VALIDATE_SIGNATURES must be true in production")
            if not re.fullmatch(r"AC[0-9a-fA-F]{32}", self.twilio_account_sid or ""):
                raise ValueError("TWILIO_ACCOUNT_SID must be an AC-prefixed 34-character Twilio SID")
            if len(self.twilio_auth_token or "") < 16:
                raise ValueError("TWILIO_AUTH_TOKEN appears invalid or too short")
            if not re.fullmatch(r"\+[1-9][0-9]{7,14}", self.twilio_from_number or ""):
                raise ValueError("TWILIO_FROM_NUMBER must use E.164 format, for example +15551234567")
            self.validate_sms_compliance()

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            environment=os.getenv("WHACKAMOLE_ENV", "development").lower(),
            database_path=os.getenv("WHACKAMOLE_DATABASE", "whackamole.db"),
            twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID"),
            twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN"),
            twilio_from_number=os.getenv("TWILIO_FROM_NUMBER"),
            public_base_url=os.getenv("WHACKAMOLE_PUBLIC_BASE_URL"),
            validate_twilio_signatures=os.getenv("TWILIO_VALIDATE_SIGNATURES", "true").lower() not in {"0", "false", "no"},
            sms_brand_name=os.getenv("SMS_BRAND_NAME", "Project Whack-a-Mole"),
            sms_message_frequency=os.getenv("SMS_MESSAGE_FREQUENCY", "Up to 2 messages/day; frequency varies."),
            sms_support_email=os.getenv("SMS_SUPPORT_EMAIL", "support@example.com"),
            sms_privacy_url=os.getenv("SMS_PRIVACY_URL", "https://example.com/privacy.html"),
            sms_terms_url=os.getenv("SMS_TERMS_URL", "https://example.com/terms.html"),
            sms_disclosure_version=os.getenv("SMS_DISCLOSURE_VERSION", "2026-08-16"),
            timezone=os.getenv("WHACKAMOLE_TIMEZONE", "UTC"),
            default_morning_time=_time(os.getenv("DEFAULT_MORNING_TIME", "08:00"), "DEFAULT_MORNING_TIME"),
            default_evening_time=_time(os.getenv("DEFAULT_EVENING_TIME", "19:00"), "DEFAULT_EVENING_TIME"),
            default_quiet_hours_start=_optional_time(os.getenv("DEFAULT_QUIET_HOURS_START"), "DEFAULT_QUIET_HOURS_START"),
            default_quiet_hours_end=_optional_time(os.getenv("DEFAULT_QUIET_HOURS_END"), "DEFAULT_QUIET_HOURS_END"),
            default_daily_minutes=_integer(os.getenv("DEFAULT_DAILY_MINUTES", "15"), "DEFAULT_DAILY_MINUTES"),
            scheduler_poll_seconds=_integer(os.getenv("SCHEDULER_POLL_SECONDS", "60"), "SCHEDULER_POLL_SECONDS"),
            scheduler_stale_seconds=_integer(os.getenv("SCHEDULER_STALE_SECONDS", "180"), "SCHEDULER_STALE_SECONDS"),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            log_format=os.getenv("LOG_FORMAT", "json").lower(),
            log_file=os.getenv("LOG_FILE"),
            log_max_bytes=_integer(os.getenv("LOG_MAX_BYTES", "10485760"), "LOG_MAX_BYTES"),
            log_backup_count=_integer(os.getenv("LOG_BACKUP_COUNT", "5"), "LOG_BACKUP_COUNT", minimum=0),
            backup_directory=os.getenv("BACKUP_DIRECTORY", "backups"),
            backup_interval_hours=_integer(os.getenv("BACKUP_INTERVAL_HOURS", "24"), "BACKUP_INTERVAL_HOURS"),
            backup_retention_days=_integer(os.getenv("BACKUP_RETENTION_DAYS", "30"), "BACKUP_RETENTION_DAYS"),
        )
