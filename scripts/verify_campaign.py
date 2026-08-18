"""Fail-closed publication checks for the public SMS campaign site."""

from __future__ import annotations

import argparse
import re
import ssl
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_MARKERS = ("REPLACE_", "example.com", "5550000000")
CAMPAIGN_FILES = ("index.html", "privacy.html", "terms.html", "site-config.js", "campaign-submission.md")


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.links: list[str] = []

    def handle_data(self, data: str) -> None:
        self.text.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

    @property
    def normalized_text(self) -> str:
        return " ".join(" ".join(self.text).split())


def parse_page(source: str) -> PageParser:
    parser = PageParser()
    parser.feed(source)
    return parser


def parse_site_config(source: str) -> dict[str, str]:
    return dict(re.findall(r"^\s*([A-Za-z][A-Za-z0-9]*):\s*\"([^\"]*)\"", source, re.MULTILINE))


def parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def normalized_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    return f"+{digits}" if digits else ""


def is_placeholder(value: str) -> bool:
    compact = re.sub(r"\D", "", value)
    return any(marker.lower() in value.lower() for marker in PLACEHOLDER_MARKERS[:2]) or "5550000000" in compact


def require_text(errors: list[str], page: str, text: str, required: tuple[str, ...]) -> None:
    for phrase in required:
        if phrase not in text:
            errors.append(f"{page}: missing required text: {phrase!r}")


def audit_source(docs: Path, env_file: Path) -> list[str]:
    errors: list[str] = []
    missing = [name for name in CAMPAIGN_FILES if not (docs / name).is_file()]
    if missing:
        return [f"missing campaign file: {name}" for name in missing]

    sources = {name: (docs / name).read_text(encoding="utf-8") for name in CAMPAIGN_FILES}
    config = parse_site_config(sources["site-config.js"])
    required_config = ("brandName", "smsNumber", "optInKeyword", "messageFrequency", "supportEmail", "publicSiteUrl")
    for key in required_config:
        if not config.get(key):
            errors.append(f"site-config.js: missing {key}")
        elif is_placeholder(config[key]):
            errors.append(f"site-config.js: {key} is still a placeholder")

    if config.get("brandName") != "Project Whack-a-Mole":
        errors.append("site-config.js: brandName must be 'Project Whack-a-Mole'")
    if config.get("optInKeyword") != "START":
        errors.append("site-config.js: optInKeyword must be START")
    if config.get("messageFrequency") != "Up to 2 messages/day; frequency varies.":
        errors.append("site-config.js: messageFrequency does not match the SMS implementation")
    if not re.fullmatch(r"\+1\d{10}", normalized_phone(config.get("smsNumber", ""))):
        errors.append("site-config.js: smsNumber must be a real US E.164 number")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", config.get("supportEmail", "")):
        errors.append("site-config.js: supportEmail must be a valid monitored address")
    public_url = config.get("publicSiteUrl", "")
    parsed_public_url = urlparse(public_url)
    if parsed_public_url.scheme != "https" or not parsed_public_url.netloc:
        errors.append("site-config.js: publicSiteUrl must be a public HTTPS URL")

    pages = {name: parse_page(sources[name]) for name in ("index.html", "privacy.html", "terms.html")}
    require_text(errors, "index.html", pages["index.html"].normalized_text, (
        "Project Whack-a-Mole", "START", "Up to 2 messages/day; frequency varies.", "Message and data rates may apply",
        "Reply HELP for help", "Reply STOP to unsubscribe",
    ))
    for href in ("privacy.html", "terms.html"):
        if href not in pages["index.html"].links:
            errors.append(f"index.html: missing link to {href}")

    require_text(errors, "privacy.html", pages["privacy.html"].normalized_text, (
        "Information we collect", "How we use information", "Up to 2 messages/day; frequency varies.",
        "Message and data rates may apply", "Reply STOP", "Reply HELP",
        "We do not sell, rent, or share mobile telephone numbers, SMS opt-in data, or SMS consent with third parties or affiliates for marketing or promotional purposes",
        "Contact us",
    ))
    require_text(errors, "terms.html", pages["terms.html"].normalized_text, (
        "Service description", "Up to 2 messages/day; frequency varies.", "Reply STOP", "Reply HELP",
        "Wireless carriers are not liable for delayed or undelivered messages",
        "Message and data rates may apply", "limitation of liability", "Contact",
    ))

    for name, source in sources.items():
        if name == "site-config.js":
            continue
        if "REPLACE_" in source:
            errors.append(f"{name}: contains unresolved REPLACE_ values")

    if not env_file.is_file():
        errors.append(f"environment file not found: {env_file}")
        return errors
    env = parse_env(env_file)
    expected = {
        "SMS_BRAND_NAME": config.get("brandName", ""),
        "SMS_MESSAGE_FREQUENCY": config.get("messageFrequency", ""),
        "SMS_SUPPORT_EMAIL": config.get("supportEmail", ""),
        "TWILIO_FROM_NUMBER": normalized_phone(config.get("smsNumber", "")),
        "SMS_PRIVACY_URL": urljoin(public_url.rstrip("/") + "/", "privacy.html"),
        "SMS_TERMS_URL": urljoin(public_url.rstrip("/") + "/", "terms.html"),
    }
    for key, expected_value in expected.items():
        actual = env.get(key)
        if not actual:
            errors.append(f"{env_file.name}: missing {key}")
        elif actual != expected_value:
            errors.append(f"{env_file.name}: {key} does not match the public site")
    return errors


def verify_live(base_url: str, timeout: float = 15.0) -> list[str]:
    errors: list[str] = []
    if urlparse(base_url).scheme != "https":
        return ["live base URL must use HTTPS"]
    expected = {
        "index.html": "Project Whack-a-Mole",
        "privacy.html": "Privacy Policy",
        "terms.html": "SMS Terms &amp; Conditions",
    }
    context = ssl.create_default_context()
    for path, marker in expected.items():
        url = urljoin(base_url.rstrip("/") + "/", path)
        try:
            request = Request(url, headers={"User-Agent": "Whack-a-Mole publication verifier/1.0"})
            with urlopen(request, timeout=timeout, context=context) as response:
                body = response.read().decode("utf-8")
                if response.status != 200:
                    errors.append(f"{url}: expected HTTP 200, got {response.status}")
                if urlparse(response.url).scheme != "https":
                    errors.append(f"{url}: final response is not HTTPS")
                if marker not in parse_page(body).normalized_text:
                    errors.append(f"{url}: response does not contain {marker!r}")
        except Exception as exc:  # pragma: no cover - exercised against a deployed site
            errors.append(f"{url}: {type(exc).__name__}: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=ROOT / "docs")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--live-base-url", help="Also require public HTTPS HTTP 200 responses")
    args = parser.parse_args()

    errors = audit_source(args.docs, args.env_file)
    if args.live_base_url:
        errors.extend(verify_live(args.live_base_url))
    if errors:
        print("Campaign publication verification FAILED:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("Campaign publication verification PASSED")
    print("- source disclosures and policy links are present")
    print("- public campaign values match the runtime environment")
    if args.live_base_url:
        print("- landing, Privacy, and Terms returned HTTP 200 over HTTPS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
