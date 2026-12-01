"""Local object-storage adapter (Phase 4).

Raw uploaded CSVs are NEVER stored in the database — only a relative
``stored_path`` (``datasets/<website_id>/<job_id>/<filename>``) is
persisted on the ImportJob row. This adapter is the storage boundary:
later phases can add an S3-compatible adapter behind the same
interface without touching services.

Path resolution: ``STORAGE_PATH`` from settings. A relative path is
resolved against the repository root (the parent directory of
``Backend/``), so the default ``Infra/storage`` works regardless of
the process working directory. An absolute path is used as-is.
"""

import io
import logging
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def repo_root() -> Path:
    """Repository root: ``app/core/storage.py`` -> parents[3]."""
    return Path(__file__).resolve().parents[3]


def resolve_storage_path(raw: str | None = None) -> Path:
    """Resolve the storage root to an absolute path."""
    value = raw if raw is not None else get_settings().storage_path
    path = Path(value)
    if path.is_absolute():
        return path
    return repo_root() / path


class LocalStorageAdapter:
    """Filesystem-backed storage. All paths are relative to the root
    and are validated to stay inside it (no ``..`` escapes)."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = resolve_storage_path() if root is None else Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, relative_path: str) -> Path:
        candidate = (self.root / relative_path).resolve()
        root = self.root.resolve()
        if candidate != root and root not in candidate.parents:
            raise ValueError(f"Refusing storage path outside root: {relative_path}")
        return candidate

    def save(self, relative_path: str, data: bytes) -> str:
        """Write ``data`` at ``relative_path`` (creating parents).
        Returns the relative path, which is what the DB stores."""
        target = self._safe_path(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        logger.info("Stored upload at %s (%d bytes)", relative_path, len(data))
        return relative_path

    def exists(self, relative_path: str) -> bool:
        return self._safe_path(relative_path).is_file()

    def open_text(self, relative_path: str, encoding: str = "utf-8-sig") -> io.TextIOWrapper:
        """Open a stored file for streaming text reads. The caller
        owns the returned handle (use as a context manager)."""
        return self._safe_path(relative_path).open(
            "r", encoding=encoding, newline=""
        )

    def read_bytes(self, relative_path: str) -> bytes:
        return self._safe_path(relative_path).read_bytes()


def get_storage_adapter() -> LocalStorageAdapter:
    """Adapter for the configured storage root. Reads settings at
    call time so tests can point it at a tmp dir by overriding
    ``STORAGE_PATH`` / the cached settings object."""
    return LocalStorageAdapter()
