import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from gyetojeong_file.gyetojeong import Event, render


class EditorTests(unittest.TestCase):
    def test_edit_undo_and_reopen(self):
        with sync_playwright() as driver, tempfile.TemporaryDirectory() as temp:
            chrome = shutil.which("chromium") or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest("Chromium이 필요합니다.")
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(4000)
            page.set_content(render([Event(70, 4, "길"), Event(None, 4)], "봄", "정악", 0))
            first = 'span[data-index="0"]'
            page.click(first)
            page.select_option("#pitch", "")
            page.click("button[type=submit]")
            self.assertEqual(page.inner_text(first), "△")
            page.click("#undo")
            self.assertEqual(page.inner_text(first), "林")
            page.click(first)
            page.select_option("#pitch", "75")
            page.fill("#beats", "128")
            page.fill("#lyric", "</script>별")
            page.click("button[type=submit]")
            self.assertEqual(page.locator("article").count(), 2)
            page.select_option("#flute", "산조")
            page.click('[data-step="1"]')
            with page.expect_download() as downloaded:
                page.click("#save")
            saved = Path(temp)/"edit.html"
            downloaded.value.save_as(saved)
            second = browser.new_page()
            second.set_default_timeout(4000)
            second.set_content(saved.read_text(encoding="utf8"))
            second.click(first)
            self.assertEqual(second.input_value("#lyric"), "</script>별")
            self.assertEqual(second.input_value("#beats"), "128")
            self.assertEqual(second.input_value("#pitch"), "75")
            self.assertEqual(second.input_value("#flute"), "산조")
            self.assertEqual(second.inner_text("output"), "+1 반음")
            second.click("#cancel")
            second.pdf(path=str(Path(temp)/"print.pdf"), prefer_css_page_size=True)
            browser.close()
