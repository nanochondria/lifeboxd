"""Unit tests for LifeBoxd database rules, immutability, and formatting."""

from __future__ import annotations

import csv
import io
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import db


class LifeBoxdDbTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = db.connect(":memory:")
        self.today = date(2026, 12, 6)

    def tearDown(self) -> None:
        self.conn.close()

    def test_schema_columns_and_local_timestamp(self) -> None:
        cols = {
            row["name"]: row["type"]
            for row in self.conn.execute("PRAGMA table_info(day_entry)").fetchall()
        }
        self.assertEqual(
            cols,
            {
                "entry_date": "TEXT",
                "liked": "INTEGER",
                "relive": "INTEGER",
                "rating": "REAL",
                "review": "TEXT",
                "created_at": "TEXT",
            },
        )

        entry = db.create_entry(
            self.conn,
            self.today,
            liked=True,
            today=self.today,
        )
        parsed_ts = datetime.fromisoformat(entry.created_at)
        self.assertIsNotNone(parsed_ts.tzinfo)

    def test_empty_entry_rule_rejected(self) -> None:
        with self.assertRaises(ValueError):
            db.create_entry(self.conn, self.today, today=self.today)
        with self.assertRaises(ValueError):
            db.create_entry(self.conn, self.today, review="   \n\t ", today=self.today)
        self.assertFalse(db.has_entry(self.conn, self.today))

    def test_three_day_window_dec3_to_dec6_then_dec7_cutoff(self) -> None:
        # On Dec 6, Dec 3 is allowed (3 days ago)
        entry_dec3 = db.create_entry(
            self.conn,
            date(2026, 12, 3),
            rating=4.0,
            today=date(2026, 12, 6),
        )
        self.assertEqual(entry_dec3.entry_date, "2026-12-03")

        # On Dec 7, Dec 3 is 4 days ago -> rejected; Dec 4 is allowed
        with self.assertRaises(ValueError):
            db.create_entry(
                self.conn,
                date(2026, 12, 2),
                liked=True,
                today=date(2026, 12, 6),
            )
        with self.assertRaises(ValueError):
            db.create_entry(
                self.conn,
                date(2026, 12, 3),
                liked=True,
                today=date(2026, 12, 7),
            )
        entry_dec4 = db.create_entry(
            self.conn,
            date(2026, 12, 4),
            relive=True,
            today=date(2026, 12, 7),
        )
        self.assertEqual(entry_dec4.entry_date, "2026-12-04")

        # Future date rejected
        with self.assertRaises(ValueError):
            db.create_entry(
                self.conn,
                date(2026, 12, 7),
                liked=True,
                today=date(2026, 12, 6),
            )

    def test_available_log_dates_when_all_four_filled(self) -> None:
        for offset in range(4):
            d = date(2026, 12, 6 - offset)
            db.create_entry(self.conn, d, liked=True, today=self.today)

        self.assertEqual(db.get_available_log_dates(self.conn, today=self.today), [])

    def test_available_log_dates_subset(self) -> None:
        db.create_entry(self.conn, date(2026, 12, 6), liked=True, today=self.today)
        db.create_entry(self.conn, date(2026, 12, 4), liked=True, today=self.today)

        available = db.get_available_log_dates(self.conn, today=self.today)
        self.assertEqual(available, [date(2026, 12, 5), date(2026, 12, 3)])

    def test_review_1000_char_limit(self) -> None:
        exact_1000 = "a1 \n!" * 200  # 5 chars * 200 = 1000 chars
        self.assertEqual(len(exact_1000), 1000)
        entry = db.create_entry(
            self.conn,
            self.today,
            review=exact_1000,
            today=self.today,
        )
        self.assertEqual(len(entry.review or ""), 1000)

        with self.assertRaises(ValueError):
            db.create_entry(
                self.conn,
                date(2026, 12, 5),
                review=exact_1000 + "x",
                today=self.today,
            )

    def test_rating_half_steps_only(self) -> None:
        for idx in range(1, 11):
            val = idx * 0.5
            d = date(2026, 12, 6)
            conn = db.connect(":memory:")
            entry = db.create_entry(conn, d, rating=val, today=d)
            self.assertEqual(entry.rating, val)
            conn.close()

        for invalid in (0.0, 0.25, 4.3, 5.5, -1.0):
            with self.assertRaises(ValueError):
                db.create_entry(self.conn, self.today, rating=invalid, today=self.today)

    def test_entry_immutability_in_api_and_sqlite(self) -> None:
        db.create_entry(self.conn, self.today, liked=True, rating=4.5, today=self.today)

        # Duplicate insert rejected
        with self.assertRaises(ValueError):
            db.create_entry(self.conn, self.today, liked=False, rating=1.0, today=self.today)

        # SQLite triggers block UPDATE and DELETE
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute(
                "UPDATE day_entry SET rating = 1.0 WHERE entry_date = ?",
                (self.today.isoformat(),),
            )
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute(
                "DELETE FROM day_entry WHERE entry_date = ?",
                (self.today.isoformat(),),
            )

    def test_comments_allowed_on_any_day_max_5_50_words_and_immutable(self) -> None:
        old_day = date(2026, 11, 1)
        db.create_entry(self.conn, old_day, review="Old memory", today=old_day)

        # Can comment on a day older than 3 days (today = Dec 6)
        for i in range(1, 6):
            c = db.add_comment(self.conn, old_day, f"Comment number {i}")
            self.assertEqual(c.body, f"Comment number {i}")

        # 6th comment rejected
        with self.assertRaises(ValueError):
            db.add_comment(self.conn, old_day, "Sixth comment")

        # Empty or >50 word comment rejected on another day
        db.create_entry(self.conn, self.today, liked=True, today=self.today)
        with self.assertRaises(ValueError):
            db.add_comment(self.conn, self.today, "   ")
        fifty_words = " ".join(f"w{i}" for i in range(50))
        db.add_comment(self.conn, self.today, fifty_words)
        fifty_one_words = " ".join(f"w{i}" for i in range(51))
        with self.assertRaises(ValueError):
            db.add_comment(self.conn, self.today, fifty_one_words)

        # Comments are immutable & non-deletable
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("UPDATE day_comment SET body = 'changed' WHERE id = 1")
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("DELETE FROM day_comment WHERE id = 1")

        entries = db.list_entries(self.conn)
        self.assertEqual([e.entry_date for e in entries], ["2026-12-06", "2026-11-01"])
        self.assertEqual(entries[0].comment_count, 1)
        self.assertEqual(entries[1].comment_count, 5)

    def test_formatting_helpers(self) -> None:
        self.assertEqual(db.format_stars(None), "—")
        self.assertEqual(db.format_stars(4.5), "★★★★½")
        self.assertEqual(db.format_stars(0.5), "½")
        self.assertEqual(db.format_entry_row_date("2026-12-05"), "05 SAT")
        self.assertEqual(db.format_month_header("2026-12-05"), "DECEMBER 2026")
        self.assertEqual(db.format_full_date("2026-12-05"), "Saturday, Dec 5, 2026")
        self.assertEqual(db.format_review_preview(None), "")
        self.assertEqual(db.format_review_preview("Line 1\nLine 2"), "Line 1 Line 2")

    def test_get_default_db_path_prefers_flet_app_storage_on_android(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            android_dir = Path(tmpdir) / "android_data"
            local_dir = Path(tmpdir) / "local_app_data"

            with mock.patch.dict(
                os.environ,
                {"FLET_APP_STORAGE_DATA": str(android_dir), "LOCALAPPDATA": str(local_dir)},
                clear=False,
            ):
                self.assertEqual(db.get_default_db_path(), android_dir / "lifeboxd.db")
                self.assertTrue(android_dir.is_dir())

            with mock.patch.dict(
                os.environ,
                {"FLET_APP_STORAGE_DATA": "", "LOCALAPPDATA": str(local_dir)},
                clear=False,
            ):
                self.assertEqual(db.get_default_db_path(), local_dir / db.APP_NAME / "lifeboxd.db")
                self.assertTrue((local_dir / db.APP_NAME).is_dir())

    def test_export_entries_csv_and_save_to_downloads(self) -> None:
        db.create_entry(
            self.conn,
            self.today,
            liked=True,
            relive=False,
            rating=4.5,
            review="Line 1\nLine 2, \"quoted\"",
            today=self.today,
        )
        db.add_comment(self.conn, self.today, "First follow-up")
        db.create_entry(
            self.conn,
            date(2026, 12, 5),
            liked=False,
            relive=True,
            rating=None,
            review=None,
            today=self.today,
        )

        csv_text = db.export_entries_csv(self.conn)
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["entry_date"], "2026-12-06")
        self.assertEqual(rows[0]["liked"], "Yes")
        self.assertEqual(rows[0]["relive"], "No")
        self.assertEqual(rows[0]["rating"], "4.5")
        self.assertEqual(rows[0]["review"], 'Line 1\nLine 2, "quoted"')
        self.assertEqual(rows[0]["comment_count"], "1")
        self.assertEqual(rows[0]["comment_1"], "First follow-up")
        self.assertEqual(rows[0]["comment_2"], "")
        self.assertEqual(rows[1]["entry_date"], "2026-12-05")
        self.assertEqual(rows[1]["rating"], "")

        with tempfile.TemporaryDirectory() as tmpdir:
            downloads = Path(tmpdir)
            first_file = db.save_csv_to_downloads(csv_text, downloads_dir=downloads, today=self.today)
            second_file = db.save_csv_to_downloads(csv_text, downloads_dir=downloads, today=self.today)
            self.assertEqual(first_file.name, "lifeboxd-export-2026-12-06.csv")
            self.assertEqual(second_file.name, "lifeboxd-export-2026-12-06-2.csv")
            self.assertEqual(first_file.read_bytes().decode("utf-8-sig"), csv_text)


if __name__ == "__main__":
    unittest.main()
