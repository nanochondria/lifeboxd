# DESIGN.md — LifeBoxd

> Design system for **LifeBoxd**, an offline-first personal daily rating & diary app (Python + Flet + SQLite) inspired by Letterboxd. Grounded in [PRD.md](PRD.md) — **In-Scope MVP only** (no accounts, sync, social feeds, movie posters, or entry editing/deletion).

---

## Visual Direction
Darkened cinema-lobby aesthetic adapted for personal daily reflection ("log every day like a film you watched forever"). Puts daily ratings, emotional markers, and written reflections first through deep slate surfaces, high-contrast neutral typography, crisp `3px–4px` editorial corners, and Letterboxd's signature green/blue/orange accents for ratings, actions, and permanence cues.

Designed for a focused single-column desktop portrait window (`560×800` default, minimum `430×620`) that scales cleanly to Android mobile screens without layout rewrites.

---

## Color Palette

### Core Surfaces & Neutrals
- **Background Primary (App Canvas):** `#14181C` (Deep Cinema Black/Slate)
- **Background Recessed (Date Tiles, Inputs, Inactive Pills):** `#1C2229` (Recessed Slate)
- **Background Elevated (Cards, Diary Rows, Modals, Snackbars):** `#2C3440` (Dark Slate)
- **Border / Divider:** `#445566` (Muted Slate) — or subtle `1px solid rgba(255,255,255,0.1)` on inset tiles
- **Text Primary:** `#FFFFFF` (Pure White)
- **Text Secondary / Muted:** `#99AABB` (Pewter Gray)

### Semantic Accents
- **Brand Primary / CTA / Star Ratings:** `#00AC1C` (Letterboxd Green) — primary buttons (`Save`, `+ Log a Day`, `Confirm Save`, `Add Comment`), active `0.5–5.0` star icons, active date highlights, and `Daily Check-In` eyebrow label.
- **Accent Secondary (Will Relive / Action):** `#40BCF4` (Sky Blue) — `Will relive` (`↻`) toggle state, diary badge, and detail pill.
- **Accent Tertiary (Liked / Permanence / Highlights):** `#FF8000` (Cinema Orange) — `Liked` (`♥`) toggle state & diary badge, immutability lock icons (`LOCK_OUTLINE`), and `5/5` comment limit notice.
- **Validation / Error State:** `#F87171` (Soft Red) — inline validation messages and character/word limit overflow counters only.

---

## Typography

### Font Families
- **Display / Editorial Headlines:** `Tiempos Headline`, `Georgia`, `serif`
  - **Screen Date Headline / App Wordmark:** `24px–28px`, Weight `700`, Line-height `1.2`, Color `#FFFFFF`
- **UI / Headings & Body:** `GraphikWeb`, `Inter`, `Segoe UI`, `Roboto`, `-apple-system`, `sans-serif`
  - **Section / Month Group Heading:** `11px–12px`, Weight `600`, Uppercase, Letter-spacing `0.08em`, Color `#99AABB`
  - **Card / Modal Title:** `16px–20px`, Weight `600`–`700`, Color `#FFFFFF`
  - **Body / Review & Comment Prose:** `14px–16px`, Weight `400`, Line-height `1.5`, Color `#FFFFFF`
  - **Button Labels:** `12px–13px`, Weight `700`, Uppercase, Letter-spacing `0.05em`
  - **Metadata / Counters / Timestamps:** `11px–12px`, Weight `400`–`600`, Color `#99AABB`

> **Offline Asset Rule:** LifeBoxd runs strictly offline. Do not fetch remote webfonts; bundle `Tiempos Headline` / `GraphikWeb` locally if licensed assets are added, or rely on the system serif (`Georgia`) and platform sans-serif (`Segoe UI` on Windows, `Roboto` on Android) fallbacks.

---

## Layout & Spacing
- **Base Unit:** `4px` / `8px` grid
- **Viewport & Container:** Single-column layout, max width `560px–640px` centered (`16px–20px` horizontal padding; `16px` vertical padding)
- **Card / Diary Row Gap:** `8px–12px`
- **Section Spacing:** `24px–32px` (or `16px` compact vertical spacing within dense forms)
- **Corner Radius:** `3px–4px` across buttons, cards, date tiles, toggles, status chips, inputs, and dialogs (crisp editorial edges; avoid heavy `10px+` pill rounding)
- **Elevation:** Flat hierarchy using surface color shifts (`#14181C` -> `#1C2229` -> `#2C3440`) and `1px` borders rather than heavy drop shadows.

---

## Core Components & Rules

### 1. Date Tile (Diary Row Anchor)
LifeBoxd's visual counterpart to Letterboxd's `2:3` movie poster thumbnail.
- **Dimensions:** Fixed vertical tile (`52px × 64px` or `54px` wide), `3px–4px` border-radius.
- **Surface & Border:** `#1C2229` background with `1px solid rgba(255,255,255,0.1)` border; hover/focus shifts row/tile border toward `#00AC1C`.
- **Content:** Two-line stacked date (`05` bold `#FFFFFF` above `SAT` uppercase `11px` `#99AABB`).

### 2. Primary & Secondary Buttons
- **Primary Button (`Save`, `+ Log a Day`, `Confirm Save`, `Add Comment`):** `#00AC1C` background, `#FFFFFF` uppercase bold text (`12px–13px`), `3px` border-radius, subtle top inner highlight (`rgba(255,255,255,0.15)`). Disabled state lowers opacity (`0.4`) on `#2C3440` with muted text.
- **Secondary / Cancel Button (`Cancel`, `Close`):** Transparent or `#2C3440` surface, `1px solid #445566` border, `#99AABB` text (`#FFFFFF` on hover), `3px` border-radius.

