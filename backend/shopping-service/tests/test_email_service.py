
from datetime import date

from app.services.email_service import send_reminder_email


class FakeSMTP:
    def __init__(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.started_tls = False
        self.auth_mechanism = None
        self.auth_responses = []
        self.sent_message = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def ehlo(self):
        pass

    def starttls(self, context=None):
        self.started_tls = True

    def auth(self, mechanism, authobject, initial_response_ok=True):
        self.auth_mechanism = mechanism

        self.auth_responses.append(authobject(None))
        self.auth_responses.append(authobject(b"password challenge"))

        return 235, b"Authentication successful"

    def send_message(self, message):
        self.sent_message = message


def test_send_reminder_email(monkeypatch):
    import smtplib

    fake_smtp = FakeSMTP(
        "smtp.gmail.com",
        587,
        20,
    )

    def fake_smtp_factory(host, port, timeout):
        return fake_smtp

    monkeypatch.setattr(
        smtplib,
        "SMTP",
        fake_smtp_factory,
    )

    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "test_user")
    monkeypatch.setenv("SMTP_PASSWORD", "test_password")
    monkeypatch.setenv(
        "SMTP_FROM_EMAIL",
        "familyplan@example.com",
    )

    result = send_reminder_email(
        recipient_email="recipient@example.com",
        overdue_items=[
            {
                "name": "Хліб",
                "quantity": 1,
                "category": "Продукти",
                "planned_date": date(2026, 11, 10),
            }
        ],
        today_items=[
            {
                "name": "Молоко",
                "quantity": 2,
                "category": "Продукти",
                "planned_date": date(2026, 11, 12),
            }
        ],
        tomorrow_items=[
            {
                "name": "Сік",
                "quantity": 1,
                "category": "Напої",
                "planned_date": date(2026, 11, 13),
            }
        ],
        today=date(2026, 11, 12),
    )

    assert result is True
    assert fake_smtp.started_tls is True

    assert fake_smtp.auth_mechanism == "LOGIN"
    assert fake_smtp.auth_responses == [
        "test_user",
        "test_password",
    ]

    message = fake_smtp.sent_message

    assert message is not None
    assert message["To"] == "recipient@example.com"
    assert "FamilyPlan" in message["Subject"]
    assert "12.11.2026" in message["Subject"]

    body = message.get_content()

    assert "Хліб" in body
    assert "Молоко" in body
    assert "Сік" in body

    assert "ПРОСТРОЧЕНІ ПОКУПКИ" in body
    assert "ПОКУПКИ НА СЬОГОДНІ" in body
    assert "ПОКУПКИ НА ЗАВТРА" in body

    assert "10.11.2026" in body
    assert "12.11.2026" in body
    assert "13.11.2026" in body


def test_empty_digest_is_not_sent(monkeypatch):
    result = send_reminder_email(
        recipient_email="recipient@example.com",
        overdue_items=[],
        today_items=[],
        tomorrow_items=[],
        today=date(2026, 11, 12),
    )

    assert result is False
