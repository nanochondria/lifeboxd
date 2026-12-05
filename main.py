"""LifeBoxd — Offline-first daily rating & diary app (Flet + SQLite, Windows & Android)."""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path
import sqlite3

import flet as ft

import db

ASSETS_DIR = Path(os.getenv("FLET_ASSETS_DIR") or (Path(__file__).resolve().parent / "assets"))
ICON_PATH = ASSETS_DIR / "window_icon.ico"


def _resolve_icon_path() -> Path:
    """Resolve window_icon.ico from FLET_ASSETS_DIR in packaged builds or local assets/."""
    env_dir = os.getenv("FLET_ASSETS_DIR")
    if env_dir:
        candidate = Path(env_dir) / "window_icon.ico"
        if candidate.exists():
            return candidate
    return ICON_PATH

BG_COLOR = "#14181C"
SURFACE_RECESSED = "#1C2229"
CARD_COLOR = "#2C3440"
CARD_BORDER = "#445566"
TILE_BORDER = ft.Colors.with_opacity(0.1, "#FFFFFF")
TEXT_PRIMARY = "#FFFFFF"
TEXT_MUTED = "#99AABB"
ACCENT_GREEN = "#00AC1C"
ACCENT_ORANGE = "#FF8000"
ACCENT_BLUE = "#40BCF4"
ERROR_COLOR = "#F87171"

FONT_DISPLAY = "Georgia"
RADIUS_TILE = 3
RADIUS_CARD = 4
MAX_CONTENT_WIDTH = 960
MAX_DIALOG_WIDTH = 460
DESKTOP_PLATFORMS = frozenset(
    {
        ft.PagePlatform.WINDOWS,
        ft.PagePlatform.MACOS,
        ft.PagePlatform.LINUX,
    }
)


def _primary_button(
    label: str,
    on_click: object,
    *,
    disabled: bool = False,
) -> ft.FilledButton:
    """Create a crisp Letterboxd-style primary green CTA button."""
    return ft.FilledButton(
        content=label,
        bgcolor=ACCENT_GREEN,
        color=TEXT_PRIMARY,
        disabled=disabled,
        on_click=on_click,
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=RADIUS_TILE),
            text_style=ft.TextStyle(size=12, weight=ft.FontWeight.BOLD, letter_spacing=0.6),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
        ),
    )


def _secondary_button(label: str, on_click: object) -> ft.OutlinedButton:
    """Create a muted-slate bordered secondary action button."""
    return ft.OutlinedButton(
        content=label,
        on_click=on_click,
        style=ft.ButtonStyle(
            color=TEXT_MUTED,
            side=ft.BorderSide(1, CARD_BORDER),
            shape=ft.RoundedRectangleBorder(radius=RADIUS_TILE),
            text_style=ft.TextStyle(size=12, weight=ft.FontWeight.W_600, letter_spacing=0.5),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
        ),
    )


def _text_button(label: str, on_click: object) -> ft.TextButton:
    """Create a subtle dialog text button."""
    return ft.TextButton(
        content=label,
        on_click=on_click,
        style=ft.ButtonStyle(
            color=TEXT_MUTED,
            shape=ft.RoundedRectangleBorder(radius=RADIUS_TILE),
            text_style=ft.TextStyle(size=12, weight=ft.FontWeight.W_600, letter_spacing=0.5),
        ),
    )


