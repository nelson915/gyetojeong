import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from gyetojeong_file.gyetojeong import Event, render


class EditorTests(unittest.TestCase):
    def test_fingering_and_recommendations(self):
        with sync_playwright() as driver:
            chrome = shutil.which("chromium") or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest("Chromium이 필요합니다.")
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(4000)
            page.set_content(render([Event(58, 2), Event(None, 4)], "임종", "정악", 0))
            page.click("#analysis > summary")
            first = 'span[data-index="0"]'
            page.click(first)
            self.assertIn("●●●●●●", page.inner_text("#fingers"))
            page.select_option("#pitch", "59")
            self.assertIn("반공", page.inner_text("#fingers"))
            page.click("#cancel")
            page.select_option("#flute", "산조")
            self.assertIn("음역 밖 1회", page.inner_text("#analysis > summary"))
            page.click("#analysis details:first-of-type summary")
            self.assertIn("부담 감소", page.inner_text("#analysis details:first-of-type"))
            page.click('[data-shift="3"]')
            self.assertEqual(page.inner_text(first), "㑣")
            self.assertIn("음역 밖 0회", page.inner_text("#analysis > summary"))
            page.click(first)
            page.select_option("#pitch", "")
            page.click("button[type=submit]")
            self.assertEqual(page.locator("[data-shift]").count(), 0)
            page.click("#undo")
            self.assertIn("추천 +3", page.inner_text("#analysis > summary"))
            browser.close()

    def test_jeongak_chart_and_alternatives(self):
        # Read the supplied chart bottom to top, including half holes.
        expected = """
            ●●●●●● ●●●●●◐ ●●●●●○ ●●●●○● ●●●●○○ ●●●○○○
            ●●◐○○○ ●●○○○● ●○●○○● ●○○○○● ○●●○○● ○○○○○○
            ○●●●●● ●●●●●◐ ●●●●●○ ●●●●○● ●●●●○○ ●●●○○○
            ●●◐○○○ ●●○○○○ ●○●○○○ ●○○○○● ○○○○○● ○●●○○○
            ○●●●○● ●●●○○● ●●○○○● ●○○○○● ●○○●●● ○○○●●●
        """.split()
        with sync_playwright() as driver:
            chrome = shutil.which("chromium") or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest("Chromium이 필요합니다.")
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={'width': 390, 'height': 844})
            page.set_default_timeout(5000)
            notes = [Event(n, 4) for n in range(58, 88)]
            page.set_content(render(notes, '정악 안공표', '정악', 0))
            titles = page.locator('span[data-note]').evaluate_all('els=>els.map(el=>el.title)')
            self.assertEqual(len(titles), 30)
            for i, (title, pattern) in enumerate(zip(titles, expected)):
                register = ['저취', '평취', '역취'][i//12]
                self.assertTrue(title.startswith(f'{register} · 기본 {pattern}'), title)
                self.assertNotIn('운지 미확인', title)
            self.assertIn('반공 확인 4회', page.inner_text('#analysis summary'))
            page.click('span[data-index="18"]')
            self.assertIn('제3공 반공', page.inner_text('#fingers'))
            rows = page.locator('.fingeringRow b')
            for offset, patterns in [
                (1, ['●●●●●◐']), (3, ['●●●●○●', '●●●●○○']),
                (7, ['●●○○○●', '●●○○○○']), (19, ['●●○○○○']),
                (24, ['○●●●○●', '●●●○○○', '●●●○○●', '○●●●○○']),
                (27, ['●○○○○●', '●○○○●●', '●○○○○○'])
            ]:
                page.select_option('#pitch', str(58+offset))
                self.assertEqual(rows.all_text_contents(), patterns)
            page.select_option('#pitch', '84')
            self.assertIn('제2공 반공', page.inner_text('#fingers'))
            self.assertNotIn('반공 확인', page.inner_text('#fingers'))
            page.select_option('#pitch', '88')
            self.assertIn('운지 미확인', page.inner_text('#fingers'))
            page.click('#cancel')
            page.click('[data-step="1"]')
            page.click('span[data-index="0"]')
            self.assertIn('제6공 반공', page.inner_text('#fingers'))
            page.click('#cancel')
            page.select_option('#flute', '산조')
            page.click('span[data-index="7"]')
            self.assertEqual(rows.all_text_contents(), ['●●●○○○'])
            browser.close()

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

    def test_note_arrows_apply_only_changes_and_validate(self):
        with sync_playwright() as driver:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={'width': 360, 'height': 780}, has_touch=True)
            page.set_default_timeout(5000)
            notes = [Event(65, 8, measure='1', review='검토'), Event(None, 8, measure='1'),
                     Event(70, 4, measure='2', review='검토')]
            page.set_content(render(notes, '이동', '정악', 0))
            page.tap('span[data-index="0"]')
            self.assertTrue(page.is_disabled('#prevNote'))
            page.tap('#nextNote')
            self.assertEqual(page.input_value('#pitch'), '')
            page.tap('#prevNote')
            self.assertTrue(page.is_disabled('#undo'))
            self.assertEqual(page.locator('[data-check]').count(), 2)
            page.select_option('#pitch', '67')
            page.fill('#beats', 'x')
            page.tap('#nextNote')
            self.assertEqual(page.input_value('#beats'), 'x')
            page.fill('#beats', '2')
            page.tap('#nextNote')
            page.tap('#nextNote')
            self.assertIn('2마디', page.inner_text('#location'))
            self.assertTrue(page.is_disabled('#nextNote'))
            page.fill('#lyric', '달')
            page.tap('#prevNote')
            page.tap('#prevNote')
            self.assertEqual(page.input_value('#pitch'), '67')
            page.select_option('#pitch', '60')
            page.tap('#cancel')
            self.assertEqual(page.locator('[data-check]').count(), 0)
            page.tap('#undo')
            self.assertEqual(page.locator('[data-check]').count(), 1)
            page.tap('#undo')
            self.assertEqual(page.locator('[data-check]').count(), 2)
            self.assertTrue(page.is_disabled('#undo'))
            browser.close()

    def test_review_and_listen(self):
        with sync_playwright() as driver:
            chrome = shutil.which("chromium") or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest("Chromium이 필요합니다.")
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            notes = [Event(65,4), Event(80,4), Event(66,4), Event(68,4,review="붙임줄 확인")]
            page.set_content(render(notes, "검토", "정악", 0))
            self.assertEqual(page.locator("[data-check]").count(), 2)
            page.click("#reviewNext")
            self.assertIn("옥타브", page.inner_text("#reason"))
            page.select_option("#pitch", "68")
            page.click("#listen")
            page.wait_for_function("document.querySelector('#listen').textContent === '정지'")
            page.click("#listen")
            page.click("#edit button[type=submit]")
            self.assertEqual(page.locator("[data-check]").count(), 1)
            page.click("#reviewNext")
            self.assertIn("붙임줄", page.inner_text("#reason"))
            page.click("#cancel")
            page.click("#undo")
            self.assertEqual(page.locator("[data-check]").count(), 2)
            self.assertEqual(errors, [])
            browser.close()

    def test_repeated_phrase_corrections_need_confirmation(self):
        with sync_playwright() as driver:
            chrome = shutil.which("chromium") or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest("Chromium이 필요합니다.")
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(5000)
            notes = [Event(p, 4, lyric=str(m), measure=str(m))
                     for m in range(1, 5) for p in (65, 67, 69, 70)]
            notes[-1] = Event(71, 4, measure="4")
            source = dict(images={"1-1": ""}, points=[["1-1", 5*i] for i in range(16)])
            page.set_content(render(notes, "반복", "산조", 3, source=source))

            def change(index, pitch):
                page.click(f'span[data-index="{index}"]')
                page.select_option('#pitch', str(pitch))
                page.click('#apply')

            change(0, 66)
            self.assertIn('2개', page.inner_text('#suggestions'))
            page.click('#suggestions')
            self.assertIn('2마디', page.inner_text('#fixTitle'))
            page.click('#nextFix')
            self.assertIn('3마디', page.inner_text('#fixTitle'))
            third = page.locator('span[data-index="8"]')
            self.assertEqual(third.get_attribute('data-note'), '65')
            page.click('#useFix')
            page.click('#closeFix')
            self.assertEqual(third.get_attribute('data-note'), '66')
            self.assertEqual(page.locator('i[data-index="8"]').inner_text(), '3')
            page.click('#undo')
            self.assertEqual(third.get_attribute('data-note'), '65')
            change(4, 68)
            self.assertTrue(page.is_hidden('#suggestions'))
            page.click('#undo')
            self.assertIn('2개', page.inner_text('#suggestions'))
            browser.close()

    def test_sounding_keyboard_and_measure_crop(self):
        from gyetojeong_file.web import preview
        from tests.test_pdf_pixels import score

        with sync_playwright() as driver, tempfile.TemporaryDirectory() as temp:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={'width': 390, 'height': 844}, has_touch=True)
            page.set_default_timeout(5000)
            path = Path(temp) / 'score.pdf'
            path.write_bytes(score(raster=True))
            page.set_content(preview(path, dict(pdfDraft='auto', shift=3)).decode())
            page.evaluate("""() => {
                const start = OscillatorNode.prototype.start;
                OscillatorNode.prototype.start = function(...args) {
                    window.heard = this.frequency.value;
                    return start.apply(this,args);
                };
            }""")
            page.select_option('#workflow', 'manual')
            first = page.locator('#eventList button').first
            first.tap()
            img = page.locator('#original img')
            img.evaluate('i=>i.decode()')
            self.assertTrue(page.locator('#editor').evaluate('e=>e.scrollWidth<=e.clientWidth'))
            self.assertGreater(img.bounding_box()['width'], page.locator('#original').bounding_box()['width']*1.8)
            page.tap('#zoom')
            self.assertLessEqual(img.bounding_box()['width'], page.locator('#original').bounding_box()['width'])
            self.assertEqual(page.inner_text('#piano [aria-pressed=true]'), 'A♭4')
            page.locator('#piano').get_by_text('A4', exact=True).tap()
            page.wait_for_function('window.heard===440')
            self.assertEqual(page.input_value('#pitch'), '66')
            page.tap('#octaveUp')
            page.locator('#piano').get_by_text('C♯5', exact=True).tap()
            self.assertEqual(page.input_value('#pitch'), '70')
            page.tap('#cancel')
            first.tap()
            self.assertEqual(page.input_value('#pitch'), '65')
            self.assertEqual(page.get_attribute('#zoom', 'aria-pressed'), 'true')
            page.tap('#rest')
            self.assertTrue(page.is_disabled('#lyric'))
            page.locator('#piano').get_by_text('A4', exact=True).tap()
            page.tap('#apply')
            first.tap()
            self.assertEqual(page.input_value('#pitch'), '66')
            page.tap('#cancel')
            page.tap('#undo')
            first.tap()
            self.assertEqual(page.input_value('#pitch'), '65')
            browser.close()

    def test_relocate_cropped_measure_and_undo(self):
        from gyetojeong_file.web import preview
        from tests.test_pdf_pixels import score

        with sync_playwright() as driver, tempfile.TemporaryDirectory() as temp:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={'width': 390, 'height': 844}, has_touch=True)
            page.set_default_timeout(5000)
            path = Path(temp) / 'score.pdf'
            path.write_bytes(score(raster=True))
            page.set_content(preview(path, dict(pdfDraft='auto')).decode())
            page.select_option('#workflow', 'manual')
            page.tap('#togglePage')
            page.locator('#pageImage').evaluate('img=>img.decode()')
            before = page.inner_text('#eventList')
            page.tap('#placeBar')
            area = page.locator('.placeArea')
            box = area.bounding_box()
            for x, y in [(5, 80), (130, 120)]:
                area.tap(position={'x': box['width']*x/360, 'y': box['height']*y/220})
            self.assertIn('직접 지정', page.inner_text('#measureInfo'))
            self.assertEqual(page.inner_text('#eventList'), before)
            self.assertEqual(page.get_attribute('[data-tool=note]', 'aria-pressed'), 'true')
            page.locator('#pagePins .writeArea').tap(position={'x': box['width']*12/360, 'y': box['height']*95/220})
            self.assertEqual(page.locator('#eventList button').count(), 3)
            page.tap('#undo')
            page.tap('#undo')
            self.assertIn('1쪽 1단', page.inner_text('#measureInfo'))
            self.assertEqual(page.inner_text('#eventList'), before)
            browser.close()

    def test_staff_entry_and_playback_range(self):
        from gyetojeong_file.web import preview
        from tests.test_pdf_pixels import score

        with sync_playwright() as driver, tempfile.TemporaryDirectory() as temp:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={'width': 390, 'height': 844}, has_touch=True)
            page.set_default_timeout(5000)
            path = Path(temp) / 'score.pdf'
            path.write_bytes(score(raster=True))
            page.set_content(preview(path, dict(pdfDraft='auto')).decode())
            page.select_option('#workflow', 'manual')

            def second_bar():
                page.fill('#fromBar', '2')
                page.fill('#toBar', '2')
                with page.expect_download() as download:
                    page.click('#midi')
                return download.value.path().read_bytes()

            before = second_bar()
            page.tap('[data-tool=note]')
            page.select_option('#writeLength', '12')
            area = page.locator('.writeArea')
            size = area.bounding_box()
            area.tap(position={'x': size['width']*.22, 'y': size['height']*8/14})
            self.assertEqual(page.locator('#eventList button').count(), 3)
            self.assertIn('0.5박 많음', page.inner_text('#barDelta'))
            self.assertEqual(second_bar(), before)
            with page.expect_download() as saved:
                page.click('#save')
            other = browser.new_page()
            other.set_content(saved.value.path().read_text())
            self.assertEqual(other.locator('.notePin.added').count(), 1)
            self.assertEqual(other.get_attribute('[data-tool=select]', 'aria-pressed'), 'true')
            other.click('[data-tool=delete]')
            other.click('.notePin.added')
            self.assertEqual(other.locator('#eventList button').count(), 2)
            self.assertFalse(other.locator('#barDelta').count())
            other.click('#undo')
            self.assertEqual(other.locator('.notePin.added').count(), 1)
            page.click('#undo')
            page.tap('[data-tool=delete]')
            page.locator('#eventList button').first.tap()
            page.tap('[data-tool=delete]')
            page.locator('#eventList button').first.tap()
            self.assertIn('쉼표', page.inner_text('#eventList'))
            self.assertEqual(page.locator('#measureList option').count(), 2)
            browser.close()

    def test_manual_image_pickup_and_reopen(self):
        from gyetojeong_file.web import preview
        from tests.test_pdf_pixels import piano_picture

        with sync_playwright() as driver, tempfile.TemporaryDirectory() as temp:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={'width': 390, 'height': 844}, has_touch=True)
            page.set_default_timeout(5000)
            path = Path(temp) / 'piano.png'
            path.write_bytes(piano_picture('png'))
            page.set_content(preview(path, dict(manualMeter='4/4')).decode())
            page.locator('#layoutImage').evaluate('img=>img.decode()')
            self.assertTrue(page.locator('#layout').evaluate('e=>e.scrollWidth<=e.clientWidth'))
            page.select_option('#layoutPickup', '2')
            sheet = page.locator('#layoutSheet')
            size = sheet.bounding_box()
            for x, y in [(20, 60), (340, 100), (165, 80)]:
                sheet.tap(position={'x': x*size['width']/360, 'y': y*size['height']/260})
            page.tap('#layoutDone')
            self.assertIn('2박', page.inner_text('#measureInfo'))
            self.assertIn('미입력', page.inner_text('#eventList'))
            page.tap('[data-tool=note]')
            area = page.locator('.writeArea')
            box = area.bounding_box()
            area.tap(position={'x': box['width']*.2, 'y': box['height']*8/14})
            self.assertIn('1박', page.inner_text('#eventList .missing'))
            with page.expect_download() as saved:
                page.click('#save')
            html = saved.value.path().read_text()
            self.assertNotIn('id="layoutRoot"', html)
            other = browser.new_page()
            other.set_content(html)
            self.assertEqual(other.locator('#measureList option').count(), 2)
            self.assertTrue(other.is_hidden('#togglePage'))
            self.assertEqual(other.locator('.notePin.added').count(), 1)
            other.click('#nextMeasure')
            self.assertIn('4박', other.inner_text('#measureInfo'))
            browser.close()

    def test_layout_split_line_and_time_digit_on_piano(self):
        with sync_playwright() as driver:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            script = Path(__file__).parents[1]/'gyetojeong_file'/'detect-layout.js'
            page.add_script_tag(content=script.read_text(encoding='utf8'))
            rows = page.evaluate("""async () => {
                const c = document.createElement('canvas');
                c.width=500; c.height=260;
                const ctx=c.getContext('2d');
                ctx.fillStyle='white'; ctx.fillRect(0,0,500,260);
                ctx.fillStyle='black';
                for(const y of [50,59,61,70,80,90,160,170,180,190,200])
                    ctx.fillRect(20,y,460,1);
                for(const x of [20,230,479]) ctx.fillRect(x,50,1,151);
                ctx.fillRect(75,50,1,41);
                const img=new Image();
                img.src=c.toDataURL();
                await img.decode();
                return detectLayout(img,true);
            }""")
            self.assertEqual(len(rows), 1)
            self.assertAlmostEqual(rows[0]['top'], 50/260)
            self.assertEqual(len(rows[0]['cuts']), 1)
            self.assertAlmostEqual(rows[0]['cuts'][0], 230/500)
            browser.close()

    def test_detect_layout_across_pages_and_keep_edits(self):
        from gyetojeong_file.web import preview
        from tests.test_pdf_pixels import score

        with sync_playwright() as driver, tempfile.TemporaryDirectory() as temp:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(5000)
            path = Path(temp) / 'stems.pdf'
            path.write_bytes(score(raster=True, count=2))
            page.set_content(preview(path, dict(manualMeter='2/4', detectLayout='1')).decode())
            page.wait_for_selector('#layoutDone:enabled')
            # The long note stems reach both edges of the staff, just like barlines.
            self.assertEqual(page.inner_text('#layoutCount'), '1단 · 2마디')
            corner = page.locator('.corner').first
            box = corner.bounding_box()
            x, y = box['x'] + box['width']/2, box['y'] + box['height']/2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 9, y + 4, steps=4)
            page.mouse.up()
            self.assertAlmostEqual(corner.bounding_box()['x'], box['x']+9, delta=1)
            page.click('#layoutUndo')
            self.assertAlmostEqual(corner.bounding_box()['x'], box['x'], delta=1)
            page.click('.grip:not(.corner)')
            page.select_option('#layoutPage', '1')
            page.wait_for_selector('#layoutDone:enabled')
            self.assertEqual(page.inner_text('#layoutCount'), '2단 · 3마디')
            page.select_option('#layoutKey', '-2')
            page.click('#layoutApplyKey')
            page.select_option('#layoutPage', '0')
            page.wait_for_selector('#layoutDone:enabled')
            self.assertEqual(page.inner_text('#layoutCount'), '2단 · 3마디')
            page.click('#layoutDone')
            page.wait_for_selector('#noteTools')
            data = page.locator('#state').evaluate('e=>JSON.parse(e.textContent).source.staves')
            self.assertEqual([s['key'] for s in data.values()], [-2, -2])
            self.assertEqual([len(s['bars']) for s in data.values()], [1, 2])
            browser.close()

    def test_manual_display_uses_pdf_measure_meter(self):
        from gyetojeong_file.pdf_score import source_points

        system = dict(page=1, system=1, staff=dict(top=50), key=0, meter='4/4',
                      measures=[dict(number=i, left=i*100, right=i*100+100, meter=m)
                                for i, m in enumerate(['4/4', '3/4', '4/4'], 1)])
        source = source_points({}, {'1-1': (0, 400, 10)},
                               [(1, 1, x) for x in (120, 220, 320)], [system])
        notes = [Event(65, ticks, measure=str(i)) for i, ticks in enumerate([16, 12, 16], 1)]
        with sync_playwright() as driver:
            chrome = shutil.which('chromium') or driver.chromium.executable_path
            if not Path(chrome).exists():
                self.skipTest('Chromium이 필요합니다.')
            browser = driver.chromium.launch(executable_path=chrome)
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.set_content(render(notes, '변박', '정악', 0, source=source))
            page.select_option('#workflow', 'manual')
            for i, meter in enumerate(['4/4', '3/4', '4/4']):
                page.select_option('#measureList', index=i)
                self.assertIn(meter+'박자', page.inner_text('#measureInfo'))
            browser.close()
