"""Password recovery and email verification, through the API."""

import json
import re
from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.models import AccountToken, User, utcnow
from app.services import email_service

EMAIL = "priya@example.com"
OLD, NEW = "correct-horse", "another-horse-7"


def outbox(settings):
    files = sorted(email_service.outbox(settings).glob("*.txt"))
    return [file.read_text(encoding="utf-8") for file in files]


def newest_token(settings, page):
    [*_, link] = [m for text in outbox(settings) for m in re.findall(rf"/{page}#token=(\S+)", text)]
    return link


def forgot(client, email=EMAIL):
    return client.post("/api/auth/forgot-password", json={"email": email})


def reset(client, token, password=NEW):
    return client.post("/api/auth/reset-password", json={"token": token, "new_password": password})


def check(client, token):
    return client.get("/api/auth/verify-reset-token", headers={"X-Reset-Token": token})


def login(client, password):
    return client.post("/api/auth/login", json={"email": EMAIL, "password": password})


@pytest.fixture
def token(client, anonymous, settings):
    assert forgot(anonymous).status_code == 202
    return newest_token(settings, "reset-password")


class TestPasswordReset:
    def test_complete_flow(self, client, anonymous, settings, token):
        assert check(anonymous, token).status_code == 200
        assert reset(anonymous, token).status_code == 200
        assert login(anonymous, OLD).status_code == 401
        assert login(anonymous, NEW).status_code == 200
        assert client.get("/api/auth/me").status_code == 401  # every session ended
        assert "password was changed" in outbox(settings)[-1]

    def test_only_the_hash_is_stored(self, db, token):
        rows = db.scalars(select(AccountToken).where(AccountToken.purpose == "password_reset"))
        [row] = rows
        assert token not in (row.token_hash, row.email)
        assert len(row.token_hash) == 64
        assert row.expires_at - row.created_at == timedelta(minutes=30)

    def test_works_once(self, anonymous, token):
        assert reset(anonymous, token).status_code == 200
        for response in (reset(anonymous, token), check(anonymous, token)):
            assert (response.status_code, response.json()["code"]) == (400, "invalid_token")

    def test_expires(self, anonymous, db, token):
        for row in db.scalars(select(AccountToken)):
            row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
        assert check(anonymous, token).status_code == 400
        assert reset(anonymous, token).status_code == 400
        assert login(anonymous, OLD).status_code == 200

    def test_a_new_link_revokes_the_previous_one(self, anonymous, settings, token):
        forgot(anonymous)
        assert check(anonymous, token).status_code == 400
        assert check(anonymous, newest_token(settings, "reset-password")).status_code == 200

    def test_invalid_tokens(self, anonymous, settings, client):
        assert reset(anonymous, "x" * 43).status_code == 400
        # A token for another purpose is no key either.
        assert reset(anonymous, newest_token(settings, "verify-email")).status_code == 400
        assert anonymous.get("/api/auth/verify-reset-token").status_code == 422

    @pytest.mark.parametrize("password", ["short1", "onlyletters", "1234567890", "password123"])
    def test_weak_passwords_do_not_use_up_the_link(self, anonymous, token, password):
        response = reset(anonymous, token, password)
        assert response.status_code == 422
        assert password not in response.text
        assert check(anonymous, token).status_code == 200

    def test_unknown_addresses_look_the_same(self, client, anonymous, settings):
        before = len(outbox(settings))
        known, unknown = forgot(anonymous), forgot(anonymous, "nobody@example.com")
        assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
        assert len(outbox(settings)) == before + 1

    def test_rate_limit_does_not_reveal_accounts(self, client, anonymous):
        for email in (EMAIL, "nobody@example.com"):
            statuses = [forgot(anonymous, email).status_code for _ in range(6)]
            assert statuses == [202] * 5 + [429]

    def test_nothing_secret_is_logged(self, client, anonymous, settings, caplog):
        with caplog.at_level("DEBUG"):
            forgot(anonymous)
            token = newest_token(settings, "reset-password")
            check(anonymous, token)
            reset(anonymous, token)
        assert token not in caplog.text
        assert NEW not in caplog.text and EMAIL not in caplog.text


