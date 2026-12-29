import os
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from tasks import Checklist, Period, Task
from migration import merge_legacy


class PeriodTests(unittest.TestCase):
    def test_week_starts_monday_and_spans_year(self):
        monday = Period.containing("weekly", date(2026, 12, 28))
        self.assertEqual(monday, Period.containing("weekly", date(2027, 1, 3)))
        self.assertEqual(monday.shift_day(monday.start, 1), date(2027, 1, 4))

    def test_leap_day_and_month(self):
        leap = date(2024, 2, 29)
        self.assertEqual(Period.containing("daily", leap).shift_day(leap, 1), date(2024, 3, 1))
        self.assertEqual(Period.containing("monthly", leap).start, date(2024, 2, 1))
        jan = Period.containing("monthly", date(2025, 1, 31))
        self.assertEqual(jan.shift_day(jan.start, -1), date(2024, 12, 1))
        self.assertEqual(jan.shift_day(date(2025, 1, 31), 1), date(2025, 2, 28))


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.day = date(2026, 12, 28)
        self.period = Period.containing("daily", self.day)
        self.book = Checklist(self.data, self.day)

    def test_round_trip_and_isolation(self):
        items = [Task("读完第 1 章"), Task("买牛奶 🥛", True), Task("<b>一段文字</b>")]
        self.book.save(items)
        self.assertEqual(Checklist(self.data, self.day).items, items)
        self.assertEqual(self.book.path.read_text(), "- [ ] 读完第 1 章\n- [x] 买牛奶 🥛\n- [ ] <b>一段文字</b>\n")
        self.assertEqual(Checklist(self.data, date(2026, 12, 29)).items, [])

    def test_metadata_roundtrip(self):
        items = [Task("优先", False, 0, "红", True), Task("另一个", True, 23, "绿"),
                 Task("测试 <!-- 玻璃代办 09:00 红 置顶 -->"), Task("未安排", priority="绿")]
        self.book.save(items)
        self.assertEqual(Checklist(self.data, self.day).items, items)
        for bad in (24, -1, "09"):
            with self.assertRaises(ValueError):
                Task("不合法", hour=bad)

    def test_legacy_metadata_is_read_and_upgraded_only_on_save(self):
        original = "- [x] 周报 <!-- 示例待办 09:00 红 置顶 -->\n"
        self.book.path.parent.mkdir(parents=True)
        self.book.path.write_text(original)
        book = Checklist(self.data, self.day)
        self.assertEqual(book.items, [Task("周报", True, 9, "红", True)])
        self.assertEqual(book.path.read_text(), original)
        book.save(book.items)
        self.assertEqual(book.path.read_text(), original.replace("示例待办", "玻璃代办"))

    def test_migration_preserves_originals_and_deduplicates(self):
        self.book.save([Task("共同"), Task("共同"), Task("日期")])
        original = self.book.path.read_bytes()
        stamp = datetime(2026, 12, 28, 16).timestamp()
        for group, name in [("weekly","2026-12-28.md"), ("monthly","2026-12.md")]:
            path = self.data / group / name
            path.parent.mkdir()
            path.write_text(f"- [ ] 共同\n- [x] {group}\n")
            os.utime(path, (stamp, stamp))
        backup = merge_legacy(self.data)
        merge_legacy(self.data)
        self.assertEqual((backup / "daily" / self.book.path.name).read_bytes(), original)
        self.assertEqual(len(list(backup.glob("*/*.md"))), 3)
        self.assertEqual(Checklist(self.data, self.day).items,
                         self.book.items + [Task("weekly", True), Task("monthly", True)])

    def test_external_edit_and_malformed_file_are_preserved(self):
        self.book.save([Task("原文")])
        self.book.path.write_text("外部更新")
        with self.assertRaises(FileExistsError):
            self.book.save([Task("另外一条")])
        with self.assertRaises(ValueError):
            Checklist(self.data, self.day)
        self.assertEqual(self.book.path.read_text(), "外部更新")
        self.assertEqual(self.book.items, [Task("原文")])

    def test_migration_reports_bad_files_and_continues_without_data_loss(self):
        folder = self.data / "weekly"
        folder.mkdir()
        broken = folder / "2026-12-21.md"
        broken.write_bytes(b"\xff")
        valid = folder / "2026-12-28.md"
        valid.write_text("- [ ] 正常条目\n")
        stamp = datetime(2026, 12, 28, 16).timestamp()
        os.utime(valid, (stamp, stamp))
        skipped = []
        backup = merge_legacy(self.data, on_error=skipped.append)
        self.assertEqual(skipped, [broken])
        self.assertEqual(broken.read_bytes(), b"\xff")
        self.assertEqual((backup / "weekly" / valid.name).read_text(), "- [ ] 正常条目\n")
        self.assertEqual(Checklist(self.data, self.day).items, [Task("正常条目")])

    def test_empty_list_and_invalid_input(self):
        self.book.save([])
        for bad in ("", "   ", "a\nb", "a\rb"):
            with self.assertRaises(ValueError):
                self.book.save([Task(bad)])
        self.assertEqual(Checklist(self.data, self.day).items, [])
