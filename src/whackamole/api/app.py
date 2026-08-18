import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from starlette.concurrency import run_in_threadpool

from whackamole import __version__
from whackamole.api.schemas import (
    AreaInput, BehaviorSignalInput, CompletionInput, FeedbackInput, InferenceDecisionInput,
    ItemInput, PreferencesInput, UserProfileInput,
)
from whackamole.config import Settings, configure_logging, masked_phone
from whackamole.domain import (
    Area, BehaviorSignal, Completion, DeliveryStatus, FeedbackType, InferenceStatus,
    MaintenanceItem, MessagingPreferences, RecommendationFeedback, ServiceHeartbeat,
    SignalType, UserProfile,
)
from whackamole.messaging import (
    CoachService, ComplianceService, ComplianceTemplates, ConsentRequiredError,
    NotificationScheduler, SMSProvider, TwilioSMSProvider, UnavailableSMSProvider,
)
from whackamole.messaging.providers import valid_twilio_signature
from whackamole.repositories import Repository, SQLiteRepository
from whackamole.services import HealthService, RecoveryPlanner, UserIntelligenceService
from whackamole.coaching import CoachingContext, CoachingService

logger = logging.getLogger(__name__)


def create_app(repository: Repository | None = None, settings: Settings | None = None,
               sms_provider: SMSProvider | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    settings.validate("api")
    configure_logging(settings, "api")
    repository = repository or SQLiteRepository(settings.database_path)
    repository.initialize()
    if sms_provider is None and settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number:
        settings.validate_sms_compliance()
        callback = f"{settings.public_base_url.rstrip('/')}/sms/status" if settings.public_base_url else None
        sms_provider = TwilioSMSProvider(
            settings.twilio_account_sid, settings.twilio_auth_token, settings.twilio_from_number, callback,
        )
    sms_provider = sms_provider or UnavailableSMSProvider()
    coach = CoachService(repository, sms_provider, brand_name=settings.sms_brand_name)
    coaching = CoachingService(repository)
    compliance = ComplianceService(repository, sms_provider, ComplianceTemplates(
        settings.sms_brand_name, settings.sms_message_frequency, settings.sms_support_email,
        settings.sms_privacy_url, settings.sms_terms_url, settings.sms_disclosure_version,
    ), coach, {
        "morning_time": settings.default_morning_time,
        "evening_time": settings.default_evening_time,
        "timezone": settings.timezone,
        "quiet_hours_start": settings.default_quiet_hours_start,
        "quiet_hours_end": settings.default_quiet_hours_end,
        "daily_minutes": settings.default_daily_minutes,
    })

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        started_at = datetime.now(timezone.utc)
        repository.update_heartbeat(ServiceHeartbeat("api", started_at, started_at, "running"))
        logger.info("api_started", extra={"event": "service.start", "service": "api"})
        try:
            yield
        finally:
            stopped_at = datetime.now(timezone.utc)
            repository.update_heartbeat(ServiceHeartbeat("api", started_at, stopped_at, "stopped"))
            logger.info("api_stopped", extra={"event": "service.stop", "service": "api"})

    app = FastAPI(title="Project Whack-a-Mole API", version=__version__, lifespan=lifespan)
    app.state.repository = repository
    app.state.coach = coach
    app.state.coaching = coaching
    app.state.compliance = compliance

    def checked_at(value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise HTTPException(422, "at must include timezone information")
        return value

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(_: Request, exc: sqlite3.IntegrityError) -> JSONResponse:
        logger.info("Database constraint rejected request: %s", exc)
        message = "Resource already exists" if "UNIQUE" in str(exc) else "Related resource does not exist"
        return JSONResponse(status_code=409, content={"detail": message})

    @app.exception_handler(ConsentRequiredError)
    async def consent_required(_: Request, exc: ConsentRequiredError) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_request_error", exc_info=exc, extra={
            "event": "api.error", "method": request.method, "path": request.url.path,
        })
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    @app.get("/areas")
    def list_areas() -> list[Area]:
        return repository.list_areas()

    @app.post("/areas", status_code=201)
    def create_area(body: AreaInput) -> Area:
        return repository.add_area(Area(body.identifier, body.display_name, body.weight))

    @app.get("/maintenance-items")
    def list_items(area_id: str | None = None) -> list[MaintenanceItem]:
        return repository.list_items(area_id)

    @app.post("/maintenance-items", status_code=201)
    def create_item(body: ItemInput) -> MaintenanceItem:
        if repository.get_area(body.area_id) is None:
            raise HTTPException(404, "Area not found")
        return repository.add_item(MaintenanceItem(
            body.identifier, body.area_id, body.display_name, body.decay_model,
            timedelta(hours=body.expected_interval_hours), body.weight, body.estimated_completion_minutes,
        ))

    @app.post("/maintenance-items/{item_id}/completions", status_code=201)
    def record_completion(item_id: str, body: CompletionInput) -> Completion:
        item = repository.get_item(item_id)
        if item is None:
            raise HTTPException(404, "Maintenance item not found")
        completed_at = body.completed_at or datetime.now(timezone.utc)
        if completed_at.tzinfo is None:
            raise HTTPException(422, "completed_at must include timezone information")
        result = repository.add_completion(Completion(item_id, completed_at, body.method, body.notes))
        repository.add_behavior_signal(BehaviorSignal(SignalType.COMPLETED, completed_at, item_id,
                                                       item.estimated_completion_minutes))
        return result

    @app.get("/completions")
    def list_completions(area_id: str | None = None, limit: int = Query(default=100, ge=1, le=500)) -> list[Completion]:
        if area_id is not None and repository.get_area(area_id) is None:
            raise HTTPException(404, "Area not found")
        return repository.list_completions(area_id, limit)

    @app.get("/health")
    def current_health(at: datetime | None = None) -> object:
        now = datetime.now(timezone.utc)
        try:
            snapshot = HealthService(repository).snapshot(checked_at(at))
        except sqlite3.Error as exc:
            logger.error("health_database_failed", extra={"event": "health.database", "error": str(exc)})
            return JSONResponse(status_code=503, content={
                "status": "unhealthy", "api": {"status": "ok"},
                "database": {"status": "error"}, "scheduler": {"status": "unknown"},
                "version": __version__, "timestamp": now.isoformat(),
            })
        heartbeat = repository.get_heartbeat("scheduler")
        if heartbeat is None:
            scheduler = {"status": "not_started", "heartbeat_at": None, "age_seconds": None}
        else:
            age_seconds = max(0, (now - heartbeat.heartbeat_at).total_seconds())
            status = heartbeat.status if age_seconds <= settings.scheduler_stale_seconds else "stale"
            scheduler = {
                "status": status, "heartbeat_at": heartbeat.heartbeat_at.isoformat(),
                "age_seconds": round(age_seconds, 1),
            }
        operational_status = "healthy" if scheduler["status"] == "running" else "degraded"
        return {
            "status": operational_status,
            "api": {"status": "ok"},
            "database": {"status": "ok"},
            "scheduler": scheduler,
            "version": __version__,
            "timestamp": now.isoformat(),
            "calculated_at": snapshot.calculated_at,
            "home_health": snapshot.home_health,
            "area_health": snapshot.area_health,
            "maintenance_health": snapshot.maintenance_health,
        }

    @app.get("/health/live")
    def live() -> dict:
        return {"status": "ok", "service": "api"}

    @app.get("/ready")
    @app.get("/health/ready")
    def ready() -> dict:
        try:
            if repository.ping():
                return {"status": "ready", "service": "api", "database": "ok"}
        except sqlite3.Error as exc:
            logger.error("database_readiness_failed", extra={"event": "health.database", "error": str(exc)})
        raise HTTPException(503, "Database is not ready")

    @app.get("/health/scheduler")
    def scheduler_health() -> dict:
        heartbeat = repository.get_heartbeat("scheduler")
        now = datetime.now(timezone.utc)
        if heartbeat is None:
            raise HTTPException(503, "Scheduler has not reported a heartbeat")
        age_seconds = max(0, (now - heartbeat.heartbeat_at).total_seconds())
        payload = {
            "status": heartbeat.status, "heartbeat_at": heartbeat.heartbeat_at.isoformat(),
            "age_seconds": round(age_seconds, 1),
        }
        if heartbeat.status not in {"running", "degraded"} or age_seconds > settings.scheduler_stale_seconds:
            raise HTTPException(503, detail=payload)
        return payload

    @app.get("/areas/{area_id}/health")
    def current_area_health(area_id: str, at: datetime | None = None) -> dict:
        if repository.get_area(area_id) is None:
            raise HTTPException(404, "Area not found")
        snapshot = HealthService(repository).snapshot(checked_at(at))
        return {"calculated_at": snapshot.calculated_at, "area_id": area_id, "health": snapshot.area_health[area_id]}

    @app.get("/recovery-recommendations")
    def recommendations(at: datetime | None = None, limit: int | None = Query(default=None, ge=1)) -> dict:
        snapshot = HealthService(repository).snapshot(checked_at(at))
        actions = RecoveryPlanner(repository).recommend(snapshot, limit, checked_at(at))
        return {"calculated_at": snapshot.calculated_at, "current_home_health": snapshot.home_health, "actions": actions}

    @app.get("/coach/daily-briefing")
    def daily_briefing(phone_number: str | None = None, at: datetime | None = None,
                       minutes: int = Query(default=15, ge=1, le=240)) -> object:
        now = checked_at(at) or datetime.now(timezone.utc)
        preferences = repository.get_preferences(phone_number) if phone_number else None
        context = CoachingContext(
            now, phone_number, preferences.timezone if preferences else settings.timezone,
            preferences.daily_minutes if preferences and minutes == 15 else minutes,
            preferences.quiet_hours_start.isoformat() if preferences and preferences.quiet_hours_start else None,
            preferences.quiet_hours_end.isoformat() if preferences and preferences.quiet_hours_end else None,
        )
        return coaching.daily_briefing(context)

    @app.get("/coach/weekly-report")
    def weekly_report(phone_number: str | None = None, at: datetime | None = None,
                      minutes: int = Query(default=30, ge=1, le=240)) -> object:
        now = checked_at(at) or datetime.now(timezone.utc)
        preferences = repository.get_preferences(phone_number) if phone_number else None
        return coaching.weekly_report(CoachingContext(
            now, phone_number, preferences.timezone if preferences else settings.timezone, minutes,
        ))

    @app.get("/coach/profile")
    def coaching_profile(phone_number: str | None = None, at: datetime | None = None) -> object:
        return coaching.habit_profile(phone_number, checked_at(at) or datetime.now(timezone.utc))

    @app.get("/coach/forecast")
    def coaching_forecast(at: datetime | None = None,
                          horizon_days: int = Query(default=3, ge=1, le=30)) -> object:
        now = checked_at(at) or datetime.now(timezone.utc)
        return {"generated_at": now, "horizon_days": horizon_days, "areas": coaching.forecasts(now, horizon_days)}

    @app.post("/coach/understand-completion")
    def understand_completion(body: str = Query(min_length=1)) -> object:
        return coaching.understand_completion(body)

    @app.get("/messaging/preferences/{phone_number}")
    def get_preferences(phone_number: str) -> MessagingPreferences:
        value = repository.get_preferences(phone_number)
        if value is None:
            raise HTTPException(404, "Messaging preferences not found")
        return value

    @app.put("/messaging/preferences/{phone_number}")
    def save_preferences(phone_number: str, body: PreferencesInput) -> MessagingPreferences:
        try:
            value = MessagingPreferences(phone_number=phone_number, **body.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return repository.save_preferences(value)

    @app.get("/user/profile")
    def get_user_profile() -> UserProfile:
        return repository.get_user_profile()

    @app.put("/user/profile")
    def save_user_profile(body: UserProfileInput) -> UserProfile:
        try:
            return repository.save_user_profile(UserProfile(**body.model_dump()))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/user/behavior", status_code=201)
    def record_behavior(body: BehaviorSignalInput) -> BehaviorSignal:
        if body.maintenance_item_id and repository.get_item(body.maintenance_item_id) is None:
            raise HTTPException(404, "Maintenance item not found")
        occurred = body.occurred_at or datetime.now(timezone.utc)
        return repository.add_behavior_signal(BehaviorSignal(body.signal_type, occurred,
                                                               body.maintenance_item_id, body.duration_minutes))

    @app.get("/user/behavior/summary")
    def behavior_summary() -> dict:
        return UserIntelligenceService(repository).aggregate()

    @app.post("/recommendations/{item_id}/feedback", status_code=201)
    def recommendation_feedback(item_id: str, body: FeedbackInput) -> RecommendationFeedback:
        if repository.get_item(item_id) is None:
            raise HTTPException(404, "Maintenance item not found")
        occurred = body.occurred_at or datetime.now(timezone.utc)
        result = repository.add_recommendation_feedback(RecommendationFeedback(item_id, body.feedback, occurred))
        if body.feedback == FeedbackType.NOT_TODAY:
            repository.add_behavior_signal(BehaviorSignal(SignalType.DEFERRED, occurred, item_id))
        elif body.feedback == FeedbackType.ALREADY_DONE:
            item = repository.get_item(item_id)
            repository.add_completion(Completion(item_id, occurred, "recommendation_feedback"))
            repository.add_behavior_signal(BehaviorSignal(SignalType.COMPLETED, occurred, item_id,
                                                           item.estimated_completion_minutes if item else None))
        return result

    @app.get("/user/inferences")
    def inferred_preferences(refresh: bool = True) -> list:
        service = UserIntelligenceService(repository)
        if refresh:
            service.refresh_inferences()
        return repository.list_inferences()

    @app.put("/user/inferences/{identifier}")
    def decide_inference(identifier: int, body: InferenceDecisionInput) -> object:
        result = repository.update_inference_status(
            identifier, InferenceStatus.CONFIRMED.value if body.confirmed else InferenceStatus.REJECTED.value)
        if result is None:
            raise HTTPException(404, "Inferred preference not found")
        return result

    @app.get("/user/insights")
    def habit_insights(at: datetime | None = None) -> object:
        checked = checked_at(at)
        snapshot = HealthService(repository).snapshot(checked)
        return UserIntelligenceService(repository).insights(snapshot, checked)

    @app.get("/user/data-export")
    def export_user_data() -> dict:
        return repository.export_user_data()

    @app.delete("/user/data", status_code=204)
    def delete_user_data() -> Response:
        repository.delete_user_data()
        return Response(status_code=204)

    @app.get("/messaging/history/{phone_number}")
    def message_history(phone_number: str, limit: int = Query(default=100, ge=1, le=500)) -> list:
        return repository.list_messages(phone_number, limit)

    @app.get("/messaging/consent/{phone_number}")
    def consent_history(phone_number: str) -> dict:
        return {
            "summary": repository.consent_summary(phone_number),
            "events": repository.list_consent_events(phone_number),
        }

    @app.post("/messaging/{phone_number}/morning", status_code=201)
    def send_morning(phone_number: str, at: datetime | None = None) -> object:
        preferences = repository.get_preferences(phone_number) or MessagingPreferences(phone_number)
        return coach.send_morning(phone_number, checked_at(at) or datetime.now(timezone.utc), preferences.daily_minutes)

    @app.post("/messaging/{phone_number}/evening", status_code=201)
    def send_evening(phone_number: str, at: datetime | None = None) -> object:
        return coach.send_evening(phone_number, checked_at(at) or datetime.now(timezone.utc))

    @app.post("/messaging/run-scheduled")
    def run_scheduled(at: datetime | None = None) -> dict:
        sent = NotificationScheduler(repository, coach).run_pending(checked_at(at))
        return {"sent": sent}

    async def form_parameters(request: Request) -> dict[str, str]:
        values = parse_qs((await request.body()).decode(), keep_blank_values=True)
        return {key: entries[-1] for key, entries in values.items()}

    def validate_twilio(request: Request, parameters: dict[str, str]) -> None:
        if not settings.validate_twilio_signatures:
            return
        if not settings.twilio_auth_token:
            raise HTTPException(503, "Twilio webhook validation is not configured")
        signature = request.headers.get("X-Twilio-Signature", "")
        url = f"{settings.public_base_url.rstrip('/')}{request.url.path}" if settings.public_base_url else str(request.url)
        if not valid_twilio_signature(url, parameters, signature, settings.twilio_auth_token):
            raise HTTPException(403, "Invalid Twilio signature")

    @app.post("/sms/webhook")
    async def sms_webhook(request: Request) -> Response:
        parameters = await form_parameters(request)
        validate_twilio(request, parameters)
        phone = parameters.get("From", "")
        body = parameters.get("Body", "")
        if not phone or not body.strip():
            raise HTTPException(422, "From and Body are required")
        logger.info("incoming_sms", extra={
            "event": "sms.inbound", "phone": masked_phone(phone),
            "provider_message_id": parameters.get("MessageSid"),
            "has_opt_out_type": bool(parameters.get("OptOutType")),
        })
        await run_in_threadpool(
            compliance.process_inbound, phone, body, None, parameters.get("MessageSid"),
            request.client.host if request.client else None, request.headers.get("User-Agent"),
            parameters.get("OptOutType") in {"START", "STOP", "HELP"},
        )
        return Response("<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response/>", media_type="application/xml")

    @app.post("/sms/status", status_code=204)
    async def sms_status(request: Request) -> Response:
        parameters = await form_parameters(request)
        validate_twilio(request, parameters)
        message_sid = parameters.get("MessageSid", "")
        raw_status = parameters.get("MessageStatus", "")
        if not message_sid or raw_status not in DeliveryStatus._value2member_map_:
            raise HTTPException(422, "Valid MessageSid and MessageStatus are required")
        repository.update_message_status(message_sid, raw_status)
        return Response(status_code=204)

    dashboard_dir = Path(__file__).with_name("dashboard")
    if dashboard_dir.exists():
        app.mount("/dashboard-assets", StaticFiles(directory=dashboard_dir), name="dashboard-assets")

        @app.get("/", include_in_schema=False)
        def dashboard() -> FileResponse:
            return FileResponse(dashboard_dir / "index.html")

    return app


app = create_app()
