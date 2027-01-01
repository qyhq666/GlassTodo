"""A Monday-first calendar for the selected week or month."""
from calendar import Calendar
from datetime import timedelta

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QAbstractButton, QGridLayout, QLabel, QWidget

from glass import gradient
from widgets import ACCENT, INK, font


def dates_for(period):
    start = period.start
    if period.mode == "weekly":
        return [start + timedelta(days=i) for i in range(7)]
    if period.mode == "monthly":
        return list(Calendar(firstweekday=0).itermonthdates(start.year, start.month))
    return []


class DayButton(QAbstractButton):
    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)

    def configure(self, day, today, selected, period, has_tasks, ui):
        self.day = day
        self.today = day == today
        self.selected = day == selected
        self.outside = period.mode == "monthly" and day.month != period.start.month
        self.has_tasks = has_tasks
        title = ui.date(day, year=True)
        self.setText(str(day.day))
        self.setAccessibleName(title + (ui("，今天", ", today") if self.today else ""))
        self.setToolTip(ui(f"查看 {title} 的任务", f"View tasks for {title}"))
        self.setFont(font(16 if period.mode == "weekly" else 14,
                          QFont.Bold if self.today or self.selected else QFont.Medium))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        center = QPointF(self.width()/2, self.height()/2)
        color = QColor(ACCENT if self.day.weekday() >= 5 else INK)
        if self.outside:
            color.setAlpha(105)
        if self.selected:
            radius = 15 if self.height() > 34 else 14
            box = QRectF(center.x()-radius, center.y()-radius, radius*2, radius*2)
            p.setBrush(gradient(box, (0, "#7394b9"), (1, "#3d5d83")))
            p.drawEllipse(box)
            color = QColor(Qt.white)
        elif self.today:
            p.setPen(QColor(ACCENT))
            p.setBrush(QColor(255, 255, 255, 85))
            p.drawEllipse(center, 13, 13)
        elif self.underMouse() or self.hasFocus():
            p.setBrush(QColor(255, 255, 255, 140))
            p.drawEllipse(center, 14, 14)
        if self.has_tasks:
            p.setBrush(color)
            p.drawEllipse(center + QPointF(0, 10), 1.5, 1.5)
        p.setPen(color)
        p.drawText(self.rect().translated(0, -1 if self.has_tasks else 0), Qt.AlignCenter, self.text())

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


class CalendarView(QWidget):
    picked = pyqtSignal(object)

    def __init__(self, data):
        super().__init__()
        self.daily = data / "daily"
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(2, 2, 2, 16)
        self.grid.setSpacing(0)
        self.days = []
        self.weekdays = []
        for col in range(7):
            label = QLabel(alignment=Qt.AlignCenter)
            self.weekdays.append(label)
            label.setFixedHeight(24)
            label.setFont(font(13))
            label.setStyleSheet("color: #465e7a;")
            self.grid.setColumnStretch(col, 1)
            self.grid.addWidget(label, 0, col)

    def show_period(self, period, today, selected, ui):
        for i, label in enumerate(self.weekdays):
            label.setText(ui.weekday(i, short=True))
        dates = dates_for(period)
        self.setVisible(bool(dates))
        if not dates:
            return 0
        row_height = 38 if period.mode == "weekly" else 33
        while len(self.days) < len(dates):
            row, col = divmod(len(self.days), 7)
            cell = DayButton()
            cell.clicked.connect(lambda checked, button=cell: self.picked.emit(button.day))
            self.grid.addWidget(cell, row + 1, col)
            self.days.append(cell)
        for index, cell in enumerate(self.days):
            cell.setVisible(index < len(dates))
            if index < len(dates):
                day = dates[index]
                try:
                    has_tasks = (self.daily / (day.isoformat() + ".md")).stat().st_size > 0
                except OSError:
                    has_tasks = False
                cell.setFixedHeight(row_height)
                cell.configure(day, today, selected, period, has_tasks, ui)
        height = 42 + len(dates)//7 * row_height
        self.setFixedHeight(height)
        return height

    def paintEvent(self, event):
        p = QPainter(self)
        p.setPen(QColor(45, 69, 101, 40))
        p.drawLine(6, self.height()-8, self.width()-6, self.height()-8)
