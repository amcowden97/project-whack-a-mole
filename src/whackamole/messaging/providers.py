import base64
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Protocol
from urllib import parse, request


class SMSProvider(Protocol):
    def send(self, to: str, body: str) -> tuple[str | None, str]: ...


@dataclass
class RecordingSMSProvider:
    sent: list[tuple[str, str]] = field(default_factory=list)

    def send(self, to: str, body: str) -> tuple[str, str]:
        self.sent.append((to, body))
        return f"test-{len(self.sent)}", "sent"


class UnavailableSMSProvider:
    def send(self, to: str, body: str) -> tuple[str | None, str]:
        raise RuntimeError("SMS delivery is not configured")


class TwilioSMSProvider:
    def __init__(self, account_sid: str, auth_token: str, from_number: str, status_callback_url: str | None = None) -> None:
        if not account_sid or not auth_token or not from_number:
            raise ValueError("Twilio account SID, auth token, and from number are required")
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.status_callback_url = status_callback_url

    def send(self, to: str, body: str) -> tuple[str | None, str]:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        fields = {"To": to, "From": self.from_number, "Body": body}
        if self.status_callback_url:
            fields["StatusCallback"] = self.status_callback_url
        payload = parse.urlencode(fields).encode()
        call = request.Request(url, data=payload, method="POST")
        credentials = base64.b64encode(f"{self.account_sid}:{self.auth_token}".encode()).decode()
        call.add_header("Authorization", f"Basic {credentials}")
        call.add_header("Content-Type", "application/x-www-form-urlencoded")
        with request.urlopen(call, timeout=15) as response:
            result = json.loads(response.read())
        return result.get("sid"), result.get("status", "queued")


def valid_twilio_signature(url: str, parameters: dict[str, str], signature: str, auth_token: str) -> bool:
    value = url + "".join(key + parameters[key] for key in sorted(parameters))
    expected = base64.b64encode(hmac.new(auth_token.encode(), value.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(expected, signature)
