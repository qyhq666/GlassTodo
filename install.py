#!/usr/bin/python3 -B
"""Install desktop integration for the current checkout and user."""
import argparse
import os
import subprocess
from pathlib import Path

from gi.repository import GLib

from i18n import Language
from tasks import APP_NAME, ROOT, atomic_write

DESKTOP_FILE = ROOT / "glasstodo.desktop"
TIMER = "glasstodo-reminder.timer"


def quoted_path(path, *, systemd=False):
    """Quote one argument for the desktop Exec or systemd ExecStart syntax."""
    value = str(path)
    if any(ch in value for ch in "\r\n\t"):
        ui = Language()
        raise ValueError(ui("请将项目放在不含换行符和制表符的目录中",
                            "Choose a folder without tabs or line breaks"))
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    if systemd:
        value = value.replace("$", "$$")
    else:
        value = value.replace("$", "\\$").replace("`", "\\`")
    return f'"{value}"'


def write_launcher(root=ROOT):
    # GLib handles key-file escaping separately from Exec's argument quoting.
    entry = GLib.KeyFile()
    for key, value in {
        "Type": "Application",
        "Name": "GlassTodo",
        "GenericName": "Desktop todo list",
        "Comment": "Plan tasks on your desktop and get reminders",
        "Exec": quoted_path(root / "run.sh"),
        "Icon": str(root / "icon.svg"),
        "Terminal": "false",
        "StartupNotify": "false",
        "X-GNOME-UsesNotifications": "true",
        "Categories": "Office;",
        "Keywords": "todo;task;glass;代办;待办;任务;桌面;便签;清单;",
    }.items():
        entry.set_string("Desktop Entry", key, value)
    for key, label in {"Name": APP_NAME, "GenericName": "桌面待办清单",
                       "Comment": "在桌面管理日历和任务，接收到点提醒"}.items():
        entry.set_locale_string("Desktop Entry", key, "zh", label)
    launcher = root / DESKTOP_FILE.name
    atomic_write(launcher, entry.to_data()[0].encode())
    launcher.chmod(0o755)
    return launcher


def install_menu(applications):
    applications.mkdir(parents=True, exist_ok=True)
    link = applications / DESKTOP_FILE.name
    if link.is_symlink() and link.resolve() == DESKTOP_FILE:
        write_launcher()
        return
    if link.exists() or link.is_symlink():
        ui = Language()
        raise FileExistsError(ui(f"已有其他启动项，请先检查 {link}",
                                 f"Another launcher already exists at {link}"))
    link.symlink_to(write_launcher())


def install_reminders(units, root=ROOT):
    template = (root / "systemd" / "glasstodo-reminder.service.in").read_text()
    service = template.replace("@SCRIPT@", quoted_path(root / "reminders.py", systemd=True))
    timer = (root / "systemd" / TIMER).read_text()
    files = {units / "glasstodo-reminder.service": service, units / TIMER: timer}
    for path in files:
        if path.is_symlink() or (path.exists() and not path.read_text().startswith("# GlassTodo\n")):
            ui = Language()
            raise FileExistsError(ui(f"已有其他服务配置，请先检查 {path}",
                                     f"Another service configuration exists at {path}"))
    for path, content in files.items():
        atomic_write(path, ("# GlassTodo\n" + content).encode())
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", TIMER], check=True)


def main():
    ui = Language()
    parser = argparse.ArgumentParser(description=ui(f"将{APP_NAME}添加到当前用户的应用菜单",
                                                   "Add GlassTodo to the application menu"))
    parser.add_argument("--reminders", action="store_true",
                        help=ui("同时启用整点和 10 分钟后的桌面提醒", "Enable desktop reminders and follow-ups"))
    args = parser.parse_args()
    data = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    config = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    install_menu(data / "applications")
    print(ui(f"已安装{APP_NAME}菜单入口", "Installed the GlassTodo launcher"))
    if args.reminders:
        install_reminders(config / "systemd/user")
        print(ui("已启用桌面提醒", "Desktop reminders enabled"))


if __name__ == "__main__":
    main()
