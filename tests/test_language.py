import json
import os
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GSETTINGS_BACKEND"] = "memory"
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMenu

from i18n import Language
from main import Note
from reminders import remind
from tasks import Checklist, Period, Task
from widgets import Row, STYLE


class LocaleTests(unittest.TestCase):
    def test_system_locale_and_explicit_override(self):
        cases = [
            ({"LANG": "zh_CN.UTF-8"}, "zh"),
            ({"LANG": "zh-Hant-TW"}, "zh"),
            ({"LANG": "zh_CN", "LC_MESSAGES": "en_GB.UTF-8"}, "en"),
            ({"LANG": "en_US", "LC_ALL": "zh_TW.UTF-8"}, "zh"),
            ({"LANG": "en_US", "LANGUAGE": "zh_CN:en"}, "zh"),
            ({"LANGUAGE": "en:zh", "LANG": "zh_CN"}, "en"),
            ({"LANG": "fr_FR.UTF-8"}, "en"),
            ({}, "en"),
        ]
        for env, expected in cases:
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                self.assertEqual(Language().code, expected)
                self.assertEqual(Language([]).preference, "system")
                self.assertEqual(Language("invalid").code, expected)
                self.assertEqual(Language("zh").code, "zh")
                self.assertEqual(Language("en").code, "en")

    def test_cross_year_calendar_titles(self):
        today = date(2027, 1, 1)
        week = Period.containing("weekly", today)
        self.assertEqual(Language("en").heading(week, today), "Dec 28–Jan 3")
        self.assertEqual(Language("zh").heading(week, today), week.heading(today))
        past = Period.containing("daily", date(2024, 2, 29))
        self.assertEqual(Language("en").heading(past, today), "Feb 29, 2024")

    @patch("reminders.popup")
    def test_background_reminders_read_current_preference(self, popup):
        with TemporaryDirectory() as folder:
            data = Path(folder)
            when = datetime(2027, 1, 1, 9)
            Checklist(data, when.date()).save([Task("Task 中文", hour=9), Task("Walk", hour=9)])
            settings = data / "settings.json"
            settings.write_text('{"language":"en"}')
            self.assertTrue(remind(data, when))
            popup.assert_called_once_with("09:00 · Task due (2 tasks)", "• Task 中文\n• Walk",
                                          app_name="GlassTodo")
            settings.write_text('{"language":"zh"}')
            self.assertFalse(remind(data, when))
            self.assertTrue(remind(data, when.replace(minute=10)))
            popup.assert_called_with("09:10 · 再次提醒（2 项）", "• Task 中文\n• Walk",
                                     app_name="玻璃代办")


class LanguageWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        locale = patch("i18n.system_language", return_value="zh")
        self.system = locale.start()
        self.addCleanup(locale.stop)
        self.addCleanup(self.app.setApplicationDisplayName, self.app.applicationDisplayName())
        self.note = self.open_note()

    def open_note(self):
        note = Note(self.data)
        self.addCleanup(note.close)
        note.show()
        QTest.qWait(15)
        return note

    def choose_language(self, label, current):
        def select(menu, pos):
            submenu = next(a.menu() for a in menu.actions() if "Language" in a.text())
            self.assertEqual([a.text() for a in submenu.actions() if a.isChecked()], [current])
            return next(a for a in submenu.actions() if a.text() == label)
        with patch.object(QMenu, "exec_", select):
            self.note.more.click()

    def test_menu_switch_restart_and_follow_system(self):
        note = self.note
        self.assertEqual(note.ui.preference, "system")
        self.assertEqual(note.tabs.buttons["daily"].text(), "今日")
        self.choose_language("English", "跟随系统")
        self.assertEqual(note.windowTitle(), "GlassTodo")
        self.assertEqual(note.tabs.buttons["daily"].text(), "Today")
        self.assertEqual(note.entry.placeholderText(), "Add a task…")
        self.assertEqual(note.empty.caption.text(), "No tasks today")
        self.assertEqual(note.composer.clock.text(), "Time")
        self.assertEqual(note.composer.dots["红"].toolTip(), "Red · High priority")
        self.assertEqual(json.loads(note.settings_file.read_text())["language"], "en")
        note.close()
        self.note = self.open_note()
        self.assertEqual(self.note.ui.code, "en")
        self.choose_language("简体中文", "English")
        self.assertEqual(self.note.windowTitle(), "玻璃代办")
        self.system.return_value = "en"
        self.choose_language("跟随系统", "简体中文")
        self.assertEqual(self.note.ui.code, "en")
        self.assertEqual(json.loads(note.settings_file.read_text())["language"], "system")
        self.note.close()
        self.system.return_value = "zh"
        self.assertEqual(self.open_note().ui.code, "zh")

    def test_switch_keeps_editor_locked_geometry_and_markdown(self):
        note = self.note
        note.go_to("monthly", date(2024, 2, 29))
        note.set_position_locked(True)
        original = Task("Review 设计稿", hour=14, priority="红", pinned=True)
        note.save([original])
        note.entry.setText("pending")
        note.edit(0)
        note.entry.setText("修改 Draft")
        note.entry.setSelection(0, 2)
        draft, geometry = note.editor_draft(), note.geometry()
        raw = note.book.path.read_bytes()
        note.set_language("en")
        QTest.qWait(20)
        self.assertEqual(note.editor_draft(), draft)
        self.assertEqual(note.entry.selectedText(), "修改")
        self.assertEqual(note.geometry(), geometry)
        self.assertEqual(note.book.path.read_bytes(), raw)
        self.assertEqual(note.position_pin.toolTip(), "Unlock position")
        self.assertEqual(note.title.text(), "Feb 2024")
        self.assertEqual(note.calendar.weekdays[0].text(), "Mon")
        cell = next(c for c in note.calendar.days if c.day == note.day)
        self.assertEqual(cell.toolTip(), "View tasks for Feb 29, 2024")
        self.assertEqual(note.composer.action.toolTip(), "Save changes")
        self.assertEqual(note.tabs.buttons["monthly"].text(), "Month  0/1")
        row = note.rows_widget.findChild(Row)
        self.assertEqual(row.label.text(), original.text)
        self.assertEqual(row.pin.toolTip(), "Unpin task")
        note.submit()
        self.assertEqual(note.entry.text(), "pending")
        self.assertIn("<!-- 玻璃代办 14:00 红 置顶 -->", note.book.path.read_text())
        note.go_to("weekly")
        self.assertEqual(note.geometry(), geometry)
        self.assertEqual(note.previous.toolTip(), "Previous week")

    def test_switch_preserves_undo_and_external_change_warning(self):
        note = self.note
        note.save([Task("Buy milk")])
        note.delete(0)
        note.set_language("en")
        self.assertIn("Undo", note.toast.text())
        note.toast.click()
        self.assertEqual(note.book.items, [Task("Buy milk")])
        note.book.path.write_text("- [ ] 外部更新\n")
        note.toggle(0)
        self.assertIn("reload", note.toast.text())
        note.set_language("zh")
        self.assertIn("重新加载", note.toast.text())
        note.toast.click()
        self.assertEqual(note.book.items, [Task("外部更新")])

    def test_invalid_task_file_stays_protected_on_switch(self):
        note = self.note
        path = note.book.path
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"\xff")
        note.load_day(note.day)
        note.set_language("en")
        self.assertFalse(note.composer.isEnabled())
        self.assertEqual(note.empty.caption.text(), "Unable to read the task file")
        self.assertEqual(path.read_bytes(), b"\xff")

    @patch("reminders.popup")
    def test_english_notification_preview(self, popup):
        self.note.set_language("en")
        def select(menu, pos):
            return next(a for a in menu.actions() if a.text() == "Preview desktop reminder")
        with patch.object(QMenu, "exec_", select):
            self.note.show_menu()
        self.assertEqual(popup.call_args.args[0], "Reminder preview")
        self.assertEqual(popup.call_args.kwargs, {"app_name": "GlassTodo"})
