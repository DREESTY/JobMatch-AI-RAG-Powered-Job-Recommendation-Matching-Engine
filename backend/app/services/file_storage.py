"""Where uploaded resumes are kept: on the local disk, or in a private bucket at Supabase.

Files are addressed by a path that starts with the id of their owner. Nothing here hands out
a file or a link to it; only the backend holds the key.
"""

import logging
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


class StorageUnavailableError(AppError):
    status_code = 503
    code = "storage_unavailable"


class FileStorage(Protocol):
    def save(self, path: str, content: bytes) -> None: ...

    def delete(self, path: str) -> None: ...

    def delete_folder(self, folder: str) -> None: ...


class LocalStorage:
    def __init__(self, directory: Path):
        self._directory = directory

    def save(self, path: str, content: bytes) -> None:
        target = self._directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def delete(self, path: str) -> None:
        try:
            (self._directory / path).unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not delete an old resume file: %s", type(exc).__name__)

    def delete_folder(self, folder: str) -> None:
        shutil.rmtree(self._directory / folder, ignore_errors=True)


class SupabaseStorage:
    def __init__(
        self, url: str, key: str, bucket: str, transport: httpx.BaseTransport | None = None
    ):
        self._bucket = bucket
        self._client = httpx.Client(
            base_url=f"{url}/storage/v1/",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "User-Agent": "JobMatchAI/1.0",
            },
            timeout=30,
            transport=transport,
        )

    def prepare(self, max_bytes: int) -> None:
        """Create the bucket if necessary. Refuses to work with a public one."""
        answer = self._request("GET", f"bucket/{self._bucket}", allowed={400, 404})
        if answer.is_success:
            if answer.json().get("public") is not False:
                raise StorageUnavailableError("The bucket for resumes must be private.")
            return
        self._request(
            "POST",
            "bucket",
            json={
                "id": self._bucket,
                "name": self._bucket,
                "public": False,
                "file_size_limit": max_bytes,
            },
        )
        logger.info("Created the private bucket for resumes")

    def save(self, path: str, content: bytes) -> None:
        self._request(
            "POST",
            f"object/{self._bucket}/{path}",
            content=content,
            headers={"Content-Type": "application/octet-stream"},
        )

    def delete(self, path: str) -> None:
        self._delete([path])

    def delete_folder(self, folder: str) -> None:
        try:
            answer = self._request(
                "POST", f"object/list/{self._bucket}", json={"prefix": folder, "limit": 1000}
            )
        except StorageUnavailableError:
            logger.error("Could not list the resume files of a deleted account")
            return
        self._delete([f"{folder}/{item['name']}" for item in answer.json()])

    def _delete(self, paths: list[str]) -> None:
        if not paths:
            return
        try:
            self._request("DELETE", f"object/{self._bucket}", json={"prefixes": paths})
        except StorageUnavailableError:
            logger.error("Could not delete %d old resume files", len(paths))

    def _request(
        self, method: str, path: str, allowed: set[int] | None = None, **arguments: Any
    ) -> httpx.Response:
        try:
            answer = self._client.request(method, path, **arguments)
        except httpx.HTTPError as exc:
            logger.error("File storage cannot be reached (%s)", type(exc).__name__)
            raise StorageUnavailableError(_UNAVAILABLE) from exc
        if not answer.is_success and answer.status_code not in (allowed or set()):
            logger.error("File storage answered with status %d", answer.status_code)
            raise StorageUnavailableError(_UNAVAILABLE)
        return answer


_UNAVAILABLE = "The file storage is temporarily unavailable. Please try again."


def build_storage(settings: Settings) -> FileStorage:
    if settings.supabase_url and settings.supabase_secret_key:
        return SupabaseStorage(
            settings.supabase_url,
            settings.supabase_secret_key.get_secret_value(),
            settings.resume_bucket,
        )
    return LocalStorage(settings.upload_dir)


@lru_cache
def get_storage() -> FileStorage:
    return build_storage(get_settings())
