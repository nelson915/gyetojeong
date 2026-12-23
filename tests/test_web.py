import shutil
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from gyetojeong_file.web import Handler, ThreadingHTTPServer, FOLDER


class UploadTests(unittest.TestCase):
    def test_upload_edit_and_print(self):
        with sync_playwright() as driver:
            chrome = shutil.which("chromium") or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest("Chromium이 필요합니다.")
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(4000)
            home = f"http://127.0.0.1:{server.server_port}/"
            page.goto(home)
            page.click("#demo")
            page.wait_for_selector("article")
            self.assertEqual(page.locator("span[data-index]").count(), 3)
            self.assertTrue(page.is_hidden('#workspace'))
            page.goto(home)
            page.check('[name=workflow][value=manual]')
            page.click('#demo')
            page.wait_for_selector('#workspace')
            self.assertTrue(page.is_hidden('#staffStrip'))
            page.click('#eventList button')
            original = page.input_value('#pitch')
            page.select_option('#pitch', '71')
            page.click('#apply')
            page.click('#autoView')
            self.assertTrue(page.is_hidden('#workspace'))
            page.click('span[data-index="0"]')
            self.assertEqual(page.input_value('#pitch'), '71')
            page.click('#cancel')
            page.select_option('#workflow', 'manual')
            with page.expect_download() as saved:
                page.click('#save')
            other = browser.new_page()
            other.set_content(saved.value.path().read_text(encoding='utf8'))
            self.assertTrue(other.is_visible('#workspace'))
            other.click('#eventList button')
            self.assertEqual(other.input_value('#pitch'), '71')
            other.close()
            page.click('#undo')
            page.click('#eventList button')
            self.assertEqual(page.input_value('#pitch'), original)
            page.goto(home)
            page.set_input_files("#file", FOLDER.parent / "examples/두손.musicxml")
            page.select_option("[name=mode]", "2")
            page.check('[name=flute][value=산조]')
            page.fill("[name=shift]", "12")
            page.click("button[type=submit]")
            page.wait_for_selector("article")
            self.assertEqual(page.input_value("#flute"), "산조")
            first = 'span[data-index="0"]'
            before = page.inner_text(first)
            page.click('[data-step="1"]')
            self.assertNotEqual(page.inner_text(first), before)
            page.click(first)
            self.assertEqual(page.input_value("#pitch"), "48")
            page.fill("#lyric", "봄")
            page.click("#edit button[type=submit]")
            with page.expect_download() as download:
                page.click("#hwpx")
            with ZipFile(download.value.path()) as archive:
                xml = ET.fromstring(archive.read("Contents/section0.xml"))
                words = [t.text for t in xml.iterfind(".//{*}t")]
                self.assertIn("봄", words)
                self.assertIn("㑣", words)
                self.assertTrue(any("산조대금 · +13" in (t or "") for t in words))
            self.assertTrue(page.pdf().startswith(b"%PDF"))
            page.goto(home)
            page.set_input_files("#file", FOLDER.parent / "examples/물결.musicxml")
            page.click("button[type=submit]")
            page.wait_for_selector("article")
            self.assertEqual(page.locator(".beat").count(), 120)
            self.assertEqual(page.locator(".beat").nth(3).locator("span").count(), 6)
            page.click(first)
            self.assertEqual(page.input_value("#beats"), "1/3")
            page.fill("#beats", "1/6")
            page.select_option("#ornament", "추성")
            page.click("#edit button[type=submit]")
            self.assertEqual(page.get_attribute(first, "data-mark"), "추성")
            with page.expect_download() as download:
                page.click("#hwpx")
            with ZipFile(download.value.path()) as archive:
                xml = ET.fromstring(archive.read("Contents/section0.xml"))
                content = "".join(xml.itertext())
                self.assertIn("9/8", content)
                self.assertIn("姑추성", content)
            page.click("#undo")
            self.assertIsNone(page.get_attribute(first, "data-mark"))
            browser.close()
