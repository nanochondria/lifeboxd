"""SQLite persistence and domain rules for LifeBoxd."""

from __future__ import annotations

import csv
import io
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

APP_NAME = "LifeBoxd"
MAX_PAST_DAYS = 3
MAX_REVIEW_CHARS = 1000
MAX_COMMENTS_PER_DAY = 5
MAX_COMMENT_WORDS = 50
VALID_RATINGS = frozenset(step * 0.5 for step in range(1, 11))


@dataclass(frozen=True)
class DayEntry:
    """Immutable daily log entry."""

    entry_date: str
    liked: bool
    relive: bool
    rating: float | None
    review: str | None
    created_at: str
    comment_count: int = 0


@dataclass(frozen=True)
class DayComment:
    """Append-only, read-only comment attached to a logged day."""

    id: int
    entry_date: str
    body: str
    created_at: str


def get_default_db_path() -> Path:
    """Return the per-user/app-private database path for Windows, Android, or local fallback."""
    flet_storage = os.getenv("FLET_APP_STORAGE_DATA")
    if flet_storage:
        base_dir = Path(flet_storage)
    elif local_app_data := os.getenv("LOCALAPPDATA"):
        base_dir = Path(local_app_data) / APP_NAME
    else:
        base_dir = Path.home() / ".lifeboxd"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / "lifeboxd.db"


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and initialize schema."""
    target = str(get_default_db_path()) if db_path is None else str(db_path)
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create tables and immutability triggers if they do not exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS day_entry (
            entry_date TEXT PRIMARY KEY,
            liked INTEGER NOT NULL DEFAULT 0 CHECK (liked IN (0, 1)),
            relive INTEGER NOT NULL DEFAULT 0 CHECK (relive IN (0, 1)),
            rating REAL CHECK (
                rating IS NULL OR (
                    rating >= 0.5
                    AND rating <= 5.0
                    AND (rating * 2) = CAST(rating * 2 AS INTEGER)
                )
            ),
            review TEXT CHECK (review IS NULL OR length(review) <= 1000),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS day_comment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_date TEXT NOT NULL REFERENCES day_entry(entry_date),
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TRIGGER IF NOT EXISTS prevent_day_entry_update
        BEFORE UPDATE ON day_entry
        BEGIN
            SELECT RAISE(ABORT, 'day_entry records are immutable');
        END;

        CREATE TRIGGER IF NOT EXISTS prevent_day_entry_delete
        BEFORE DELETE ON day_entry
        BEGIN
            SELECT RAISE(ABORT, 'day_entry records cannot be deleted');
        END;

        CREATE TRIGGER IF NOT EXISTS prevent_day_comment_update
        BEFORE UPDATE ON day_comment
        BEGIN
            SELECT RAISE(ABORT, 'day_comment records are immutable');
        END;

        CREATE TRIGGER IF NOT EXISTS prevent_day_comment_delete
        BEFORE DELETE ON day_comment
        BEGIN
            SELECT RAISE(ABORT, 'day_comment records cannot be deleted');
        END;
        """
    )
    conn.commit()


def local_today() -> date:
    """Return the device's current local calendar date."""
    return datetime.now().date()


def local_now_iso() -> str:
    """Return the device's current local timestamp as an ISO-8601 string."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse_iso_date(value: str | date) -> date:
    """Parse a date object or strict YYYY-MM-DD string into a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("Date must be a date object or YYYY-MM-DD string.")
    return date.fromisoformat(value)


def count_words(text: str) -> int:
    """Count whitespace-separated words in text."""
    return len(text.split())


def is_within_log_window(target_date: str | date, today: date | None = None) -> bool:
    """Return True if target_date is between today - 3 days and today (inclusive)."""
    parsed = parse_iso_date(target_date)
    ref_today = local_today() if today is None else today
    earliest = ref_today - timedelta(days=MAX_PAST_DAYS)
    return earliest <= parsed <= ref_today


def has_entry(conn: sqlite3.Connection, entry_date: str | date) -> bool:
    """Return True if a day_entry exists for entry_date."""
    iso_date = parse_iso_date(entry_date).isoformat()
    row = conn.execute(
        "SELECT 1 FROM day_entry WHERE entry_date = ?",
        (iso_date,),
    ).fetchone()
    return row is not None


def get_available_log_dates(
    conn: sqlite3.Connection,
    today: date | None = None,
) -> list[date]:
    """Return unlogged dates in [today - 3 days .. today], newest first."""
    ref_today = local_today() if today is None else today
    candidates = [ref_today - timedelta(days=offset) for offset in range(MAX_PAST_DAYS + 1)]
    iso_candidates = [d.isoformat() for d in candidates]
    placeholders = ",".join("?" for _ in iso_candidates)
    rows = conn.execute(
        f"SELECT entry_date FROM day_entry WHERE entry_date IN ({placeholders})",
        iso_candidates,
    ).fetchall()
    logged = {row["entry_date"] for row in rows}
    return [d for d in candidates if d.isoformat() not in logged]


