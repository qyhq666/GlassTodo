import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GSETTINGS_BACKEND"] = "memory"
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PyQt5.QtGui import QContextMenuEvent, QInputMethodEvent, QMouseEvent, QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QPushButton

from main import Note
from tasks import Period, Task
from widgets import Row, STYLE


class WidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        locale = patch("i18n.system_language", return_value="zh")
        locale.start()
        self.addCleanup(locale.stop)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.w = Note(self.data)
        self.w.show()
        QTest.qWait(20)
        self.addCleanup(self.w.close)

    def click(self, widget):
        QTest.mouseClick(widget, Qt.LeftButton)
        QTest.qWait(10)

    def commit_text(self, text):
        self.click(self.w.entry)
        event = QInputMethodEvent()
        event.setCommitString(text)
        self.app.sendEvent(self.w.entry, event)
        QTest.keyClick(self.w.entry, Qt.Key_Return)
        QTest.qWait(10)

    def rows(self):
        return self.w.scroll.widget().findChildren(Row)

    def test_entry_check_edit_delete_and_undo(self):
        w = self.w
        self.commit_text("  写作计划  ")
        self.assertEqual(w.book.items, [Task("写作计划")])
        self.click(self.rows()[0].toggle)
        self.click(self.rows()[0].label)
        w.entry.setText("写作计划 📖")
        self.click(w.composer.action)
        self.assertEqual(w.book.items, [Task("写作计划 📖", True)])
        self.click(self.rows()[0].trash)
        self.assertTrue(w.empty.isVisible())
        self.click(w.toast)
        self.assertEqual(w.book.items, [Task("写作计划 📖", True)])
        self.assertIn("- [x] 写作计划", w.book.path.read_text())

    def test_shared_day_add_edit_complete_delete_and_undo(self):
        w = self.w
        self.commit_text("日视图添加")
        original = w.book.path
        self.click(w.tabs.buttons["weekly"])
        self.assertEqual(w.book.items, [Task("日视图添加")])
        self.commit_text("周视图添加")
        self.click(w.tabs.buttons["monthly"])
        self.assertEqual(w.book.path, original)
        self.click(self.rows()[0].label)
        w.entry.setText("月视图修改")
        self.click(w.composer.action)
        self.click(self.rows()[1].toggle)
        self.click(w.tabs.buttons["daily"])
        self.assertEqual(w.book.items, [Task("月视图修改"), Task("周视图添加", True)])
        self.click(self.rows()[0].trash)
        self.click(w.toast)
        self.click(w.tabs.buttons["weekly"])
        self.assertEqual(w.book.items, [Task("月视图修改"), Task("周视图添加", True)])
        self.click(w.next)
        self.assertEqual(w.book.items, [])
        self.click(w.back)
        self.assertEqual(w.book.path, original)
        self.assertEqual(len(w.book.items), 2)

    def test_other_day_remains_selected_and_separate(self):
        w = self.w
        w.go_to("monthly", date(2026, 12, 28))
        self.commit_text("第一天")
        self.click(next(c for c in w.calendar.days if c.day == date(2026, 12, 29)))
        self.assertFalse(w.book.items)
        self.assertTrue(w.calendar.isVisible())
        self.commit_text("第二天")
        for mode in ("weekly", "daily", "monthly"):
            self.click(w.tabs.buttons[mode])
            self.assertEqual(w.day, date(2026, 12, 29))
            self.assertEqual(w.book.items, [Task("第二天")])
        self.click(next(c for c in w.calendar.days if c.day == date(2026, 12, 28)))
        self.assertEqual(w.book.items, [Task("第一天")])

    def test_long_text_scroll_and_new_period_starts_at_top(self):
        w = self.w
        self.commit_text("中文很长的一行文字" * 8)
        self.assertGreater(self.rows()[0].height(), 44)
        for n in range(8):
            self.commit_text(f"第 {n} 条任务")
        bar = w.scroll.verticalScrollBar()
        self.assertGreater(bar.value(), 0)
        self.click(w.next)
        self.click(w.previous)
        self.assertEqual(bar.value(), 0)

    def test_calendar_rollover_keeps_previous_list(self):
        w = self.w
        self.commit_text("今天的任务")
        tomorrow = w.today + timedelta(days=1)
        with patch("main.date") as clock:
            clock.today.return_value = tomorrow
            w.check_date()
            self.assertEqual(w.period, Period.containing("daily", tomorrow))
            self.assertEqual(w.book.items, [])
            w.navigate(-1)
            self.assertEqual(w.book.items, [Task("今天的任务")])

    def test_first_tab_click_after_midnight_follows_today_only_when_idle(self):
        w = self.w
        old = w.today
        tomorrow = old + timedelta(days=1)
        with patch("main.date") as clock:
            clock.today.return_value = tomorrow
            self.click(w.tabs.buttons["weekly"])
            w.check_date()
            self.assertEqual(w.day, tomorrow)
            self.assertEqual(w.period, Period.containing("weekly", tomorrow))
            w.composer.clock.set_hour(0)
            clock.today.return_value += timedelta(days=1)
            w.check_date()
            self.assertEqual(w.day, tomorrow)
            self.assertEqual(w.composer.clock.hour, 0)
            self.click(w.back)
            self.assertEqual(w.day, clock.today.return_value)
            w.load_day(old)
            clock.today.return_value += timedelta(days=1)
            self.click(w.tabs.buttons["monthly"])
            self.assertEqual(w.day, old)

    def test_edit_and_add_drafts_survive_view_and_day_switches(self):
        w = self.w
        self.commit_text("原文")
        pending = Task("待添加", hour=12, priority="绿")
        edited = Task("修改中", hour=0, priority="红")
        w.composer.fill(pending)
        self.click(self.rows()[0].label)
        w.composer.fill(edited)
        for mode in ("monthly", "weekly", "daily"):
            self.click(w.tabs.buttons[mode])
            self.assertEqual(w.edit_index, 0)
            self.assertEqual(w.composer.draft(), edited)
        self.click(w.next)
        self.assertEqual(w.composer.draft(), Task(""))
        w.entry.setText("另一天")
        self.click(w.previous)
        self.assertEqual(w.composer.draft(), edited)
        self.click(w.composer.action)
        self.assertEqual(w.book.items, [edited])
        self.assertEqual(w.composer.draft(), pending)
        self.click(w.next)
        self.assertEqual(w.entry.text(), "另一天")

    def test_clicking_a_row_does_not_discard_unsaved_changes(self):
        w = self.w
        self.commit_text("第一项")
        self.commit_text("第二项")
        self.click(self.rows()[0].label)
        w.entry.setText("尚未保存")
        for row in self.rows():
            self.click(row.label)
            self.assertEqual(w.entry.text(), "尚未保存")
            self.assertEqual(w.edit_index, 0)
        self.click(w.composer.dismiss)
        self.click(self.rows()[1].label)
        self.assertEqual(w.entry.text(), "第二项")

    def test_conflict_preserves_edit_without_overwriting_replaced_task(self):
        w = self.w
        self.commit_text("原任务")
        w.entry.setText("添加草稿")
        self.click(self.rows()[0].label)
        changed = Task("我的修改", hour=19, priority="红")
        w.composer.fill(changed)
        w.book.path.write_text("- [ ] 外部替换\n")
        self.click(w.composer.action)
        self.click(w.toast)
        self.assertIsNone(w.edit_index)
        self.assertEqual(w.composer.draft(), changed)
        self.assertEqual(w.book.items, [Task("外部替换")])
        self.click(w.tabs.buttons["weekly"])
        self.click(w.composer.action)
        self.assertEqual(w.book.items, [Task("外部替换"), changed])
        self.assertEqual(w.entry.text(), "添加草稿")

    def test_unreadable_file_does_not_erase_draft_or_edit_wrong_item(self):
        w = self.w
        self.commit_text("原任务")
        self.click(self.rows()[0].label)
        w.entry.setText("恢复后继续")
        path = w.book.path
        path.write_bytes(b"\xff")
        w.load_day(w.day)
        self.assertFalse(w.composer.isEnabled())
        self.assertEqual(path.read_bytes(), b"\xff")
        path.write_text("- [ ] 原任务\n- [ ] 新任务\n")
        w.load_day(w.day)
        self.assertEqual(w.edit_index, 0)
        self.assertEqual(w.entry.text(), "恢复后继续")
        self.click(w.composer.action)
        self.assertEqual(w.book.items, [Task("恢复后继续"), Task("新任务")])

    def test_cancel_recovered_edit_restores_pending_addition(self):
        w = self.w
        self.commit_text("原任务")
        pending = Task("添加草稿", hour=8, priority="绿")
        w.composer.fill(pending)
        self.click(self.rows()[0].label)
        w.entry.setText("未保存的修改")
        w.book.path.unlink()
        self.click(w.tabs.buttons["monthly"])
        self.assertTrue(w.composer.dismiss.isVisible())
        self.assertEqual(w.composer.action.accessibleName(), "另存为新任务")
        self.click(w.composer.dismiss)
        self.assertEqual(w.composer.draft(), pending)
        self.assertFalse(w.toast.isVisible())
        self.assertFalse(w.book.path.exists())

    def test_unchanged_edit_does_not_resurrect_removed_task(self):
        w = self.w
        self.commit_text("原任务")
        self.click(self.rows()[0].toggle)
        self.click(self.rows()[0].pin)
        self.click(self.rows()[0].label)
        w.book.path.unlink()
        self.click(w.tabs.buttons["weekly"])
        self.assertIsNone(w.edit_index)
        self.assertEqual(w.composer.draft(), Task(""))
        self.assertFalse(w.composer.dismiss.isVisible())

    def test_drag_and_restore(self):
        w = self.w
        initial = w.pos()
        title_pos = QPoint(90, 49)
        QTest.mousePress(w, Qt.LeftButton, pos=title_pos)
        # Qt's offscreen mouseMove does not carry the held mouse button.
        end = title_pos + QPoint(-80, 65)
        self.app.sendEvent(w, QMouseEvent(QEvent.MouseMove, QPointF(end),
                           QPointF(w.mapToGlobal(end)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        QTest.mouseRelease(w, Qt.LeftButton, pos=title_pos)
        self.assertEqual(w.pos(), initial + QPoint(-80, 65))
        other = Note(self.data)
        self.addCleanup(other.close)
        self.assertEqual(other.pos(), w.pos())

    def test_invalid_coordinates_fall_back_to_visible_position(self):
        self.w.settings_file.write_text('{"x": 99999999999999, "y": 10, "position_locked": true}')
        other = Note(self.data)
        self.addCleanup(other.close)
        self.assertTrue(other.position_locked)
        self.assertEqual(other.pos(), self.w.pos())

    def test_drafts_and_cancel(self):
        w = self.w
        self.commit_text("已有任务")
        w.entry.setText("未提交")
        self.click(self.rows()[0].label)
        w.entry.setText("取消修改")
        QTest.keyClick(w.entry, Qt.Key_Escape)
        self.assertEqual(w.entry.text(), "未提交")
        self.click(w.tabs.buttons["weekly"])
        self.assertEqual(w.entry.text(), "未提交")
        self.click(w.next)
        self.assertEqual(w.entry.text(), "")
        self.click(w.previous)
        self.click(w.tabs.buttons["daily"])
        self.assertEqual(w.entry.text(), "未提交")
        self.assertEqual(w.book.items, [Task("已有任务")])

    def test_calendar_cross_year_click_and_daily_marker(self):
        w = self.w
        week = Period.containing("weekly", date(2026, 12, 31))
        w.go_to("weekly", week.start)
        days = [cell for cell in w.calendar.days if cell.isVisible()]
        self.assertEqual([cell.day.day for cell in days], [28, 29, 30, 31, 1, 2, 3])
        self.click(days[4])
        self.assertEqual(w.day, date(2027, 1, 1))
        self.assertTrue(w.calendar.isVisible())
        self.commit_text("新年计划")
        w.go_to("weekly", week.start)
        self.assertTrue(w.calendar.days[4].has_tasks)
        self.assertEqual(w.book.items, [])

    def test_month_grid_and_current_day(self):
        w = self.w
        w.go_to("monthly")
        highlighted = [cell for cell in w.calendar.days if cell.isVisible() and cell.today]
        self.assertEqual([cell.day for cell in highlighted], [date.today()])
        for day, count in [(date(2026, 11, 1), 42), (date(2021, 2, 1), 28),
                           (date(2024, 2, 1), 35)]:
            w.go_to("monthly", day)
            cells = [cell for cell in w.calendar.days if cell.isVisible()]
            self.assertEqual(len(cells), count)
            self.assertEqual(cells[0].day.weekday(), 0)
            self.assertEqual(cells[-1].day.weekday(), 6)
            self.assertEqual([cell.day.day for cell in cells if not cell.outside][0], 1)
        self.assertIn(date(2024, 2, 29), [cell.day for cell in cells])

    def test_both_edges_lock_width_and_font_and_restore_height(self):
        w = self.w
        old = w.geometry()
        size = w.entry.font().pixelSize()
        for edge, dy in [(w.card.bottom(), 24), (w.card.top(), -18)]:
            start = QPoint(170, edge)
            end = start + QPoint(55, dy)
            QTest.mousePress(w, Qt.LeftButton, pos=start)
            self.app.sendEvent(w, QMouseEvent(QEvent.MouseMove, QPointF(end),
                               QPointF(w.mapToGlobal(end)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
            QTest.mouseRelease(w, Qt.LeftButton, pos=start)
        self.assertEqual(w.height(), old.height() + 42)
        self.assertEqual(w.y(), old.y() - 18)
        self.assertEqual(w.width(), old.width())
        self.assertEqual(w.entry.font().pixelSize(), size)
        w.go_to("weekly")
        w.go_to("daily")
        self.assertEqual(w.height(), old.height() + 42)
        other = Note(self.data)
        self.addCleanup(other.close)
        self.assertEqual(w.geometry(), other.geometry())

    def test_hide_reveal_pin_and_opacity_preferences(self):
        w = self.w
        w.is_covered = lambda: False
        w.entry.setText("草稿")
        w.toggle_visibility()
        self.assertTrue(w.isHidden())
        w.toggle_visibility()
        self.assertTrue(w.isVisible())
        w.pinned = True
        w.set_layer()
        self.assertTrue(w.windowFlags() & Qt.WindowStaysOnTopHint)
        self.assertFalse(w.testAttribute(Qt.WA_X11NetWmWindowTypeDesktop))
        self.assertEqual(w.entry.text(), "草稿")
        w.transparency = 40
        w.save_preferences()
        other = Note(self.data)
        self.addCleanup(other.close)
        self.assertTrue(other.pinned)
        self.assertEqual(other.transparency, 40)
        w.pinned = False
        w.set_layer()
        self.assertTrue(w.testAttribute(Qt.WA_X11NetWmWindowTypeDesktop))
        w.is_covered = lambda: True
        w.toggle_visibility()
        self.assertTrue(w.peek and w.isVisible() and not w.pinned)
        w.toggle_visibility()
        self.assertTrue(w.isHidden() and not w.peek)

    def test_hour_picker_and_priority_dots(self):
        w = self.w
        def pick(label):
            menu = self.app.activePopupWidget()
            button = next((b for b in menu.findChildren(QPushButton) if b.text() == label), None)
            if button:
                QTest.mouseClick(button, Qt.LeftButton)
            else:
                menu.close()
        for label, hour in [("00:00", 0), ("23:00", 23), ("不设时间", None), ("09:00", 9)]:
            QTimer.singleShot(30, lambda name=label: pick(name))
            self.click(w.composer.clock)
            self.assertEqual(w.composer.clock.hour, hour)
        self.click(w.composer.dots["红"])
        self.commit_text("有时间")
        self.assertEqual(w.book.items, [Task("有时间", hour=9, priority="红")])
        self.assertEqual(w.composer.draft(), Task(""))
        self.click(self.rows()[0].time)
        self.assertTrue(w.composer.dots["红"].isChecked())
        self.assertEqual(w.composer.clock.hour, 9)
        self.click(w.composer.dots["绿"])
        self.click(w.composer.action)
        self.click(w.tabs.buttons["weekly"])
        self.assertEqual(w.book.items, [Task("有时间", hour=9, priority="绿")])

    def test_priority_pin_completion_reopen_and_correct_row_after_sort(self):
        w = self.w
        labels = lambda: [r.label.text() for r in self.rows()]
        for name, color, hour in [("低", "绿", 8), ("中", "黄", 9), ("高晚", "红", 17), ("高早", "红", 7)]:
            self.click(w.composer.dots[color])
            w.composer.clock.set_hour(hour)
            self.commit_text(name)
        self.assertEqual(labels(), ["高早", "高晚", "中", "低"])
        self.click(self.rows()[-1].pin)
        self.assertEqual(labels(), ["低", "高早", "高晚", "中"])
        self.click(self.rows()[0].toggle)
        self.assertEqual(labels(), ["高早", "高晚", "中", "低"])
        self.click(w.tabs.buttons["monthly"])
        self.click(self.rows()[-1].toggle)
        self.assertEqual(labels(), ["低", "高早", "高晚", "中"])
        self.click(self.rows()[0].label)
        w.entry.setText("改名")
        self.click(w.composer.action)
        self.assertEqual(w.book.items[0], Task("改名", hour=8, priority="绿", pinned=True))
        self.click(self.rows()[1].trash)
        self.assertEqual(labels(), ["改名", "高晚", "中"])
        self.click(w.toast)
        self.click(self.rows()[0].pin)
        self.assertEqual(labels(), ["高早", "高晚", "中", "改名"])

    def drag_surface(self, target, delta, start=None):
        start = start or target.rect().center()
        end = start + delta
        QTest.mousePress(target, Qt.LeftButton, pos=start)
        self.app.sendEvent(target, QMouseEvent(QEvent.MouseMove, QPointF(end),
                           QPointF(target.mapToGlobal(end)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        QTest.mouseRelease(target, Qt.LeftButton, pos=start)

    def test_drag_from_background_and_list_whitespace(self):
        w = self.w
        offset = QPoint(-30, 9)
        for target in [w.empty, w.empty.caption]:
            self.assertEqual(target.cursor().shape(), Qt.OpenHandCursor)
            origin = w.pos()
            self.drag_surface(target, offset)
            self.assertEqual(w.pos(), origin + offset)
        self.commit_text("一条任务")
        origin = w.pos()
        self.drag_surface(w.scroll.widget(), offset, QPoint(100, 100))
        self.assertEqual(w.pos(), origin + offset)
        self.assertEqual(w.entry.cursor().shape(), Qt.IBeamCursor)
        self.assertEqual(w.next.cursor().shape(), Qt.PointingHandCursor)

    def test_task_text_distinguishes_click_from_drag(self):
        w = self.w
        self.commit_text("保留文字")
        label = self.rows()[0].label
        self.assertEqual(label.cursor().shape(), Qt.OpenHandCursor)
        origin = w.pos()
        self.drag_surface(label, QPoint(-48, 19))
        self.assertEqual(w.pos(), origin + QPoint(-48, 19))
        self.assertIsNone(w.edit_index)
        self.assertEqual(w.cursor().shape(), Qt.OpenHandCursor)
        self.drag_surface(label, QPoint(1, 1))
        self.assertEqual(w.edit_index, 0)
        self.assertEqual(w.entry.text(), "保留文字")
        self.assertEqual(w.pos(), origin + QPoint(-48, 19))

    def test_interrupted_drag_does_not_stick(self):
        w = self.w
        QTest.mousePress(w.empty, Qt.LeftButton)
        self.assertIsNotNone(w.drag_offset)
        self.app.sendEvent(w, QEvent(QEvent.WindowDeactivate))
        self.assertIsNone(w.drag_offset)
        self.assertEqual(w.cursor().shape(), Qt.OpenHandCursor)
        QTest.mouseRelease(w.empty, Qt.LeftButton)
        origin = w.pos()
        self.drag_surface(w.empty, QPoint(-25, 16))
        self.assertEqual(w.pos(), origin + QPoint(-25, 16))
        QTest.mousePress(w, Qt.LeftButton, pos=QPoint(180,w.card.bottom()))
        self.assertIsNotNone(w.resize_start)
        w.hide_note()
        self.assertIsNone(w.resize_start)
        w.reveal()
        QTest.mouseRelease(w, Qt.LeftButton)
        self.assertEqual(w.cursor().shape(), Qt.OpenHandCursor)

    def toggle_lock_from_menu(self):
        history = []

        def choose_lock():
            menu = self.app.activePopupWidget()
            action = next((a for a in menu.actions() if a.text() == "锁定位置"), None)
            if not action:
                menu.close()
                return
            history.append((action.isChecked(), not action.icon().isNull()))
            QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center())

        was_locked = self.w.position_locked
        at = QPoint(86, 40)
        QTimer.singleShot(30, choose_lock)
        self.app.sendEvent(self.w, QContextMenuEvent(QContextMenuEvent.Mouse, at,
                                                     self.w.mapToGlobal(at)))
        self.assertEqual(history, [(was_locked, True)])
        self.assertEqual(self.w.position_locked, not was_locked)

    def test_position_lock_blocks_drag_resize_and_restores(self):
        w = self.w
        self.assertFalse(w.position_locked)
        start = w.geometry()
        heights = w.heights.copy()
        self.toggle_lock_from_menu()
        self.assertTrue(w.position_pin.isChecked())
        self.assertEqual(w.position_pin.icon, "pinned")
        self.assertEqual(w.cursor().shape(), Qt.ArrowCursor)
        self.assertFalse(w.pinned)
        self.assertEqual(w.minimumHeight(), w.maximumHeight())
        for y in [42, w.card.top(), w.card.bottom()]:
            self.drag_surface(w, QPoint(-56, 25), QPoint(130, y))
            self.assertEqual(w.geometry(), start)
        self.drag_surface(w.empty, QPoint(-60, 20))
        self.assertEqual(w.geometry(), start)
        self.assertEqual(w.heights, heights)
        self.assertIsNone(w.drag_offset)
        self.assertIsNone(w.resize_start)
        # Simulate a window-manager move outside of Qt's own drag handlers.
        w.move(w.pos()+QPoint(-55, 20))
        w.resize(w.width(), w.height()+48)
        QTest.qWait(25)
        self.assertEqual(w.geometry(), start)
        other = Note(self.data)
        self.addCleanup(other.close)
        self.assertTrue(other.position_locked)
        self.assertEqual(other.geometry(), start)
        self.toggle_lock_from_menu()
        self.assertFalse(w.position_pin.isChecked())
        self.assertEqual(w.cursor().shape(), Qt.OpenHandCursor)
        self.drag_surface(w.empty, QPoint(-33, 10))
        self.assertEqual(w.pos(), start.topLeft()+QPoint(-33, 10))
        self.drag_surface(w, QPoint(0, 27), QPoint(120, w.card.bottom()))
        self.assertEqual(w.height(), start.height()+27)

    def test_locked_note_keeps_task_controls_draft_and_views(self):
        w = self.w
        self.commit_text("原文")
        self.click(self.rows()[0].label)
        w.entry.setText("修改内容")
        self.click(w.position_pin)
        self.assertEqual(w.edit_index, 0)
        self.assertEqual(w.entry.text(), "修改内容")
        self.click(w.composer.action)
        self.click(self.rows()[0].toggle)
        self.click(self.rows()[0].pin)
        self.assertEqual(w.book.items[0], Task("修改内容", done=True, pinned=True))
        self.assertFalse(w.pinned)
        self.assertTrue(w.position_locked)
        origin = w.pos()
        self.drag_surface(self.rows()[0].label, QPoint(-60, 50))
        self.assertEqual(w.pos(), origin)
        self.click(self.rows()[0].label)
        self.assertEqual(w.entry.text(), "修改内容")
        w.entry.setText("再次编辑")
        self.click(w.composer.dots["红"])
        self.click(w.composer.action)
        self.assertEqual(w.book.items[0], Task("再次编辑", True, None, "红", True))
        self.commit_text("第二条")
        self.assertEqual(len(w.book.items), 2)
        heights = w.heights.copy()
        for mode in ("weekly", "monthly", "daily"):
            self.click(w.tabs.buttons[mode])
            self.assertTrue(w.position_locked)
            self.assertEqual(w.minimumHeight(), w.maximumHeight())
            self.assertEqual(len(w.book.items), 2)
        self.assertEqual(w.heights, heights)
        w.pinned = True
        w.set_layer()
        self.assertTrue(w.position_locked)
        self.click(w.position_pin)
        self.assertTrue(w.pinned)
        self.assertFalse(w.position_locked)
        self.assertEqual(self.rows()[0].label.cursor().shape(), Qt.OpenHandCursor)

    def test_locked_size_survives_view_changes_month_lengths_and_restart(self):
        w = self.w
        self.drag_surface(w, QPoint(0, 340 - w.height()), QPoint(120, w.card.bottom()))
        start, heights = w.geometry(), w.heights.copy()
        self.assertEqual(start.height(), 340)
        self.toggle_lock_from_menu()
        for mode in ("monthly", "weekly", "daily", "monthly"):
            self.click(w.tabs.buttons[mode])
            self.assertEqual(w.geometry(), start)
        for day in (date(2021, 2, 1), date(2026, 12, 1), date(2026, 11, 1)):
            w.load_day(day)
            QTest.qWait(10)
            self.assertEqual(w.geometry(), start)
            self.assertTrue(w.empty.isVisible())
            self.assertGreater(w.scroll.verticalScrollBar().maximum(), 0)
        other = Note(self.data)
        self.addCleanup(other.close)
        other.show()
        QTest.qWait(20)
        self.assertEqual(other.period.mode, "monthly")
        self.assertEqual(other.geometry(), start)
        self.assertEqual(other.heights, heights)
        self.click(other.position_pin)
        self.assertGreater(other.height(), start.height())
        self.click(other.tabs.buttons["daily"])
        self.assertEqual(other.geometry(), start)

    def test_locked_calendar_and_tasks_share_scroll_with_fixed_controls(self):
        w = self.w
        w.go_to("daily", date(2026, 11, 1))
        w.resize(w.width(), 350)
        self.click(w.position_pin)
        start = w.geometry(), w.tabs.geometry(), w.composer.geometry()
        w.save([Task("长任务" * 25)] + [Task(str(i)) for i in range(8)])
        self.click(w.tabs.buttons["monthly"])
        viewport = w.scroll.viewport()
        bar = w.scroll.verticalScrollBar()

        def wheel(steps):
            point = viewport.rect().center()
            event = QWheelEvent(QPointF(point), QPointF(viewport.mapToGlobal(point)),
                                QPoint(), QPoint(0, steps * 120), Qt.NoButton,
                                Qt.NoModifier, Qt.NoScrollPhase, False)
            self.app.sendEvent(viewport, event)

        self.assertEqual(bar.value(), 0)
        self.assertEqual(w.calendar.mapTo(viewport, QPoint()).y(), 0)
        wheel(-1)
        self.assertLess(w.calendar.mapTo(viewport, QPoint()).y(), 0)
        for _ in range(20):
            wheel(-1)
        self.assertEqual(bar.value(), bar.maximum())
        last = self.rows()[-1]
        self.assertTrue(viewport.rect().contains(last.mapTo(viewport, last.rect().bottomLeft())))
        for _ in range(20):
            wheel(1)
        self.assertEqual(bar.value(), 0)
        self.commit_text("从日历顶部新增任务")
        last = self.rows()[-1]
        self.assertTrue(viewport.rect().contains(last.mapTo(viewport, last.rect().bottomLeft())))
        self.click(last.toggle)
        self.assertTrue(w.book.items[-1].done)
        self.assertEqual((w.geometry(), w.tabs.geometry(), w.composer.geometry()), start)
        self.click(w.tabs.buttons["weekly"])
        self.assertEqual(bar.value(), 0)
        self.assertEqual(w.geometry(), start[0])