### 3. Half-Star Rating Control (`0.5–5.0`)
- **Interactive Input (Check-In):** 5 star slots with distinct left-half (`x - 0.5`) and right-half (`x.0`) hit targets (`≥ 40px × 40px` per star for desktop click + mobile touch ergonomics).
- **Coloring:** Filled/half-filled stars in `#00AC1C`; empty stars in `#445566`. Live numeric readout in `#00AC1C` (`4.5 / 5.0`) or `#99AABB` (`Unrated`).
- **Clear Rule:** Tapping the currently active half-star clears the rating back to `Unrated`.
- **Read-Only Display (Diary & Detail):** Compact star glyphs (`★★★★½`) in `#00AC1C`, or em-dash (`—`) in `#99AABB` when unrated.

### 4. Sentiment & Intent Toggles (`Liked` & `Will relive`)
Equal-width two-column row of toggle tiles (`#2C3440` background, `3px–4px` radius, `1px solid #445566` inactive border, `44px+` height).
- **Liked (`♥`):** Inactive `#99AABB` outline heart; active fills `#FF8000` heart + `1px solid #FF8000` border.
- **Will relive (`↻`):** Inactive `#99AABB` repeat icon; active turns `#40BCF4` icon + `1px solid #40BCF4` border.

### 5. Immutability Notice & "Confirm Permanent Save" Modal
- **Inline Banner (Check-In):** `#2C3440` surface, `1px solid #445566`, `3px–4px` radius, `#FF8000` lock icon + muted copy stating entries cannot be edited or deleted once saved.
- **Confirmation Modal:** Modal backdrop over `#14181C`, `#2C3440` dialog (`4px` radius, `1px solid #445566`), `#FF8000` lock header, irreversibility warning, and focused text input requiring exact `"save"` before enabling the `#00AC1C` `Confirm Save` button.

### 6. Text Inputs & Counters
- **Review & Comment Fields:** `#1C2229` background, `1px solid #445566` resting border, `#00AC1C` focused border, `3px–4px` radius, `#FFFFFF` text, `#99AABB` placeholder.
- **Counters:** Right-aligned `11px–12px` `#99AABB` (`0 / 1000` for Check-In review; `0 / 50 words` for comments), switching to `#F87171` at or above the limit.

### 7. Status Chips & Comment Badges
- **Detail Status Pills:** `#1C2229` fill, `3px` radius, `1px solid` semantic border (`#445566` for rating, `#FF8000` for `♥ Liked`, `#40BCF4` for `↻ Will relive`).
- **Diary Comment Badge:** Compact `#1C2229` chip (`n/5`, `11px` `#99AABB`, `3px` radius) shown on diary rows only when `comment_count > 0`.

---

## Screen Blueprints (In-Scope MVP)

1. **Today's Check-In (Draft Screen)**
   - **Header:** `DAILY CHECK-IN` eyebrow (`#00AC1C`, uppercase), serif full-date headline (`Saturday, Dec 5, 2026`), and `×` close icon button (returns to Diary without saving).
   - **Body Stack:** Immutability banner -> 2-column `Liked` / `Will relive` toggles -> Star rating card (`0.5–5.0` + clear hint) -> Review box (`0 / 1000` counter) -> inline validation error (if all inputs blank) -> right-aligned `Cancel` + `Save` footer.
2. **Diary (Home Screen)**
   - **Top Bar:** `LifeBoxd` serif wordmark + `DAILY DIARY` subtitle on left; `+ LOG A DAY` `#00AC1C` CTA on right.
   - **Feed:** Month-year uppercase headers (`DECEMBER 2026`) with subtle `#445566` bottom divider rule, followed by newest-first Diary rows (Date Tile + star/heart/relive row + review icon/single-line preview + optional `n/5` comment badge).
   - **Empty State:** Centered `#2C3440` card (`1px solid #445566`, `4px` radius) prompting the first log via `+ Log a Day`.
   - **"+ Log a Day" Window Picker Modal:** Lists the 4-day rolling window (`Today` through `3 days ago`). Open dates display `#2C3440` surface with `#00AC1C` border and `LOG` action; logged dates appear recessed (`#1C2229`, reduced opacity, `LOGGED` label). When all 4 days are logged, show an informational modal explaining older dates cannot be added.
3. **Entry Detail (Read-Only View + Append-Only Comments)**
   - **Header:** Back arrow (`←`), serif full-date title, `Read-only entry` caption (`#99AABB`), and `#FF8000` lock icon.
   - **Entry Card:** `#2C3440` container holding status pills, full review prose (or muted `No written review.`), and `Logged at` local ISO-8601 timestamp.
   - **Comments Thread:** `COMMENTS (n / 5)` heading paired with `Append-only • max 50 words` caption, chronological `#2C3440` comment cards, and either the word-counted composer (`Add Comment` CTA + permanence reminder) when `< 5` comments or a `#FF8000` limit-reached notice when `5 / 5`.

---

## Scope & Anti-Patterns (Do Not Build)
Per [PRD.md](PRD.md), exclude the following Letterboxd patterns from LifeBoxd:
- No movie posters, backdrops, or full-bleed hero banners.
- No community/average ratings (stars belong strictly to the user's self-rating).
- No user profiles, avatars, followers, social feeds, or cloud sync banners.
- No edit or delete icons on saved entries or comments.
- No heavy rounded pills (`12px+` radius) or heavy blur/drop shadows.
