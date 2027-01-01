"""Keep the note clickable above GNOME's transparent desktop-icons window."""
from PyQt5.QtCore import QRect, QTimer


def watch_desktop(note):
    # GNOME Desktop Icons uses a transparent desktop-sized X11 window. Clicking
    # the wallpaper raises it over sibling desktop windows. Give Mutter a
    # persistent stacking constraint instead of hiding and re-showing the note.
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkX11", "3.0")
    gi.require_version("Wnck", "3.0")
    from gi.repository import Gdk, GdkX11, Wnck

    Gdk.init([])
    screen = Wnck.Screen.get_default()
    display = Gdk.Display.get_default()

    def check():
        if note.pinned or note.peek or not note.isVisible() or not note.windowHandle():
            return
        xid = int(note.windowHandle().winId())
        current = Wnck.Window.get(xid)
        if not current or current.get_window_type() != Wnck.WindowType.DESKTOP:
            return
        center = note.geometry().center()
        for window in reversed(screen.get_windows_stacked()):
            if window.get_xid() == xid or window.get_window_type() != Wnck.WindowType.DESKTOP:
                continue
            bounds = QRect(*window.get_geometry())
            if not bounds.contains(center) or bounds.width() <= note.width():
                continue
            parent = current.get_transient()
            if parent and parent.get_xid() == window.get_xid():
                return
            # Set WM_TRANSIENT_FOR on our own X window only. No reparenting,
            # focus switch, or modification of the desktop icons' input region.
            own = GdkX11.X11Window.foreign_new_for_display(display, xid)
            icons = GdkX11.X11Window.foreign_new_for_display(display, window.get_xid())
            if own and icons:
                own.set_transient_for(icons)
                display.flush()
            return

    def covered():
        desktop = screen.get_active_workspace()
        if not desktop or screen.get_showing_desktop():
            return False
        xid = int(note.windowHandle().winId()) if note.isVisible() else None
        for w in reversed(screen.get_windows_stacked()):
            if w.get_xid() == xid:
                break
            if (w.get_window_type() not in (Wnck.WindowType.DESKTOP, Wnck.WindowType.DOCK)
                    and w.is_visible_on_workspace(desktop)
                    and QRect(*w.get_geometry()).intersects(note.card.translated(note.pos()))):
                return True
        return False

    note.is_covered = covered
    # Qt may create a new native window after a hide/show or pin change.
    # Check again after moving monitors, a desktop restart, or a missed event.
    timer = QTimer(note, interval=35, singleShot=True)
    timer.timeout.connect(check)

    def schedule(*_):
        if not timer.isActive():
            timer.start()

    note.sync_desktop = schedule
    for event in ("window-stacking-changed", "window-opened", "window-closed",
                  "showing-desktop-changed"):
        screen.connect(event, schedule)
    retry = QTimer(note, interval=2000)
    retry.timeout.connect(check)
    retry.start()
    screen.force_update()
    check()


def bind_shortcut(note):
    """Register one system-wide shortcut with the desktop's Keybinder library."""
    from ctypes import CDLL, CFUNCTYPE, c_char_p, c_int, c_void_p
    from PyQt5.QtWidgets import QApplication

    lib = CDLL("libkeybinder-3.0.so.0")
    callback_type = CFUNCTYPE(None, c_char_p, c_void_p)
    lib.keybinder_init.restype = None
    lib.keybinder_init()
    lib.keybinder_bind.argtypes = (c_char_p, callback_type, c_void_p)
    lib.keybinder_bind.restype = c_int
    lib.keybinder_unbind.argtypes = (c_char_p, callback_type)
    lib.keybinder_unbind.restype = None
    debounce = QTimer(note, interval=280, singleShot=True)

    @callback_type
    def pressed(*_):
        if not debounce.isActive():
            QTimer.singleShot(0, note.toggle_visibility)
        debounce.start()

    for letter in ("g", "y"):
        key = ("<Control><Alt>" + letter).encode()
        if lib.keybinder_bind(key, pressed, None):
            note.shortcut = "Ctrl+Alt+" + letter.upper()
            QApplication.instance().aboutToQuit.connect(lambda: lib.keybinder_unbind(key, pressed))
            print(note.ui("已注册显隐快捷键 ", "Show/hide shortcut registered: ") + note.shortcut,
                  flush=True)
            return
    note.message("快捷键被占用，可从应用菜单唤回", "Shortcut busy. Open from the app menu")
