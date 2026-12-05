"""UI controller tests for LifeBoxdApp using an in-memory SQLite DB and fake Page."""

from __future__ import annotations

import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import flet as ft

import db
import main


class FakeWindow:
    width = 0
    height = 0
    min_width = 0
    min_height = 0
    icon = None


class FakePage:
    def __init__(self, platform: ft.PagePlatform = ft.PagePlatform.WINDOWS) -> None:
        self.platform = platform
        self.title = ""
        self.bgcolor = ""
        self.theme_mode = None
        self.horizontal_alignment = None
        self.window = FakeWindow()
        self.controls: list[ft.Control] = []
        self.dialogs: list[object] = []
        self.updates = 0

    def add(self, *controls: ft.Control) -> None:
        self.controls.extend(controls)

    def update(self) -> None:
        self.updates += 1

    def show_dialog(self, dialog: object) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> None:
        if self.dialogs:
            self.dialogs.pop()


def _walk_controls(root: object):
    """Yield every Flet control in a tree."""
    if root is None:
        return
    yield root
    if hasattr(root, "content") and root.content is not None and not isinstance(root.content, str):
        yield from _walk_controls(root.content)
    if hasattr(root, "controls") and root.controls:
        for child in root.controls:
            yield from _walk_controls(child)
    if hasattr(root, "actions") and root.actions:
        for action in root.actions:
            yield from _walk_controls(action)


def _find_buttons(root: object, label: str) -> list[ft.Control]:
    return [
        ctrl
        for ctrl in _walk_controls(root)
        if isinstance(ctrl, (ft.FilledButton, ft.OutlinedButton, ft.TextButton))
        and ctrl.content == label
    ]


def _run_coro(coro):
    """Drive a coroutine whose awaits resolve synchronously (e.g. AsyncMock)."""
    try:
        while True:
            coro.send(None)
    except StopIteration as stop:
        return stop.value


class LifeBoxdUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = db.connect(":memory:")
        self.page = FakePage()
        self.today = db.local_today()

    def tearDown(self) -> None:
        self.conn.close()

    def test_startup_routes_to_checkin_then_save_dialog_and_diary(self) -> None:
        app = main.LifeBoxdApp(self.page, self.conn)
        self.assertEqual(self.page.title, "LifeBoxd")

        # Should open Check-In screen because today is not logged
        texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("Daily Check-In", texts)

        # Save while empty -> inline error, no confirmation dialog
        save_btn = _find_buttons(app.root, "Save")[0]
        save_btn.on_click(SimpleNamespace())
        texts_after_empty = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text) and c.visible]
        self.assertTrue(any("Provide at least one input" in t for t in texts_after_empty))
        self.assertEqual(len(self.page.dialogs), 0)

        # Toggle half-star 3.5, then clear it, then set 4.5
        star_targets = [
            c
            for c in _walk_controls(app.root)
            if isinstance(c, ft.Container) and c.tooltip == "3.5 stars"
        ]
        self.assertEqual(len(star_targets), 1)
        star_targets[0].on_click(SimpleNamespace())
        self.assertIn("3.5 / 5.0", [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)])

        # Clicking active half-star clears back to Unrated
        star_targets[0].on_click(SimpleNamespace())
        self.assertIn("Unrated", [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)])

        # Select 4.5 stars and fill review
        star_45 = [
            c
            for c in _walk_controls(app.root)
            if isinstance(c, ft.Container) and c.tooltip == "4.5 stars"
        ][0]
        star_45.on_click(SimpleNamespace())

        review_field = [c for c in _walk_controls(app.root) if isinstance(c, ft.TextField)][0]
        review_field.value = "Great productive day!"
        review_field.on_change(SimpleNamespace())

        # Click Save -> opens confirmation dialog requiring "save"
        save_btn.on_click(SimpleNamespace())
        self.assertEqual(len(self.page.dialogs), 1)
        dialog = self.page.dialogs[-1]
        self.assertIsInstance(dialog, ft.AlertDialog)

        confirm_btn = _find_buttons(dialog, "Confirm Save")[0]
        confirm_field = [c for c in _walk_controls(dialog) if isinstance(c, ft.TextField)][0]
        self.assertTrue(confirm_btn.disabled)

        confirm_field.value = "sav"
        confirm_field.on_change(SimpleNamespace())
        self.assertTrue(confirm_btn.disabled)

        confirm_field.value = "save"
        confirm_field.on_change(SimpleNamespace())
        self.assertFalse(confirm_btn.disabled)

        confirm_btn.on_click(SimpleNamespace())
        saved = db.get_entry(self.conn, self.today)
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.rating, 4.5)
        self.assertEqual(saved.review, "Great productive day!")

        # Routed to Diary
        diary_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("Box Of Life", diary_texts)

    def test_startup_routes_to_diary_and_all_four_days_filled_prompt(self) -> None:
        for offset in range(4):
            db.create_entry(self.conn, self.today - timedelta(days=offset), liked=True, today=self.today)

        app = main.LifeBoxdApp(self.page, self.conn)
        diary_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("Box Of Life", diary_texts)

        log_btn = _find_buttons(app.root, "+ Log?")[0]
        log_btn.on_click(SimpleNamespace())
        dialog = self.page.dialogs[-1]
        dialog_texts = [c.value for c in _walk_controls(dialog) if isinstance(c, ft.Text)]
        self.assertTrue(any("Today and the last 3 days are already filled" in t for t in dialog_texts))

    def test_skip_checkin_then_detail_comments_limit(self) -> None:
        old_day = self.today - timedelta(days=10)
        db.create_entry(self.conn, old_day, review="Ten days ago", today=old_day)

        app = main.LifeBoxdApp(self.page, self.conn)
        # Click X (Close) to skip Check-In to Diary
        close_btn = [c for c in _walk_controls(app.root) if isinstance(c, ft.IconButton) and c.icon == ft.Icons.CLOSE][0]
        close_btn.on_click(SimpleNamespace())

        # Open old entry detail
        app.show_entry_detail(old_day.isoformat())
        for idx in range(5):
            comment_field = [c for c in _walk_controls(app.root) if isinstance(c, ft.TextField)][0]
            add_btn = _find_buttons(app.root, "Add Comment")[0]
            comment_field.value = f"Follow up note {idx + 1}"
            comment_field.on_change(SimpleNamespace())
            add_btn.on_click(SimpleNamespace())

        detail_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("Comments (5 / 5)", detail_texts)
        self.assertIn("Comment limit reached (5/5).", detail_texts)
        self.assertEqual(len(_find_buttons(app.root, "Add Comment")), 0)

    def test_design_tokens_icon_and_centered_layout(self) -> None:
        app = main.LifeBoxdApp(self.page, self.conn)

        self.assertEqual(self.page.bgcolor, "#14181C")
        self.assertTrue((main.ASSETS_DIR / "icon_windows.png").exists())
        self.assertTrue((main.ASSETS_DIR / "icon.png").exists())
        self.assertTrue((main.ASSETS_DIR / "window_icon.ico").exists())
        self.assertFalse((main.ASSETS_DIR / "icon_windows.ico").exists())
        self.assertEqual(self.page.window.icon, str(main.ICON_PATH))

        # Centered max_width wrapper
        self.assertIsInstance(app.root.content, ft.Container)
        self.assertEqual(app.root.content.max_width, main.MAX_CONTENT_WIDTH)

        # Primary Save button uses DESIGN.md green & white text
        save_btn = _find_buttons(app.root, "Save")[0]
        self.assertEqual(save_btn.bgcolor, "#00AC1C")
        self.assertEqual(save_btn.color, "#FFFFFF")

        # Date headline uses Georgia display font
        headlines = [
            c
            for c in _walk_controls(app.root)
            if isinstance(c, ft.Text) and c.font_family == main.FONT_DISPLAY
        ]
        self.assertTrue(len(headlines) >= 1)

    def test_empty_diary_state_and_toggles_date_tile_and_comment_validation(self) -> None:
        app = main.LifeBoxdApp(self.page, self.conn)

        # Skip Check-In with no entries -> empty Diary state
        close_btn = [c for c in _walk_controls(app.root) if isinstance(c, ft.IconButton) and c.icon == ft.Icons.CLOSE][0]
        close_btn.on_click(SimpleNamespace())
        texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("No days logged yet", texts)

        # Open Check-In for today, toggle Liked + Will relive, and save
        app.show_check_in(self.today)
        liked_tile = [
            c
            for c in _walk_controls(app.root)
            if isinstance(c, ft.Container)
            and c.on_click is not None
            and any(isinstance(t, ft.Text) and t.value == "Liked: No" for t in _walk_controls(c))
        ][0]
        relive_tile = [
            c
            for c in _walk_controls(app.root)
            if isinstance(c, ft.Container)
            and c.on_click is not None
            and any(isinstance(t, ft.Text) and t.value == "Will relive: No" for t in _walk_controls(c))
        ][0]

        liked_tile.on_click(SimpleNamespace())
        relive_tile.on_click(SimpleNamespace())

        # Active border colors match DESIGN.md (#FF8000 Liked, #40BCF4 Will relive)
        self.assertEqual(liked_tile.border, ft.Border.all(1, "#FF8000"))
        self.assertEqual(relive_tile.border, ft.Border.all(1, "#40BCF4"))

        save_btn = _find_buttons(app.root, "Save")[0]
        save_btn.on_click(SimpleNamespace())
        dialog = self.page.dialogs[-1]
        confirm_field = [c for c in _walk_controls(dialog) if isinstance(c, ft.TextField)][0]
        confirm_btn = _find_buttons(dialog, "Confirm Save")[0]
        confirm_field.value = "save"
        confirm_field.on_change(SimpleNamespace())
        confirm_btn.on_click(SimpleNamespace())

        # Diary row shows stacked Date Tile (DD and DAY) and orange/blue badges
        day_num, weekday = db.format_entry_row_date(self.today).split()
        diary_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn(day_num, diary_texts)
        self.assertIn(weekday, diary_texts)
        self.assertIn("♥", diary_texts)
        self.assertIn("↻", diary_texts)

        # Click Diary row -> opens Entry Detail
        diary_row = [
            c
            for c in _walk_controls(app.root)
            if isinstance(c, ft.Container) and c.on_click is not None and c.bgcolor == main.CARD_COLOR
        ][0]
        diary_row.on_click(SimpleNamespace())

        detail_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("♥ Liked", detail_texts)
        self.assertIn("↻ Will Relive", detail_texts)

        # Blank comment rejected inline
        add_btn = _find_buttons(app.root, "Add Comment")[0]
        add_btn.on_click(SimpleNamespace())
        visible_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text) and c.visible]
        self.assertTrue(any("Comment cannot be empty" in t for t in visible_texts))

        # >50 words rejected inline
        comment_field = [c for c in _walk_controls(app.root) if isinstance(c, ft.TextField)][0]
        comment_field.value = " ".join(f"w{i}" for i in range(51))
        comment_field.on_change(SimpleNamespace())
        add_btn.on_click(SimpleNamespace())
        visible_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text) and c.visible]
        self.assertTrue(any("cannot exceed 50 words" in t for t in visible_texts))

    def test_log_day_picker_mixed_dates_logs_past_day(self) -> None:
        # Log today and 2 days ago; yesterday and 3 days ago remain open
        db.create_entry(self.conn, self.today, liked=True, today=self.today)
        db.create_entry(self.conn, self.today - timedelta(days=2), relive=True, today=self.today)

        app = main.LifeBoxdApp(self.page, self.conn)
        log_btn = _find_buttons(app.root, "+ Log?")[0]
        log_btn.on_click(SimpleNamespace())

        dialog = self.page.dialogs[-1]
        dialog_texts = [c.value for c in _walk_controls(dialog) if isinstance(c, ft.Text)]
        self.assertIn("LOG", dialog_texts)
        self.assertIn("LOGGED", dialog_texts)

        # Click the first open date (Yesterday)
        open_rows = [
            c
            for c in _walk_controls(dialog)
            if isinstance(c, ft.Container) and c.on_click is not None
        ]
        self.assertEqual(len(open_rows), 2)
        open_rows[0].on_click(SimpleNamespace())

        # Routed to Check-In for Yesterday
        yesterday_header = db.format_full_date(self.today - timedelta(days=1))
        checkin_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("Daily Check-In", checkin_texts)
        self.assertIn(yesterday_header, checkin_texts)

    def test_android_platform_skips_desktop_window_and_uses_safe_area(self) -> None:
        android_page = FakePage(platform=ft.PagePlatform.ANDROID)
        app = main.LifeBoxdApp(android_page, self.conn)

        self.assertIsNone(android_page.window.icon)
        self.assertEqual(android_page.window.width, 0)
        self.assertEqual(len(android_page.controls), 1)
        self.assertIsInstance(android_page.controls[0], ft.SafeArea)
        self.assertIs(android_page.controls[0].content, app.root)

    def test_export_csv_button_windows_android_and_empty_state(self) -> None:
        app = main.LifeBoxdApp(self.page, self.conn)
        app.show_diary()

        export_btn = _find_buttons(app.root, "Export")[0]
        _run_coro(export_btn.on_click(SimpleNamespace()))
        self.assertIsInstance(self.page.dialogs[-1], ft.SnackBar)
        self.assertEqual(self.page.dialogs[-1].content.value, "No entries to export yet.")

        db.create_entry(self.conn, self.today, liked=True, rating=5.0, review="Great day", today=self.today)
        with tempfile.TemporaryDirectory() as tmpdir:
            expected_path = Path(tmpdir) / "lifeboxd-export.csv"
            with mock.patch("db.save_csv_to_downloads", return_value=expected_path) as mocked_save:
                _run_coro(export_btn.on_click(SimpleNamespace()))
                mocked_save.assert_called_once()
                self.assertIn("Exported CSV to", self.page.dialogs[-1].content.value)

        android_page = FakePage(platform=ft.PagePlatform.ANDROID)
        android_app = main.LifeBoxdApp(android_page, self.conn)
        android_export_btn = _find_buttons(android_app.root, "Export")[0]
        save_mock = mock.AsyncMock(return_value="/storage/emulated/0/Download/lifeboxd-export.csv")
        android_app.file_picker.save_file = save_mock
        _run_coro(android_export_btn.on_click(SimpleNamespace()))
        save_mock.assert_awaited_once()
        kwargs = save_mock.call_args.kwargs
        self.assertEqual(kwargs["allowed_extensions"], ["csv"])
        self.assertTrue(kwargs["src_bytes"].decode("utf-8-sig").startswith("entry_date,"))
        self.assertEqual(android_page.dialogs[-1].content.value, "Exported CSV saved.")


if __name__ == "__main__":
    unittest.main()
