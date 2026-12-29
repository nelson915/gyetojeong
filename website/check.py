"""Exercise the built site under a repository subpath without an application server."""
import base64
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_optical import example as optical_example
from tests.test_scan_symbols import compound, scan
from tests.test_bitmap_pdf import bitmap_score, outline_score
from tests.test_pdf_pixels import chord_picture, piano_picture, shaded_pdf, shaded_photo, score as pixel_score

site = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1] / 'examples'


def camera_photo():
    """Synthetic tilted paper on a desk, lit more strongly from the right."""
    import cv2
    import numpy as np

    score = cv2.imdecode(np.frombuffer(piano_picture('png'), np.uint8), cv2.IMREAD_GRAYSCALE)
    h, w = score.shape
    src = np.float32([[0, 0], [w-1, 0], [w-1, h-1], [0, h-1]])
    dst = np.float32([[92, 32], [w+38, 85], [w+105, h+35], [40, h+100]])
    photo = cv2.warpPerspective(score, cv2.getPerspectiveTransform(src, dst),
                                (w+150, h+140), borderValue=40)
    photo = (photo*np.linspace(.52, 1, photo.shape[1])).astype('uint8')
    return cv2.imencode('.jpg', photo)[1].tobytes()


def sample_pdf(font_name="OpusStd"):
    # Synthetic music glyph positions, no third-party score or font embedded.
    with pymupdf.open() as doc:
        page = doc.new_page(width=360, height=240)
        for y in range(80, 121, 10):
            page.draw_line((20, y), (340, y), width=.5)
        marks = [(28, 110, '&'), (62, 90, '4'), (62, 110, '4')]
        if font_name == "TTE1234AB0t00":
            # Anonymous music font with MacRoman byte CF exposed as Latin-1.
            for y in range(160, 201, 10):
                page.draw_line((20, y), (340, y), width=.5)
            page.draw_line((20, 80), (20, 200))
            for x in (100, 150, 200):
                marks.append((x, 100, 'Ï'))
                page.draw_line((x, 100), (x, 135))
        elif font_name == "TTEABCDEF0t00":
            for x in (100, 150, 200):
                marks.append((x, 100, '\x9c'))
                page.draw_line((x, 100), (x, 135))
        elif font_name == "Maestro":
            # WinAnsi 0x9c is the filled note head (œ) in these music fonts.
            for x in (100, 130, 160):
                marks.append((x, 100, '\x9c'))
                page.draw_line((x, 100), (x, 135))
            page.draw_rect((100, 131, 160, 135), color=None, fill=(0, 0, 0))
            marks.extend([(210, 100, 'Ó'), (226, 100, '.')])
            page.draw_line((327, 80), (327, 120))
            page.draw_line((339, 80), (339, 120))
        else:
            marks.append((158, 120, 'w'))
        if font_name == 'OpaqueSubset':
            # The piano barline crosses both staves in one stroke.
            for y in range(160, 201, 10):
                page.draw_line((20, y), (340, y), width=.5)
            for x in (20, 200, 340):
                page.draw_line((x, 80), (x, 200))
            marks.append((258, 110, 'w'))
        for x, y, c in marks:
            page.insert_text((x, y), c, fontsize=12)
        font = page.get_fonts()[0][0]
        doc.xref_set_key(font, 'BaseFont', '/' + font_name)
        if font_name == 'OpaqueSubset':
            # Only the PDF's ToUnicode map identifies these SMuFL symbols.
            cmap = doc.get_new_xref()
            doc.update_object(cmap, '<<>>')
            doc.update_stream(cmap, b'''begincmap
1 begincodespacerange <00> <FF> endcodespacerange
3 beginbfchar <26> <E050> <34> <E084> <77> <E0A2> endbfchar
endcmap''')
            doc.xref_set_key(font, 'ToUnicode', f'{cmap} 0 R')
        if font_name == "Maestro":
            page.insert_text((127, 151), '3', fontname='tiro', fontsize=10)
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
    # No glyphs or staff lines. The failed file must still open with manual layout.
    assert page.is_visible('#drawStaff')
    page.select_option('#manualMeter', '3/4')
    page.click('#drawStaff')
    page.wait_for_function("!document.querySelector('#drawStaff').disabled")
    editor.locator('#layoutImage').evaluate('img=>img.decode()')
    # Recover from a failed detection, then check paired staves and editable barlines.
    editor.locator('#layoutDetect').click()
    assert '찾지 못했어요' in editor.locator('#guideStep').inner_text()
    editor.locator('#layoutKey').select_option('1')
    sheet = editor.locator('#layoutSheet')
    dims = sheet.bounding_box()

    def mark(x, y):
        sheet.click(position={'x': x*dims['width'], 'y': y*dims['height']})

    mark(.08, .10)
    mark(.02, .10)
    assert editor.locator('#layoutDone').is_disabled()
    mark(.92, .15)
    mark(.5, .12)
    assert '2마디' in editor.locator('#layoutCount').inner_text()
    editor.locator('#layoutUndo').click()
    assert '1마디' in editor.locator('#layoutCount').inner_text()
    mark(.5, .12)
    editor.locator('#layoutNext').click()
    editor.locator('#layoutClef').select_option('-10')
    mark(.08, .22)
    mark(.92, .27)
    editor.locator('#layoutDone').click()
    editor.locator('#noteTools').wait_for()
    assert editor.locator('#measureList option').count() == 3
    assert '3/4' in editor.locator('#measureInfo').inner_text()
    assert '3박' in editor.locator('#eventList .missing').inner_text()
    editor.locator('[data-tool=note]').click()
    area = editor.locator('.writeArea')
    box = area.bounding_box()
    area.click(position={'x': box['width']*.22, 'y': box['height']*8.5/14})
    assert 'F♯4' in editor.locator('.added').first.get_attribute('title')
    assert '2박' in editor.locator('#eventList .missing').inner_text()
    editor.locator('#measureList').select_option('2')
    box = area.bounding_box()
    area.click(position={'x': box['width']*.25, 'y': box['height']*9/14})
    assert 'G2' in editor.locator('.added').first.get_attribute('title')
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='masks.pdf', mimeType='application/pdf',
                                       buffer=bitmap_score()))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert '그림으로 저장된' in state['source']['notice']
    assert [(e['pitch'], e['ticks']) for e in state['events']] == [(None, 4)] + [(66, 4)]*3
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.check('[name=workflow][value=manual]')
    assert page.inner_text('#actionLabel') == '인식 후 편집하기'
    partial = outline_score(False)
    page.set_input_files('#file', dict(name='partial.pdf', mimeType='application/pdf', buffer=partial))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    assert editor.locator('[data-missing]').count() == 1
    assert editor.locator('#workspace').is_visible()
    assert editor.locator('#workflow').input_value() == 'manual'
    assert editor.locator('#staffStrip').is_visible()
    assert editor.locator('#eventList .missing').count() == 1
    # Fill an unread bar from the staff, then undo back to exactly one placeholder.
    def write_at(tool, units, x):
        editor.locator(f'[data-tool={tool}]').click()
        editor.locator('#writeLength').select_option(str(units))
        area = editor.locator('.writeArea')
        size = area.bounding_box()
        area.click(position={'x': size['width']*x, 'y': size['height']*8/14})

    write_at('note', 24, .22)
    assert '3박' in editor.locator('#eventList .missing').inner_text()
    assert editor.locator('#stripPins .added').count() == 1
    write_at('rest', 96, .12)
    assert '남은 3박' in editor.locator('#toolHint').inner_text()
    write_at('rest', 72, .12)
    assert not editor.locator('#eventList .missing').count()
    assert '쉼표' in editor.locator('#eventList button').first.inner_text()
    editor.locator('[data-tool=delete]').click()
    editor.locator('#stripPins .restPin').click()
    assert '3박 부족' in editor.locator('#barDelta').inner_text()
    for _ in range(3):
        editor.locator('#undo').click()
    assert editor.locator('#eventList button').count() == 1
    assert '4박' in editor.locator('#eventList .missing').inner_text()
    editor.locator('#eventList .missing').click()
    assert '5.5박' in editor.locator('#reason').inner_text()
    editor.locator('#pitch').select_option('67')
    editor.locator('#beats').fill('1')
    editor.locator('#apply').click()
    assert editor.locator('span[data-index]').count() == 6
    assert editor.locator('#eventList .checked').count() == 1
    assert editor.locator('#eventList .missing').count() == 1
    editor.locator('#autoView').click()
    assert editor.locator('#workspace').is_hidden()
    assert editor.locator('span[data-index]').count() == 6
    editor.locator('#workflow').select_option('manual')
    assert editor.locator('#eventList .checked').count() == 1
    editor.locator('[data-missing]').click()
    assert editor.locator('#beats').input_value() == '3'
    editor.locator('#cancel').click()
    editor.locator('#undo').click()
    assert editor.locator('span[data-index]').count() == 5
    page.set_viewport_size({'width': 390, 'height': 840})
    editor.locator('[data-missing]').click()
    assert editor.locator('#editor').evaluate('el=>el.scrollWidth<=el.clientWidth')
    assert editor.locator('#zoom').get_attribute('aria-pressed') == 'true'
    editor.locator('#zoom').click()
    assert editor.locator('#zoom').get_attribute('aria-pressed') == 'false'
    editor.locator('#zoom').click()
    img = editor.locator('#original img')
    img.evaluate('img=>img.decode()')
    box = img.bounding_box()
    page.mouse.click(box['x'] + box['width']*.11, box['y'] + box['height']*8/14)
    assert editor.locator('#pitch').input_value() == '67'
    editor.locator('#higher').click()
    assert editor.locator('#pitch').input_value() == '68'
    editor.locator('#durations').get_by_text('1', exact=True).click()
    assert '3박 남음' in editor.locator('#balance').inner_text()
    editor.locator('#continue').click()
    assert '3박' in editor.locator('#barNotes').inner_text()
    editor.locator('#backNote').click()
    assert editor.locator('#beats').input_value() == '4'
    editor.locator('#pitch').select_option('67')
    editor.locator('#beats').fill('1/3')
    editor.locator('#continue').click()
    assert editor.locator('#beats').input_value() == '1/3'
    editor.locator('#rest').click()
    editor.locator('#beats').fill('11/3')
    editor.locator('#apply').click()
    assert not editor.locator('[data-missing]').count()
    with page.expect_download() as saved:
        editor.locator('#save').click()
    restored = browser.new_page()
    restored.set_content(saved.value.path().read_text(encoding='utf-8'))
    state = json.loads(restored.locator('#state').text_content())
    assert len(state['events']) == len(state['source']['points']) == 6
    assert sum(round(e['ticks']*6) for e in state['events'][:2]) == 96
    assert not restored.locator('[data-missing]').count()
    restored.close()
    editor.locator('#suggestions').click()
    editor.locator('#rememberFix').click()
    assert '1개 마디' in editor.locator('#fixStatus').inner_text()
    editor.locator('#closeFix').click()
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.check('[name=workflow][value=auto]')
    page.set_input_files('#file', dict(name='renamed.pdf', mimeType='application/pdf', buffer=partial))
    page.click('#submit')
    editor.locator('#suggestions').click()
    assert '기억한' in editor.locator('#fixWhy').inner_text()
    assert editor.locator('[data-missing]').count() == 1
    editor.locator('#useFix').click()
    assert not editor.locator('[data-missing]').count()
    assert editor.locator('span[data-index]').count() == 6
    editor.locator('#forgetFix').click()
    editor.locator('#closeFix').click()
    editor.locator('#undo').click()
    assert editor.locator('[data-missing]').count() == 1
    assert editor.locator('#suggestions').is_hidden()
    page.set_viewport_size({'width': 1366, 'height': 900})
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    for font in ('OpusStd', 'OpaqueSubset'):
        page.set_input_files('#file', dict(name='note.pdf', mimeType='application/pdf',
                                           buffer=sample_pdf(font)))
        page.click('#submit')
        page.wait_for_function("document.querySelector('#submit').disabled === false")
        assert not page.inner_text('#status'), page.inner_text('#status')
        state = json.loads(editor.locator('#state').text_content())
        expected = [(64, 16)] if font == 'OpusStd' else [(64, 16), (67, 16)]
        assert [(n['pitch'], n['ticks']) for n in state['events']] == expected
        assert state['source']['images']['1-1'].startswith('iVBOR')
        editor.locator('#home').click()
        page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='triplet.pdf', mimeType='application/pdf',
                                       buffer=sample_pdf('Maestro')))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    notes = json.loads(editor.locator('#state').text_content())['events']
    assert [(n['pitch'], round(n['ticks']*6)) for n in notes] == [
        (71, 8), (71, 8), (71, 8), (None, 72)]
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='anonymous.pdf', mimeType='application/pdf',
                                       buffer=sample_pdf('TTE1234AB0t00')))
    assert page.input_value('[name=imageMeter]') == ''
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert state['source']['draft'] and len(state['events']) == 3
    assert '피아노 초안' in editor.locator('#hint').inner_text()
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.select_option('[name=imageMeter]', 'strict')
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert '3박' in page.inner_text('#status'), page.inner_text('#status')
    page.set_input_files('#file', dict(name='piano.pdf', mimeType='application/pdf',
                                       buffer=sample_pdf('TTEABCDEF0t00')))
    page.select_option('[name=imageMeter]', 'draft')
    assert page.is_visible('#draftDetails') and not page.is_visible('#pixelDetails')
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert state['source']['starts'] == [0, 96]
    assert all('리듬 추정' in n['review'] for n in state['events'])
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='scan.pdf', mimeType='application/pdf',
                                       buffer=pixel_score(raster=True)))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert '그림 판독으로 다시' in editor.locator('#hint').inner_text()
    assert '2/4' in state['source']['notice'] and len(state['source']['points']) == 5
    assert state['events'][0]['pitch'] == 65
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.select_option('[name=imageMeter]', '2/4')
    page.select_option('[name=imageKey]', '1')
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert [(n['pitch'], n['ticks']) for n in state['events']] == [
        (66, 4), (69, 4), (67, 4), (66, 2), (64, 2)]
    assert all(n['review'] for n in state['events'])
    assert len(state['source']['points']) == 5
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.set_viewport_size({'width': 390, 'height': 844})
    page.set_input_files('#file', dict(name='pages.pdf', mimeType='application/pdf',
                                       buffer=pixel_score(raster=True, count=2)))
    page.click('#submit')
    page.wait_for_function("!document.querySelector('#submit').disabled")
    assert not page.inner_text('#status'), page.inner_text('#status')
    editor.locator('#workflow').select_option('manual')
    assert editor.locator('#stripPins .notePin').count() == 5
    editor.locator('#stripPins .notePin').first.click()
    assert editor.locator('#pitch').input_value() == '65'
    editor.locator('#cancel').click()
    editor.locator('#pinsOn').uncheck()
    assert editor.locator('.notePin').count() == 0
    editor.locator('#pinsOn').check()
    editor.locator('#togglePage').click()
    assert editor.locator('#pageList option').count() == 2
    state = json.loads(editor.locator("#state").text_content())
    assert editor.locator('#prevPage').is_disabled()
    editor.locator('#nextPage').click()
    assert editor.locator('#nextPage').is_disabled()
    assert '2쪽' in editor.locator('#measureInfo').inner_text()
    editor.locator('#prevMeasure').click()
    assert editor.locator('#pageList').input_value() == '0'
    editor.locator('#nextMeasure').click()
    assert editor.locator('#pageList').input_value() == '1'
    editor.locator('#pageImage').evaluate('img=>img.decode()')
    editor.locator('#zoomIn').click()
    assert editor.locator('#pageScale').inner_text() == '125%'
    for include in (False, True):
        editor.locator('#includePages').set_checked(include)
        with page.expect_download() as saved:
            editor.locator('#save').click()
        html = saved.value.path().read_text()
        assert (state['source']['pages'][0]['jpeg'] in html) == include
        restored = browser.new_page()
        restored.set_content(html)
        assert restored.locator('#togglePage').is_visible() == include
        assert restored.locator('#toBar').input_value() == restored.locator('#toBar').get_attribute('max')
        if include:
            restored.locator('#pageImage').evaluate('img=>img.decode()')
            assert restored.locator('#pageList').input_value() == '1'
            assert restored.locator('#pageScale').inner_text() == '125%'
            pin = restored.locator('#pagePins .notePin.active').first
            assert restored.locator('.notePin').count() == 5
            assert 'F4' in pin.get_attribute('title')
            box = pin.bounding_box()
            x = box['x'] + box['width']/2
            y = box['y'] + box['height']/2
            step = restored.locator('#pageImage').bounding_box()['height'] * 5/220
            restored.mouse.move(x, y)
            restored.mouse.down()
            restored.mouse.move(x, y-step, steps=5)
            restored.mouse.up()
            assert 'G4' in pin.get_attribute('title')
            assert pin.get_attribute('title').split()[-1] in restored.locator('#eventList button').first.inner_text()
            restored.locator('#reset').click()
            assert 'G4' in restored.locator('#eventList button').first.inner_text()
            assert not restored.locator('#editor').is_visible()
            restored.locator('#undo').click()
            assert 'F4' in pin.get_attribute('title')
        restored.close()
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    webp = page.evaluate('''async png => {
        const image = new Image();
        image.src = 'data:image/png;base64,' + png;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.width;
        canvas.height = image.height;
        canvas.getContext('2d').drawImage(image, 0, 0);
        return canvas.toDataURL('image/webp', .95).split(',')[1];
    }''', base64.b64encode(piano_picture('png')).decode())
    for suffix in ('jpg', 'jpeg', 'png', 'webp'):
        mime = 'image/jpeg' if suffix in ('jpg', 'jpeg') else 'image/'+suffix
        picture = base64.b64decode(webp) if suffix == 'webp' else piano_picture(suffix)
        page.set_input_files('#file', dict(name='piano.'+suffix, mimeType=mime,
                                           buffer=picture))
        assert page.is_visible('#pixelDetails') and page.is_disabled('[name=mode]')
        assert page.input_value('[name=imageMeter]') == 'auto'
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        if suffix != 'webp':
            page.select_option('[name=imageMeter]', '2/4')
        page.click('#submit')
        page.wait_for_function("document.querySelector('#submit').disabled === false")
        assert not page.inner_text('#status'), page.inner_text('#status')
        state = json.loads(editor.locator('#state').text_content())
        assert [(n['pitch'], n['ticks']) for n in state['events']] == [(67, 4)]*4
        editor.locator('span[data-index]').first.click()
        assert editor.locator('#original img').evaluate('(img)=>img.naturalWidth') > 0
        editor.locator('#cancel').click()
        editor.locator('#workflow').select_option('manual')
        editor.locator('#togglePage').click()
        editor.locator('#pageImage').evaluate('img=>img.decode()')
        assert editor.locator('#nextPage').is_disabled()
        assert editor.locator('body').evaluate('el=>el.scrollWidth<=innerWidth')
        page.go_back()
        page.wait_for_selector('iframe', state='detached')
    # A full sheet on a dark surface is rectified before reading. Source
    # positions must refer to the flattened page, not the camera frame.
    camera = camera_photo()
    page.set_input_files('#file', dict(name='desk.jpg', mimeType='image/jpeg', buffer=camera))
    assert page.input_value('[name=photoCorrection]') == 'auto'
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.click('#submit')
    page.wait_for_function("!document.querySelector('#submit').disabled")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert '원근과 밝기' in state['source']['notice']
    assert state['meter'] == '2/4'
    assert [(n['pitch'], n['ticks']) for n in state['events']] == [(67, 4)]*4
    anchor = state['source']['pages'][0]['anchors']['1']
    assert abs(anchor[0]-20/360) < .01 and abs(anchor[1]-80/260) < .01
    page.go_back()
    page.wait_for_selector('iframe', state='detached')
    page.check('[name=workflow][value=manual]')
    page.set_input_files('#file', dict(name='desk.jpg', mimeType='image/jpeg', buffer=camera))
    page.select_option('[name=photoCorrection]', 'off')
    page.click('#drawStaff')
    page.wait_for_function("!document.querySelector('#drawStaff').disabled")
    image = editor.locator('#layoutImage')
    image.evaluate('img=>img.decode()')
    assert abs(image.evaluate('img=>img.naturalWidth/img.naturalHeight') - 1230/920) < .002
    page.go_back()
    page.wait_for_selector('iframe', state='detached')
    # Direct entry also works on a photo, before attempting recognition.
    page.check('[name=workflow][value=manual]')
    page.set_input_files('#file', dict(name='direct.png', mimeType='image/png',
                                       buffer=piano_picture('png')))
    page.select_option('#manualMeter', '2/4')
    page.click('#findStaff')
    page.wait_for_function("!document.querySelector('#findStaff').disabled")
    editor.locator('#layoutDone:enabled').wait_for()
    assert '1단 · 2마디' == editor.locator('#layoutCount').inner_text()
    editor.locator('#layoutGroup').select_option('all')
    editor.locator('#layoutDetect').click()
    assert '2단 · 4마디' == editor.locator('#layoutCount').inner_text()
    editor.locator('#layoutUndo').click()
    assert editor.locator('#layoutGroup').input_value() == 'upper'
    grip = editor.locator('.grip:not(.corner)').first
    box = grip.bounding_box()
    x, y = box['x']+box['width']/2, box['y']+box['height']/2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x+20, y, steps=5)
    page.mouse.up()
    assert abs(grip.bounding_box()['x'] - box['x'] - 20) < 2
    grip.click()
    assert editor.locator('#layoutCount').inner_text() == '1단 · 1마디'
    editor.locator('#layoutUndo').click()
    editor.locator('#layoutUndo').click()
    assert abs(grip.bounding_box()['x'] - box['x']) < 2
    editor.locator('#layoutDelete').click()
    assert editor.locator('#layoutDone').is_disabled()
    editor.locator('#layoutUndo').click()
    editor.locator('#layoutDone').click()
    assert editor.locator('#measureList option').count() == 2
    # Only replace selected bars. A second scan must leave filled bars unchecked.
    editor.locator('#readBar').click()
    editor.locator('#regionApply:enabled').wait_for(timeout=15000)
    assert editor.locator('#regionRows input:checked').count() == 1
    editor.locator('#regionClose').click()
    assert editor.locator('#eventList .missing').count() == 1
    editor.locator('#readStaff').click()
    editor.locator('#regionApply:enabled').wait_for(timeout=15000)
    assert editor.locator('#regionRows input:checked').count() == 2
    editor.locator('#regionRows input').last.uncheck()
    editor.locator('#regionApply').click()
    assert editor.locator('#eventList button').count() == 2
    editor.locator('#readStaff').click()
    editor.locator('#regionApply:enabled').wait_for(timeout=15000)
    assert not editor.locator('#regionRows input').first.is_checked()
    editor.locator('#regionRows input').first.check()
    editor.locator('#regionApply').click()
    editor.locator('#nextMeasure').click()
    assert editor.locator('#eventList button').count() == 2
    editor.locator('#undo').click()
    assert editor.locator('#eventList button').count() == 2
    editor.locator('#nextMeasure').click()
    assert editor.locator('#eventList .missing').count() == 1
    editor.locator('#undo').click()
    assert editor.locator('#eventList .missing').count() == 1
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.click('#drawStaff')
    page.wait_for_function("!document.querySelector('#drawStaff').disabled")
    editor.locator('#layoutImage').evaluate('img=>img.decode()')
    dims = sheet.bounding_box()
    mark(20/360, 60/260)
    mark(340/360, 100/260)
    editor.locator('#layoutDone').click()
    assert '미입력' in editor.locator('#eventList .missing').inner_text()
    editor.locator('#home').click()
    page.wait_for_selector('iframe', state='detached')
    page.check('[name=workflow][value=auto]')
    page.set_input_files('#file', dict(name='voices.png', mimeType='image/png',
                                       buffer=piano_picture('png', accompaniment=True)))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert state['meter'] == '2/4'
    assert [(n['pitch'], n['ticks']) for n in state['events']] == [(67, 4)]*4
    assert '위 성부' in state['events'][0]['review']
    page.go_back()
    page.wait_for_selector('iframe', state='detached')
    # Exercise the actual shipped network in Pyodide. A 6/8 bar has the
    # same written duration as 3/4. Only the printed digits distinguish it.
    page.set_input_files('#file', dict(name='neural.png', mimeType='image/png',
                                       buffer=optical_example().tobytes('png')))
    assert page.input_value('[name=imageKey]') == 'auto'
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert state['meter'] == '6/8', state['meter']
    assert 'AI' in state['source']['notice'], state['source']['notice']
    assert [e['pitch'] for e in state['events']] == [66, 69, 72, 74, None, 66, 69]
    page.go_back()
    page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='compound.png', mimeType='image/png',
                                       buffer=scan('6/8', compound, png=True)))
    page.select_option('[name=imageMeter]', '6/8')
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert state['meter'] == '6/8'
    assert [e['pitch'] for e in state['events']] == [69, None, None], state['events']
    assert abs(sum(e['ticks'] for e in state['events']) - 16) < .001
    page.go_back()
    page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='chords.png', mimeType='image/png',
                                       buffer=chord_picture('png')))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert not page.inner_text('#status'), page.inner_text('#status')
    state = json.loads(editor.locator('#state').text_content())
    assert [(n['pitch'], n['ticks']) for n in state['events']] == [
        (74, 4), (71, 4), (76, 4), (72, 4), (79, 8), (76, 8)]
    page.go_back()
    page.wait_for_selector('iframe', state='detached')
    for name, mime, picture in [('shaded.pdf', 'application/pdf', shaded_pdf()),
                                ('photo.png', 'image/png', shaded_photo(3).tobytes())]:
        page.set_input_files('#file', dict(name=name, mimeType=mime, buffer=picture))
        page.click('#submit')
        page.wait_for_function("document.querySelector('#submit').disabled === false")
        assert not page.inner_text('#status'), page.inner_text('#status')
        state = json.loads(editor.locator('#state').text_content())
        assert '자동 보정' in state['source']['notice']
        assert [(n['pitch'], n['ticks']) for n in state['events']] == [(67, 4)]*4
        editor.locator('span[data-index]').first.click()
        assert editor.locator('#original img').evaluate('(img)=>img.naturalWidth') > 0
        editor.locator('#cancel').click()
        editor.locator('#workflow').select_option('manual')
        editor.locator('#togglePage').click()
        editor.locator('#pageImage').evaluate('img=>img.decode()')
        assert editor.locator('#nextPage').is_disabled()
        assert editor.locator('body').evaluate('el=>el.scrollWidth<=innerWidth')
        page.go_back()
        page.wait_for_selector('iframe', state='detached')
    page.set_input_files('#file', dict(name='invalid.png', mimeType='image/png', buffer=b'bad'))
    page.click('#submit')
    page.wait_for_function("document.querySelector('#submit').disabled === false")
    assert 'PNG' in page.inner_text('#status')
    page.set_input_files('#file', examples / '두손.musicxml')
    assert page.is_enabled('[name=mode]')
    assert not errors, errors
    browser.close()
    server.shutdown()
