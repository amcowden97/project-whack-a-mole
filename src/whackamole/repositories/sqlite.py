import json
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from whackamole.domain import (
    Area, Completion, ConversationMessage, DecayModel, DeliveryStatus,
    ConsentEvent, ConsentEventType, ConsentStatus, ConsentSummary,
    MaintenanceItem, MessageDirection, MessagingPreferences,
    ServiceHeartbeat,
    BehaviorSignal, DayPeriod, FeedbackType, HouseholdType, InferredPreference,
    InferenceStatus, RecommendationFeedback, SignalType, UserProfile,
)


class SQLiteRepository:
    def __init__(self, database: str | Path = "whackamole.db") -> None:
        self.database = str(database)
        self._connection: sqlite3.Connection | None = None

    def _connect(self) -> sqlite3.Connection:
        if self.database == ":memory:":
            if self._connection is None:
                self._connection = sqlite3.connect(":memory:", check_same_thread=False, timeout=10)
                self._connection.row_factory = sqlite3.Row
                self._connection.execute("PRAGMA foreign_keys = ON")
                self._connection.execute("PRAGMA busy_timeout = 10000")
            return self._connection
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        return connection

    def _close(self, connection: sqlite3.Connection) -> None:
        if self.database != ":memory:":
            connection.close()

    def initialize(self) -> None:
        connection = self._connect()
        try:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS areas (
                    identifier TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    weight REAL NOT NULL CHECK(weight > 0)
                );
                CREATE TABLE IF NOT EXISTS maintenance_items (
                    identifier TEXT PRIMARY KEY,
                    area_id TEXT NOT NULL REFERENCES areas(identifier),
                    display_name TEXT NOT NULL,
                    decay_model TEXT NOT NULL,
                    expected_interval_seconds REAL NOT NULL CHECK(expected_interval_seconds > 0),
                    weight REAL NOT NULL CHECK(weight > 0),
                    estimated_completion_minutes REAL NOT NULL CHECK(estimated_completion_minutes > 0)
                );
                CREATE TABLE IF NOT EXISTS completions (
                    identifier INTEGER PRIMARY KEY AUTOINCREMENT,
                    maintenance_item_id TEXT NOT NULL REFERENCES maintenance_items(identifier),
                    completed_at TEXT NOT NULL,
                    method TEXT,
                    notes TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_completions_item_time
                    ON completions(maintenance_item_id, completed_at DESC);
                CREATE TABLE IF NOT EXISTS messaging_preferences (
                    phone_number TEXT PRIMARY KEY,
                    channel TEXT NOT NULL DEFAULT 'sms',
                    morning_enabled INTEGER NOT NULL DEFAULT 1,
                    evening_enabled INTEGER NOT NULL DEFAULT 0,
                    morning_time TEXT NOT NULL DEFAULT '08:00:00',
                    evening_time TEXT NOT NULL DEFAULT '19:00:00',
                    timezone TEXT NOT NULL DEFAULT 'UTC',
                    quiet_hours_start TEXT,
                    quiet_hours_end TEXT,
                    daily_minutes INTEGER NOT NULL DEFAULT 15 CHECK(daily_minutes BETWEEN 1 AND 240)
                );
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    identifier INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone_number TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    body TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider_message_id TEXT,
                    kind TEXT NOT NULL DEFAULT 'conversation'
                );
                CREATE INDEX IF NOT EXISTS idx_messages_phone_time
                    ON conversation_messages(phone_number, timestamp DESC);
                CREATE TABLE IF NOT EXISTS consent_events (
                    identifier INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone_number TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    method TEXT NOT NULL,
                    disclosure_version TEXT NOT NULL,
                    source_ip TEXT,
                    user_agent TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_consent_phone_time
                    ON consent_events(phone_number, occurred_at, identifier);
                CREATE TABLE IF NOT EXISTS service_heartbeats (
                    service_name TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    heartbeat_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    details TEXT
                );
                CREATE TABLE IF NOT EXISTS user_profile (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                    preferred_cleaning_days TEXT NOT NULL, typical_available_minutes INTEGER NOT NULL,
                    day_period TEXT NOT NULL, notification_windows TEXT NOT NULL,
                    cleanliness_target INTEGER NOT NULL, household_type TEXT NOT NULL,
                    timezone TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS behavior_signals (
                    identifier INTEGER PRIMARY KEY AUTOINCREMENT, signal_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL, maintenance_item_id TEXT, duration_minutes REAL
                );
                CREATE INDEX IF NOT EXISTS idx_behavior_time ON behavior_signals(occurred_at DESC);
                CREATE TABLE IF NOT EXISTS recommendation_feedback (
                    identifier INTEGER PRIMARY KEY AUTOINCREMENT, maintenance_item_id TEXT NOT NULL,
                    feedback TEXT NOT NULL, occurred_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS inferred_preferences (
                    identifier INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, value TEXT NOT NULL,
                    evidence_count INTEGER NOT NULL, explanation TEXT NOT NULL, status TEXT NOT NULL,
                    UNIQUE(key, value)
                );
            """)
            connection.commit()
        finally:
            self._close(connection)

    def list_areas(self) -> list[Area]:
        connection = self._connect()
        try:
            rows = connection.execute("SELECT * FROM areas ORDER BY identifier").fetchall()
            return [Area(row["identifier"], row["display_name"], row["weight"]) for row in rows]
        finally:
            self._close(connection)

    def get_area(self, identifier: str) -> Area | None:
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM areas WHERE identifier = ?", (identifier,)).fetchone()
            return Area(row["identifier"], row["display_name"], row["weight"]) if row else None
        finally:
            self._close(connection)

    def add_area(self, area: Area) -> Area:
        connection = self._connect()
        try:
            connection.execute("INSERT INTO areas VALUES (?, ?, ?)", (area.identifier, area.display_name, area.weight))
            connection.commit()
            return area
        finally:
            self._close(connection)

    @staticmethod
    def _item(row: sqlite3.Row) -> MaintenanceItem:
        return MaintenanceItem(
            row["identifier"], row["area_id"], row["display_name"], DecayModel(row["decay_model"]),
            timedelta(seconds=row["expected_interval_seconds"]), row["weight"], row["estimated_completion_minutes"]
        )

    def list_items(self, area_id: str | None = None) -> list[MaintenanceItem]:
        connection = self._connect()
        try:
            if area_id is None:
                rows = connection.execute("SELECT * FROM maintenance_items ORDER BY identifier").fetchall()
            else:
                rows = connection.execute("SELECT * FROM maintenance_items WHERE area_id = ? ORDER BY identifier", (area_id,)).fetchall()
            return [self._item(row) for row in rows]
        finally:
            self._close(connection)

    def get_item(self, identifier: str) -> MaintenanceItem | None:
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM maintenance_items WHERE identifier = ?", (identifier,)).fetchone()
            return self._item(row) if row else None
        finally:
            self._close(connection)

    def add_item(self, item: MaintenanceItem) -> MaintenanceItem:
        connection = self._connect()
        try:
            connection.execute(
                "INSERT INTO maintenance_items VALUES (?, ?, ?, ?, ?, ?, ?)",
                (item.identifier, item.area_id, item.display_name, item.decay_model.value,
                 item.expected_interval.total_seconds(), item.weight, item.estimated_completion_minutes),
            )
            connection.commit()
            return item
        finally:
            self._close(connection)

    def add_completion(self, completion: Completion) -> Completion:
        completed_at = completion.completed_at.astimezone(timezone.utc)
        connection = self._connect()
        try:
            cursor = connection.execute(
                "INSERT INTO completions(maintenance_item_id, completed_at, method, notes) VALUES (?, ?, ?, ?)",
                (completion.maintenance_item_id, completed_at.isoformat(), completion.method, completion.notes),
            )
            connection.commit()
            return Completion(completion.maintenance_item_id, completed_at, completion.method, completion.notes, cursor.lastrowid)
        finally:
            self._close(connection)

    def list_completions(self, area_id: str | None = None, limit: int = 100) -> list[Completion]:
        connection = self._connect()
        try:
            if area_id is None:
                rows = connection.execute("""
                    SELECT c.* FROM completions c
                    ORDER BY c.completed_at DESC, c.identifier DESC LIMIT ?
                """, (limit,)).fetchall()
            else:
                rows = connection.execute("""
                    SELECT c.* FROM completions c
                    JOIN maintenance_items i ON i.identifier = c.maintenance_item_id
                    WHERE i.area_id = ?
                    ORDER BY c.completed_at DESC, c.identifier DESC LIMIT ?
                """, (area_id, limit)).fetchall()
            return [Completion(
                row["maintenance_item_id"], datetime.fromisoformat(row["completed_at"]),
                row["method"], row["notes"], row["identifier"],
            ) for row in rows]
        finally:
            self._close(connection)

    def latest_completions(self, at: datetime) -> dict[str, Completion]:
        at = at.astimezone(timezone.utc)
        connection = self._connect()
        try:
            rows = connection.execute("""
                SELECT c.* FROM completions c
                JOIN (
                    SELECT maintenance_item_id, MAX(completed_at) completed_at
                    FROM completions WHERE completed_at <= ? GROUP BY maintenance_item_id
                ) latest ON latest.maintenance_item_id = c.maintenance_item_id
                        AND latest.completed_at = c.completed_at
            """, (at.isoformat(),)).fetchall()
            return {row["maintenance_item_id"]: Completion(
                row["maintenance_item_id"], datetime.fromisoformat(row["completed_at"]),
                row["method"], row["notes"], row["identifier"]
            ) for row in rows}
        finally:
            self._close(connection)

    @staticmethod
    def _preferences(row: sqlite3.Row) -> MessagingPreferences:
        return MessagingPreferences(
            phone_number=row["phone_number"], channel=row["channel"],
            morning_enabled=bool(row["morning_enabled"]), evening_enabled=bool(row["evening_enabled"]),
            morning_time=time.fromisoformat(row["morning_time"]), evening_time=time.fromisoformat(row["evening_time"]),
            timezone=row["timezone"],
            quiet_hours_start=time.fromisoformat(row["quiet_hours_start"]) if row["quiet_hours_start"] else None,
            quiet_hours_end=time.fromisoformat(row["quiet_hours_end"]) if row["quiet_hours_end"] else None,
            daily_minutes=row["daily_minutes"],
        )

    def list_preferences(self) -> list[MessagingPreferences]:
        connection = self._connect()
        try:
            rows = connection.execute("SELECT * FROM messaging_preferences ORDER BY phone_number").fetchall()
            return [self._preferences(row) for row in rows]
        finally:
            self._close(connection)

    def get_preferences(self, phone_number: str) -> MessagingPreferences | None:
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM messaging_preferences WHERE phone_number = ?", (phone_number,)).fetchone()
            return self._preferences(row) if row else None
        finally:
            self._close(connection)

    def save_preferences(self, value: MessagingPreferences) -> MessagingPreferences:
        connection = self._connect()
        try:
            connection.execute("""
                INSERT INTO messaging_preferences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(phone_number) DO UPDATE SET
                    channel=excluded.channel, morning_enabled=excluded.morning_enabled,
                    evening_enabled=excluded.evening_enabled, morning_time=excluded.morning_time,
                    evening_time=excluded.evening_time, timezone=excluded.timezone,
                    quiet_hours_start=excluded.quiet_hours_start, quiet_hours_end=excluded.quiet_hours_end,
                    daily_minutes=excluded.daily_minutes
            """, (
                value.phone_number, value.channel, value.morning_enabled, value.evening_enabled,
                value.morning_time.isoformat(), value.evening_time.isoformat(), value.timezone,
                value.quiet_hours_start.isoformat() if value.quiet_hours_start else None,
                value.quiet_hours_end.isoformat() if value.quiet_hours_end else None, value.daily_minutes,
            ))
            connection.commit()
            return value
        finally:
            self._close(connection)

    def add_message(self, value: ConversationMessage) -> ConversationMessage:
        timestamp = value.timestamp.astimezone(timezone.utc)
        connection = self._connect()
        try:
            cursor = connection.execute("""
                INSERT INTO conversation_messages(phone_number, direction, body, timestamp, status, provider_message_id, kind)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (value.phone_number, value.direction.value, value.body, timestamp.isoformat(), value.status.value,
                    value.provider_message_id, value.kind))
            connection.commit()
            return ConversationMessage(value.phone_number, value.direction, value.body, timestamp, value.status,
                                       value.provider_message_id, value.kind, cursor.lastrowid)
        finally:
            self._close(connection)

    @staticmethod
    def _message(row: sqlite3.Row) -> ConversationMessage:
        return ConversationMessage(
            row["phone_number"], MessageDirection(row["direction"]), row["body"],
            datetime.fromisoformat(row["timestamp"]), DeliveryStatus(row["status"]),
            row["provider_message_id"], row["kind"], row["identifier"],
        )

    def list_messages(self, phone_number: str, limit: int = 100) -> list[ConversationMessage]:
        connection = self._connect()
        try:
            rows = connection.execute("""
                SELECT * FROM conversation_messages WHERE phone_number = ?
                ORDER BY timestamp DESC, identifier DESC LIMIT ?
            """, (phone_number, limit)).fetchall()
            return [self._message(row) for row in rows]
        finally:
            self._close(connection)

    def update_message_status(self, provider_message_id: str, status: str) -> bool:
        DeliveryStatus(status)
        connection = self._connect()
        try:
            cursor = connection.execute(
                "UPDATE conversation_messages SET status = ? WHERE provider_message_id = ?",
                (status, provider_message_id),
            )
            connection.commit()
            return cursor.rowcount > 0
        finally:
            self._close(connection)

    def has_outbound_kind_on_local_date(self, phone_number: str, kind: str, local_date: str, timezone_name: str) -> bool:
        wanted = date.fromisoformat(local_date)
        zone = ZoneInfo(timezone_name)
        return any(
            message.direction is MessageDirection.OUTBOUND
            and message.kind == kind
            and message.timestamp.astimezone(zone).date() == wanted
            for message in self.list_messages(phone_number, 500)
        )

    def add_consent_event(self, value: ConsentEvent) -> ConsentEvent:
        occurred_at = value.occurred_at.astimezone(timezone.utc)
        connection = self._connect()
        try:
            cursor = connection.execute("""
                INSERT INTO consent_events(phone_number, event_type, occurred_at, method,
                                           disclosure_version, source_ip, user_agent)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (value.phone_number, value.event_type.value, occurred_at.isoformat(), value.method,
                    value.disclosure_version, value.source_ip, value.user_agent))
            connection.commit()
            return ConsentEvent(value.phone_number, value.event_type, occurred_at, value.method,
                                value.disclosure_version, value.source_ip, value.user_agent, cursor.lastrowid)
        finally:
            self._close(connection)

    @staticmethod
    def _consent_event(row: sqlite3.Row) -> ConsentEvent:
        return ConsentEvent(
            row["phone_number"], ConsentEventType(row["event_type"]), datetime.fromisoformat(row["occurred_at"]),
            row["method"], row["disclosure_version"], row["source_ip"], row["user_agent"], row["identifier"],
        )

    def list_consent_events(self, phone_number: str) -> list[ConsentEvent]:
        connection = self._connect()
        try:
            rows = connection.execute("""
                SELECT * FROM consent_events WHERE phone_number = ?
                ORDER BY occurred_at, identifier
            """, (phone_number,)).fetchall()
            return [self._consent_event(row) for row in rows]
        finally:
            self._close(connection)

    def consent_summary(self, phone_number: str) -> ConsentSummary:
        events = self.list_consent_events(phone_number)
        status = ConsentStatus.NONE
        requested_at = confirmed_at = opted_out_at = None
        method = disclosure_version = None
        for event in events:
            method, disclosure_version = event.method, event.disclosure_version
            if event.event_type is ConsentEventType.OPT_IN_REQUESTED:
                status, requested_at, confirmed_at = ConsentStatus.PENDING, event.occurred_at, None
            elif event.event_type is ConsentEventType.CONSENT_CONFIRMED:
                status, confirmed_at, opted_out_at = ConsentStatus.ACTIVE, event.occurred_at, None
            elif event.event_type is ConsentEventType.OPTED_OUT:
                status, opted_out_at = ConsentStatus.OPTED_OUT, event.occurred_at
        return ConsentSummary(phone_number, status, requested_at, confirmed_at, opted_out_at, method, disclosure_version)

    def ping(self) -> bool:
        connection = self._connect()
        try:
            return connection.execute("SELECT 1").fetchone()[0] == 1
        finally:
            self._close(connection)

    def update_heartbeat(self, value: ServiceHeartbeat) -> ServiceHeartbeat:
        started_at = value.started_at.astimezone(timezone.utc)
        heartbeat_at = value.heartbeat_at.astimezone(timezone.utc)
        connection = self._connect()
        try:
            connection.execute("""
                INSERT INTO service_heartbeats VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(service_name) DO UPDATE SET started_at=excluded.started_at,
                    heartbeat_at=excluded.heartbeat_at, status=excluded.status, details=excluded.details
            """, (value.service_name, started_at.isoformat(), heartbeat_at.isoformat(), value.status, value.details))
            connection.commit()
            return ServiceHeartbeat(value.service_name, started_at, heartbeat_at, value.status, value.details)
        finally:
            self._close(connection)

    def get_heartbeat(self, service_name: str) -> ServiceHeartbeat | None:
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM service_heartbeats WHERE service_name = ?", (service_name,)).fetchone()
            return ServiceHeartbeat(
                row["service_name"], datetime.fromisoformat(row["started_at"]),
                datetime.fromisoformat(row["heartbeat_at"]), row["status"], row["details"],
            ) if row else None
        finally:
            self._close(connection)

    @staticmethod
    def _profile(row: sqlite3.Row) -> UserProfile:
        windows = json.loads(row["notification_windows"])
        return UserProfile(
            tuple(json.loads(row["preferred_cleaning_days"])), row["typical_available_minutes"],
            DayPeriod(row["day_period"]), tuple((time.fromisoformat(a), time.fromisoformat(b)) for a, b in windows),
            row["cleanliness_target"], HouseholdType(row["household_type"]), row["timezone"],
            datetime.fromisoformat(row["updated_at"]),
        )

    def get_user_profile(self) -> UserProfile:
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM user_profile WHERE singleton = 1").fetchone()
            return self._profile(row) if row else UserProfile()
        finally:
            self._close(connection)

    def save_user_profile(self, value: UserProfile) -> UserProfile:
        updated = value.updated_at or datetime.now(timezone.utc)
        stored = UserProfile(value.preferred_cleaning_days, value.typical_available_minutes, value.day_period,
                             value.notification_windows, value.cleanliness_target, value.household_type,
                             value.timezone, updated)
        connection = self._connect()
        try:
            connection.execute("""INSERT INTO user_profile VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(singleton) DO UPDATE SET preferred_cleaning_days=excluded.preferred_cleaning_days,
                typical_available_minutes=excluded.typical_available_minutes, day_period=excluded.day_period,
                notification_windows=excluded.notification_windows, cleanliness_target=excluded.cleanliness_target,
                household_type=excluded.household_type, timezone=excluded.timezone, updated_at=excluded.updated_at""", (
                json.dumps(stored.preferred_cleaning_days), stored.typical_available_minutes, stored.day_period.value,
                json.dumps([(a.isoformat(), b.isoformat()) for a, b in stored.notification_windows]),
                stored.cleanliness_target, stored.household_type.value, stored.timezone, updated.isoformat()))
            connection.commit()
            return stored
        finally:
            self._close(connection)

    def add_behavior_signal(self, value: BehaviorSignal) -> BehaviorSignal:
        occurred = value.occurred_at.astimezone(timezone.utc)
        connection = self._connect()
        try:
            cursor = connection.execute("INSERT INTO behavior_signals(signal_type,occurred_at,maintenance_item_id,duration_minutes) VALUES(?,?,?,?)",
                (value.signal_type.value, occurred.isoformat(), value.maintenance_item_id, value.duration_minutes))
            connection.commit()
            return BehaviorSignal(value.signal_type, occurred, value.maintenance_item_id, value.duration_minutes, cursor.lastrowid)
        finally: self._close(connection)

    def list_behavior_signals(self) -> list[BehaviorSignal]:
        connection = self._connect()
        try:
            rows = connection.execute("SELECT * FROM behavior_signals ORDER BY occurred_at, identifier").fetchall()
            return [BehaviorSignal(SignalType(r["signal_type"]), datetime.fromisoformat(r["occurred_at"]), r["maintenance_item_id"], r["duration_minutes"], r["identifier"]) for r in rows]
        finally: self._close(connection)

    def add_recommendation_feedback(self, value: RecommendationFeedback) -> RecommendationFeedback:
        occurred = value.occurred_at.astimezone(timezone.utc)
        connection = self._connect()
        try:
            cursor = connection.execute("INSERT INTO recommendation_feedback(maintenance_item_id,feedback,occurred_at) VALUES(?,?,?)",
                (value.maintenance_item_id, value.feedback.value, occurred.isoformat()))
            connection.commit()
            return RecommendationFeedback(value.maintenance_item_id, value.feedback, occurred, cursor.lastrowid)
        finally: self._close(connection)

    def list_recommendation_feedback(self) -> list[RecommendationFeedback]:
        connection = self._connect()
        try:
            rows = connection.execute("SELECT * FROM recommendation_feedback ORDER BY occurred_at, identifier").fetchall()
            return [RecommendationFeedback(r["maintenance_item_id"], FeedbackType(r["feedback"]), datetime.fromisoformat(r["occurred_at"]), r["identifier"]) for r in rows]
        finally: self._close(connection)

    def save_inference(self, value: InferredPreference) -> InferredPreference:
        connection = self._connect()
        try:
            connection.execute("""INSERT INTO inferred_preferences(key,value,evidence_count,explanation,status) VALUES(?,?,?,?,?)
                ON CONFLICT(key,value) DO UPDATE SET evidence_count=excluded.evidence_count, explanation=excluded.explanation""",
                (value.key, value.value, value.evidence_count, value.explanation, value.status.value))
            connection.commit()
            row = connection.execute("SELECT * FROM inferred_preferences WHERE key=? AND value=?", (value.key,value.value)).fetchone()
            return self._inference(row)
        finally: self._close(connection)

    @staticmethod
    def _inference(row: sqlite3.Row) -> InferredPreference:
        return InferredPreference(row["key"], row["value"], row["evidence_count"], row["explanation"], InferenceStatus(row["status"]), row["identifier"])

    def list_inferences(self) -> list[InferredPreference]:
        connection = self._connect()
        try: return [self._inference(r) for r in connection.execute("SELECT * FROM inferred_preferences ORDER BY identifier").fetchall()]
        finally: self._close(connection)

    def update_inference_status(self, identifier: int, status: str) -> InferredPreference | None:
        parsed = InferenceStatus(status)
        connection = self._connect()
        try:
            connection.execute("UPDATE inferred_preferences SET status=? WHERE identifier=?", (parsed.value, identifier)); connection.commit()
            row = connection.execute("SELECT * FROM inferred_preferences WHERE identifier=?", (identifier,)).fetchone()
            return self._inference(row) if row else None
        finally: self._close(connection)

    def export_user_data(self) -> dict:
        from dataclasses import asdict
        return {"profile": asdict(self.get_user_profile()), "behavior_signals": [asdict(x) for x in self.list_behavior_signals()],
                "feedback": [asdict(x) for x in self.list_recommendation_feedback()], "inferences": [asdict(x) for x in self.list_inferences()]}

    def delete_user_data(self) -> None:
        connection = self._connect()
        try:
            connection.executescript("DELETE FROM user_profile; DELETE FROM behavior_signals; DELETE FROM recommendation_feedback; DELETE FROM inferred_preferences;")
            connection.commit()
        finally: self._close(connection)
