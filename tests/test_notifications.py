"""Alert sending, checked with stand-ins for WhatsApp and the mail server."""
import json
import smtplib

import httpx
import pytest

import services.notification_service as ns
from database.db_manager import DatabaseManager

LIVE = dict(
    mode="live", smtp_host="mail.test", smtp_user="from@example.test", smtp_password="x",
    email_to=("to@example.test",), whatsapp_on=True, whatsapp_phone_id="111", whatsapp_token="secret-token",
    whatsapp_to=("+1 000-000-0001",),
)


@pytest.fixture
def whatsapp(monkeypatch):
    """pywa runs for real, and only the network below it is replaced."""
    class Server:
        calls, replies = [], []

    server = Server()
    server.calls, server.replies = [], []

    def answer(request):
        server.calls.append((request, json.loads(request.content)))
        reply = server.replies.pop(0) if server.replies else None
        if isinstance(reply, Exception):
            raise reply
        if reply:
            code, error = reply
            return httpx.Response(code, json={"error": error})
        return httpx.Response(200, json={
            "messaging_product": "whatsapp", "contacts": [{"input": "10000000001", "wa_id": "10000000001"}],
            "messages": [{"id": "wamid.1", "message_status": "accepted"}]})

    monkeypatch.setattr(ns, "_http_client", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(ns.time, "sleep", lambda s: None)
    return server


@pytest.fixture
def mail(monkeypatch):
    sent = []

    class FakeSMTP:
        error = None
        def __init__(self, *args, **kwargs): self.secure = False
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self, context): self.secure = True
        def login(self, user, password):
            assert self.secure, "the password must only be sent over an encrypted connection"
            if FakeSMTP.error: raise FakeSMTP.error
        def send_message(self, message): sent.append(message)

    monkeypatch.setattr(ns.smtplib, "SMTP", FakeSMTP)
    return sent, FakeSMTP


def test_test_mode_sends_nothing(whatsapp, mail):
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**{**LIVE, "mode": "test"}))
    assert {r["status"] for r in service.notify("e1", "Subject", "Body")} == {"test"}
    assert not whatsapp.calls and not mail[0]


def test_live_mode_sends_once_on_both_channels(whatsapp, mail):
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**LIVE))
    assert {r["status"] for r in service.notify("e1", "Subject", "Body")} == {"sent"}
    request, sent = whatsapp.calls[0]
    assert request.url.host == "graph.facebook.com" and request.url.path.endswith("/111/messages")
    assert request.headers["Authorization"] == "Bearer secret-token"
    assert (sent["to"], sent["type"], sent["text"]["body"]) == ("10000000001", "text", "*Subject*\n\nBody")
    assert mail[0][0]["To"] == "to@example.test" and mail[0][0]["Subject"] == "Subject"
    assert service.notify("e1", "Subject", "Body") == []
    assert len(whatsapp.calls) == 1 and len(mail[0]) == 1


def test_temporary_failure_is_tried_again(whatsapp, mail):
    whatsapp.replies = [(503, {"code": 131016, "message": "busy"})]
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**LIVE))
    assert {r["status"] for r in service.notify("e1", "S", "B")} == {"sent"}
    assert len(whatsapp.calls) == 2


def test_wrong_password_fails_without_stopping_whatsapp(whatsapp, mail):
    mail[1].error = smtplib.SMTPAuthenticationError(535, b"no")
    whatsapp.replies = [(400, {"code": 131047, "message": "Re-engagement message"})]
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**LIVE))
    results = {r["channel"]: r for r in service.notify("e1", "S", "B")}
    assert results["email"]["status"] == "failed" and "app password" in results["email"]["detail"]
    assert results["whatsapp"]["status"] == "failed" and "131047" in results["whatsapp"]["detail"]
    assert len(whatsapp.calls) == 1


def test_hourly_limit_and_missing_settings(whatsapp, mail):
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**{**LIVE, "max_per_hour": 1}))
    results = [r["status"] for r in service.notify("e1", "S", "B")]
    assert results == ["sent", "skipped"]
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(mode="live", whatsapp_on=True))
    assert {r["status"] for r in service.notify("e2", "S", "B")} == {"skipped"}


def test_settings_file(tmp_path):
    path = tmp_path / "a.env"
    path.write_text("ALERT_MODE=LIVE\nALERT_EMAIL_TO=a@x.test, b@x.test\nSMTP_PASSWORD=secret\n")
    settings = ns.AlertSettings.load(path)
    assert settings.mode == "live" and settings.email_to == ("a@x.test", "b@x.test")
    assert "secret" not in repr(settings)
    path.write_text("ALERT_MODE=yes\n")
    assert ns.AlertSettings.load(path).mode == "test"


def test_template_is_used_when_set(whatsapp, mail):
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(
        **LIVE, whatsapp_template="aquaguard_alert", whatsapp_language="en_US"))
    service.notify("e1", "High leakage risk", "Source: Replay\n\nRisk score 80")
    sent = whatsapp.calls[0][1]
    assert sent["type"] == "template" and sent["template"]["name"] == "aquaguard_alert"
    assert sent["template"]["language"]["code"] == "en_US"
    values = [p["text"] for p in sent["template"]["components"][0]["parameters"]]
    assert values == ["High leakage risk", "Source: Replay | Risk score 80"]


@pytest.mark.parametrize("reply, text", [
    (httpx.ReadTimeout("slow"), "may still arrive"),
    ((401, {"code": 190, "message": "expired"}), "WHATSAPP_TOKEN"),
    ((400, {"code": 131030, "message": "not allowed"}), "allowed recipients"),
])
def test_failures_that_must_not_be_repeated(whatsapp, mail, reply, text):
    whatsapp.replies = [reply]
    service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**LIVE))
    result = service.notify("e1", "S", "B")[1]
    assert result["status"] == "failed" and text in result["detail"]
    assert "secret-token" not in result["detail"] and len(whatsapp.calls) == 1


def test_wrong_number_or_language_is_explained(whatsapp, mail):
    for change, text in (({"whatsapp_to": ("Ali",)}, "phone number"),
                         ({"whatsapp_template": "t", "whatsapp_language": "zz"}, "LANGUAGE")):
        service = ns.NotificationService(DatabaseManager(), ns.AlertSettings(**{**LIVE, **change}))
        assert text in service.notify(text, "S", "B")[1]["detail"]
    assert not whatsapp.calls


def test_email_works_alone_while_whatsapp_is_off(tmp_path, whatsapp, mail):
    path = tmp_path / "a.env"
    path.write_text(
        "ALERT_MODE=live\nSMTP_HOST=smtp.gmail.com\nSMTP_USER=a@x.test\nSMTP_PASSWORD=abcd efgh\n"
        "ALERT_EMAIL_TO=b@x.test\nWHATSAPP_PHONE_ID=1\nWHATSAPP_TOKEN=t\nALERT_WHATSAPP_TO=+1000\n")
    settings = ns.AlertSettings.load(path)
    assert settings.smtp_password == "abcdefgh" and not settings.whatsapp_on
    db = DatabaseManager()
    results = ns.NotificationService(db, settings).notify("e1", "S", "B")
    assert [(r["channel"], r["status"]) for r in results] == [("email", "sent")]
    assert len(db.get_notifications()) == 1 and not whatsapp.calls
    path.write_text(path.read_text() + "WHATSAPP_ENABLED=yes\n")
    assert ns.AlertSettings.load(path).whatsapp_on
