"""SHA-256 hashing and evidence integrity verification helpers."""

import hashlib
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return hex SHA-256 digest of a file on disk."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file_sha256(path: Path, expected_sha256: str) -> tuple[bool, str | None]:
    """Verify file existence and SHA-256 digest on read.

    Returns (is_valid, actual_sha256_or_none).
    """
    if not path.exists() or not path.is_file():
        return False, None
    actual = sha256_file(path)
    return actual == expected_sha256, actual
