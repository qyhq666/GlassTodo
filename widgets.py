"""Small controls for the checklist. Text entry and input methods stay native."""
from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QIcon, QPixmap, QPainter, QPainterPath,
                         QPen, QRadialGradient)
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QSizePolicy, QWidget, QGridLayout, QMenu, QWidgetAction)

from glass import gradient
from tasks import MODES, ROOT, PRIORITIES, Task

INK = "#22364e"
ACCENT = "#476990"
COLORS = {"红": "#e35855", "黄": "#e7aa22", "绿": "#32a675"}
PRIORITY_LABELS = {"红": ("红色 · 高优先级", "Red · High priority"),
                   "黄": ("黄色 · 中优先级", "Yellow · Medium priority"),
                   "绿": ("绿色 · 低优先级", "Green · Low priority")}
TAB_LABELS = {"daily": "Today", "weekly": "Week", "monthly": "Month"}


def font(size, weight=QFont.Normal):
    f = QFont("Noto Sans CJK SC")
    f.setFamilies(["Noto Sans CJK SC", "Noto Color Emoji"])
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


STYLE = """
QWidget { color: #22364e; outline: none; }
QLabel, QScrollArea, QScrollArea > QWidget > QWidget, QWidget#rows {
    background: transparent; border: none;
}
QFrame#tabs {
    background: rgba(45, 69, 101, 0.095);
    border: 1px solid rgba(255,255,255,0.42); border-radius: 15px;
}
QPushButton { background: transparent; border: none; border-radius: 11px; }
QPushButton:hover { background: rgba(255,255,255,0.34); }
QPushButton:checked {
    color: #405f85; background: rgba(255,255,255,0.90);
    border: 1px solid rgba(255,255,255,0.96);
    border-bottom-color: rgba(44,67,97,0.15);
}
QPushButton:focus { border: 1px solid rgba(76,111,154,0.48); }
QFrame#composer {
    background: rgba(255,255,255,0.57);
    border: 1px solid rgba(255,255,255,0.85); border-radius: 17px;
}
QFrame#composer[active="true"] {
    background: rgba(255,255,255,0.79);
    border: 1px solid rgba(72,109,155,0.6);
}
QLineEdit { border: none; background: transparent; padding: 0;
    selection-background-color: #597da5; selection-color: white; }
QScrollBar:vertical { width: 5px; background: transparent; margin: 4px 0; }
QScrollBar::handle:vertical { background: rgba(47,70,103,0.22); border-radius: 2px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QMenu { background: #f4f8fc; border: 1px solid #cad6e3; padding: 5px; }
QMenu::item { padding: 7px 22px 7px 26px; border-radius: 6px; }
QMenu::item:selected { background: #d9e6f4; }
QMenu::separator { height: 1px; background: #d4dfea; margin: 4px 8px; }
QToolTip { background: #2c435e; color: white; border: none; padding: 4px; }
"""


