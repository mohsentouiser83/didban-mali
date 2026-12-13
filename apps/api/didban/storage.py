"""Private file storage.

Files live under the installation's private storage directory, outside the
web root, and are served only through authorized API routes. Each file is
addressed by the SHA-256 of its content inside a company namespace, so a
stored file never changes and identical uploads share one file. Writes are
atomic and readable only by the service user.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from didban.settings import get_settings

_NAMESPACE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
_KEY = re.compile(r"^[0-9a-f-]{36}/[a-z][a-z0-9_-]{0,39}/[0-9a-f]{64}$")


@dataclass(frozen=True)
class StoredFile:
    key: str
    sha256: str
    size: int


def _root() -> Path:
    return get_settings().private_storage_dir.resolve()


def _path(key: str) -> Path:
    if not _KEY.fullmatch(key):
        raise ValueError("invalid storage key")
    path = (_root() / key).resolve()
    if _root() not in path.parents:
        raise ValueError("storage key escapes the private storage directory")
    return path


def put(company_id: uuid.UUID, namespace: str, content: bytes) -> StoredFile:
    """Store content for a company and return its key. Idempotent per content."""
    if not _NAMESPACE.fullmatch(namespace):
        raise ValueError("invalid storage namespace")
    digest = hashlib.sha256(content).hexdigest()
    key = f"{company_id}/{namespace}/{digest}"
    path = _path(key)
    if path.exists():
        return StoredFile(key, digest, len(content))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return StoredFile(key, digest, len(content))


def read(key: str, sha256: str) -> bytes:
    """Read a stored file and verify it against its recorded checksum."""
    content = _path(key).read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise OSError("stored file does not match its checksum")
    return content
