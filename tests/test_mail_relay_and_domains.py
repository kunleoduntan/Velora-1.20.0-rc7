"""Shared mail relay (email works with no per-company SMTP) and web-address suggestions from the company name."""
import smtplib
import pytest

from velora import domains
from velora.exceptions import ValidationError
from velora_notify import channels


class FakeSMTP:
    sent = []
    def __init__(self, host, port, timeout=0, context=None): self.host = host
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, context=None): pass
    def login(self, u, p): pass
    def send_message(self, msg, to_addrs=None): FakeSMTP.sent.append((self.host, msg))


@pytest.fixture(autouse=True)
def _fake(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(channels, "_company_label", lambda: "Acme Foods")


def test_company_without_smtp_uses_platform_relay(monkeypatch):
    monkeypatch.setattr(channels, "platform_relay", lambda: {"host": "relay.velora.test", "from_addr": "no-reply@velora.test", "port": 587})
    monkeypatch.setattr(channels, "settings", lambda: {})
    channels.send_email({"recipient": "a@b.ng", "subject": "Hi", "body": "x", "payload": {}})
    host, msg = FakeSMTP.sent[0]
    assert host == "relay.velora.test"
    assert msg["From"] == "Acme Foods <no-reply@velora.test>"


def test_companys_own_smtp_wins(monkeypatch):
    monkeypatch.setattr(channels, "platform_relay", lambda: {"host": "relay.velora.test", "from_addr": "no-reply@velora.test"})
    monkeypatch.setattr(channels, "settings", lambda: {"email": {"host": "smtp.acme.ng", "from_addr": "ops@acme.ng"}})
    channels.send_email({"recipient": "a@b.ng", "subject": "Hi", "body": "x", "payload": {}})
    assert FakeSMTP.sent[0][0] == "smtp.acme.ng" and FakeSMTP.sent[0][1]["From"] == "ops@acme.ng"


def test_managed_mail_reply_to_company(monkeypatch):
    monkeypatch.setattr(channels, "platform_relay", lambda: {"host": "r.test", "from_addr": "no-reply@velora.test"})
    monkeypatch.setattr(channels, "settings", lambda: {"email": {"reply_to": "accounts@acme.ng"}})
    channels.send_email({"recipient": "a@b.ng", "subject": "Hi", "body": "x", "payload": {}})
    assert FakeSMTP.sent[0][1]["Reply-To"] == "accounts@acme.ng"


def test_nothing_configured_says_who_to_ask(monkeypatch):
    monkeypatch.setattr(channels, "platform_relay", lambda: None)
    monkeypatch.setattr(channels, "settings", lambda: {})
    with pytest.raises(channels.PermanentError, match="platform administrator"):
        channels.send_email({"recipient": "a@b.ng", "subject": "Hi", "body": "x", "payload": {}})


def test_suggest_drops_generic_words():
    s = domains.suggest_domains("Velora Business Solution")
    assert s[0] == "erp.velora.com" and "velora.com" in s
    assert not any("business" in d or "solution" in d for d in s)


def test_suggest_with_base_domain_first_and_ltd_stripped():
    s = domains.suggest_domains("Acme Foods Nigeria Ltd", "velora.app")
    assert s[0] == "acme.velora.app" and "erp.acme.com" in s and "acmefoods.velora.app" in s


def test_suggest_accents_and_all_generic_name():
    assert domains.suggest_domains("Ṣọlá & Sons Limited")[0].endswith(".com")
    assert domains.suggest_domains("Group Holdings Ltd")        # nothing left -> falls back to the full name
    with pytest.raises(ValidationError):
        domains.suggest_domains("  ")
