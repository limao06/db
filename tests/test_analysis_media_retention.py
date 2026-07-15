"""Regression coverage for persisted analysis image cache retention."""

import os
import tempfile
import time
import unittest
from pathlib import Path

from services.analysis_media_retention import cache_key_for_filename, cleanup_analysis_media


class AnalysisMediaRetentionTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.media_dir = self.root / "analysis_media"
        self.upload_dir = self.root / "uploads"
        self.output_dir = self.root / "outputs"
        self.media_dir.mkdir()
        self.upload_dir.mkdir()
        self.output_dir.mkdir()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _source(self, filename: str) -> Path:
        path = self.output_dir / filename
        path.write_bytes(b"xlsx")
        return path

    def _cache(self, filename: str, size: int = 1, age_seconds: int = 0) -> Path:
        cache_dir = self.media_dir / cache_key_for_filename(filename)
        cache_dir.mkdir()
        (cache_dir / "image.jpeg").write_bytes(b"x" * size)
        if age_seconds:
            timestamp = time.time() - age_seconds
            os.utime(cache_dir, (timestamp, timestamp))
        return cache_dir

    def test_removes_cache_when_source_file_has_been_deleted(self):
        cache_dir = self._cache("deleted.xlsx")

        report = cleanup_analysis_media(
            media_dir=self.media_dir,
            source_dirs=[self.upload_dir, self.output_dir],
            ttl_seconds=3600,
            max_bytes=1024,
        )

        self.assertFalse(cache_dir.exists())
        self.assertEqual(report.removed_orphaned, 1)

    def test_removes_expired_cache_even_when_source_file_still_exists(self):
        self._source("stale.xlsx")
        cache_dir = self._cache("stale.xlsx", age_seconds=3601)

        report = cleanup_analysis_media(
            media_dir=self.media_dir,
            source_dirs=[self.upload_dir, self.output_dir],
            ttl_seconds=3600,
            max_bytes=1024,
        )

        self.assertFalse(cache_dir.exists())
        self.assertEqual(report.removed_expired, 1)

    def test_evicts_oldest_cache_until_total_size_is_within_limit(self):
        self._source("old.xlsx")
        self._source("new.xlsx")
        old_cache = self._cache("old.xlsx", size=8, age_seconds=20)
        new_cache = self._cache("new.xlsx", size=8, age_seconds=10)

        report = cleanup_analysis_media(
            media_dir=self.media_dir,
            source_dirs=[self.upload_dir, self.output_dir],
            ttl_seconds=3600,
            max_bytes=8,
        )

        self.assertFalse(old_cache.exists())
        self.assertTrue(new_cache.exists())
        self.assertEqual(report.removed_capacity, 1)
        self.assertLessEqual(report.remaining_bytes, 8)

    def test_preserves_current_cache_when_it_alone_exceeds_the_limit(self):
        self._source("current.xlsx")
        cache_dir = self._cache("current.xlsx", size=16, age_seconds=20)

        report = cleanup_analysis_media(
            media_dir=self.media_dir,
            source_dirs=[self.upload_dir, self.output_dir],
            ttl_seconds=3600,
            max_bytes=8,
            protected_keys={cache_dir.name},
        )

        self.assertTrue(cache_dir.exists())
        self.assertEqual(report.removed_capacity, 0)
        self.assertEqual(report.remaining_bytes, 16)


if __name__ == "__main__":
    unittest.main()
