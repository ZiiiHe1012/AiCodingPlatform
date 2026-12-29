import hashlib
import io
import json
import struct
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from backend import backups


class ExamDeltaTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.base = self.root / "daily-20260101.sqlite3"
        self.output = self.root / "reconstructed.sqlite3"
        self.original = b"a" * 512 + b"b" * 512
        self.base.write_bytes(self.original)

    def delta(self, changes, expected, **overrides):
        manifest = {
            "format": "codelab-exam-pages-v1", "base": self.base.name,
            "base_sha256": hashlib.sha256(self.original).hexdigest(),
            "target_sha256": hashlib.sha256(expected).hexdigest(),
            "page_size": 512, "pages": len(expected) // 512, "changed": len(changes),
            **overrides,
        }
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("pages.bin", b"".join(struct.pack(">I", i) + data for i, data in changes))
        return buffer.getvalue()

    def reconstruct(self, delta):
        with ZipFile(io.BytesIO(delta)) as archive:
            backups._materialize_delta(archive, backups._manifest(archive), self.base, self.output)

    def test_replace_and_append_preserve_unchanged_pages_and_daily_base(self):
        expected = b"c" * 512 + b"b" * 512 + b"d" * 512
        self.reconstruct(self.delta([(0, b"c" * 512), (2, b"d" * 512)], expected))
        self.assertEqual(self.output.read_bytes(), expected)
        self.assertEqual(self.base.read_bytes(), self.original)

    def test_shrinking_snapshot_truncates_unused_pages(self):
        expected = self.original[:512]
        self.reconstruct(self.delta([], expected))
        self.assertEqual(self.output.read_bytes(), expected)

    def test_manifest_rejects_bad_base_names_lengths_and_page_counts(self):
        for options in ({"base": "../daily-20260101.sqlite3"}, {"page_size": 513},
                        {"changed": True}, {"changed": 1}, {"changed": 3}, {"pages": 0},
                        {"target_sha256": "invalid"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.reconstruct(self.delta([], self.original, **options))
            self.assertFalse(self.output.exists())

    def test_duplicate_page_is_rejected_even_if_target_digest_matches(self):
        pages = [(0, b"c" * 512), (0, b"a" * 512)]
        with self.assertRaisesRegex(ValueError, "页号"):
            self.reconstruct(self.delta(pages, self.original))

    def test_wrong_daily_snapshot_is_rejected_before_applying_changes(self):
        self.base.write_bytes(b"x" * 1024)
        with self.assertRaisesRegex(ValueError, "基线 SHA-256"):
            self.reconstruct(self.delta([], self.original))

    def test_unexpected_page_content_fails_final_verification(self):
        with self.assertRaisesRegex(ValueError, "恢复后数据库"):
            self.reconstruct(self.delta([(0, b"x" * 512)], self.original))

    def test_pruning_keeps_referenced_bases_until_recovery_points_expire(self):
        for day in range(2, 10):
            (self.root / f"daily-202601{day:02}.sqlite3").touch()
        point = self.root / "exam-20260109T1000Z.cldelta"
        point.write_bytes(self.delta([], self.original))
        backups._prune(self.root, datetime(2026, 1, 10, 10, tzinfo=timezone.utc))
        self.assertTrue(point.exists())
        self.assertTrue(self.base.exists())
        self.assertFalse((self.root / "daily-20260102.sqlite3").exists())
        backups._prune(self.root, datetime(2026, 1, 10, 10, 1, tzinfo=timezone.utc))
        self.assertFalse(point.exists())
        self.assertFalse(self.base.exists())
        self.assertEqual(len(list(self.root.glob("daily-*.sqlite3"))), 7)
