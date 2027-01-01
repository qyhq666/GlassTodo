#!/usr/bin/python3
"""玻璃代办 — a small desktop-layer checklist for GNOME on X11."""
import json
import os
import sys
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from PyQt5.QtCore import QEvent, QObject, QPoint, Qt, QTimer, QUrl, pyqtSlot
from PyQt5.QtDBus import QDBusConnection, QDBusMessage
from PyQt5.QtGui import QDesktopServices, QFont, QIcon, QPainter
from PyQt5.QtWidgets import (QWIDGETSIZE_MAX, QApplication, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

from calendar_view import CalendarView
from glass import Wallpaper, panel
from i18n import Language, read_preferences
from install import DESKTOP_FILE, write_launcher
from migration import merge_legacy
from tasks import APP_NAME, DATA, MODES, ROOT, Checklist, Period, Task, atomic_write
from widgets import Composer, EmptyView, IconButton, Row, STYLE, Tabs, TaskText, font, position_icon

WIDTH = 432
MIN_HEIGHT = 314
DEFAULT_HEIGHTS = {"daily": 464, "weekly": 522, "monthly": 634}
AUTOSTART = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / DESKTOP_FILE.name


def visible_position(point, screen, size):
    area = screen.availableGeometry()
    return QPoint(max(area.x(), min(point.x(), area.right() + 1 - size.width())),
                  max(area.y(), min(point.y(), area.bottom() + 1 - size.height())))


@dataclass(frozen=True)
class EditorDraft:
    """Input for one date, including a pending addition while editing a row."""
    value: Task = Task("")
    index: int | None = None
    original: Task | None = None
    pending_add: Task | None = None

    @property
    def changed(self):
        return self.original is not None and self.value != replace(
            self.original, pinned=False, done=False)

    @property
    def recovered(self):
        return self.index is None and self.pending_add is not None


class Note(QWidget):
    def __init__(self, data=DATA):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(WIDTH)
        self.setMouseTracking(True)
        self.data = data
        self.settings_file = data / "settings.json"
        prefs = read_preferences(self.settings_file)
        self.ui = Language(prefs.get("language"))
        self.setWindowTitle(self.ui.app_name)
        self.pinned = prefs.get("pinned") is True
        self.position_locked = prefs.get("position_locked") is True
        locked_height = prefs.get("locked_height") if self.position_locked else None
        self.locked_height = (locked_height if type(locked_height) is int
                              and MIN_HEIGHT <= locked_height <= 16384 else None)
        self.lock_origin = None
        self.restore_timer = QTimer(self, singleShot=True, interval=0)
        self.restore_timer.timeout.connect(self.restore_locked_position)
        self.peek = False
        self.is_covered = lambda: False
        self.sync_desktop = lambda: None
        self.shortcut = ""
        self.transparency = prefs.get("transparency", 25)
        if self.transparency not in (10, 25, 40, 55):
            self.transparency = 25
        self.set_layer()
        self.heights = DEFAULT_HEIGHTS.copy()
        saved_heights = prefs.get("heights")
        if isinstance(saved_heights, dict):
            for key, height in saved_heights.items():
                if key in MODES and type(height) is int and 250 <= height <= 16384:
                    self.heights[key] = height
        self.drag_offset = self.resize_start = None
        self.pending_click = None
        self.book = None
        self.drafts = {}
        self.edit_index = None
        self.pending_add = None
        self.undo_data = None
        self.surface = None
        self.wallpaper = Wallpaper()
        self.wallpaper.changed.connect(self.refresh_glass)
        self.repaint_timer = QTimer(self, interval=40, singleShot=True)
        self.repaint_timer.timeout.connect(self.refresh_glass)
        self.today = date.today()
        mode = prefs.get("mode")
        self.day = self.today
        self.period = Period.containing(mode if isinstance(mode, str) and mode in MODES else "daily", self.day)
        self.resize(WIDTH, self.locked_height or self.heights[self.period.mode])
        self.build_layout()
        self.update_lock_controls()
        self.restore_position(prefs)
        self.load_day(self.day)
        self.refresh_glass()

        self.clock = QTimer(self, interval=15000)
        self.clock.timeout.connect(self.check_date)
        self.clock.start()
        app = QApplication.instance()
        app.screenRemoved.connect(self.check_screen)
        for screen in app.screens():
            screen.geometryChanged.connect(self.check_screen)

    def build_layout(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(39, 31, 39, 44)
        layout.setSpacing(0)
        header = QHBoxLayout()
        header.setSpacing(1)
        header.setContentsMargins(3, 0, 0, 0)
        self.title = QLabel()
        self.title.setFixedHeight(35)
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.subtitle = QLabel()
        self.subtitle.setStyleSheet("color: #4c637f; padding-top: 4px;")
        self.subtitle.setFont(font(14))
        self.subtitle.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.back = QPushButton()
        self.back.setFixedHeight(28)
        self.back.setFont(font(13, QFont.Medium))
        self.back.setStyleSheet("color: #45678e; padding: 0 5px;")
        self.back.setCursor(Qt.PointingHandCursor)
        self.back.clicked.connect(lambda: self.load_day(date.today()))
        self.previous = IconButton("left", "")
        self.next = IconButton("right", "")
        self.position_pin = IconButton("pin", "", 28)
        self.position_pin.setCheckable(True)
        self.position_pin.clicked.connect(self.set_position_locked)
        self.more = IconButton("menu", self.ui("更多选项", "More options"))
        self.previous.clicked.connect(lambda: self.navigate(-1))
        self.next.clicked.connect(lambda: self.navigate(1))
        self.more.clicked.connect(lambda: self.show_menu())
        header.addWidget(self.title)
        header.addSpacing(9)
        header.addWidget(self.subtitle)
        header.addWidget(self.back)
        header.addStretch(1)
        header.addWidget(self.previous)
        header.addWidget(self.next)
        header.addWidget(self.position_pin)
        header.addWidget(self.more)
        layout.addLayout(header)
        layout.addSpacing(14)
        self.tabs = Tabs()
        self.tabs.selected.connect(self.go_to)
        layout.addWidget(self.tabs)
        layout.addSpacing(10)
        self.calendar = CalendarView(self.data)
        self.calendar.picked.connect(self.load_day)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.verticalScrollBar().setCursor(Qt.ArrowCursor)
        self.scroll.viewport().installEventFilter(self)
        layout.addWidget(self.scroll, 1)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)
        self.empty = EmptyView()
        self.empty.setMinimumHeight(72)
        self.content_layout.addWidget(self.empty, 1)
        self.rows_widget = None
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addSpacing(12)
        self.composer = Composer(self.ui)
        self.entry = self.composer.entry
        self.composer.submit.connect(self.submit)
        self.composer.cancel.connect(self.stop_editing)
        layout.addWidget(self.composer)

        for surface in (self.tabs, self.calendar, content, self.empty, self.empty.caption,
                        self.composer):
            surface.installEventFilter(self)

        self.toast = QPushButton(self)
        self.toast.setFont(font(14))
        self.toast.setStyleSheet("background: #324d6b; color: white; border-radius: 15px; padding: 4px 14px;")
        self.toast.clicked.connect(self.toast_clicked)
        self.toast.hide()
        self.toast_timer = QTimer(self, interval=5000, singleShot=True)
        self.toast_timer.timeout.connect(self.clear_message)

    def check_date(self):
        now = date.today()
        if now != self.today:
            if self.following_today():
                self.load_day(now)
            else:
                self.today = now
                self.update_header()

    def following_today(self):
        return (self.day == self.today and self.pending_add is None
                and self.composer.draft() == Task(""))

    def go_to(self, mode, day=None):
        # A tab click can precede the first clock tick after midnight.
        if day is None:
            day = date.today() if self.following_today() else self.day
        self.load_day(day, mode)
        self.save_preferences()

    def navigate(self, delta):
        self.load_day(self.period.shift_day(self.day, delta))

    def editor_draft(self):
        index = self.edit_index
        original = self.book.items[index] if index is not None else None
        return EditorDraft(self.composer.draft(), index, original, self.pending_add)

    def restore_draft(self):
        # Leave saved input alone while a malformed file is being repaired.
        draft = EditorDraft()
        if self.book is not None:
            draft = self.drafts.pop(self.day, draft)
        index = draft.index
        if index is not None and (index >= len(self.book.items) or
                                  self.book.items[index] != draft.original):
            # The file has no stable row IDs. Never apply an edit to a different task.
            if draft.changed:
                draft = replace(draft, index=None, original=None)
            else:
                draft = EditorDraft(draft.pending_add or Task(""))
        self.edit_index = draft.index
        self.pending_add = draft.pending_add
        self.composer.fill(draft.value)
        self.composer.set_editing(draft.index is not None, recovered=draft.recovered)
        if draft.recovered:
            self.message("原任务已变化，按回车另存为新任务", "Task changed. Press Enter to save a copy")

    def load_day(self, day, mode=None):
        if self.book is not None:
            draft = self.editor_draft()
            if draft != EditorDraft():
                self.drafts[self.day] = draft
        self.clear_message()
        self.today = date.today()
        self.day = day
        self.period = Period.containing(mode or self.period.mode, day)
        self.update_header()
        try:
            self.book = Checklist(self.data, day)
        except (OSError, ValueError) as exc:
            self.book = None
            self.error_text = ((str(exc), "Check the Markdown checklist format")
                               if type(exc) is ValueError else
                               ("无法读取清单，请检查文件", "Unable to read the task file"))
        self.composer.setEnabled(self.book is not None)
        self.restore_draft()
        self.render_list(reset=True)

    def update_header(self):
        mode = self.period.mode
        ui = self.ui
        calendar_height = self.calendar.show_period(self.period, self.today, self.day, ui)
        self.content_minimum = MIN_HEIGHT + calendar_height
        self.fit_to_screen()
        is_now = self.day == self.today
        title = ui.heading(self.period, self.today)
        size = 23 if len(title) < 10 else (21 if is_now else 17)
        self.title.setFont(font(size, QFont.Bold))
        available = 205 if is_now else 145
        while size > 14 and self.title.fontMetrics().horizontalAdvance(title) > available:
            size -= 1
            self.title.setFont(font(size, QFont.Bold))
        self.title.setText(title)
        self.subtitle.setText(ui.weekday(self.day.weekday()))
        self.subtitle.setVisible(is_now and mode == "daily")
        self.back.setText(ui("回到今天", "Today"))
        self.back.setToolTip(ui("回到今天", "Back to today"))
        self.back.setVisible(not is_now)
        zh, en = {"daily": ("一天", "day"), "weekly": ("一周", "week"),
                  "monthly": ("个月", "month")}[mode]
        self.previous.describe(ui("上" + zh, "Previous " + en))
        self.next.describe(ui("下" + zh, "Next " + en))
        desc = ui.date(self.day)
        self.entry.setPlaceholderText(ui("添加今日任务…", "Add a task…") if is_now else
                                      ui(f"添加{self.day.day}日任务…", f"Add for {desc}…"))
        self.empty.caption.setText(ui("今天还没有任务", "No tasks today") if is_now else
                                   ui(desc + "还没有任务", "No tasks for " + desc))

    def render_list(self, reveal=None, reset=False):
        items = self.book.items if self.book is not None else []
        self.tabs.select(self.period.mode, items, self.ui)
        old_scroll = 0 if reset else self.scroll.verticalScrollBar().value()
        if self.rows_widget is not None:
            self.rows_widget.setParent(None)
            self.rows_widget.deleteLater()
            self.rows_widget = None
        self.empty.setVisible(not items)
        if not items:
            self.scroll.verticalScrollBar().setValue(0)
            if self.book is None:
                self.empty.caption.setText(self.ui(*self.error_text))
            return
        widget = QWidget()
        widget.setObjectName("rows")
        widget.installEventFilter(self)
        rows = QVBoxLayout(widget)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        target = None
        for i, task in self.book.ordered():
            row = Row(task, self.ui)
            row.installEventFilter(self)
            row.label.set_locked(self.position_locked)
            row.label.installEventFilter(self)
            row.toggle.clicked.connect(lambda checked, n=i: self.toggle(n))
            row.label.clicked.connect(lambda checked, n=i: self.edit(n))
            row.pin.clicked.connect(lambda checked, n=i: self.pin_task(n))
            row.trash.clicked.connect(lambda checked, n=i: self.delete(n))
            rows.addWidget(row)
            if i == reveal:
                target = row
        rows.addStretch()
        self.rows_widget = widget
        self.content_layout.addWidget(widget, 1)

        def position():
            if self.rows_widget is not widget:
                return
            if target is not None:
                # Refresh the scroll range after the new labels have wrapped.
                self.scroll.widget().adjustSize()
            self.scroll.verticalScrollBar().setValue(old_scroll)
            if target is not None:
                self.scroll.ensureWidgetVisible(target, 0, 2)
        QTimer.singleShot(0, position)

    def save(self, items, reveal=None):
        try:
            self.book.save(items)
        except FileExistsError:
            self.message("文件有变化，点击重新加载", "File changed. Click to reload", reload=True)
            return False
        except ValueError as exc:
            self.message(str(exc), "Use one line of text per task")
            return False
        except OSError:
            self.message("保存失败，请检查数据目录", "Could not save. Check the data folder")
            return False
        self.clear_message()
        self.calendar.show_period(self.period, self.today, self.day, self.ui)
        self.render_list(reveal)
        return True

    def toggle(self, index):
        items = self.book.items.copy()
        items[index] = replace(items[index], done=not items[index].done)
        self.save(items)

    def pin_task(self, index):
        items = self.book.items.copy()
        items[index] = replace(items[index], pinned=not items[index].pinned)
        self.save(items, reveal=index)

    def edit(self, index):
        if self.edit_index == index:
            self.entry.setFocus()
            return
        draft = self.editor_draft()
        if draft.changed or draft.recovered:
            self.message("请先保存当前修改，或按 Esc 取消", "Save changes or press Esc to cancel")
            return
        if self.pending_add is None:
            self.pending_add = draft.value
        self.edit_index = index
        self.composer.set_editing(True)
        self.composer.fill(self.book.items[index])
        self.entry.setFocus()
        self.entry.selectAll()

    def stop_editing(self):
        if self.pending_add is not None and not self.undo_data:
            self.clear_message()
        self.edit_index = None
        self.composer.fill(self.pending_add or Task(""))
        self.pending_add = None
        self.composer.set_editing(False)

    def submit(self):
        self.entry.setFocus()
        draft = self.composer.draft()
        text = draft.text.strip()
        if not text:
            return
        items = self.book.items.copy()
        index = self.edit_index
        if index is None:
            index = len(items)
            items.append(replace(draft, text=text))
        else:
            items[index] = replace(items[index], text=text, hour=draft.hour, priority=draft.priority)
        if self.save(items, reveal=index):
            self.stop_editing()

    def delete(self, index):
        items = self.book.items.copy()
        deleted = items.pop(index)
        if self.save(items):
            if self.edit_index == index:
                self.stop_editing()
            elif self.edit_index is not None and self.edit_index > index:
                self.edit_index -= 1
            self.message("已删除    撤销", "Task deleted    Undo", undo=(index, deleted))

    def message(self, zh, en, *, undo=None, reload=False):
        self.undo_data, self.reload_on_click = undo, reload
        self.message_text = (zh, en)
        self.update_message()
        self.toast.setCursor(Qt.PointingHandCursor)
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start()

    def update_message(self):
        self.toast.setText(self.ui(*self.message_text))
        self.toast.adjustSize()
        self.toast.move((self.width()-self.toast.width())//2,
                        self.composer.y() - self.toast.height() - 8)

    def clear_message(self):
        self.undo_data = None
        self.reload_on_click = False
        self.toast_timer.stop()
        self.toast.hide()

    def toast_clicked(self):
        if self.undo_data:
            index, task = self.undo_data
            items = self.book.items.copy()
            items.insert(index, task)
            if self.save(items) and self.edit_index is not None and self.edit_index >= index:
                self.edit_index += 1
        elif self.reload_on_click:
            self.load_day(self.day)
        else:
            self.clear_message()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.stop_editing()
            self.entry.clearFocus()
        else:
            super().keyPressEvent(event)

    def toggle_visibility(self):
        if self.isVisible() and not self.isMinimized() and (
                self.pinned or self.peek or not self.is_covered()):
            self.hide_note()
        else:
            self.reveal()

    def hide_note(self):
        self.hide()
        if self.peek:
            self.peek = False
            self.set_layer()

    def reveal(self):
        self.check_date()
        if not self.pinned and not self.peek and self.is_covered():
            self.peek = True
            self.set_layer()
        self.showNormal()
        if self.pinned or self.peek:
            self.raise_()
            self.activateWindow()
        self.entry.setFocus()

    def event(self, event):
        # WindowDeactivate and UngrabMouse can arrive without a mouse release.
        # QWidget does not route either event through changeEvent().
        if event.type() in (QEvent.WindowDeactivate, QEvent.UngrabMouse) and hasattr(self, "drag_offset"):
            self.finish_gesture()
            if event.type() == QEvent.WindowDeactivate and self.peek:
                QTimer.singleShot(100, self.finish_peek)
        return super().event(event)

    def finish_peek(self):
        if self.peek and not self.isActiveWindow() and not QApplication.activePopupWidget():
            self.peek = False
            self.set_layer()

    def set_layer(self):
        # Changing the X11 type requires remapping the window. Keep its geometry
        # and its children, including any unsubmitted text, intact.
        shown, geometry = self.isVisible(), self.geometry()
        if shown:
            self.hide()
        above = self.pinned or self.peek
        flags = Qt.Tool | Qt.WindowStaysOnTopHint if above else Qt.Window
        self.setWindowFlags(Qt.FramelessWindowHint | flags)
        self.setAttribute(Qt.WA_X11NetWmWindowTypeDesktop, not above)
        self.setAttribute(Qt.WA_QuitOnClose)
        self.setGeometry(geometry)
        if shown:
            self.show()
            self.move(geometry.topLeft())

    def contextMenuEvent(self, event):
        if self.card.contains(event.pos()) and event.y() < self.tabs.y():
            self.show_menu(event.globalPos())
            event.accept()
        else:
            event.ignore()

    def show_menu(self, pos=None):
        menu = QMenu(self)
        menu.setFont(font(14))
        ui = self.ui
        pin = menu.addAction(ui("置于顶层", "Always on top"))
        pin.setCheckable(True)
        pin.setChecked(self.pinned)
        lock = menu.addAction(position_icon(self.position_locked), ui("锁定位置", "Lock position"))
        lock.setCheckable(True)
        lock.setChecked(self.position_locked)
        lock.setIconVisibleInMenu(True)
        hide = menu.addAction(ui("隐藏便签", "Hide note") + ("\t" + self.shortcut if self.shortcut else ""))
        opacity_menu = menu.addMenu(ui("背景透明度", "Background transparency"))
        choices = {}
        for percent in (10, 25, 40, 55):
            action = opacity_menu.addAction(f"{percent}%")
            action.setCheckable(True)
            action.setChecked(self.transparency == percent)
            choices[action] = percent
        language_menu = menu.addMenu(ui("语言 / Language", "Language / 语言"))
        languages = {}
        for value, label in (("system", ui("跟随系统", "System default")),
                             ("zh", "简体中文"), ("en", "English")):
            action = language_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.ui.preference == value)
            languages[action] = value
        menu.addSeparator()
        preview = menu.addAction(ui("预览桌面提醒", "Preview desktop reminder"))
        startup = menu.addAction(ui("登录时自动启动", "Start at login"))
        startup.setCheckable(True)
        startup.setChecked(AUTOSTART.exists())
        folder = menu.addAction(ui("打开数据目录", "Open data folder"))
        reload_action = menu.addAction(ui("重新加载清单", "Reload tasks"))
        menu.addSeparator()
        quit_action = menu.addAction(ui("退出便签", "Quit"))
        if pos is None:
            pos = self.more.mapToGlobal(self.more.rect().bottomRight()) - QPoint(menu.sizeHint().width(), 0)
        selected = menu.exec_(pos)
        if selected == pin:
            self.pinned = pin.isChecked()
            self.peek = False
            self.set_layer()
            self.save_preferences()
        elif selected == lock:
            self.set_position_locked(lock.isChecked())
        elif selected == hide:
            self.hide_note()
        elif selected in choices:
            self.transparency = choices[selected]
            self.update()
            self.save_preferences()
        elif selected in languages:
            self.set_language(languages[selected])
        elif selected == preview:
            from gi.repository import GLib
            from reminders import popup
            try:
                popup(ui("桌面提醒测试", "Reminder preview"),
                      ui("任务到点时会在这里提醒你，10 分钟后仍未完成会再提醒一次。",
                         "You’ll get a reminder here when a task is due and again after 10 minutes if it’s still open."),
                      app_name=ui.app_name)
            except GLib.Error:
                self.message("无法连接桌面通知服务", "Desktop notifications unavailable")
        elif selected == startup:
            try:
                if startup.isChecked():
                    write_launcher()
                    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
                    AUTOSTART.symlink_to(DESKTOP_FILE)
                elif AUTOSTART.is_symlink() and AUTOSTART.resolve() == DESKTOP_FILE:
                    AUTOSTART.unlink()
                else:
                    self.message("请在系统启动应用中管理", "Use your system’s startup settings")
            except OSError:
                self.message("无法更改自动启动设置", "Could not change startup settings")
        elif selected == folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data)))
        elif selected == reload_action:
            self.load_day(self.day)
        elif selected == quit_action:
            self.close()
        menu.deleteLater()

    def set_language(self, preference):
        # Redraw the existing book, never reopen files or reset an active edit.
        self.ui = Language(preference)
        self.setWindowTitle(self.ui.app_name)
        QApplication.instance().setApplicationDisplayName(self.ui.app_name)
        self.more.describe(self.ui("更多选项", "More options"))
        self.update_pin_label()
        self.composer.set_language(self.ui)
        self.composer.set_editing(self.edit_index is not None,
                                  recovered=self.edit_index is None and self.pending_add is not None)
        self.update_header()
        self.render_list()
        if self.toast_timer.isActive():
            self.update_message()
        self.save_preferences()

    def update_pin_label(self):
        self.position_pin.describe(self.ui("解除位置锁定", "Unlock position") if self.position_locked
                                   else self.ui("锁定位置", "Lock position"))

    def update_lock_controls(self):
        locked = self.position_locked
        # A locked note may be shorter than the calendar itself. Scroll it
        # together with the tasks, keeping the tabs and composer in place.
        if locked:
            self.content_layout.insertWidget(0, self.calendar)
        else:
            self.layout().insertWidget(self.layout().indexOf(self.scroll), self.calendar)
        self.calendar.setVisible(self.period.mode != "daily")
        self.position_pin.setChecked(locked)
        self.position_pin.icon = "pinned" if locked else "pin"
        self.update_pin_label()
        self.position_pin.update()
        self.setCursor(Qt.ArrowCursor if locked else Qt.OpenHandCursor)
        for label in self.scroll.findChildren(TaskText):
            label.set_locked(locked)

    def set_position_locked(self, locked):
        self.finish_gesture()
        self.position_locked = locked
        self.restore_timer.stop()
        if locked:
            self.anchor = self.pos()
            self.locked_height = self.height()
        else:
            self.lock_origin = None
            self.locked_height = None
            self.setMaximumHeight(QWIDGETSIZE_MAX)
        self.update_lock_controls()
        self.fit_to_screen()
        self.save_preferences()

    def restore_locked_position(self):
        # Window-manager shortcuts can move a floating tool without Qt mouse events.
        if self.position_locked and self.isVisible() and self.lock_origin is not None:
            if self.pos() != self.lock_origin:
                self.move(self.lock_origin)

    def save_preferences(self):
        prefs = dict(language=self.ui.preference, mode=self.period.mode, x=self.anchor.x(), y=self.anchor.y(),
                     pinned=self.pinned, position_locked=self.position_locked,
                     heights=self.heights, transparency=self.transparency)
        if self.position_locked:
            prefs["locked_height"] = self.locked_height
        try:
            atomic_write(self.settings_file, (json.dumps(prefs, indent=2) + "\n").encode())
        except OSError:
            self.message("无法保存便签设置", "Could not save settings")

    def restore_position(self, prefs):
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry()
        pos = QPoint(geo.right()+1 - self.width() - 32, geo.top() + 68)
        # Reject invalid settings before converting Python integers to Qt coordinates.
        if all(type(prefs.get(k)) is int and abs(prefs[k]) <= QWIDGETSIZE_MAX
               for k in ("x", "y")):
            saved = QPoint(prefs["x"], prefs["y"])
            found = QApplication.screenAt(saved + self.rect().center())
            if found:
                screen, pos = found, saved
        self.anchor = pos

    @property
    def card(self):
        return self.rect().adjusted(18, 14, -18, -24)

    def fit_to_screen(self, *_):
        # Keep the preferred top-left corner independent of temporary clamping.
        screen = QApplication.screenAt(self.anchor + QPoint(WIDTH//2, 40)) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        if self.locked_height is None:
            remaining = area.bottom() + 1 - max(self.anchor.y(), area.top())
            preferred = self.heights[self.period.mode]
            height = max(self.content_minimum, min(preferred, remaining))
            if self.position_locked:  # Upgrade settings saved without a locked height.
                self.locked_height = height
            else:
                self.setMinimumHeight(self.content_minimum)
                self.resize(WIDTH, height)
        if self.position_locked:
            self.setFixedHeight(min(self.locked_height, area.height()))
        target = visible_position(self.anchor, screen, self.size())
        self.lock_origin = target if self.position_locked else None
        self.move(target)
        self.refresh_glass()

    def check_screen(self, *_):
        self.fit_to_screen()

    def edge_at(self, pos):
        if self.position_locked:
            return None
        if self.card.left()+9 < pos.x() < self.card.right()-9:
            if abs(pos.y() - self.card.top()) <= 9:
                return "top"
            if abs(pos.y() - self.card.bottom()) <= 9:
                return "bottom"
        return None

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_desktop()

    def hideEvent(self, event):
        self.finish_gesture()
        super().hideEvent(event)

    def eventFilter(self, surface, event):
        # The scroll viewport, empty view and task labels receive mouse events
        # before the top-level window. Only intercept an actual left drag;
        # editors, controls, scrollbars, calendar days and wheel events stay native.
        if self.position_locked:
            return super().eventFilter(surface, event)
        kind = event.type()
        if kind == QEvent.Enter and self.drag_offset is None and self.resize_start is None:
            self.setCursor(Qt.OpenHandCursor)
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self.begin_gesture(event, surface)
            if isinstance(surface, TaskText):
                self.pending_click = surface
                return False
            return True
        if kind == QEvent.MouseMove and self.drag_offset is not None:
            self.mouseMoveEvent(event)
            return True
        if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            if self.drag_offset is not None:
                keep_click = self.pending_click is not None
                self.finish_gesture()
                return not keep_click
        if kind == QEvent.UngrabMouse and self.drag_offset is not None:
            self.finish_gesture()
        return super().eventFilter(surface, event)

    def begin_gesture(self, event, surface=None):
        if self.position_locked:
            return
        self.finish_gesture()
        self.gesture_start = self.geometry()
        pos = self.mapFromGlobal(event.globalPos())
        edge = self.edge_at(pos)
        if edge:
            screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
            self.resize_start = (edge, event.globalY(), self.geometry(), screen.availableGeometry())
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.drag_offset = pos
            self.drag_origin = event.globalPos()
            if not isinstance(surface, TaskText):
                self.setCursor(Qt.ClosedHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.begin_gesture(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.position_locked:
            return super().mouseMoveEvent(event)
        if not event.buttons() & Qt.LeftButton:
            self.finish_gesture()
            self.setCursor(Qt.SizeVerCursor if self.edge_at(event.pos()) else Qt.OpenHandCursor)
            return
        if self.resize_start:
            edge, y, start, area = self.resize_start
            dy = event.globalY() - y
            top, bottom = start.top(), start.bottom() + 1
            if edge == "top":
                top = max(area.top(), min(bottom - self.minimumHeight(), top + dy))
            else:
                bottom = min(area.bottom()+1, max(top + self.minimumHeight(), bottom + dy))
            self.setGeometry(start.x(), top, WIDTH, bottom - top)
        elif self.drag_offset is not None:
            if self.pending_click is not None:
                distance = (event.globalPos() - self.drag_origin).manhattanLength()
                if distance < QApplication.startDragDistance():
                    return
                self.pending_click.setDown(False)
                self.pending_click = None
                self.setCursor(Qt.ClosedHandCursor)
            self.move(event.globalPos() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.finish_gesture()

    def finish_gesture(self):
        if self.resize_start is None and self.drag_offset is None:
            return
        resized = self.resize_start is not None
        self.resize_start = self.drag_offset = self.pending_click = None
        self.setCursor(Qt.OpenHandCursor)
        if self.geometry() == self.gesture_start:
            return
        if resized:
            self.heights[self.period.mode] = self.height()
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        self.anchor = visible_position(self.pos(), screen, self.size())
        self.move(self.anchor)
        self.refresh_glass()
        self.save_preferences()
        self.sync_desktop()

    def moveEvent(self, event):
        if self.position_locked and self.lock_origin is not None and self.pos() != self.lock_origin:
            self.restore_timer.start()
        self.repaint_timer.start()

    def resizeEvent(self, event):
        self.repaint_timer.start()

    def refresh_glass(self):
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        sample = self.wallpaper.sample(screen, self.card.translated(self.pos()))
        self.surface = panel(self.size(), self.card, sample)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(1 - self.transparency/100)
        p.drawPixmap(self.rect(), self.surface)


class Launcher(QObject):
    """A second launch brings back the existing note, including a hidden one."""

    @pyqtSlot()
    def Reveal(self):
        self.parent().reveal()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(ROOT / "icon.svg")))
    app.setDesktopFileName("glasstodo")
    app.setStyleSheet(STYLE)
    bus = QDBusConnection.sessionBus()
    service = "local.glasstodo.Note"
    if bus.isConnected() and not bus.registerService(service):
        bus.call(QDBusMessage.createMethodCall(service, "/Note", service, "Reveal"), timeout=1500)
        return 0
    (DATA / "daily").mkdir(parents=True, exist_ok=True)
    skipped = []
    merge_legacy(DATA, on_error=skipped.append)
    window = Note()
    app.setApplicationDisplayName(window.ui.app_name)
    launcher = Launcher(window)
    if bus.isConnected():
        bus.registerObject("/Note", service, launcher, QDBusConnection.ExportAllSlots)
    window.show()
    if skipped:
        window.message(f"{len(skipped)} 份旧清单未导入，原文件已保留",
                       f"Skipped {len(skipped)} old lists. Originals kept")
    if app.platformName() == "xcb":
        from desktop import bind_shortcut, watch_desktop
        watch_desktop(window)
        bind_shortcut(window)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
