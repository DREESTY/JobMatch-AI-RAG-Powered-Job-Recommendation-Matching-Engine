import json

import httpx
import pytest

from app.core.config import Settings
from app.services.file_storage import (
    LocalStorage,
    StorageUnavailableError,
    SupabaseStorage,
    build_storage,
)

KEY = "sb_secret_test"


def storage(answer) -> tuple[SupabaseStorage, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answer(request)

    return (
        SupabaseStorage("https://abc.supabase.co", KEY, "resumes", httpx.MockTransport(handle)),
        requests,
    )


def test_saves_and_deletes_with_the_key_in_the_headers_only():
    files, requests = storage(lambda _: httpx.Response(200, json=[{"name": "a.pdf"}]))
    files.save("7/a.pdf", b"%PDF")
    files.delete("7/a.pdf")
    files.delete_folder("7")
    assert [(r.method, r.url.path) for r in requests] == [
        ("POST", "/storage/v1/object/resumes/7/a.pdf"),
        ("DELETE", "/storage/v1/object/resumes"),
        ("POST", "/storage/v1/object/list/resumes"),
        ("DELETE", "/storage/v1/object/resumes"),
    ]
    assert json.loads(requests[3].content) == {"prefixes": ["7/a.pdf"]}
    assert all(r.headers["apikey"] == KEY and KEY not in str(r.url) for r in requests)


def test_creates_a_missing_bucket_as_private():
    files, requests = storage(lambda r: httpx.Response(400 if r.method == "GET" else 200, json={}))
    files.prepare(1000)
    assert json.loads(requests[1].content)["public"] is False


def test_refuses_a_public_bucket():
    files, _ = storage(lambda _: httpx.Response(200, json={"public": True}))
    with pytest.raises(StorageUnavailableError):
        files.prepare(1000)


def test_failures_are_reported_without_details(caplog):
    files, _ = storage(lambda _: httpx.Response(500, text="secret detail"))
    with pytest.raises(StorageUnavailableError) as error:
        files.save("7/a.pdf", b"x")
    files.delete("7/a.pdf")  # an old file must not stop the request
    files.delete_folder("7")
    assert "secret" not in error.value.detail + caplog.text and KEY not in caplog.text


def test_choice_of_storage(settings):
    assert isinstance(build_storage(settings), LocalStorage)
    common = {"_env_file": None, "environment": "test", "jwt_secret": "x" * 40}
    remote = Settings(**common, supabase_url="https://a.supabase.co/", supabase_secret_key=KEY)
    assert isinstance(build_storage(remote), SupabaseStorage)
    for wrong in ({"supabase_url": "https://a.supabase.co"}, {"supabase_url": "http://a.b"}):
        with pytest.raises(ValueError):
            Settings(**common, **wrong)
    with pytest.raises(ValueError, match="PostgreSQL"):
        Settings(**common, index_backend="database")