def draw_pin(p, filled, hover=False):
    p.save()
    p.rotate(36)
    p.setPen(QPen(QColor("#365b86" if filled or hover else "#607994"),
                  1.55, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("#52779f") if filled else Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(-4.4, -7)
    for x, y in [(4.4, -7), (3.2, -5.4), (3.2, -.5), (6, 2.2),
                 (-6, 2.2), (-3.2, -.5), (-3.2, -5.4)]:
        path.lineTo(x, y)
    path.closeSubpath()
    p.drawLine(0, 3, 0, 8)
    p.drawPath(path)
    p.restore()


def position_icon(locked):
    image = QPixmap(36, 36)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(18, 18)
    p.scale(2, 2)
    draw_pin(p, locked)
    p.end()
    image.setDevicePixelRatio(2)
    return QIcon(image)


class IconButton(QAbstractButton):
    def __init__(self, icon, name, size=32):
        super().__init__()
        self.icon = icon
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.describe(name)

    def describe(self, name):
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width()/2, self.height()/2)
        hover = self.underMouse() or self.hasFocus()
        p.setPen(Qt.NoPen)
        ink = QColor("#3e5672")
        if self.icon == "pinned" and self.isCheckable():
            p.setBrush(QColor(255, 255, 255, 190 if hover else 150))
            p.drawEllipse(QPointF(), 13, 13)
        elif self.icon in ("add", "save", "done"):
            r = 10 if self.icon == "done" else 16
            bounds = QRectF(-r, -r, 2*r, 2*r)
            p.setBrush(gradient(bounds, (0, "#7f9fc2"), (1, "#44668e")))
            p.drawEllipse(bounds)
            if hover:
                p.setBrush(QColor(255, 255, 255, 33))
                p.drawEllipse(bounds)
            ink = QColor(Qt.white)
        elif self.icon == "check":
            p.setBrush(QColor(255, 255, 255, 110))
            p.setPen(QPen(QColor(ACCENT if hover else "#778da6"), 1.6))
            p.drawEllipse(QPointF(), 9.4, 9.4)
            return
        elif self.icon == "trash" and not hover and not self.parent().underMouse():
            return
        elif hover:
            if self.icon == "trash":
                ink = QColor("#b84444")
            p.setBrush(QColor(255, 255, 255, 120))
            p.drawEllipse(QPointF(), 14, 14)
        if self.isDown():
            p.scale(.90, .90)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ink, 1.85, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        path = QPainterPath()
        if self.icon == "menu":
            p.setPen(Qt.NoPen)
            p.setBrush(ink)
            for x in (-6.5, 0, 6.5):
                p.drawEllipse(QPointF(x, 0), 1.7, 1.7)
        elif self.icon in ("left", "right"):
            direction = 1 if self.icon == "left" else -1
            path.moveTo(2.4*direction, -5.4)
            path.lineTo(-3*direction, 0)
            path.lineTo(2.4*direction, 5.4)
        elif self.icon in ("add", "cancel"):
            if self.icon == "cancel":
                p.rotate(45)
            p.drawLine(-6, 0, 6, 0)
            p.drawLine(0, -6, 0, 6)
        elif self.icon in ("save", "done"):
            if self.icon == "save":
                p.scale(1.35, 1.35)
            path.moveTo(-4.5, .1)
            path.lineTo(-1.1, 3.5)
            path.lineTo(4.8, -3.3)
        elif self.icon in ("pin", "pinned"):
            draw_pin(p, self.icon == "pinned", hover)
            return
        elif self.icon == "trash":
            p.setPen(QPen(ink, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(-7, -5, 7, -5)
            p.drawLine(-2, -8, 2, -8)
            path.moveTo(-5.4, -2.5)
            path.lineTo(-4.6, 6)
            path.quadTo(-4.5, 7.4, -3, 7.4)
            path.lineTo(3, 7.4)
            path.quadTo(4.5, 7.4, 4.6, 6)
            path.lineTo(5.4, -2.5)
            for x in [-1.7, 1.7]:
                path.moveTo(x, -1.6)
                path.lineTo(x, 3.8)
        p.drawPath(path)

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


class Tabs(QFrame):
    selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("tabs")
        self.setFixedHeight(44)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)
        self.buttons = {}
        for mode, title in MODES.items():
            button = QPushButton(title)
            self.buttons[mode] = button
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFont(font(15, QFont.Medium))
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            button.clicked.connect(lambda checked, m=mode: self.selected.emit(m))
            layout.addWidget(button, 1)

    def select(self, active, items, ui):
        self.buttons[active].setChecked(True)
        for mode, button in self.buttons.items():
            text = ui(MODES[mode], TAB_LABELS[mode])
            if mode == active and items:
                text += f"  {sum(t.done for t in items)}/{len(items)}"
            size = 15
            button.setFont(font(size, QFont.Medium))
            while size > 11 and button.fontMetrics().horizontalAdvance(text) > 102:
                size -= 1
                button.setFont(font(size, QFont.Medium))
            button.setText(text)


class EmptyView(QWidget):
    def __init__(self):
        super().__init__()
        self.caption = QLabel(self, alignment=Qt.AlignCenter)
        self.caption.setFont(font(15))
        self.caption.setStyleSheet("color: #465d79;")
        self.icon = QSvgRenderer(str(ROOT / "icon.svg"))

    def resizeEvent(self, event):
        offset = max(0, min(51, (self.height()-54)//2))
        self.caption.setGeometry(0, self.height()//2 + offset - 13, self.width(), 28)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width()/2, (self.height()-32)/2)
        scale = min(1., max(.22, (self.height()-52) / 108))
        p.scale(scale, scale)
        p.setPen(Qt.NoPen)
        glow = QRadialGradient(QPointF(0, 3), 74)
        glow.setColorAt(0, QColor("#8cffffff"))
        glow.setColorAt(1, QColor("#00ffffff"))
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 3), 74, 74)
        self.icon.render(p, QRectF(-43, -41, 86, 86))
        for x, y, r, color in [(-49, -26, 7, "#f8ffff"), (51, 9, 6, "#ffffff"),
                                (40, -32, 4, "#7796bc")]:
            star = QPainterPath()
            star.moveTo(x, y-r)
            for dx, dy in [(1, 0), (0, 1), (-1, 0), (0, -1)]:
                star.quadTo(x, y, x+r*dx, y+r*dy)
            p.fillPath(star, QColor(color))


class TaskText(QAbstractButton):
    flags = Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWrapAnywhere

    def __init__(self, task, ui):
        super().__init__()
        self.ui = ui
        self.setText(task.text)
        self.setAccessibleName(ui("编辑任务 ", "Edit task ") + task.text)
        self.setFocusPolicy(Qt.TabFocus)
        self.done = task.done
        f = font(16)
        f.setStrikeOut(self.done)
        self.setFont(f)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_locked(self, locked):
        self.setToolTip(self.ui("单击编辑", "Click to edit") if locked else
                        self.ui("单击编辑，按住拖动便签", "Click to edit or drag to move the note"))
        if locked:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.unsetCursor()

    def resizeEvent(self, event):
        height = self.fontMetrics().boundingRect(0, 0, self.width(), 0, self.flags, self.text()).height()
        self.setFixedHeight(max(44, height + 16))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setPen(QColor("#5a6c82" if self.done else INK))
        p.drawText(self.rect(), self.flags, self.text())


class PriorityDot(QAbstractButton):
    def __init__(self, priority, ui, selectable=True):
        super().__init__()
        self.priority = priority
        self.setFixedSize(23 if selectable else 14, 32)
        self.set_language(ui)
        self.setCheckable(selectable)
        self.setAutoExclusive(selectable)
        self.setFocusPolicy(Qt.TabFocus if selectable else Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)

    def set_language(self, ui):
        self.setToolTip(ui(*PRIORITY_LABELS[self.priority]))
        self.setAccessibleName(self.toolTip())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        center = QPointF(self.width()/2, self.height()/2)
        c = QColor(COLORS[self.priority])
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(c.darker(117), 1.45))
            p.setBrush(QColor(255, 255, 255, 175))
            p.drawEllipse(center, 8.6, 8.6)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        r = 5.4 if self.isCheckable() else 4.2
        p.drawEllipse(center, r, r)


class HourButton(QAbstractButton):
    picked = pyqtSignal()

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setFixedSize(66, 32)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFont(font(13, QFont.Medium))
        self.set_hour(None)
        self.clicked.connect(self.choose)

    def set_hour(self, hour):
        self.hour = hour
        ui = self.ui
        self.setText(ui("时间", "Time") if hour is None else f"{hour:02d}:00")
        hint = (ui("选择整点时间", "Choose an hour") if hour is None else
                self.text() + ui(" · 点击修改", " · Click to change"))
        self.setToolTip(hint + "\n" + ui("到点弹窗，10 分钟后仍未完成会再提醒一次",
                                         "Remind me then and again in 10 minutes if unfinished"))
        self.setAccessibleName(self.toolTip())
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.hasFocus():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 130))
            p.drawRoundedRect(self.rect(), 9, 9)
        p.setPen(QPen(QColor("#4a6586"), 1.45, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(QPointF(12, 16), 6.6, 6.6)
        p.drawLine(12, 12, 12, 16)
        p.drawLine(12, 16, 15, 18)
        p.drawText(self.rect().adjusted(24, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text())

    def choose(self):
        menu = QMenu(self)
        widget = QWidget()
        grid = QGridLayout(widget)
        grid.setContentsMargins(6, 4, 6, 6)
        grid.setSpacing(2)
        title = QLabel(self.ui("选择时间", "Choose a time"))
        title.setFont(font(14, QFont.Medium))
        grid.addWidget(title, 0, 0, 1, 4)
        def select(hour):
            self.set_hour(hour)
            menu.close()
            self.picked.emit()
        for h in [None, *range(24)]:
            button = QPushButton(self.ui("不设时间", "No time") if h is None else f"{h:02d}:00")
            button.setFixedSize(100 if h is None else 50, 30)
            button.setCheckable(True)
            button.setChecked(h == self.hour)
            button.setCursor(Qt.PointingHandCursor)
            button.setFont(font(13))
            button.setStyleSheet("QPushButton:hover {background: #dfebf8;} "
                                 "QPushButton:checked {background: #52769f; color: white;}")
            button.clicked.connect(lambda checked, hour=h: select(hour))
            if h is None:
                grid.addWidget(button, 0, 4, 1, 2)
            else:
                grid.addWidget(button, 1+h//6, h%6)
        action = QWidgetAction(menu)
        action.setDefaultWidget(widget)
        menu.addAction(action)
        anchor = self.parent().mapToGlobal(self.parent().rect().topLeft())
        menu.exec_(anchor + QPointF(0, -menu.sizeHint().height()-5).toPoint())
        menu.deleteLater()


class Row(QWidget):
    def __init__(self, task, ui):
        super().__init__()
        self.setAttribute(Qt.WA_Hover)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(3)
        self.toggle = IconButton("done" if task.done else "check",
                                 ui("标为未完成", "Mark incomplete") if task.done else
                                 ui("标为完成", "Mark complete"), 36)
        self.label = TaskText(task, ui)
        self.dot = PriorityDot(task.priority, ui, selectable=False)
        self.dot.clicked.connect(self.label.click)
        self.pin = IconButton("pinned" if task.pinned else "pin",
                              ui("取消任务置顶", "Unpin task") if task.pinned else
                              ui("置顶任务", "Pin task"), 27)
        self.trash = IconButton("trash", ui("删除任务", "Delete task"), 27)
        layout.addWidget(self.toggle)
        layout.addWidget(self.dot)
        layout.addSpacing(3)
        layout.addWidget(self.label, 1)
        self.time = QPushButton()
        self.time.setFont(font(13, QFont.Medium))
        self.time.setStyleSheet("color: #385775; background: rgba(245,250,255,0.46); border-radius: 8px;")
        self.time.setFixedSize(51, 24)
        self.time.setToolTip(ui("修改时间", "Change time"))
        self.time.setAccessibleName(self.time.toolTip())
        self.time.setCursor(Qt.PointingHandCursor)
        if task.hour is not None:
            self.time.setText(f"{task.hour:02d}:00")
        self.time.setVisible(task.hour is not None)
        self.time.clicked.connect(self.label.click)
        layout.addWidget(self.time)
        layout.addWidget(self.pin)
        layout.addWidget(self.trash)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.label.hasFocus():
            p.setBrush(QColor(255, 255, 255, 80))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(self.rect(), 12, 12)
        else:
            p.setPen(QColor(45, 69, 101, 31))
            p.drawLine(6, self.height()-1, self.width()-6, self.height()-1)


class Composer(QFrame):
    submit = pyqtSignal()
    cancel = pyqtSignal()

    def __init__(self, ui):
        super().__init__()
        self.setObjectName("composer")
        self.setFixedHeight(52)
        layout = QHBoxLayout(self)
        layout.setSpacing(1)
        layout.setContentsMargins(13, 0, 7, 0)
        self.entry = QLineEdit()
        self.entry.setFont(font(16))
        palette = self.entry.palette()
        palette.setColor(palette.PlaceholderText, QColor("#5c718b"))
        self.entry.setPalette(palette)
        self.entry.installEventFilter(self)
        self.entry.returnPressed.connect(self.submit)
        self.dismiss = IconButton("cancel", "")
        self.dismiss.clicked.connect(self.cancel)
        self.action = IconButton("add", "", 36)
        self.action.clicked.connect(self.submit)
        layout.addWidget(self.entry, 1)
        self.clock = HourButton(ui)
        self.clock.picked.connect(self.entry.setFocus)
        layout.addWidget(self.clock)
        self.dots = {}
        for priority in PRIORITIES:
            dot = PriorityDot(priority, ui)
            dot.clicked.connect(lambda checked: self.entry.setFocus())
            self.dots[priority] = dot
            layout.addWidget(dot)
        self.dots["黄"].setChecked(True)
        layout.addSpacing(4)
        layout.addWidget(self.dismiss)
        layout.addWidget(self.action)
        self.set_language(ui)

    def set_language(self, ui):
        self.ui = ui
        self.entry.setAccessibleName(ui("任务内容", "Task description"))
        self.dismiss.describe(ui("取消编辑", "Cancel edit"))
        self.clock.ui = ui
        self.clock.set_hour(self.clock.hour)
        for dot in self.dots.values():
            dot.set_language(ui)

    def draft(self):
        priority = next(key for key, dot in self.dots.items() if dot.isChecked())
        return Task(self.entry.text(), hour=self.clock.hour, priority=priority)

    def fill(self, task):
        self.entry.setText(task.text)
        self.clock.set_hour(task.hour)
        self.dots[task.priority].setChecked(True)

    def set_editing(self, editing, *, recovered=False):
        self.dismiss.setVisible(editing or recovered)
        self.action.icon = "save" if editing else "add"
        label = self.ui("保存修改", "Save changes") if editing else self.ui("添加任务", "Add task")
        self.action.describe(self.ui("另存为新任务", "Save as new task") if recovered else label)
        self.action.update()

    def eventFilter(self, child, event):
        if event.type() in (event.FocusIn, event.FocusOut):
            self.setProperty("active", event.type() == event.FocusIn)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()
        return False
