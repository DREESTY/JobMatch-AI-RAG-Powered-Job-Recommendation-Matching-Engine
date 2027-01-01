"""Sign-in with Google. Google's servers are simulated; tokens are really signed and verified."""

import json
import logging
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr
from sqlalchemy import func, select

from app.core.logging import _HideQuery
from app.models import AccountToken, User
from app.services import email_service, google_service
from tests.conftest import upload_resume

CLIENT_ID = "client-1.apps.googleusercontent.com"
EMAIL, PASSWORD = "priya@example.com", "correct-horse"


def new_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


KEY, FOREIGN_KEY = new_key(), new_key()


class FakeGoogle:
    """Answers the token request with an ID token that a test can falsify."""

    def __init__(self):
        self.claims, self.key, self.kid, self.status = {}, KEY, "k1", 200
        self.requests, self.nonce = [], ""

    def __call__(self, request):
        self.requests.append(request)
        if str(request.url) == google_service.KEYS_URL:
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
            return httpx.Response(200, json={"keys": [{**jwk, "kid": "k1", "alg": "RS256"}]})
        assert str(request.url) == google_service.TOKEN_URL
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "invalid_client"})
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "google-1",
            "email": EMAIL, "email_verified": True, "name": "Priya Sharma",
            "nonce": self.nonce, "iat": now, "exp": now + 3600, **self.claims,
        }  # fmt: skip
        token = jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid})
        return httpx.Response(200, json={"id_token": token})


@pytest.fixture
def google(settings, monkeypatch):
    settings.google_client_id = CLIENT_ID
    settings.google_client_secret = SecretStr("google-secret")
    google_service.key_store.clear()
    fake = FakeGoogle()
    original = httpx.Client
    monkeypatch.setattr(
        google_service.httpx, "Client",
        lambda **options: original(**options, transport=httpx.MockTransport(fake)),
    )  # fmt: skip
    yield fake
    google_service.key_store.clear()


def begin(client, google, path=""):
    response = client.get(f"/api/auth/google/start{path}", follow_redirects=False)
    query = {k: v[0] for k, v in parse_qs(urlsplit(response.headers["location"]).query).items()}
    google.nonce = query["nonce"]
    return query


def callback(client, **params):
    response = client.get("/api/auth/google/callback", params=params, follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("http://localhost:3000/")
    return location.removeprefix("http://localhost:3000")


def sign_in(client, google, path=""):
    query = begin(client, google, path)
    return callback(client, state=query["state"], code="one-time-code")


def users_in(db):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(User))


def connect(client, password=PASSWORD):
    return client.post("/api/auth/google/link", json={"password": password})


class TestWithoutCredentials:
    def test_is_not_offered_and_email_login_works(self, client, anonymous, settings):
        options = {"google": False, "google_setup_hint": True, "email": True}
        assert anonymous.get("/api/auth/options").json() == options
        response = anonymous.get("/api/auth/google/start", follow_redirects=False)
        assert response.headers["location"].endswith("/login?google=google_not_configured")
        assert callback(anonymous, state="x", code="y") == "/login?google=google_not_configured"
        data = {"email": EMAIL, "password": PASSWORD}
        assert anonymous.post("/api/auth/login", json=data).status_code == 200
        settings.environment = "production"
        options = {"google": False, "google_setup_hint": False, "email": False}
        assert anonymous.get("/api/auth/options").json() == options


