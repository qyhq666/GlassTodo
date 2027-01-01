"""Desktop reminders for saved tasks. The user timer invokes this at :00 and :10."""
from datetime import datetime
from html import escape
from pathlib import Path

from gi.repository import Gio, GLib

from i18n import Language, read_preferences
from tasks import DATA, ROOT, Checklist, atomic_write

NOTIFICATIONS = "org.freedesktop.Notifications"
NOTIFICATION_PATH = "/org/freedesktop/Notifications"


def popup(title, body, *, app_name=None):
    # The body accepts Pango markup on GNOME. Show task text literally.
    hints = {
        "desktop-entry": GLib.Variant("s", "glasstodo"),
        "urgency": GLib.Variant("y", 1),
    }
    arguments = GLib.Variant(
        "(susssasa{sv}i)",
        (app_name or Language().app_name, 0, str(ROOT / "icon.svg"), title,
         escape(body, quote=False), [], hints, -1),
    )
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    reply = bus.call_sync(
        NOTIFICATIONS, NOTIFICATION_PATH, NOTIFICATIONS, "Notify", arguments,
        GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 4000, None,
    )
    return reply.unpack()[0]


def remind(data: Path, now: datetime, send=None):
    """Read today's saved state afresh on both runs, regardless of the UI's date."""
    if now.minute not in (0, 10):
        return False
    slot = now.strftime("%Y-%m-%d %H:%M")
    marker = data / ".last-reminder"
    try:
        last = marker.read_text(encoding="utf-8").strip()
    except (FileNotFoundError, UnicodeDecodeError):
        last = None
    if last == slot:
        return False

    book = Checklist(data, now.date())
    due = [t for _, t in book.ordered() if not t.done and t.hour == now.hour]
    if not due:
        return False

    ui = Language(read_preferences(data / "settings.json").get("language"))
    kind = ui("到点提醒", "Task due")
    if now.minute == 10:
        # After sleep or a failed notification this may be the first delivery.
        kind = (ui("再次提醒", "Follow-up reminder") if last == now.strftime("%Y-%m-%d %H:00")
                else ui("任务提醒", "Task reminder"))
    title = f"{now:%H:%M} · {kind}"
    if len(due) == 1:
        body = due[0].text
    else:
        title += ui(f"（{len(due)} 项）", f" ({len(due)} tasks)")
        body = "\n".join(f"• {task.text}" for task in due)
    if send is None:
        popup(title, body, app_name=ui.app_name)
    else:
        send(title, body)
    # Record only the time, never a copy of the user's task text.
    atomic_write(marker, (slot + "\n").encode())
    return True


if __name__ == "__main__":
    remind(DATA, datetime.now())
