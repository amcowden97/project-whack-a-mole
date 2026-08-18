import re
import shutil
from pathlib import Path
from urllib.parse import urljoin

from scripts.verify_campaign import audit_source, normalized_phone, parse_page, parse_site_config
from whackamole.messaging import ComplianceTemplates


ROOT = Path(__file__).resolve().parents[1]


def test_public_pages_have_required_review_content() -> None:
    index = parse_page((ROOT / "docs/index.html").read_text(encoding="utf-8"))
    for required in (
        "Project Whack-a-Mole", "START", "Up to 2 messages/day; frequency varies.",
        "Message and data rates may apply", "Reply HELP for help", "Reply STOP to unsubscribe",
    ):
        assert required in index.normalized_text
    assert {"privacy.html", "terms.html"}.issubset(index.links)


def test_site_config_is_machine_readable() -> None:
    config = parse_site_config((ROOT / "docs/site-config.js").read_text(encoding="utf-8"))
    assert config["brandName"] == "Project Whack-a-Mole"
    assert config["optInKeyword"] == "START"
    assert config["messageFrequency"] == "Up to 2 messages/day; frequency varies."
    assert normalized_phone("+1 (555) 123-4567") == "+15551234567"


def test_live_campaign_values_fit_twilio_keyword_messages() -> None:
    config = parse_site_config((ROOT / "docs/site-config.js").read_text(encoding="utf-8"))
    base_url = config["publicSiteUrl"].rstrip("/") + "/"
    templates = ComplianceTemplates(
        config["brandName"],
        config["messageFrequency"],
        config["supportEmail"],
        urljoin(base_url, "privacy.html"),
        urljoin(base_url, "terms.html"),
    )
    assert len(templates.opt_in_request()) <= 320
    assert len(templates.help()) <= 320
    assert normalized_phone(config["smsNumber"]) == "+18155975338"


def test_publication_gate_reports_draft_placeholders(tmp_path: Path) -> None:
    draft_docs = tmp_path / "docs"
    shutil.copytree(ROOT / "docs", draft_docs)
    config_path = draft_docs / "site-config.js"
    config = config_path.read_text(encoding="utf-8")
    replacements = {
        "smsNumber": "+1 (555) 000-0000",
        "supportEmail": "REPLACE_WITH_SUPPORT_EMAIL",
        "publicSiteUrl": "REPLACE_WITH_PUBLIC_SITE_URL",
    }
    for key, value in replacements.items():
        config = re.sub(rf'({key}:\s*)"[^"]*"', rf'\1"{value}"', config)
    config_path.write_text(config, encoding="utf-8")
    errors = audit_source(draft_docs, tmp_path / ".env")
    assert any("smsNumber is still a placeholder" in error for error in errors)
    assert any("supportEmail is still a placeholder" in error for error in errors)
    assert any("publicSiteUrl is still a placeholder" in error for error in errors)
    assert any("environment file not found" in error for error in errors)