class TestNewAccount:
    def test_complete_flow(self, anonymous, google, db):
        assert anonymous.get("/api/auth/options").json()["google"] is True
        query = begin(anonymous, google)
        assert query["redirect_uri"] == "http://localhost:3000/api/auth/google/callback"
        assert (query["code_challenge_method"], query["scope"]) == ("S256", "openid email profile")
        assert callback(anonymous, state=query["state"], code="c") == "/profile"
        me = anonymous.get("/api/auth/me").json()
        assert (me["email"], me["name"]) == (EMAIL, "Priya Sharma")
        assert (me["email_verified"], me["has_password"]) == (True, False)
        sent = parse_qs(google.requests[0].content.decode())
        assert sent["code_verifier"] and sent["client_secret"] == ["google-secret"]

    def test_second_sign_in_uses_the_same_account(self, anonymous, google, db):
        sign_in(anonymous, google)
        assert anonymous.post("/api/auth/logout").status_code == 204
        assert anonymous.get("/api/auth/me").status_code == 401
        google.claims = {"email": "new-address@example.com"}  # changed at Google
        assert sign_in(anonymous, google) == "/dashboard"
        assert anonymous.get("/api/auth/me").json()["email"] == EMAIL
        assert users_in(db) == 1

    @pytest.mark.parametrize(
        ("given", "expected"),
        [("/jobs/7", "/jobs/7"), ("//evil.example", "/profile"), ("https://e.example", "/profile"),
         ("/%5Cevil.example", "/profile"), ("/a%0d%0ab", "/profile")],
    )  # fmt: skip
    def test_only_returns_to_this_site(self, anonymous, google, given, expected):
        assert sign_in(anonymous, google, f"?next={given}") == expected


class TestRejected:
    @pytest.mark.parametrize(
        "claims",
        [
            {"aud": "another-client"},
            {"iss": "https://evil.example"},
            {"nonce": "another-nonce"},
            {"exp": 1_000_000_000},
            {"azp": "another-client"},
        ],
    )
    def test_wrong_claims(self, anonymous, google, db, claims):
        google.claims = claims
        assert sign_in(anonymous, google) == "/login?google=google_failed"
        assert users_in(db) == 0
        assert anonymous.get("/api/auth/me").status_code == 401

    def test_wrong_signature_or_unknown_key(self, anonymous, google, db):
        google.key = FOREIGN_KEY
        assert sign_in(anonymous, google) == "/login?google=google_failed"
        google.kid = "k2"
        assert sign_in(anonymous, google) == "/login?google=google_failed"
        assert users_in(db) == 0

    @pytest.mark.parametrize("verified", [False, "false", None])
    def test_unverified_address(self, anonymous, google, db, verified):
        google.claims = {"email_verified": verified}
        assert sign_in(anonymous, google) == "/login?google=google_unverified"
        assert users_in(db) == 0

    def test_state(self, app, anonymous, google, new_client):
        query = begin(anonymous, google)
        assert callback(anonymous, state="wrong", code="c") == "/login?google=google_expired"
        # The attempt is used up, and another browser cannot finish it either.
        assert callback(anonymous, state=query["state"], code="c") == "/login?google=google_expired"
        query = begin(anonymous, google)
        other = new_client("other@example.com")
        assert callback(other, state=query["state"], code="c") == "/login?google=google_expired"
        assert google.requests == []

    def test_cancelled_or_refused(self, anonymous, google, caplog):
        begin(anonymous, google)
        assert callback(anonymous, error="access_denied") == "/login?google=google_cancelled"
        google.status = 401
        assert sign_in(anonymous, google) == "/login?google=google_failed"
        # Without the log of the test's own HTTP client.
        log = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("app."))
        assert "invalid_client" in log
        assert "google-secret" not in log and "one-time-code" not in log

    def test_flow_cookie_is_no_session(self, anonymous, google):
        begin(anonymous, google)
        [cookie] = [c for c in anonymous.cookies.jar if c.name == google_service.FLOW_COOKIE]
        headers = {"Authorization": f"Bearer {cookie.value}"}
        assert anonymous.get("/api/auth/me", headers=headers).status_code == 401


