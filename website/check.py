"""Exercise the built site under a repository subpath without an application server."""
import json
import shutil
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

import pymupdf
from playwright.sync_api import sync_playwright

site = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1] / 'examples'


def sample_pdf():
    # Synthetic Opus glyph positions, no third-party score or font embedded.
    with pymupdf.open() as doc:
        page = doc.new_page(width=360, height=240)
        for y in range(80, 121, 10):
            page.draw_line((20, y), (340, y), width=.5)
        for x, y, c in [(28, 110, '&'), (62, 90, '4'), (62, 110, '4'), (158, 120, 'w')]:
            page.insert_text((x, y), c, fontsize=12)
        font = page.get_fonts()[0][0]
        doc.xref_set_key(font, 'BaseFont', '/OpusStd')
        return doc.tobytes()


class Static(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        if not path.startswith('/gyetojeong/'):
            return str(site / 'missing')
        return super().translate_path(path.removeprefix('/gyetojeong'))


handler = partial(Static, directory=str(site))
with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as driver:
    Thread(target=server.serve_forever, daemon=True).start()
    browser = driver.chromium.launch(executable_path=shutil.which('chromium'))
    page = browser.new_page(viewport={'width': 390, 'height': 844})
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.set_default_timeout(60000)
    page.goto(f'http://127.0.0.1:{server.server_port}/gyetojeong/')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.click('#demo')
    editor = page.frame_locator('iframe')
    editor.locator('article').first.wait_for()
    assert editor.locator('span[data-index]').count() == 3
    with page.expect_download() as download:
        editor.locator('#hwpx').click()
    with ZipFile(download.value.path()) as archive:
        assert 'Contents/section0.xml' in archive.namelist()
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.set_viewport_size({'width': 1366, 'height': 900})
    for name in ('산들바람.xlsx', '물결.musicxml'):
        page.set_input_files('#file', examples / name)
        page.check('[value=산조]')
        page.fill('#shift', '3')
        page.click('#submit')
        editor.locator('article').first.wait_for()
        assert editor.locator('#flute').input_value() == '산조'
        assert editor.locator('output').inner_text() == '+3 반음'
        editor.locator('#home').click()
        page.wait_for_selector('iframe', state='detached')
    with pymupdf.open() as empty:
        empty.new_page()
        page.set_input_files('#file', dict(name='blank.pdf', mimeType='application/pdf',
                                           buffer=empty.tobytes()))
    assert page.is_disabled('[name=mode]')
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert '오선' in page.inner_text('#status'), page.inner_text('#status')
    page.set_input_files('#file', dict(name='note.pdf', mimeType='application/pdf',
                                       buffer=sample_pdf()))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert [(n['pitch'], n['ticks']) for n in state['events']] == [(64, 16)]
    assert state['source']['images']['1-1'].startswith('iVBOR')
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', examples / '두손.musicxml')
    assert page.is_enabled('[name=mode]')
    assert not errors, errors
    browser.close()
    server.shutdown()
