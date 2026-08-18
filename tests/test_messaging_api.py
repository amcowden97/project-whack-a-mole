from whackamole.api import create_app
from whackamole.config import Settings
from whackamole.domain import Area, DecayModel, MaintenanceItem
from whackamole.messaging import RecordingSMSProvider
from datetime import timedelta
from fastapi.testclient import TestClient


def test_preferences_history_and_sms_webhook(repository) -> None:
    repository.add_area(Area("kitchen", "Kitchen"))
    repository.add_item(MaintenanceItem("dishwasher", "kitchen", "Run dishwasher", DecayModel.LINEAR, timedelta(days=1)))
    provider = RecordingSMSProvider()
    app = create_app(repository, Settings(database_path=":memory:", validate_twilio_signatures=False), provider)
    client = TestClient(app)
    phone = "+15551234567"
    response = client.put(f"/messaging/preferences/{phone}", json={
        "morning_enabled": True, "evening_enabled": True, "morning_time": "08:30:00",
        "evening_time": "19:00:00", "timezone": "America/Los_Angeles", "daily_minutes": 10,
    })
    assert response.status_code == 200
    assert client.get(f"/messaging/preferences/{phone}").json()["timezone"] == "America/Los_Angeles"
    client.post("/sms/webhook", content="From=%2B15551234567&Body=START&MessageSid=SMSTART")
    client.post("/sms/webhook", content="From=%2B15551234567&Body=YES&MessageSid=SMYES")
    response = client.post(
        "/sms/webhook", content="From=%2B15551234567&Body=Did+the+dishes&MessageSid=SM123",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 200
    assert provider.sent and "Kitchen health is now 100%" in provider.sent[-1][1]
    history = client.get(f"/messaging/history/{phone}").json()
    assert len(history) == 6


def test_webhook_requires_signature_when_enabled(repository) -> None:
    provider = RecordingSMSProvider()
    settings = Settings(database_path=":memory:", twilio_auth_token="secret", validate_twilio_signatures=True)
    client = TestClient(create_app(repository, settings, provider))
    assert client.post("/sms/webhook", content="From=x&Body=y").status_code == 403