class TestExistingAccount:
    def test_password_is_needed_and_everything_is_kept(self, client, anonymous, google, db):
        assert upload_resume(client).status_code == 200
        profile = client.get("/api/resume/profile").json()
        assert sign_in(anonymous, google, "?next=/jobs") == "/login?google=connect"
        # Nothing has happened yet.
        assert anonymous.get("/api/auth/me").status_code == 401
        assert db.scalars(select(User)).one().google_sub is None

        response = connect(anonymous, "wrong-password")
        assert (response.status_code, response.json()["code"]) == (403, "wrong_password")
        response = connect(anonymous)
        assert (response.status_code, response.json()["next"]) == (200, "/jobs")
        assert response.json()["user"]["google_connected"] is True
        assert anonymous.get("/api/resume/profile").json() == profile
        assert users_in(db) == 1
        assert connect(anonymous).status_code == 400  # the ticket is gone

        # From now on, both ways work.
        anonymous.post("/api/auth/logout")
        assert sign_in(anonymous, google) == "/dashboard"
        data = {"email": EMAIL, "password": PASSWORD}
        assert anonymous.post("/api/auth/login", json=data).status_code == 200

    def test_guessing_the_password_is_limited(self, client, anonymous, google):
        sign_in(anonymous, google)
        statuses = [connect(anonymous, "wrong-password").status_code for _ in range(9)]
        assert statuses == [403] * 8 + [429]

    def test_connecting_needs_a_ticket(self, client, anonymous, google):
        assert connect(anonymous).status_code == 400

    def test_another_google_account_with_the_same_address(self, anonymous, google, db):
        sign_in(anonymous, google)
        google.claims = {"sub": "google-2"}
        assert sign_in(anonymous, google) == "/login?google=google_conflict"
        assert users_in(db) == 1


class TestPasswordRules:
    def forgot(self, client, settings):
        answer = client.post("/api/auth/forgot-password", json={"email": EMAIL})
        assert answer.status_code == 202
        files = sorted(email_service.outbox(settings).glob("*.txt"))
        return answer.json(), files[-1].read_text(encoding="utf-8")

    def test_google_only_accounts_get_an_explanation(self, anonymous, google, settings, db):
        sign_in(anonymous, google)
        answer, mail = self.forgot(anonymous, settings)
        assert "sign in with Google" in mail and "token=" not in mail
        assert db.scalars(select(AccountToken)).all() == []
        # The page does not reveal which kind of account it is, or whether there is one.
        data = {"email": "nobody@example.com"}
        assert anonymous.post("/api/auth/forgot-password", json=data).json() == answer

    def test_accounts_with_both_can_reset(self, client, anonymous, google, settings):
        sign_in(anonymous, google)
        connect(anonymous)
        assert "reset-password#token=" in self.forgot(anonymous, settings)[1]

    def test_google_only_accounts_have_no_password_to_use(self, anonymous, google):
        sign_in(anonymous, google)
        data = {"current_password": "x", "new_password": "another-horse-7"}
        assert anonymous.post("/api/account/password", json=data).status_code == 409
        data = {"name": "New", "email": "other@example.com", "current_password": ""}
        assert anonymous.put("/api/account", json=data).status_code == 409
        assert anonymous.put("/api/account", json={**data, "email": EMAIL}).status_code == 200
        login = {"email": EMAIL, "password": "anything-1"}
        assert anonymous.post("/api/auth/login", json=login).status_code == 401

    def test_deleting_needs_a_recent_sign_in(self, anonymous, google, db, monkeypatch):
        sign_in(anonymous, google)
        now = time.time()
        with monkeypatch.context() as patch:
            patch.setattr("app.services.auth_service.time.time", lambda: now + 16 * 60)
            response = anonymous.post("/api/account/delete", json={})
        assert (response.status_code, response.json()["code"]) == (403, "sign_in_again")
        assert anonymous.post("/api/account/delete", json={}).status_code == 204
        assert users_in(db) == 0

    def test_deleting_still_needs_the_password_if_there_is_one(self, client):
        assert client.post("/api/account/delete", json={}).status_code == 403


def test_the_code_stays_out_of_the_access_log(caplog):
    path = "/api/auth/google/callback?state=s&code=secret"
    record = logging.LogRecord("a", 20, "", 0, '%s "%s" %d', ("1.2.3.4", path, 303), None)
    assert _HideQuery().filter(record)
    assert record.getMessage() == '1.2.3.4 "/api/auth/google/callback" 303'