def validate_entry_input(
    entry_date: str | date,
    *,
    liked: bool = False,
    relive: bool = False,
    rating: float | None = None,
    review: str | None = None,
    today: date | None = None,
) -> tuple[str, int, int, float | None, str | None]:
    """Validate and normalize inputs for a new day_entry."""
    parsed_date = parse_iso_date(entry_date)
    ref_today = local_today() if today is None else today
    earliest = ref_today - timedelta(days=MAX_PAST_DAYS)
    if parsed_date > ref_today:
        raise ValueError("Future dates cannot be logged.")
    if parsed_date < earliest:
        raise ValueError(
            f"Dates older than {MAX_PAST_DAYS} days cannot be logged "
            f"(earliest allowed: {earliest.isoformat()})."
        )

    liked_int = 1 if liked else 0
    relive_int = 1 if relive else 0

    normalized_rating: float | None = None
    if rating is not None:
        normalized_rating = float(rating)
        if normalized_rating not in VALID_RATINGS:
            raise ValueError("Rating must be between 0.5 and 5.0 in 0.5 steps.")

    normalized_review: str | None = None
    if review is not None:
        if len(review) > MAX_REVIEW_CHARS:
            raise ValueError(f"Review cannot exceed {MAX_REVIEW_CHARS} characters.")
        if review.strip():
            normalized_review = review

    if not any((liked_int, relive_int, normalized_rating is not None, normalized_review is not None)):
        raise ValueError("Provide at least one input (Liked, Will relive, Rating, or Review).")

    return parsed_date.isoformat(), liked_int, relive_int, normalized_rating, normalized_review


def create_entry(
    conn: sqlite3.Connection,
    entry_date: str | date,
    *,
    liked: bool = False,
    relive: bool = False,
    rating: float | None = None,
    review: str | None = None,
    today: date | None = None,
    created_at: str | None = None,
) -> DayEntry:
    """Insert a new immutable day_entry and return it."""
    iso_date, liked_int, relive_int, clean_rating, clean_review = validate_entry_input(
        entry_date,
        liked=liked,
        relive=relive,
        rating=rating,
        review=review,
        today=today,
    )

    if has_entry(conn, iso_date):
        raise ValueError(f"An entry already exists for {iso_date} and cannot be overwritten.")

    timestamp = created_at or local_now_iso()
    conn.execute(
        """
        INSERT INTO day_entry (entry_date, liked, relive, rating, review, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (iso_date, liked_int, relive_int, clean_rating, clean_review, timestamp),
    )
    conn.commit()
    entry = get_entry(conn, iso_date)
    assert entry is not None
    return entry


def _row_to_entry(row: sqlite3.Row) -> DayEntry:
    return DayEntry(
        entry_date=row["entry_date"],
        liked=bool(row["liked"]),
        relive=bool(row["relive"]),
        rating=row["rating"],
        review=row["review"],
        created_at=row["created_at"],
        comment_count=row["comment_count"] if "comment_count" in row.keys() else 0,
    )


def get_entry(conn: sqlite3.Connection, entry_date: str | date) -> DayEntry | None:
    """Fetch a single day_entry by date, including its comment count."""
    iso_date = parse_iso_date(entry_date).isoformat()
    row = conn.execute(
        """
        SELECT e.*, COUNT(c.id) AS comment_count
        FROM day_entry e
        LEFT JOIN day_comment c ON c.entry_date = e.entry_date
        WHERE e.entry_date = ?
        GROUP BY e.entry_date
        """,
        (iso_date,),
    ).fetchone()
    return _row_to_entry(row) if row is not None else None


def list_entries(conn: sqlite3.Connection) -> list[DayEntry]:
    """Return all logged entries ordered newest first."""
    rows = conn.execute(
        """
        SELECT e.*, COUNT(c.id) AS comment_count
        FROM day_entry e
        LEFT JOIN day_comment c ON c.entry_date = e.entry_date
        GROUP BY e.entry_date
        ORDER BY e.entry_date DESC
        """
    ).fetchall()
    return [_row_to_entry(row) for row in rows]


def list_comments(conn: sqlite3.Connection, entry_date: str | date) -> list[DayComment]:
    """Return all comments for a logged day in chronological order."""
    iso_date = parse_iso_date(entry_date).isoformat()
    rows = conn.execute(
        """
        SELECT id, entry_date, body, created_at
        FROM day_comment
        WHERE entry_date = ?
        ORDER BY id ASC
        """,
        (iso_date,),
    ).fetchall()
    return [
        DayComment(
            id=row["id"],
            entry_date=row["entry_date"],
            body=row["body"],
            created_at=row["created_at"],
        )
        for row in rows
    ]


def add_comment(
    conn: sqlite3.Connection,
    entry_date: str | date,
    body: str,
    *,
    created_at: str | None = None,
) -> DayComment:
    """Append an immutable comment to any existing logged day (max 5, max 50 words)."""
    iso_date = parse_iso_date(entry_date).isoformat()
    if not has_entry(conn, iso_date):
        raise ValueError(f"Cannot add comment: no entry exists for {iso_date}.")

    clean_body = body.strip() if isinstance(body, str) else ""
    if not clean_body:
        raise ValueError("Comment cannot be empty.")
    if count_words(clean_body) > MAX_COMMENT_WORDS:
        raise ValueError(f"Comment cannot exceed {MAX_COMMENT_WORDS} words.")

    existing_count = conn.execute(
        "SELECT COUNT(*) FROM day_comment WHERE entry_date = ?",
        (iso_date,),
    ).fetchone()[0]
    if existing_count >= MAX_COMMENTS_PER_DAY:
        raise ValueError(f"Maximum of {MAX_COMMENTS_PER_DAY} comments reached for {iso_date}.")

    timestamp = created_at or local_now_iso()
    cursor = conn.execute(
        """
        INSERT INTO day_comment (entry_date, body, created_at)
        VALUES (?, ?, ?)
        """,
        (iso_date, clean_body, timestamp),
    )
    conn.commit()
    return DayComment(
        id=int(cursor.lastrowid),
        entry_date=iso_date,
        body=clean_body,
        created_at=timestamp,
    )


def get_downloads_dir() -> Path:
    """Return the user's Downloads directory, creating it if needed."""
    downloads_dir = Path.home() / "Downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    return downloads_dir


def build_export_filename(today: date | None = None) -> str:
    """Return the default CSV export filename for the given or current local date."""
    target_day = today or local_today()
    return f"lifeboxd-export-{target_day.isoformat()}.csv"


def export_entries_csv(conn: sqlite3.Connection) -> str:
    """Serialize all day entries and their append-only comments to CSV text."""
    entries = list_entries(conn)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)

    headers = [
        "entry_date",
        "liked",
        "relive",
        "rating",
        "review",
        "created_at",
        "comment_count",
    ]
    for idx in range(1, MAX_COMMENTS_PER_DAY + 1):
        headers.extend([f"comment_{idx}", f"comment_{idx}_created_at"])
    writer.writerow(headers)

    for entry in entries:
        comments = list_comments(conn, entry.entry_date)
        row: list[object] = [
            entry.entry_date,
            "Yes" if entry.liked else "No",
            "Yes" if entry.relive else "No",
            f"{entry.rating:.1f}" if entry.rating is not None else "",
            entry.review or "",
            entry.created_at,
            entry.comment_count,
        ]
        for idx in range(MAX_COMMENTS_PER_DAY):
            if idx < len(comments):
                row.extend([comments[idx].body, comments[idx].created_at])
            else:
                row.extend(["", ""])
        writer.writerow(row)

    return buffer.getvalue()


