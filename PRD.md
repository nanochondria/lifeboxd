# PRD.md — LifeBoxd (Weekend MVP)

## 1. Overview
A Letterboxd-inspired daily rating app. Each day the user logs how it went (Like, Relive, 0.5–5.0 star rating, review). Past days are shown in a diary list. All data stays on the user's phone.

---

## 2. Tech Stack
* **Language:** Python only
* **UI framework:** Flet (Python UI targeting Windows desktop first, single codebase portable to Android)
* **Database:** SQLite (built-in `sqlite3`), stored on the device. Each install has its own private data.
* **No backend, no accounts, no internet required.**

---

## 3. Features

### 3.1 Today's Check-In (landing screen)
* On app open, use the phone's local date.
* If today has **no entry**, open the check-in screen with today's date (e.g. *Saturday, Dec 5, 2026*).
* If today **is already logged**, open the Diary.
* All inputs are optional:
  1. **Liked:** heart toggle (default No)
  2. **Will relive:** repeat-icon toggle (default No)
  3. **Rating:** stars in 0.5 steps (0.5 to 5.0), or unrated
  4. **Review:** text box (max 1000 characters including spaces, numbers, newlines, and special characters)
* **Save:** saves the entry (after typing `save` in an immutability confirmation dialog) and opens the Diary.
* **X (Close):** opens the Diary without saving.
* **Empty rule:** a day is saved only if at least one of these is true: liked, relive, a rating, or non-blank review text. Otherwise nothing is saved and the day does not appear in the Diary.

### 3.2 Diary
* Vertical list grouped by month and year (e.g. *DECEMBER 2026*), newest first.
* Only logged days appear.
* Each row shows:
  * Date (e.g. `05 SAT`)
  * Star rating (e.g. `★★★★½`), or a dash if unrated
  * `♥` if liked
  * `↻` if relive
  * Review: if text exists, show the icon **plus** a short text preview. If not, show the icon only.
* **"+ Log a Day"** button: choose today or an unlogged date from the past 3 days (`today - 3 days .. today`). Future dates and dates older than 3 days are not allowed. If today and the last 3 days are all filled, prompt that they are already filled.

### 3.3 Logged Days Are Read-Only (+ Append-Only Comments)
* Tapping a row opens a read-only view with the full review.
* A logged day **cannot be edited or deleted**.
* Saving is final, confirmed by typing `save` in a modal dialog before saving.
* Users can append up to **5 read-only comments** on any logged day (even older than 3 days), max **50 words** each; comments cannot be edited or deleted.

---

## 4. Database (`day_entry` table)

| Column | Type | Notes |
|---|---|---|
| `entry_date` | TEXT (`YYYY-MM-DD`) | Primary key, one entry per date |
| `liked` | INTEGER | 0 or 1, default 0 |
| `relive` | INTEGER | 0 or 1, default 0 |
| `rating` | REAL | Nullable, 0.5 to 5.0 in 0.5 steps |
| `review` | TEXT | Nullable, max 1000 characters |
| `created_at` | TEXT | Device local ISO-8601 timestamp |

### `day_comment` table
| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER | Primary key, autoincrement |
| `entry_date` | TEXT | Foreign key -> `day_entry(entry_date)` |
| `body` | TEXT | Non-blank, max 50 words |
| `created_at` | TEXT | Device local ISO-8601 timestamp |

---

## 5. Out of Scope
Accounts and login, cloud sync, editing or deleting entries, photo uploads, social features.