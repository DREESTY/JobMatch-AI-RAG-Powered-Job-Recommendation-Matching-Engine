from app.core.security import COOKIE_NAME


def test_register_starts_a_session_and_normalises_the_email(anonymous):
    response = anonymous.post(
        "/api/auth/register",
        json={"name": " Ada ", "email": "Ada@Example.com", "password": "correct-horse"},
    )
    assert response.status_code == 201
    assert response.json()["user"]["email"] == "ada@example.com"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert anonymous.get("/api/auth/me").json()["name"] == "Ada"


def test_password_is_stored_hashed(client, db):
    from app.repositories.users import get_by_email

    user = get_by_email(db, "priya@example.com")
    assert user.password_hash.startswith("$argon2")
    assert "correct-horse" not in user.password_hash


def test_invalid_registration_is_rejected_without_echoing_the_password(anonymous):
    response = anonymous.post(
        "/api/auth/register", json={"name": "", "email": "nope", "password": "short"}
    )
    assert response.status_code == 422
    assert {e["field"] for e in response.json()["errors"]} == {"name", "email", "password"}
    assert "short" not in response.text.replace("at least", "")


def test_duplicate_email_conflicts(client, anonymous):
    response = anonymous.post(
        "/api/auth/register",
        json={"name": "X", "email": "PRIYA@example.com", "password": "correct-horse"},
    )
    assert response.status_code == 409


def test_login_with_token_and_logout(client, anonymous):
    credentials = {"email": "priya@example.com", "password": "correct-horse"}
    token = anonymous.post("/api/auth/login", json=credentials).json()["access_token"]
    anonymous.cookies.clear()
    headers = {"Authorization": f"Bearer {token}"}
    assert anonymous.get("/api/auth/me", headers=headers).status_code == 200

    assert client.post("/api/auth/logout").status_code == 204
    assert COOKIE_NAME not in client.cookies
    assert client.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(client, anonymous):
    wrong = anonymous.post(
        "/api/auth/login", json={"email": "priya@example.com", "password": "nope"}
    )
    unknown = anonymous.post(
        "/api/auth/login", json={"email": "who@example.com", "password": "nope"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_repeated_failures_are_rate_limited(client, anonymous):
    bad = {"email": "priya@example.com", "password": "nope"}
    statuses = [anonymous.post("/api/auth/login", json=bad).status_code for _ in range(9)]
    assert statuses == [401] * 8 + [429]


def test_protected_endpoints_need_a_valid_session(anonymous):
    for method, path in [
        ("get", "/api/auth/me"),
        ("get", "/api/resume/profile"),
        ("post", "/api/jobs"),
        ("post", "/api/jobs/search/live"),
        ("get", "/api/admin/jobs/providers"),
        ("get", "/api/recommendations"),
        ("post", "/api/recommendations/generate"),
        ("get", "/api/analysis/dashboard"),
        ("get", "/api/account/settings"),
    ]:
        assert getattr(anonymous, method)(path).status_code == 401, path
    headers = {"Authorization": "Bearer not.a.token"}
    assert anonymous.get("/api/auth/me", headers=headers).status_code == 401


def test_password_change_signs_out_other_sessions(client, anonymous):
    credentials = {"email": "priya@example.com", "password": "correct-horse"}
    anonymous.post("/api/auth/login", json=credentials)
    change = {"current_password": "correct-horse", "new_password": "battery-staple"}
    assert client.post("/api/account/password", json=change).status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert anonymous.get("/api/auth/me").status_code == 401
    assert anonymous.post("/api/auth/login", json=credentials).status_code == 401


def test_changing_the_email_needs_the_password(client):
    data = {"name": "Priya S", "email": "new@example.com"}
    assert client.put("/api/account", json=data).status_code == 403
    response = client.put("/api/account", json={**data, "current_password": "correct-horse"})
    assert response.json()["email"] == "new@example.com"


def test_deleting_the_account_removes_data_and_files(ready_client, settings, db):
    from sqlalchemy import func, select

    from app.models import CandidateChunk, CandidateProfile, Job, Recommendation, User

    assert any(settings.upload_dir.rglob("*.pdf"))
    assert ready_client.post("/api/account/delete", json={"password": "x"}).status_code == 403
    response = ready_client.post("/api/account/delete", json={"password": "correct-horse"})
    assert response.status_code == 204
    assert not any(settings.upload_dir.rglob("*.pdf"))
    for model in (User, CandidateProfile, CandidateChunk, Job, Recommendation):
        assert db.scalar(select(func.count()).select_from(model)) == 0
