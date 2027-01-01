"""UI language shared by the Qt window and the standalone reminder process."""
import json
import os
import re
from datetime import timedelta

from tasks import APP_NAME


def read_preferences(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def system_language():
    # GNOME can set a preferred translation list separately from date formats.
    locales = os.environ.get("LANGUAGE", "").split(":")
    locales.append(next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG")
                         if os.environ.get(k)), "C"))
    for locale in locales:
        code = re.split(r"[_@.\-]", locale.strip(), maxsplit=1)[0].lower()
        if code in ("zh", "en"):
            return code
    return "en"


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class Language:
    """A preference and its resolved UI language. Never translate stored task data."""

    def __init__(self, preference="system"):
        self.preference = preference if preference in ("zh", "en") else "system"
        self.code = system_language() if self.preference == "system" else self.preference
        self.app_name = self(APP_NAME, "GlassTodo")

    def __call__(self, zh, en):
        return zh if self.code == "zh" else en

    def weekday(self, index, *, short=False):
        zh = "一二三四五六日"[index]
        en = WEEKDAYS[index]
        return self("周" + zh, en[:3]) if short else self("星期" + zh, en)

    def date(self, day, *, year=False):
        zh = f"{day.month}月{day.day}日"
        en = f"{MONTHS[day.month - 1]} {day.day}"
        if year:
            return self(f"{day.year}年{zh}", f"{en}, {day.year}")
        return self(zh, en)

    def heading(self, period, today):
        if self.code == "zh":
            return period.heading(today)
        start = period.start
        if period.mode == "monthly":
            return f"{MONTHS[start.month - 1]} {start.year}"
        if period.mode == "weekly":
            end = start + timedelta(days=6)
            last = str(end.day) if end.month == start.month else self.date(end)
            year = "" if today.year in (start.year, end.year) else f", {end.year}"
            return f"{self.date(start)}–{last}{year}"
        return self.date(start, year=start.year != today.year)
