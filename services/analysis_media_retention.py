"""Retention controls for extracted spreadsheet images used by analysis pages."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from core.config import ANALYSIS_MEDIA_DIR, BASE_DIR, OUTPUT_DIR, UPLOAD_DIR

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnalysisMediaCleanupReport:
    """Summary of a best-effort cache cleanup run."""

    removed_orphaned: int = 0
    removed_expired: int = 0
    removed_capacity: int = 0
    remaining_bytes: int = 0


def cache_key_for_dataset(dataset_id: str) -> str:
    """Return the stable directory key used for a spreadsheet dataset."""
    value = str(dataset_id or "").strip()
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", value)[:80]
    digest = hashlib.md5(value.encode("utf-8")).hexdigest()[:8]
    return f"{base or 'dataset'}_{digest}"


def cache_key_for_filename(filename: str) -> str:
    """Return the media cache key for a source file name."""
    return cache_key_for_dataset(Path(str(filename or "")).stem)


def cleanup_analysis_media(
    media_dir: str | Path = ANALYSIS_MEDIA_DIR,
    source_dirs: Iterable[str | Path] | None = None,
    ttl_seconds: int | None = None,
    max_bytes: int | None = None,
    protected_keys: set[str] | None = None,
) -> AnalysisMediaCleanupReport:
    """Remove orphaned, expired, and least-recently-created media caches.

    Source directories must be readable before cleanup proceeds. This avoids
    deleting valid previews when a mounted data volume is temporarily absent.
    Protected keys represent the analysis currently being served and are never
    removed by this invocation, even if that one cache exceeds the quota.
    """
    from core.config import ANALYSIS_MEDIA_MAX_BYTES, ANALYSIS_MEDIA_TTL_SECONDS

    root = Path(media_dir)
    if not root.exists():
        return AnalysisMediaCleanupReport()
    if not root.is_dir():
        logger.warning("Analysis media path is not a directory: %s", root)
        return AnalysisMediaCleanupReport()

    source_dirs = list(source_dirs or (UPLOAD_DIR, OUTPUT_DIR, BASE_DIR))
    source_keys = _source_cache_keys(source_dirs)
    if source_keys is None:
        return AnalysisMediaCleanupReport(remaining_bytes=_directory_size(root))

    ttl_seconds = ANALYSIS_MEDIA_TTL_SECONDS if ttl_seconds is None else max(0, int(ttl_seconds))
    max_bytes = ANALYSIS_MEDIA_MAX_BYTES if max_bytes is None else max(0, int(max_bytes))
    protected_keys = set(protected_keys or ())
    now = time.time()
    removed_orphaned = 0
    removed_expired = 0
    removed_capacity = 0

    cache_dirs = _cache_directories(root)
    for cache_dir in cache_dirs:
        if cache_dir.name in protected_keys:
            continue
        if cache_dir.name not in source_keys:
            if _remove_cache_directory(cache_dir):
                removed_orphaned += 1
            continue
        try:
            is_expired = now - cache_dir.stat().st_mtime > ttl_seconds
        except OSError as exc:
            logger.warning("Unable to inspect analysis media cache %s: %s", cache_dir, exc)
            continue
        if is_expired and _remove_cache_directory(cache_dir):
            removed_expired += 1

    retained = _cache_directories(root)
    total_bytes = sum(_directory_size(cache_dir) for cache_dir in retained)
    for cache_dir in sorted(retained, key=_cache_mtime):
        if total_bytes <= max_bytes:
            break
        if cache_dir.name in protected_keys:
            continue
        cache_size = _directory_size(cache_dir)
        if _remove_cache_directory(cache_dir):
            total_bytes -= cache_size
            removed_capacity += 1

    report = AnalysisMediaCleanupReport(
        removed_orphaned=removed_orphaned,
        removed_expired=removed_expired,
        removed_capacity=removed_capacity,
        remaining_bytes=max(0, total_bytes),
    )
    if removed_orphaned or removed_expired or removed_capacity:
        logger.info(
            "Cleaned analysis media cache: orphaned=%s expired=%s capacity=%s remaining_bytes=%s",
            report.removed_orphaned,
            report.removed_expired,
            report.removed_capacity,
            report.remaining_bytes,
        )
    return report


def _source_cache_keys(source_dirs: Iterable[str | Path]) -> set[str] | None:
    keys: set[str] = set()
    for source_dir in source_dirs:
        directory = Path(source_dir)
        if not directory.exists():
            continue
        try:
            for candidate in directory.iterdir():
                if candidate.is_file() and candidate.suffix.lower() in {".xlsx", ".xls", ".csv"}:
                    keys.add(cache_key_for_filename(candidate.name))
        except OSError as exc:
            logger.warning("Skipping analysis media cleanup because source directory is unreadable: %s (%s)", directory, exc)
            return None
    return keys


def _cache_directories(root: Path) -> list[Path]:
    try:
        return [path for path in root.iterdir() if path.is_dir() and not path.is_symlink()]
    except OSError as exc:
        logger.warning("Unable to list analysis media cache directory %s: %s", root, exc)
        return []


def _cache_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _directory_size(directory: Path) -> int:
    total = 0
    try:
        for path in directory.rglob("*"):
            if path.is_file() and not path.is_symlink():
                try:
                    total += path.stat().st_size
                except OSError:
                    continue
    except OSError as exc:
        logger.warning("Unable to calculate analysis media cache size for %s: %s", directory, exc)
    return total


def _remove_cache_directory(directory: Path) -> bool:
    try:
        shutil.rmtree(directory)
    except OSError as exc:
        logger.warning("Unable to remove analysis media cache %s: %s", directory, exc)
        return False
    return True
