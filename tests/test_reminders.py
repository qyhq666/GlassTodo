import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from gi.repository import Gio, GLib

from reminders import popup, remind
from install import TIMER, install_reminders, write_launcher
from tasks import APP_NAME, ROOT, Checklist, Task


class ReminderTests(unittest.TestCase):
    def setUp(self):
        locale = patch("i18n.system_language", return_value="zh")
        locale.start()
        self.addCleanup(locale.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.at = datetime(2026, 12, 28, 18, 0, 0)
        self.book = Checklist(self.data, self.at.date())
        self.send = Mock(return_value=1)

    def tick(self, minutes=0):
        return remind(self.data, self.at + timedelta(minutes=minutes), self.send)

    def test_first_then_ten_minutes_later_only(self):
        self.book.save([Task("准备材料", hour=18)])
        for offset in range(-1, 60):
            self.assertEqual(self.tick(offset), offset in (0, 10))
            self.assertFalse(self.tick(offset))
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args_list[0].args, ("18:00 · 到点提醒", "准备材料"))
        self.assertEqual(self.send.call_args_list[1].args, ("18:10 · 再次提醒", "准备材料"))

    def test_no_alerts_for_done_unscheduled_other_hours_or_dates(self):
        self.book.save([Task("已完成", done=True, hour=18, pinned=True),
                        Task("没有时间"), Task("另一小时", hour=17)])
        Checklist(self.data, self.at.date()+timedelta(days=1)).save([Task("明天", hour=18)])
        self.assertFalse(self.tick())
        self.assertFalse(self.tick(10))
        self.send.assert_not_called()

    def test_complete_before_second_cancels_it(self):
        self.book.save([Task("去取快递", hour=18)])
        self.assertTrue(self.tick())
        self.book.save([replace(self.book.items[0], done=True)])
        self.assertFalse(self.tick(10))
        self.send.assert_called_once()

    def test_recheck_changed_tasks_and_preserve_priority_order(self):
        self.book.save([Task("低", hour=18, priority="绿"), Task("高", hour=18, priority="红"),
                        Task("置顶", hour=18, pinned=True), Task("删除", hour=18)])
        self.tick()
        self.assertEqual(self.send.call_args.args[1], "• 置顶\n• 高\n• 删除\n• 低")
        self.book.save([Task("更新内容", hour=18), Task("高", hour=19), Task("置顶", hour=18, done=True)])
        self.tick(10)
        self.assertEqual(self.send.call_args.args[1], "更新内容")
        self.tick(60)
        self.assertEqual(self.send.call_args.args[1], "高")

    def test_midnight_and_new_year(self):
        self.at = datetime(2026, 12, 31, 23)
        Checklist(self.data, date(2026,12,31)).save([Task("上年", hour=23)])
        Checklist(self.data, date(2027,1,1)).save([Task("元旦", hour=0)])
        for delta in [0, 10, 60, 70]:
            self.assertTrue(self.tick(delta))
        self.assertEqual([c.args[1] for c in self.send.call_args_list], ["上年", "上年", "元旦", "元旦"])

    def test_error_does_not_mark_as_delivered(self):
        self.book.save([Task("继续提醒", hour=18)])
        self.send.side_effect = RuntimeError("服务不可用")
        with self.assertRaises(RuntimeError):
            self.tick()
        self.send.side_effect = None
        self.assertTrue(self.tick())

    def test_invalid_marker_does_not_disable_reminders(self):
        self.book.save([Task("开会", hour=18)])
        (self.data / ".last-reminder").write_bytes(b"\xff")
        self.assertTrue(self.tick())
        self.assertFalse(self.tick())
        self.assertTrue(self.tick(10))
        self.assertEqual(self.send.call_count, 2)

    def test_missed_hour_uses_neutral_notification_at_ten_past(self):
        self.book.save([Task("开会", hour=18)])
        self.assertTrue(self.tick(10))
        self.assertEqual(self.send.call_args.args, ("18:10 · 任务提醒", "开会"))
        self.assertFalse(self.tick(10))

    @patch.object(Gio, "bus_get_sync")
    def test_desktop_popup_name_and_literal_text(self, connect):
        bus = connect.return_value
        bus.call_sync.return_value = GLib.Variant("(u)", (23,))
        self.assertEqual(popup("到点提醒", "<开会> A & B"), 23)
        args = bus.call_sync.call_args.args
        self.assertEqual(args[3], "Notify")
        info = args[4].unpack()
        self.assertEqual(info[0], "玻璃代办")
        self.assertEqual(info[4], "&lt;开会&gt; A &amp; B")
        self.assertEqual(info[6]["desktop-entry"], "glasstodo")
        root = self.data / "项目 目录"
        root.mkdir()
        (root / "run.sh").symlink_to(ROOT / "run.sh")
        desktop = Gio.DesktopAppInfo.new_from_filename(str(write_launcher(root)))
        self.assertEqual(desktop.get_string("Name"), "GlassTodo")
        self.assertIn("Name[zh]=" + APP_NAME, (root / "glasstodo.desktop").read_text())
        self.assertEqual(GLib.shell_parse_argv(desktop.get_commandline())[1], [str(root / "run.sh")])

    @patch("install.subprocess.run")
    def test_user_timer_uses_checkout_path_and_protects_other_configs(self, run):
        root = self.data / "项目 % $ 目录"
        root.mkdir()
        (root / "systemd").symlink_to(ROOT / "systemd")
        units = self.data / "units"
        for _ in range(2):
            install_reminders(units, root)
        run.assert_called_with(["systemctl", "--user", "enable", "--now", TIMER], check=True)
        service = units / "glasstodo-reminder.service"
        self.assertIn('项目 %% $$ 目录/reminders.py"', service.read_text())
        self.assertIn("玻璃代办", (units / TIMER).read_text())
        service.write_text("custom")
        with self.assertRaises(FileExistsError):
            install_reminders(units, root)
        self.assertEqual(service.read_text(), "custom")
