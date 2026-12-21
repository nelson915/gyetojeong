import shutil
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from gyetojeong_file.gyetojeong import Event, render


class PracticeTests(unittest.TestCase):
    def setUp(self):
        driver = sync_playwright().start()
        self.addCleanup(driver.stop)
        chrome = shutil.which("chromium") or driver.chromium.executable_path
        if not Path(chrome).exists():
            self.skipTest("Chromium이 필요합니다.")
        browser = driver.chromium.launch(executable_path=chrome)
        self.addCleanup(browser.close)
        self.page = browser.new_page()
        self.page.set_default_timeout(4000)
        self.errors = []
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_compound_midi_pickup_and_clipping(self):
        p = self.page
        p.set_content(render([Event(70, 6), Event(None, 2), Event(72, 8)],
                             "연습", "산조", 3, pickup=.5, meter="6/8"))
        self.assertEqual(p.input_value("#fromBar"), "0")
        self.assertEqual(p.input_value("#toBar"), "2")
        p.fill("#fromBar", "1")
        p.fill("#toBar", "1")
        p.fill("#tempo", "80")
        p.check("#loop")
        with p.expect_download() as file:
            p.click("#midi")
        data = file.value.path().read_bytes()
        self.assertEqual(data[:14], bytes.fromhex("4d546864 00000006 0000 0001 01e0"))
        self.assertEqual(int.from_bytes(data[18:22], "big"), len(data)-22)
        # 80 dotted quarters/min = 500000 microseconds per quarter.
        # Clip to 720 ticks of C#5, 360 rest and 360 of D#5.
        self.assertEqual(data[22:], bytes.fromhex(
            "00 ff5103 07a120 00 ff5804 06032408 "
            "00 904958 8550 804900 8268 904b58 8268 804b00 00 ff2f00"))

    def test_play_pause_and_transpose(self):
        p = self.page
        p.set_content(render([Event(70, 16)], "길게", "정악", 0))
        p.click("#play")
        p.wait_for_selector(".beat.current")
        p.click("#play")
        self.assertEqual(p.inner_text("#play"), "이어 재생")
        p.click("#play")
        self.assertEqual(p.inner_text("#play"), "일시정지")
        p.click('[data-step="1"]')
        self.assertEqual(p.locator(".current").count(), 0)
        self.assertEqual(p.inner_text("#play"), "재생")

    def test_rest_and_pickup_follow_grid(self):
        p = self.page
        p.set_content(render([Event(None, 2), Event(70, 4)], "시작", "정악", 0, pickup=.5))
        p.fill("#tempo", "120")
        p.click("#play")
        p.wait_for_selector("section:first-of-type .beat:last-child.current")
        p.wait_for_function("document.querySelector('#position').textContent === '1마디 1박'")
        p.wait_for_function("document.querySelector('#play').textContent === '재생'")
        self.assertEqual(p.locator(".current").count(), 0)

    def test_midi_loop_and_stop(self):
        p = self.page
        p.set_content(render([Event(70, 4)], "반복", "정악", -1))
        p.evaluate("""() => {
            window.messages = [];
            const output = {id:'bus', name:'Test', state:'connected',
                open: async () => {}, clear: () => messages.push('clear'),
                send: (data,time) => messages.push([data,time])};
            Object.defineProperty(navigator, 'requestMIDIAccess', {
                value: async () => ({outputs:new Map([['bus',output]])})
            });
        }""")
        p.click("#connectMidi")
        p.select_option("#port", "bus")
        p.check("#loop")
        p.fill("#tempo", "120")
        p.click("#play")
        p.wait_for_function("messages.length >= 4")
        p.click("#stop")
        messages = p.evaluate("messages")
        self.assertEqual(messages[0][0], [144, 69, 88])
        self.assertEqual(messages[1][0], [128, 69, 0])
        self.assertAlmostEqual(messages[1][1]-messages[0][1], 500, delta=1)
        self.assertEqual(messages[2][0], messages[0][0])
        self.assertEqual(messages[-2:], ["clear", [[128, 69, 0], None]])
