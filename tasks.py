"""Calendar periods and plain Markdown checklists, independent of the desktop UI."""
import os
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

APP_NAME = "玻璃代办"
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MODES = {"daily": "今日", "weekly": "本周", "monthly": "本月"}
CHECKBOX = re.compile(r"- \[([ xX])\] (.+)")


@dataclass(frozen=True)
class Period:
    mode: str
    start: date

    @classmethod
    def containing(cls, mode, day):
        if mode == "weekly":
            day -= timedelta(days=day.weekday())
        elif mode == "monthly":
            day = day.replace(day=1)
        elif mode != "daily":
            raise ValueError(mode)
        return cls(mode, day)

    def shift_day(self, day, delta):
        """Move a selected date with the page, clamping the end of short months."""
        if self.mode == "monthly":
            year, month = divmod(day.year * 12 + day.month - 1 + delta, 12)
            return date(year, month + 1, min(day.day, monthrange(year, month+1)[1]))
        return day + timedelta(days=delta * (7 if self.mode == "weekly" else 1))

    def heading(self, today):
        d = self.start
        if self.mode == "monthly":
            return f"{d.year}年{d.month}月"
        if self.mode == "weekly":
            end = d + timedelta(days=6)
            if d.year != today.year and end.year != today.year:
                return f"{d.year}.{d.month}.{d.day} – {end.month}.{end.day}"
            month = f"{end.month}月" if (d.month != end.month) else ""
            return f"{d.month}月{d.day}日 – {month}{end.day}日"
        year = f"{d.year}年" if d.year != today.year else ""
        return f"{year}{d.month}月{d.day}日"


PRIORITIES = ("红", "黄", "绿")
# Older versions used a personalized two-character prefix before 待办.
# Accept those files without storing the original user's name in the code.
DETAILS = re.compile(
    rf" <!-- (?:{re.escape(APP_NAME)}|[一-鿿]{{2}}待办) "
    r"(--|[01][0-9]|2[0-3]):00 ([红黄绿])( 置顶)? -->$"
)


@dataclass(frozen=True)
class Task:
    text: str
    done: bool = False
    hour: int | None = None
    priority: str = "黄"
    pinned: bool = False

    def __post_init__(self):
        if self.hour is not None and (type(self.hour) is not int or not 0 <= self.hour <= 23):
            raise ValueError("整点时间须在 0 到 23 之间")
        if self.priority not in PRIORITIES:
            raise ValueError("请选择红、黄或绿")

    def sort_key(self):
        # Completion always wins over a pin. Keep the pin for a later undo.
        return (self.done, self.done or not self.pinned, PRIORITIES.index(self.priority),
                self.hour if self.hour is not None else 24)

    def markdown(self):
        if not self.text.strip() or "\n" in self.text or "\r" in self.text:
            raise ValueError("每条任务请用一行文字")
        suffix = ""
        if self.hour is not None or self.priority != "黄" or self.pinned or DETAILS.search(self.text):
            hh = f"{self.hour:02d}" if self.hour is not None else "--"
            pin = " 置顶" if self.pinned else ""
            suffix = f" <!-- {APP_NAME} {hh}:00 {self.priority}{pin} -->"
        return f"- [{'x' if self.done else ' '}] {self.text}{suffix}\n"

    @classmethod
    def parse(cls, match):
        text, done = match[2], match[1] != " "
        meta = DETAILS.search(text)
        if meta is None or meta.start() == 0:
            return cls(text, done)
        hour = int(meta[1]) if meta[1] != "--" else None
        return cls(text[:meta.start()], done, hour, meta[2], bool(meta[3]))


def parse_items(path, raw):
    items = []
    for line in raw.decode("utf-8-sig").split("\n"):
        if not line.strip():
            continue
        match = CHECKBOX.fullmatch(line.rstrip("\r"))
        if not match:
            raise ValueError(f"请检查 {path.name} 的清单格式")
        items.append(Task.parse(match))
    return items


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".writing-", delete=False) as tmp:
        try:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


class Checklist:
    """Never overwrite a file that was changed elsewhere, or couldn't be parsed."""

    def __init__(self, data, day):
        # The selected date is the entire storage key, regardless of calendar view.
        self.path = data / "daily" / (day.isoformat() + ".md")
        self.original = self.read()
        self.items = parse_items(self.path, self.original or b"")

    def ordered(self):
        # The file stays in insertion order. Actions bind to original indices so
        # sorting never causes another row to be edited (even for identical text).
        return sorted(enumerate(self.items), key=lambda pair: pair[1].sort_key())

    def read(self):
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None

    def save(self, items):
        if self.read() != self.original:
            raise FileExistsError("文件已在外部修改，请重新加载")
        raw = "".join(task.markdown() for task in items).encode("utf-8")
        atomic_write(self.path, raw)
        self.items = items
        self.original = raw
