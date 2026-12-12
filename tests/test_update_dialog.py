import unittest

from dpi_utils import WorkArea, dialog_geometry
from desktop_calendar.updates.release_notes import release_note_blocks
from desktop_calendar.updates.update_manager import UpdateInfo, parse_release, RELEASE_ASSET_NAME, CHECKSUM_ASSET_NAME


def update_info(notes="说明"):
    return UpdateInfo("v99.0.0", "99.0.0", "更新标题", notes, "", "", "")


class ReleaseNotesTests(unittest.TestCase):
    def text(self, notes):
        return "\n".join(block.text for block in release_note_blocks(notes))

    def test_empty_notes(self):
        for notes in ("", " \r\n\t"):
            self.assertIn("没有附加说明", self.text(notes))

    def test_lengths_and_final_paragraph_are_never_truncated(self):
        for length in (50, 420, 500, 2000, 20000):
            with self.subTest(length=length):
                notes = "中En123🙂" * length + "\n\n最后一段 FINAL END 🐱"
                self.assertEqual(self.text(notes), notes)

    def test_three_heading_levels(self):
        blocks = release_note_blocks("# 第一章\n## 二级\n### 三级")
        self.assertEqual([b.style for b in blocks], ["h1", "h2", "h3"])
        self.assertEqual([b.text for b in blocks], ["第一章", "二级", "三级"])

    def test_bold_lists_inline_code_and_blank_lines(self):
        notes = "**重要** 与 __加粗__\n\n- 项一\n* 项二\n1. first\n2. second\n`Ctrl+K`"
        self.assertEqual(self.text(notes), "重要 与 加粗\n\n• 项一\n• 项二\n1. first\n2. second\nCtrl+K")

    def test_line_endings_normalized(self):
        self.assertEqual(self.text("一\r\n\r\n二\r三"), "一\n\n二\n三")

    def test_code_preserves_literal_markers(self):
        self.assertEqual(self.text("`**literal**`\n```text\n## not heading\n```"), "**literal**\n## not heading")

    def test_untrusted_html_and_links_are_only_text(self):
        value = '<script>alert(1)</script>\n[link](https://example.test)'
        self.assertEqual(self.text(value), '<script>alert(1)</script>\nlink (https://example.test)')

    def test_release_parser_retains_full_source_body(self):
        notes = "测试" * 3000 + "\n最后一段"
        info = parse_release({"tag_name": "v99.0.0", "body": notes, "assets": [
            {"name": name, "browser_download_url": "https://example.test/" + name}
            for name in (RELEASE_ASSET_NAME, CHECKSUM_ASSET_NAME)
        ]})
        self.assertEqual(info.notes, notes)
        self.assertTrue(self.text(info.notes).endswith("最后一段"))


class DialogGeometryTests(unittest.TestCase):
    def test_scaling_and_bounds(self):
        for dpi in (96, 120, 144, 168, 192):
            for area in (WorkArea(0, 0, 3840, 2120), WorkArea(-1280, -80, 0, 640), WorkArea(0, 0, 800, 560)):
                with self.subTest(dpi=dpi, area=area):
                    w, h, x, y = dialog_geometry(area, dpi, (10000, -10000, 744, 1100))
                    self.assertGreater(w, 0)
                    self.assertGreater(h, 0)
                    self.assertGreaterEqual(x, area.left)
                    self.assertGreaterEqual(y, area.top)
                    self.assertLessEqual(x + w, area.right)
                    self.assertLessEqual(y + h, area.bottom)

    def test_size_not_dependent_on_notes(self):
        self.assertEqual(dialog_geometry(WorkArea(0, 0, 1920, 1040), 96, (0, 0, 500, 500))[:2], (540, 520))


if __name__ == "__main__":
    unittest.main()