def save_csv_to_downloads(
    csv_text: str,
    downloads_dir: Path | None = None,
    today: date | None = None,
) -> Path:
    """Write CSV text (UTF-8 with BOM) to a unique file inside Downloads."""
    target_dir = downloads_dir if downloads_dir is not None else get_downloads_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    base_name = build_export_filename(today)
    stem = Path(base_name).stem
    suffix = Path(base_name).suffix
    candidate = target_dir / base_name
    counter = 2
    while candidate.exists():
        candidate = target_dir / f"{stem}-{counter}{suffix}"
        counter += 1

    candidate.write_bytes(csv_text.encode("utf-8-sig"))
    return candidate


def format_stars(rating: float | None) -> str:
    """Format a 0.5-5.0 star rating using glyphs, or an em-dash if unrated."""
    if rating is None:
        return "—"
    full = int(rating)
    has_half = (rating - full) >= 0.5
    return ("★" * full) + ("½" if has_half else "")


def format_entry_row_date(entry_date: str | date) -> str:
    """Format date for a Diary row, e.g. '05 SAT'."""
    d = parse_iso_date(entry_date)
    return f"{d.day:02d} {d.strftime('%a').upper()}"


def format_month_header(entry_date: str | date) -> str:
    """Format month-year group header, e.g. 'DECEMBER 2026'."""
    d = parse_iso_date(entry_date)
    return f"{d.strftime('%B').upper()} {d.year}"


def format_full_date(entry_date: str | date) -> str:
    """Format full human-readable date, e.g. 'Saturday, Dec 5, 2026'."""
    d = parse_iso_date(entry_date)
    return f"{d.strftime('%A, %b')} {d.day}, {d.year}"


def format_review_preview(review: str | None, max_chars: int = 44) -> str:
    """Return a single-line truncated preview of review text, or empty string."""
    if not review or not review.strip():
        return ""
    single_line = " ".join(review.split())
    if len(single_line) <= max_chars:
        return single_line
    return single_line[: max_chars - 1].rstrip() + "…"