class TestDelivery:
    @pytest.fixture
    def resend(self, settings, monkeypatch):
        """Resend with credentials and a scripted answer."""
        monkeypatch.setattr(email_service, "RETRY_SECONDS", 0)
        settings.resend_api_key = SecretStr("re_test_key")
        settings.email_from = "JobMatch AI <no-reply@example.com>"
        sent, answer = [], {"status": 200}

        def respond(request):
            sent.append(request)
            return httpx.Response(answer["status"], json={"id": "1"})

        original = httpx.Client
        monkeypatch.setattr(
            email_service.httpx, "Client",
            lambda **options: original(**{**options, "transport": httpx.MockTransport(respond)}),
        )  # fmt: skip
        return sent, answer

    def test_message(self, client, anonymous, resend, settings):
        sent, _ = resend
        assert forgot(anonymous).json()["local_outbox"] is False
        [request] = sent
        assert str(request.url) == "https://api.resend.com/emails"
        assert request.headers["authorization"] == "Bearer re_test_key"
        body = json.loads(request.content)
        assert (body["to"], body["from"]) == ([EMAIL], settings.email_from)
        assert "http://localhost:3000/reset-password#token=" in body["text"]
        assert "30 minutes" in body["html"]

    def test_failure_revokes_the_link_and_is_not_revealed(self, client, anonymous, resend, db):
        sent, answer = resend
        answer["status"] = 500
        assert forgot(anonymous).status_code == 202
        assert len(sent) == 2  # tried again, but never delivered twice
        assert len({request.headers["idempotency-key"] for request in sent}) == 1
        [row] = db.scalars(select(AccountToken).where(AccountToken.purpose == "password_reset"))
        assert row.revoked_at is not None
        # A signed-in user is told that the message could not be sent.
        assert client.post("/api/auth/resend-verification").status_code == 502

    def test_rejected_credentials_are_not_tried_again(self, client, resend, caplog):
        sent, answer = resend
        answer["status"] = 403
        assert client.post("/api/auth/resend-verification").status_code == 502
        assert len(sent) == 1
        assert "re_test_key" not in caplog.text and EMAIL not in caplog.text

    def test_production_without_credentials_does_not_pretend(self, client, anonymous, settings):
        settings.environment = "production"
        for email in (EMAIL, "nobody@example.com"):
            response = forgot(anonymous, email)
            assert (response.status_code, response.json()["code"]) == (503, "email_not_configured")
        assert client.post("/api/auth/resend-verification").status_code == 503


class TestVerification:
    def test_complete_flow(self, client, anonymous, settings):
        assert client.get("/api/auth/me").json()["email_verified"] is False
        token = newest_token(settings, "verify-email")
        assert anonymous.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        assert client.get("/api/auth/me").json()["email_verified"] is True
        assert anonymous.post("/api/auth/verify-email", json={"token": token}).status_code == 400
        assert "already" in client.post("/api/auth/resend-verification").json()["detail"]

    def test_resend_replaces_the_link_and_is_limited(self, client, settings):
        first = newest_token(settings, "verify-email")
        statuses = [client.post("/api/auth/resend-verification").status_code for _ in range(4)]
        assert statuses == [202] * 3 + [429]
        assert client.post("/api/auth/verify-email", json={"token": first}).status_code == 400

    def test_a_new_address_has_to_be_confirmed(self, client, settings, db):
        old = newest_token(settings, "verify-email")
        db.scalars(select(User)).one().email_verified_at = utcnow()
        db.commit()
        data = {"name": "Priya", "email": "new@example.com", "current_password": OLD}
        response = client.put("/api/account", json=data)
        assert response.status_code == 200, response.text
        assert response.json()["email_verified"] is False
        assert outbox(settings)[-1].startswith("To: new@example.com")
        assert client.post("/api/auth/verify-email", json={"token": old}).status_code == 400

    def test_existing_accounts_stay_usable(self, client, anonymous):
        """Accounts from before this feature are unverified and keep working."""
        assert login(anonymous, OLD).status_code == 200
        assert client.get("/api/recommendations").status_code == 200


def test_messages_state_expiry_and_repeat_the_link_as_text():
    link = "https://example.com/reset-password#token=a"
    message = email_service.password_reset("A", link, 30)
    for version in (message.html, message.text):
        assert "expires after 30 minutes" in version
        assert link in version
    assert message.html.count(f'href="{link}"') == 2


def test_names_are_escaped_in_emails():
    message = email_service.password_reset("<b>X</b>", "https://example.com/#token=a", 30)
    assert "<b>X</b>" not in message.html