class LifeBoxdApp:
    """Main Flet application controller for LifeBoxd."""

    def __init__(self, page: ft.Page, conn: sqlite3.Connection) -> None:
        self.page = page
        self.conn = conn
        self.file_picker = ft.FilePicker()
        self.root = ft.Container(
            expand=True,
            alignment=ft.Alignment.TOP_CENTER,
            padding=ft.Padding.symmetric(horizontal=20, vertical=16),
        )

        self.page.title = db.APP_NAME
        self.page.bgcolor = BG_COLOR
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        if getattr(self.page, "platform", None) in DESKTOP_PLATFORMS:
            icon_path = _resolve_icon_path()
            if icon_path.exists():
                self.page.window.icon = str(icon_path)
            self.page.window.width = 560
            self.page.window.height = 800
            self.page.window.min_width = 430
            self.page.window.min_height = 620
            self.page.window.resizable = True
        self.page.add(ft.SafeArea(content=self.root, expand=True))

        today = db.local_today()
        if db.has_entry(self.conn, today):
            self.show_diary()
        else:
            self.show_check_in(today)

    def _notify(self, message: str) -> None:
        self.page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message, color=TEXT_PRIMARY),
                bgcolor=CARD_COLOR,
            )
        )

    def _set_view(self, control: ft.Control) -> None:
        self.root.content = ft.Container(
            max_width=MAX_CONTENT_WIDTH,
            expand=True,
            content=control,
        )
        self.page.update()

    async def _on_export_csv(self, _: ft.ControlEvent) -> None:
        if not db.list_entries(self.conn):
            self._notify("No entries to export yet.")
            return

        csv_text = db.export_entries_csv(self.conn)
        if getattr(self.page, "platform", None) in DESKTOP_PLATFORMS:
            try:
                saved_path = db.save_csv_to_downloads(csv_text)
                self._notify(f"Exported CSV to {saved_path}")
                return
            except OSError:
                pass

        try:
            saved_path = await self.file_picker.save_file(
                dialog_title="Save LifeBoxd CSV",
                file_name=db.build_export_filename(),
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["csv"],
                src_bytes=csv_text.encode("utf-8-sig"),
            )
        except Exception as exc:
            self._notify(f"Export failed: {exc}")
            return

        if saved_path:
            self._notify("Exported CSV saved.")
        else:
            self._notify("Export cancelled.")

    # ------------------------------------------------------------------
    # Screen 1: Check-In (draft only; permanent once "save" is confirmed)
    # ------------------------------------------------------------------
    def show_check_in(self, target_date: date) -> None:
        state: dict[str, object] = {
            "liked": False,
            "relive": False,
            "rating": None,
        }

        error_text = ft.Text("", color=ERROR_COLOR, size=13, visible=False)
        rating_label = ft.Text("Unrated", color=TEXT_MUTED, size=14, weight=ft.FontWeight.W_600)
        char_counter = ft.Text(f"0 / {db.MAX_REVIEW_CHARS}", color=TEXT_MUTED, size=12)

        liked_icon = ft.Icon(ft.Icons.FAVORITE_BORDER, color=TEXT_MUTED, size=20)
        liked_label = ft.Text("Liked: No", color=TEXT_PRIMARY, size=14)
        liked_btn = ft.Container(
            content=ft.Row([liked_icon, liked_label], spacing=8, alignment=ft.MainAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(horizontal=14, vertical=12),
            border_radius=RADIUS_CARD,
            bgcolor=CARD_COLOR,
            border=ft.Border.all(1, CARD_BORDER),
            expand=True,
        )

        relive_icon = ft.Icon(ft.Icons.REPEAT, color=TEXT_MUTED, size=20)
        relive_label = ft.Text("Will relive: No", color=TEXT_PRIMARY, size=14)
        relive_btn = ft.Container(
            content=ft.Row([relive_icon, relive_label], spacing=8, alignment=ft.MainAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(horizontal=14, vertical=12),
            border_radius=RADIUS_CARD,
            bgcolor=CARD_COLOR,
            border=ft.Border.all(1, CARD_BORDER),
            expand=True,
        )

        star_icons: list[ft.Icon] = []
        star_stacks: list[ft.Stack] = []

        def refresh_stars() -> None:
            current = state["rating"]
            for idx, icon in enumerate(star_icons, start=1):
                if isinstance(current, float) and current >= idx:
                    icon.icon = ft.Icons.STAR
                    icon.color = ACCENT_GREEN
                elif isinstance(current, float) and current >= idx - 0.5:
                    icon.icon = ft.Icons.STAR_HALF
                    icon.color = ACCENT_GREEN
                else:
                    icon.icon = ft.Icons.STAR_BORDER
                    icon.color = CARD_BORDER
            rating_label.value = f"{current:.1f} / 5.0" if isinstance(current, float) else "Unrated"
            rating_label.color = ACCENT_GREEN if isinstance(current, float) else TEXT_MUTED

        def make_star_handler(value: float):
            def on_star_click(_: ft.ControlEvent) -> None:
                state["rating"] = None if state["rating"] == value else value
                error_text.visible = False
                refresh_stars()
                self.page.update()

            return on_star_click

        for idx in range(1, 6):
            icon = ft.Icon(ft.Icons.STAR_BORDER, color=CARD_BORDER, size=40)
            star_icons.append(icon)
            star_stacks.append(
                ft.Stack(
                    width=44,
                    height=44,
                    controls=[
                        ft.Container(
                            content=icon,
                            width=44,
                            height=44,
                            alignment=ft.Alignment.CENTER,
                        ),
                        ft.Row(
                            spacing=0,
                            controls=[
                                ft.Container(
                                    width=22,
                                    height=44,
                                    tooltip=f"{idx - 0.5:.1f} stars",
                                    on_click=make_star_handler(idx - 0.5),
                                ),
                                ft.Container(
                                    width=22,
                                    height=44,
                                    tooltip=f"{idx:.1f} stars",
                                    on_click=make_star_handler(float(idx)),
                                ),
                            ],
                        ),
                    ],
                )
            )

        def on_toggle_liked(_: ft.ControlEvent) -> None:
            is_liked = not bool(state["liked"])
            state["liked"] = is_liked
            liked_icon.icon = ft.Icons.FAVORITE if is_liked else ft.Icons.FAVORITE_BORDER
            liked_icon.color = ACCENT_ORANGE if is_liked else TEXT_MUTED
            liked_label.value = "Liked: Yes" if is_liked else "Liked: No"
            liked_btn.border = ft.Border.all(1, ACCENT_ORANGE if is_liked else CARD_BORDER)
            error_text.visible = False
            self.page.update()

        def on_toggle_relive(_: ft.ControlEvent) -> None:
            will_relive = not bool(state["relive"])
            state["relive"] = will_relive
            relive_icon.color = ACCENT_BLUE if will_relive else TEXT_MUTED
            relive_label.value = "Will relive: Yes" if will_relive else "Will relive: No"
            relive_btn.border = ft.Border.all(1, ACCENT_BLUE if will_relive else CARD_BORDER)
            error_text.visible = False
            self.page.update()

        liked_btn.on_click = on_toggle_liked
        relive_btn.on_click = on_toggle_relive

        review_field = ft.TextField(
            hint_text="Write about your day (optional)...",
            hint_style=ft.TextStyle(color=TEXT_MUTED),
            multiline=True,
            min_lines=5,
            max_lines=8,
            max_length=db.MAX_REVIEW_CHARS,
            border_radius=RADIUS_CARD,
            border_color=CARD_BORDER,
            focused_border_color=ACCENT_GREEN,
            bgcolor=SURFACE_RECESSED,
            color=TEXT_PRIMARY,
            expand=True,
        )

        def on_review_change(_: ft.ControlEvent) -> None:
            length = len(review_field.value or "")
            char_counter.value = f"{length} / {db.MAX_REVIEW_CHARS}"
            char_counter.color = ERROR_COLOR if length >= db.MAX_REVIEW_CHARS else TEXT_MUTED
            error_text.visible = False
            self.page.update()

        review_field.on_change = on_review_change

        def open_confirm_save_dialog() -> None:
            confirm_input = ft.TextField(
                hint_text="Type save",
                hint_style=ft.TextStyle(color=TEXT_MUTED),
                autofocus=True,
                bgcolor=SURFACE_RECESSED,
                border_radius=RADIUS_TILE,
                border_color=CARD_BORDER,
                focused_border_color=ACCENT_GREEN,
                color=TEXT_PRIMARY,
                expand=True,
            )
            confirm_btn = _primary_button("Confirm Save", None, disabled=True)

            def on_confirm_text_change(_: ft.ControlEvent) -> None:
                confirm_btn.disabled = (confirm_input.value or "").strip() != "save"
                self.page.update()

            def on_confirm_submit(_: ft.ControlEvent) -> None:
                if (confirm_input.value or "").strip() != "save":
                    return
                try:
                    db.create_entry(
                        self.conn,
                        target_date,
                        liked=bool(state["liked"]),
                        relive=bool(state["relive"]),
                        rating=state["rating"] if isinstance(state["rating"], float) else None,
                        review=review_field.value,
                    )
                except ValueError as exc:
                    self.page.pop_dialog()
                    error_text.value = str(exc)
                    error_text.visible = True
                    self.page.update()
                    return

                self.page.pop_dialog()
                self._notify(f"Saved entry for {db.format_full_date(target_date)}.")
                self.show_diary()

            confirm_input.on_change = on_confirm_text_change
            confirm_btn.on_click = on_confirm_submit

            dialog = ft.AlertDialog(
                modal=True,
                bgcolor=CARD_COLOR,
                shape=ft.RoundedRectangleBorder(radius=RADIUS_CARD),
                title=ft.Row(
                    [
                        ft.Icon(ft.Icons.LOCK_OUTLINE, color=ACCENT_ORANGE),
                        ft.Text("Confirm Permanent Save", color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=8,
                ),
                content=ft.Container(
                    max_width=MAX_DIALOG_WIDTH,
                    content=ft.Column(
                        tight=True,
                        spacing=12,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        controls=[
                            ft.Text(
                                "Once saved, this day's Liked status, Will relive status, Rating, "
                                "and Review are immutable and cannot be edited or deleted.",
                                color=TEXT_PRIMARY,
                                size=13,
                            ),
                            ft.Text(
                                'Type "save" below to confirm:',
                                color=TEXT_MUTED,
                                size=13,
                            ),
                            ft.Row([confirm_input]),
                        ],
                    ),
                ),
                actions=[
                    _text_button("Cancel", lambda _: self.page.pop_dialog()),
                    confirm_btn,
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            self.page.show_dialog(dialog)

        def on_save_click(_: ft.ControlEvent) -> None:
            try:
                db.validate_entry_input(
                    target_date,
                    liked=bool(state["liked"]),
                    relive=bool(state["relive"]),
                    rating=state["rating"] if isinstance(state["rating"], float) else None,
                    review=review_field.value,
                )
            except ValueError as exc:
                error_text.value = str(exc)
                error_text.visible = True
                self.page.update()
                return
            open_confirm_save_dialog()

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Column(
                    spacing=2,
                    expand=True,
                    controls=[
                        ft.Text(
                            "Daily Check-In",
                            size=12,
                            color=ACCENT_GREEN,
                            weight=ft.FontWeight.W_600,
                            style=ft.TextStyle(letter_spacing=0.8),
                        ),
                        ft.Text(
                            db.format_full_date(target_date),
                            size=24,
                            color=TEXT_PRIMARY,
                            font_family=FONT_DISPLAY,
                            weight=ft.FontWeight.BOLD,
                        ),
                    ],
                ),
                ft.IconButton(
                    icon=ft.Icons.CLOSE,
                    icon_color=TEXT_MUTED,
                    tooltip="Close without saving",
                    on_click=lambda _: self.show_diary(),
                ),
            ],
        )

        immutability_banner = ft.Container(
            bgcolor=CARD_COLOR,
            border=ft.Border.all(1, CARD_BORDER),
            border_radius=RADIUS_CARD,
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.LOCK_OUTLINE, color=ACCENT_ORANGE, size=18),
                    ft.Text(
                        "Saving is final — once saved, entries cannot be edited or deleted.",
                        color=TEXT_MUTED,
                        size=12,
                        expand=True,
                    ),
                ],
            ),
        )

        rating_section = ft.Container(
            bgcolor=CARD_COLOR,
            border=ft.Border.all(1, CARD_BORDER),
            border_radius=RADIUS_CARD,
            padding=ft.Padding.all(14),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text("Rating", color=TEXT_PRIMARY, size=14, weight=ft.FontWeight.W_600),
                            rating_label,
                        ],
                    ),
                    ft.Row(
                        spacing=4,
                        alignment=ft.MainAxisAlignment.CENTER,
                        controls=star_stacks,
                    ),
                    ft.Text(
                        "Tap the left or right half of a star (0.5–5.0). Tap the active half again to clear.",
                        color=TEXT_MUTED,
                        size=11,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
            ),
        )

        review_section = ft.Column(
            spacing=6,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text("Review", color=TEXT_PRIMARY, size=14, weight=ft.FontWeight.W_600),
                        char_counter,
                    ],
                ),
                ft.Row([review_field]),
            ],
        )

        view = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=14,
            controls=[
                header,
                immutability_banner,
                ft.Row([liked_btn, relive_btn], spacing=10),
                rating_section,
                review_section,
                error_text,
                ft.Row(
                    alignment=ft.MainAxisAlignment.END,
                    spacing=10,
                    controls=[
                        _secondary_button("Cancel", lambda _: self.show_diary()),
                        _primary_button("Save", on_save_click),
                    ],
                ),
            ],
        )
        self._set_view(view)

    # ------------------------------------------------------------------
    # Screen 2: Diary (Home Screen) + "+ Log a Day" 3-day window picker
    # ------------------------------------------------------------------
    def _open_log_day_picker(self) -> None:
        today = db.local_today()
        available = db.get_available_log_dates(self.conn, today=today)
        if not available:
            self.page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    bgcolor=CARD_COLOR,
                    shape=ft.RoundedRectangleBorder(radius=RADIUS_CARD),
                    title=ft.Text("All Recent Days Logged", color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
                    content=ft.Text(
                        "Today and the last 3 days are already filled. "
                        "Days older than 3 days cannot be added.",
                        color=TEXT_MUTED,
                        size=13,
                    ),
                    actions=[
                        _primary_button("OK", lambda _: self.page.pop_dialog()),
                    ],
                )
            )
            return

        available_set = set(available)
        window_dates = [today - timedelta(days=offset) for offset in range(db.MAX_PAST_DAYS + 1)]
        date_controls: list[ft.Control] = []

        def make_pick_handler(chosen: date):
            def on_pick(_: ft.ControlEvent) -> None:
                self.page.pop_dialog()
                self.show_check_in(chosen)

            return on_pick

        for d in window_dates:
            tag = "Today" if d == today else ("Yesterday" if d == today - timedelta(days=1) else f"{(today - d).days} days ago")
            label = f"{db.format_full_date(d)}  •  {tag}"
            is_open = d in available_set
            if is_open:
                date_controls.append(
                    ft.Container(
                        bgcolor=CARD_COLOR,
                        border=ft.Border.all(1, ACCENT_GREEN),
                        border_radius=RADIUS_TILE,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                        on_click=make_pick_handler(d),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text(label, color=TEXT_PRIMARY, size=13, weight=ft.FontWeight.W_500, expand=True),
                                ft.Text(
                                    "LOG",
                                    color=ACCENT_GREEN,
                                    size=11,
                                    weight=ft.FontWeight.BOLD,
                                    style=ft.TextStyle(letter_spacing=0.8),
                                ),
                            ],
                        ),
                    )
                )
            else:
                date_controls.append(
                    ft.Container(
                        bgcolor=SURFACE_RECESSED,
                        border=ft.Border.all(1, CARD_BORDER),
                        border_radius=RADIUS_TILE,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                        opacity=0.55,
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text(label, color=TEXT_MUTED, size=13, expand=True),
                                ft.Text(
                                    "LOGGED",
                                    color=TEXT_MUTED,
                                    size=11,
                                    style=ft.TextStyle(letter_spacing=0.8),
                                ),
                            ],
                        ),
                    )
                )

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                bgcolor=CARD_COLOR,
                shape=ft.RoundedRectangleBorder(radius=RADIUS_CARD),
                title=ft.Text("Log a Day", color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
                content=ft.Container(
                    max_width=MAX_DIALOG_WIDTH,
                    content=ft.Column(
                        tight=True,
                        spacing=8,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        controls=[
                            ft.Text(
                                "Choose an unlogged date from today or the past 3 days:",
                                color=TEXT_MUTED,
                                size=12,
                            ),
                            *date_controls,
                        ],
                    ),
                ),
                actions=[
                    _text_button("Close", lambda _: self.page.pop_dialog()),
                ],
            )
        )

    def _build_diary_row(self, entry: db.DayEntry) -> ft.Container:
        badges: list[ft.Control] = [
            ft.Text(
                db.format_stars(entry.rating),
                color=ACCENT_GREEN if entry.rating is not None else TEXT_MUTED,
                size=14,
                weight=ft.FontWeight.BOLD,
            )
        ]
        if entry.liked:
            badges.append(ft.Text("♥", color=ACCENT_ORANGE, size=14))
        if entry.relive:
            badges.append(ft.Text("↻", color=ACCENT_BLUE, size=14, weight=ft.FontWeight.BOLD))

        preview = db.format_review_preview(entry.review)
        if preview:
            review_row = ft.Row(
                spacing=6,
                controls=[
                    ft.Icon(ft.Icons.NOTES, color=TEXT_MUTED, size=15),
                    ft.Text(preview, color=TEXT_MUTED, size=12, expand=True, max_lines=1),
                ],
            )
        else:
            review_row = ft.Row(
                spacing=6,
                controls=[ft.Icon(ft.Icons.NOTES, color=CARD_BORDER, size=15)],
            )

        right_extras: list[ft.Control] = []
        if entry.comment_count > 0:
            right_extras.append(
                ft.Container(
                    bgcolor=SURFACE_RECESSED,
                    border=ft.Border.all(1, CARD_BORDER),
                    border_radius=RADIUS_TILE,
                    padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                    content=ft.Text(
                        f"{entry.comment_count}/{db.MAX_COMMENTS_PER_DAY}",
                        color=TEXT_MUTED,
                        size=11,
                    ),
                )
            )

        day_num, weekday = db.format_entry_row_date(entry.entry_date).split()
        date_tile = ft.Container(
            width=52,
            height=60,
            alignment=ft.Alignment.CENTER,
            bgcolor=SURFACE_RECESSED,
            border=ft.Border.all(1, TILE_BORDER),
            border_radius=RADIUS_TILE,
            content=ft.Column(
                spacing=1,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(day_num, color=TEXT_PRIMARY, size=18, weight=ft.FontWeight.BOLD),
                    ft.Text(
                        weekday,
                        color=TEXT_MUTED,
                        size=10,
                        weight=ft.FontWeight.W_600,
                        style=ft.TextStyle(letter_spacing=0.8),
                    ),
                ],
            ),
        )

        row_card = ft.Container(
            bgcolor=CARD_COLOR,
            border=ft.Border.all(1, CARD_BORDER),
            border_radius=RADIUS_CARD,
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            on_click=lambda _, iso=entry.entry_date: self.show_entry_detail(iso),
            content=ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    date_tile,
                    ft.Column(
                        expand=True,
                        spacing=4,
                        controls=[
                            ft.Row(spacing=8, controls=badges),
                            review_row,
                        ],
                    ),
                    *right_extras,
                ],
            ),
        )

        def on_row_hover(e: ft.ControlEvent) -> None:
            hovered = e.data == "true"
            row_card.border = ft.Border.all(1, ACCENT_GREEN if hovered else CARD_BORDER)
            date_tile.border = ft.Border.all(1, ACCENT_GREEN if hovered else TILE_BORDER)
            row_card.update()

        row_card.on_hover = on_row_hover
        return row_card

    def show_diary(self) -> None:
        entries = db.list_entries(self.conn)

        top_bar = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Column(
                    spacing=1,
                    expand=True,
                    controls=[
                        ft.Text(
                            db.APP_NAME,
                            size=26,
                            color=TEXT_PRIMARY,
                            font_family=FONT_DISPLAY,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            "Box Of Life",
                            size=12,
                            color=TEXT_MUTED,
                            style=ft.TextStyle(letter_spacing=0.6),
                        ),
                    ],
                ),
                ft.Row(
                    spacing=8,
                    controls=[
                        _secondary_button("Export", self._on_export_csv),
                        _primary_button("+ Log?", lambda _: self._open_log_day_picker()),
                    ],
                ),
            ],
        )

        body_controls: list[ft.Control] = []
        if not entries:
            body_controls.append(
                ft.Container(
                    bgcolor=CARD_COLOR,
                    border=ft.Border.all(1, CARD_BORDER),
                    border_radius=RADIUS_CARD,
                    padding=ft.Padding.all(24),
                    margin=ft.Margin.only(top=16),
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                        controls=[
                            ft.Text("No days logged yet", color=TEXT_PRIMARY, size=16, weight=ft.FontWeight.BOLD),
                            ft.Text(
                                'Tap "+ Log?" to log today or up to the past 3 days.',
                                color=TEXT_MUTED,
                                size=13,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                    ),
                )
            )
        else:
            current_month: str | None = None
            for entry in entries:
                month_header = db.format_month_header(entry.entry_date)
                if month_header != current_month:
                    current_month = month_header
                    body_controls.append(
                        ft.Container(
                            padding=ft.Padding.only(top=14, bottom=4),
                            border=ft.Border.only(bottom=ft.BorderSide(1, CARD_BORDER)),
                            content=ft.Text(
                                month_header,
                                color=TEXT_MUTED,
                                size=11,
                                weight=ft.FontWeight.W_600,
                                style=ft.TextStyle(letter_spacing=1.0),
                            ),
                        )
                    )
                body_controls.append(self._build_diary_row(entry))

        view = ft.Column(
            expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=12,
            controls=[
                top_bar,
                ft.ListView(
                    expand=True,
                    spacing=8,
                    controls=body_controls,
                ),
            ],
        )
        self._set_view(view)

    # ------------------------------------------------------------------
    # Screen 3: Entry Detail (Read-Only Entry + Append-Only Comments)
    # ------------------------------------------------------------------
    def show_entry_detail(self, entry_date: str) -> None:
        entry = db.get_entry(self.conn, entry_date)
        if entry is None:
            self.show_diary()
            return
        comments = db.list_comments(self.conn, entry_date)

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(
                    spacing=6,
                    expand=True,
                    controls=[
                        ft.IconButton(
                            icon=ft.Icons.ARROW_BACK,
                            icon_color=TEXT_PRIMARY,
                            tooltip="Back to Diary",
                            on_click=lambda _: self.show_diary(),
                        ),
                        ft.Column(
                            spacing=1,
                            expand=True,
                            controls=[
                                ft.Text(
                                    db.format_full_date(entry.entry_date),
                                    color=TEXT_PRIMARY,
                                    size=22,
                                    font_family=FONT_DISPLAY,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text("Read-only entry", color=TEXT_MUTED, size=11),
                            ],
                        ),
                    ],
                ),
                ft.Icon(ft.Icons.LOCK_OUTLINE, color=ACCENT_ORANGE, size=18),
            ],
        )

        status_pills: list[ft.Control] = [
            ft.Container(
                bgcolor=SURFACE_RECESSED,
                border=ft.Border.all(1, CARD_BORDER),
                border_radius=RADIUS_TILE,
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                content=ft.Text(
                    f"{db.format_stars(entry.rating)}"
                    + (f"  ({entry.rating:.1f}/5.0)" if entry.rating is not None else "  (Unrated)"),
                    color=ACCENT_GREEN if entry.rating is not None else TEXT_MUTED,
                    size=13,
                    weight=ft.FontWeight.W_600,
                ),
            )
        ]
        if entry.liked:
            status_pills.append(
                ft.Container(
                    bgcolor=SURFACE_RECESSED,
                    border=ft.Border.all(1, ACCENT_ORANGE),
                    border_radius=RADIUS_TILE,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Text("♥ Liked", color=ACCENT_ORANGE, size=13, weight=ft.FontWeight.W_600),
                )
            )
        if entry.relive:
            status_pills.append(
                ft.Container(
                    bgcolor=SURFACE_RECESSED,
                    border=ft.Border.all(1, ACCENT_BLUE),
                    border_radius=RADIUS_TILE,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Text("↻ Will Relive", color=ACCENT_BLUE, size=13, weight=ft.FontWeight.W_600),
                )
            )

        entry_card = ft.Container(
            bgcolor=CARD_COLOR,
            border=ft.Border.all(1, CARD_BORDER),
            border_radius=RADIUS_CARD,
            padding=ft.Padding.all(16),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Row(wrap=True, spacing=8, run_spacing=8, controls=status_pills),
                    ft.Text(
                        entry.review if entry.review else "No Log.",
                        color=TEXT_PRIMARY if entry.review else TEXT_MUTED,
                        size=14,
                    ),
                    ft.Text(f"Logged at: {entry.created_at}", color=TEXT_MUTED, size=11),
                ],
            ),
        )

        comment_controls: list[ft.Control] = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        f"Comments ({len(comments)} / {db.MAX_COMMENTS_PER_DAY})",
                        color=TEXT_PRIMARY,
                        size=15,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text("Append-only • max 50 words", color=TEXT_MUTED, size=11),
                ],
            )
        ]

        if not comments:
            comment_controls.append(
                ft.Text("No comments yet.", color=TEXT_MUTED, size=12)
            )
        else:
            for c in comments:
                comment_controls.append(
                    ft.Container(
                        bgcolor=CARD_COLOR,
                        border=ft.Border.all(1, CARD_BORDER),
                        border_radius=RADIUS_TILE,
                        padding=ft.Padding.all(12),
                        content=ft.Column(
                            spacing=4,
                            controls=[
                                ft.Text(c.body, color=TEXT_PRIMARY, size=13),
                                ft.Text(c.created_at, color=TEXT_MUTED, size=11),
                            ],
                        ),
                    )
                )

        if len(comments) < db.MAX_COMMENTS_PER_DAY:
            comment_field = ft.TextField(
                hint_text="Add a permanent comment (max 50 words)...",
                hint_style=ft.TextStyle(color=TEXT_MUTED),
                multiline=True,
                min_lines=2,
                max_lines=4,
                bgcolor=SURFACE_RECESSED,
                border_radius=RADIUS_CARD,
                border_color=CARD_BORDER,
                focused_border_color=ACCENT_GREEN,
                color=TEXT_PRIMARY,
                expand=True,
            )
            word_counter = ft.Text(f"0 / {db.MAX_COMMENT_WORDS} words", color=TEXT_MUTED, size=11)
            comment_error = ft.Text("", color=ERROR_COLOR, size=12, visible=False)

            def on_comment_change(_: ft.ControlEvent) -> None:
                words = db.count_words(comment_field.value or "")
                word_counter.value = f"{words} / {db.MAX_COMMENT_WORDS} words"
                word_counter.color = ERROR_COLOR if words > db.MAX_COMMENT_WORDS else TEXT_MUTED
                comment_error.visible = False
                self.page.update()

            def on_add_comment(_: ft.ControlEvent) -> None:
                try:
                    db.add_comment(self.conn, entry.entry_date, comment_field.value or "")
                except ValueError as exc:
                    comment_error.value = str(exc)
                    comment_error.visible = True
                    self.page.update()
                    return
                self._notify("Comment added.")
                self.show_entry_detail(entry.entry_date)

            comment_field.on_change = on_comment_change

            comment_controls.extend(
                [
                    ft.Row([comment_field]),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            word_counter,
                            _primary_button("Add Comment", on_add_comment),
                        ],
                    ),
                    ft.Text(
                        "Comments cannot be edited or deleted once added.",
                        color=TEXT_MUTED,
                        size=11,
                    ),
                    comment_error,
                ]
            )
        else:
            comment_controls.append(
                ft.Text(
                    f"Comment limit reached ({db.MAX_COMMENTS_PER_DAY}/{db.MAX_COMMENTS_PER_DAY}).",
                    color=ACCENT_ORANGE,
                    size=12,
                )
            )

        view = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=14,
            controls=[
                header,
                entry_card,
                ft.Column(
                    spacing=8,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=comment_controls,
                ),
            ],
        )
        self._set_view(view)


def main(page: ft.Page) -> None:
    """Flet entrypoint."""
    conn = db.connect()
    LifeBoxdApp(page, conn)


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
