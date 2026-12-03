"""Exercise real Tk controls and the real filesystem engine (run under xvfb-run on Linux)."""

import os
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from lightnovel_selector.application import ApplicationService
from linux.app import LibraryWindow, ReportHistory


class DesktopWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.library = Path(self.tmp.name) / "书库"
        self.library.mkdir()
        self.env = patch.dict(os.environ, {"LOCALAPPDATA": str(Path(self.tmp.name) / "prefs")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.callback_errors = []
        self.root.report_callback_exception = lambda kind, error, trace: self.callback_errors.append(error)
        self.service = ApplicationService()
        self.app = LibraryWindow(self.root, self.service)
        with patch("linux.app.filedialog.askdirectory", return_value=str(self.library)):
            self.app.choose.invoke()
        self.assertTrue(self.service.settings.use_network)
        self.app.switches[2].invoke()
        self.assertFalse(self.service.settings.use_network)

    def wait_for(self, condition):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.root.update()
            if self.callback_errors:
                raise self.callback_errors[0]
            if condition():
                return
            time.sleep(0.01)
        self.fail(f"GUI did not reach requested state. {self.app.message.get()}")

    @patch("linux.app.PAGE_SIZE", 1)
    def test_filtered_pages_reuse_results_until_preview_changes(self):
        for number in (1, 2, 3):
            (self.library / f"青空物语 第{number}卷.txt").write_text(str(min(number, 2)), encoding="utf-8")
        self.app.scan_button.invoke()
        self.wait_for(lambda: self.app.page_label.get() == "显示 1–1 / 3 个结果")

        self.app.search.set("青空")
        self.wait_for(lambda: self.app.filter_id is None)
        matches = self.app.matching_plans()
        self.app.following.invoke()
        self.assertEqual(self.app.page_label.get(), "显示 2–2 / 3 个结果")
        self.assertIs(self.app.matching_plans(), matches)
        self.app.status_filter.set("重复")
        self.app.status_box.event_generate("<<ComboboxSelected>>")
        self.wait_for(lambda: self.app.page_label.get() == "显示 1–1 / 1 个结果")
        self.app.status_filter.set("全部状态")
        self.app.status_box.event_generate("<<ComboboxSelected>>")
        self.wait_for(lambda: self.app.page_label.get() == "显示 1–1 / 3 个结果")
        self.app.tree.selection_set(self.app.tree.get_children()[0])
        self.root.update()
        with patch("linux.app.simpledialog.askstring", return_value="专属系列"):
            self.app.edit_button.invoke()
        self.app.search.set("专属系列")
        self.wait_for(lambda: self.app.page_label.get() == "显示 1–1 / 1 个结果")
        self.assertTrue(self.app.following.instate(["disabled"]))
        self.app.tree.selection_set(self.app.tree.get_children()[0])
        self.root.update()
        with patch("linux.app.simpledialog.askstring", return_value="其他系列"):
            self.app.edit_button.invoke()
        self.assertEqual(self.app.tree.get_children(), ())
        self.assertEqual(self.app.page_label.get(), "没有匹配的文件")

    def test_correct_series_including_hidden_volumes(self):
        names = ["青空物语 第1卷.txt", "青空物语 第2卷.txt", "落雪物语 第1卷.txt"]
        for name in names:
            (self.library / name).write_text(name, encoding="utf-8")
        self.app.scan_button.invoke()
        self.wait_for(lambda: len(self.app.tree.get_children()) == 3)
        self.app.search.set(names[0])
        self.wait_for(lambda: len(self.app.tree.get_children()) == 1)
        self.app.tree.selection_set(self.app.tree.get_children()[0])
        self.root.update()

        with patch("linux.app.simpledialog.askstring", return_value=None):
            self.app.edit_group_button.invoke()
        self.assertEqual([row["series_name"] for row in self.app.plans].count("青空物语"), 2)
        with patch("linux.app.simpledialog.askstring", return_value="修正系列"):
            self.app.edit_group_button.invoke()
        targets = {row["file_name"]: Path(row["target_dir"]).name for row in self.app.plans}
        self.assertEqual(targets, {names[0]: "修正系列", names[1]: "修正系列", names[2]: "落雪物语"})
        self.assertTrue(all((self.library / name).exists() for name in names))

    def test_refresh_history_after_an_archive_disappears(self):
        for volume in (1, 2):
            name = f"青空物语 第{volume}卷.txt"
            (self.library / name).write_text(name, encoding="utf-8")
            self.app.scan_button.invoke()
            self.wait_for(lambda: not self.app.apply.instate(["disabled"]))
            with patch("linux.app.messagebox.askyesno", return_value=True):
                self.app.apply.invoke()
            self.wait_for(lambda: self.app.state["operation"]["state"] == "success")
        self.app.history.invoke()
        dialog = next(w for w in self.root.winfo_children() if isinstance(w, ReportHistory))
        self.addCleanup(dialog.close)
        self.wait_for(lambda: len(dialog.records) == 2 and not dialog.undo.instate(["disabled"]))
        current = next(key for key, row in dialog.records.items() if row["is_latest"])
        archived = next(key for key in dialog.records if key != current)
        dialog.rows.selection_set(current)
        self.wait_for(lambda: "第2卷" in dialog.items.get("1.0", "end"))
        Path(dialog.records[archived]["path"]).unlink()
        dialog.rows.selection_set(archived)
        self.wait_for(lambda: dialog.timer is None)
        self.assertIn("报告读取失败", dialog.items.get("1.0", "end"))
        self.assertTrue(dialog.undo.instate(["disabled"]))

        dialog.reload_button.invoke()
        self.wait_for(lambda: list(dialog.records) == [current] and not dialog.undo.instate(["disabled"]))
        self.assertEqual(dialog.rows.selection(), (current,))
        self.assertEqual(dialog.status.get(), "1 个整理批次")
        self.assertIn("第2卷", dialog.items.get("1.0", "end"))

    def test_history_explains_a_skipped_duplicate(self):
        names = ["青空物语 第1卷.txt", "青空物语 第2卷.txt"]
        for name in names:
            (self.library / name).write_text("同一份正文", encoding="utf-8")
        self.app.scan_button.invoke()
        self.wait_for(lambda: len(self.app.tree.get_children()) == 2)
        skipped = next(row for row in self.app.plans if row["status"] == "duplicate")
        moved = next(row for row in self.app.plans if row["will_move"])
        with patch("linux.app.messagebox.askyesno", return_value=True):
            self.app.apply.invoke()
        self.wait_for(lambda: self.app.state["operation"]["state"] == "success")
        self.app.history.invoke()
        dialog = next(w for w in self.root.winfo_children() if isinstance(w, ReportHistory))
        self.addCleanup(dialog.close)
        self.wait_for(lambda: not dialog.undo.instate(["disabled"]))
        detail = dialog.items.get("1.0", "end")
        self.assertIn(f"已移动　{moved['source_path']}", detail)
        self.assertIn(f"实际目标　{moved['target_path']}", detail)
        self.assertIn(f"已跳过　{skipped['source_path']}", detail)
        self.assertIn(skipped["note"], detail)
        self.assertTrue(Path(skipped["source_path"]).is_file())

    def test_preview_filter_correct_apply_and_undo_history(self):
        first = self.library / "青空物语 第1卷.txt"
        second = self.library / "落雪物语 第2卷.txt"
        first.write_text("volume one", encoding="utf-8")
        second.write_text("volume two", encoding="utf-8")
        self.app.scan_button.invoke()
        self.wait_for(lambda: len(self.app.tree.get_children()) == 2)
        self.assertTrue(first.exists() and second.exists())
        self.app.search.set("青空")
        self.wait_for(lambda: len(self.app.tree.get_children()) == 1)
        self.app.tree.selection_set(self.app.tree.get_children()[0])
        self.root.update()
        with patch("linux.app.simpledialog.askstring", return_value="修正系列"):
            self.app.edit_button.invoke()
        self.assertIn("修正系列", self.app.detail_text.get("1.0", "end"))
        self.assertTrue(first.exists())
        with patch("linux.app.messagebox.askyesno", return_value=False):
            self.app.apply.invoke()
        self.assertTrue(first.exists() and second.exists())
        with patch("linux.app.messagebox.askyesno", return_value=True) as confirm:
            self.app.apply.invoke()
        self.assertIn("移动 2 个文件", confirm.call_args.args[1])
        self.wait_for(
            lambda: self.app.state["operation"]["state"] == "success" and self.app.state["operation"]["kind"] == "apply"
        )
        self.assertFalse(first.exists() or second.exists())
        self.assertEqual((self.library / "修正系列" / first.name).read_text(encoding="utf-8"), "volume one")
        self.app.history.invoke()
        dialog = next(w for w in self.root.winfo_children() if isinstance(w, ReportHistory))
        self.wait_for(lambda: bool(dialog.rows.get_children()) and not dialog.undo.instate(["disabled"]))
        self.assertIn(first.name, dialog.items.get("1.0", "end"))
        with patch("linux.history.messagebox.askyesno", return_value=True):
            dialog.undo.invoke()
        self.wait_for(
            lambda: self.app.state["operation"]["kind"] == "undo" and self.app.state["operation"]["state"] == "success"
        )
        self.assertEqual(first.read_text(encoding="utf-8"), "volume one")
        self.assertEqual(second.read_text(encoding="utf-8"), "volume two")
        self.assertEqual(self.app.tree.get_children(), ())


if __name__ == "__main__":
    unittest.main()
