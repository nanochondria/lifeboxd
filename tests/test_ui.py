"""UI controller tests for LifeBoxdApp using an in-memory SQLite DB and fake Page."""

from __future__ import annotations

import unittest
from datetime import timedelta
from types import SimpleNamespace

import flet as ft

import db
import main


class FakeWindow:
    width = 0
    height = 0
    min_width = 0
    min_height = 0


class FakePage:
    def __init__(self) -> None:
        self.title = ""
        self.bgcolor = ""
        self.theme_mode = None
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
        self.assertIn("Daily Diary", diary_texts)

    def test_startup_routes_to_diary_and_all_four_days_filled_prompt(self) -> None:
        for offset in range(4):
            db.create_entry(self.conn, self.today - timedelta(days=offset), liked=True, today=self.today)

        app = main.LifeBoxdApp(self.page, self.conn)
        diary_texts = [c.value for c in _walk_controls(app.root) if isinstance(c, ft.Text)]
        self.assertIn("Daily Diary", diary_texts)

        log_btn = _find_buttons(app.root, "+ Log a Day")[0]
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


if __name__ == "__main__":
    unittest.main()
