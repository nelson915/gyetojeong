import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from gyetojeong_file.pdf_pixels import crossing_melody, extract_file, read_page, read_region
from gyetojeong_file.pdf_score import page_previews
from gyetojeong_file.web import preview


def score(raster=False, count=1):
    """No embedded text. The last stem has the same extent as a barline."""
    with pymupdf.open() as doc:
        for _ in range(count):
            page = doc.new_page(width=360, height=220)
            for y in range(80, 121, 10):
                page.draw_line((20, y), (340, y), width=.8)
            for x in (165, 340):
                page.draw_line((x, 80), (x, 120))
            for x, y, end in [(70, 115, 80), (120, 105, 70), (200, 110, 75),
                              (250, 115, 80), (300, 120, 80)]:
                page.draw_oval((x-12, y-5, x, y+5), fill=(0, 0, 0), width=.5)
                page.draw_line((x, y), (x, end))
            page.draw_rect((250, 80, 300, 85), color=None, fill=(0, 0, 0))
        if not raster:
            return doc.tobytes()
        with pymupdf.open() as scan:
            for page in doc:
                pix = page.get_pixmap(matrix=pymupdf.Matrix(3, 3))
                scan.new_page(width=360, height=220).insert_image(page.rect, stream=pix.tobytes())
            return scan.tobytes(deflate=True)


def piano_picture(extension, connected=True, accompaniment=False):
    """Raster-only piano pair. The left hand should never enter the melody."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=360, height=260)
        for top in (60, 170):
            for y in range(top, top+41, 10):
                page.draw_line((20, y), (340, y), width=.8)
        for x in (20, 180, 340):
            page.draw_line((x, 60), (x, 210 if connected else 100))
        for x in (80, 135, 220, 285):
            page.draw_oval((x-12, 85, x, 95), fill=(0, 0, 0), width=.5)
            page.draw_line((x, 90), (x, 55))
        if accompaniment:
            # A down-stem accompaniment between two up-stem melody notes.
            page.draw_oval((95, 100, 107, 110), fill=(0, 0, 0), width=.5)
            page.draw_line((95, 105), (95, 140))
        page.draw_oval((85, 185, 100, 195), width=2)
        return page.get_pixmap(matrix=pymupdf.Matrix(3, 3)).tobytes(extension)


def chord_picture(extension):
    """One shared stem per beat or half note, including wide intervals."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=480, height=250)
        for top in (60, 160):
            for y in range(top, top+33, 8):
                page.draw_line((20, y), (460, y), width=1)
        for x in (20, 250, 460):
            page.draw_line((x, 60), (x, 192))
        for x, heads, tip in [(80, [68, 104], 48), (125, [76, 104], 56),
                              (170, [64, 92], 44), (215, [72, 92], 52),
                              (300, [56, 64, 72], 100), (400, [64, 76, 92], 44)]:
            up = tip < heads[0]
            cx = x-5 if up else x+5
            for y in heads:
                page.draw_oval((cx-5, y-4, cx+5, y+4),
                               fill=(0, 0, 0) if x < 250 else None, width=.5 if x < 250 else 1.5)
            page.draw_line((x, heads[-1] if up else heads[0]), (x, tip))
        return page.get_pixmap(matrix=pymupdf.Matrix(3, 3)).tobytes(extension)


def shaded_photo(angle):
    with pymupdf.open() as doc:
        page = doc.new_page(width=360, height=260)
        page.insert_image(page.rect, stream=piano_picture('png'))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(3, 3).prerotate(angle),
                              colorspace=pymupdf.csGRAY)
    # A paper shadow from left to right and faded ink.
    data = bytearray(pix.samples)
    for x in range(pix.width):
        paper = 145 + 100*x//pix.width
        levels = bytes(paper - (255-v)*70//255 for v in range(256))
        data[x::pix.width] = data[x::pix.width].translate(levels)
    for i in range(0, len(data), 151):
        data[i] = 0
    return pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, bytes(data), False)


def shaded_pdf():
    with pymupdf.open() as doc:
        pix = shaded_photo(3)
        page = doc.new_page(width=pix.width/3, height=pix.height/3)
        page.insert_image(page.rect, pixmap=pix)
        return doc.tobytes(deflate=True)


class PixelReader(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'melody.pdf'

    def test_faded_piano_opening_and_shared_barlines(self):
        # A single broken line used to move the entire staff past the first
        # measure. No brace survives, but two faint internal bars join the pair.
        with pymupdf.open() as doc:
            page = doc.new_page(width=450, height=250)
            for y in [60, 70, 80, 90, 100, 170, 180, 190, 200, 210]:
                left = 173 if y == 70 else 15
                page.draw_line((left, y), (435, y), color=(.73,)*3 if y<150 else (0,)*3, width=1)
            for x in [155, 295]:
                page.draw_line((x, 60), (x, 210), width=1, color=(.8,)*3)
            for x in (76, 125, 205, 250, 342, 389):
                page.draw_oval((x-12, 85, x, 95), color=None, fill=(0, 0, 0))
                page.draw_line((x, 90), (x, 55))
                page.draw_oval((x-12, 195, x, 205), color=None, fill=(0, 0, 0))
                page.draw_line((x, 200), (x, 165))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        system, = read_page(pix.samples, pix.width, 2, 1, 1, '2/4', 0)
        self.assertAlmostEqual(system['staff']['top'], 60, delta=1)
        self.assertAlmostEqual(system['measures'][0]['left'], 15, delta=1)
        self.assertEqual([n['measure'] for n in system['notes']], [1, 1, 2, 2, 3, 3])
        self.assertEqual([n['midi'] for n in system['notes']], [67]*6)

    def test_region_keeps_pickup_and_rejects_only_wrong_length(self):
        with pymupdf.open(stream=score(raster=True), filetype='pdf') as doc:
            pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        settings = dict(width=pix.width, meter='4/4', key=1, top=80/220, gap=10/220,
                        bars=[[20/360, 165/360, 48, 2], [165/360, 340/360, 96, 2]])
        pickup, failed = json.loads(read_region(pix.samples, settings))
        self.assertEqual([n['pitch'] for n in pickup['notes']], [66, 69])
        self.assertEqual(failed, {'unread': 48})
        settings.update(meter='6/8', key=0, bars=[[165/360, 340/360, 32, -10]])
        bar, = json.loads(read_region(pix.samples, settings))
        self.assertEqual([(n['pitch'], n['units']) for n in bar['notes']],
                         [(47, 16), (45, 8), (43, 8)])
        with self.assertRaises(ValueError):
            read_region(pix.samples[:-1], settings)
        settings['bars'][0][0] = -1
        with self.assertRaises(ValueError):
            read_region(pix.samples, settings)

    def test_outlines_and_scan(self):
        for raster in (False, True):
            with self.subTest(raster=raster):
                self.path.write_bytes(score(raster, 2))
                systems = extract_file(self.path, dict(imageMeter='2/4', imageKey='1'))
                self.assertEqual([bar['number'] for s in systems for bar in s['measures']],
                                 [1, 2, 3, 4])
                for system in systems:
                    self.assertEqual([(n['midi'], n['beats']) for n in system['notes']],
                                     [(66, 1), (69, 1), (67, 1), (66, .5), (64, .5)])
                self.assertIn('그림에서 추정'.encode(), preview(self.path, dict(imageMeter='2/4')))

    def test_hollow_head_down_stem_and_flat(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=360, height=220)
            for y in range(80, 121, 10):
                page.draw_line((20, y), (340, y), width=.8)
            page.draw_oval((120, 95, 132, 105), width=2)
            page.draw_line((120, 100), (120, 135))
            pdf.save(self.path)
        system, = extract_file(self.path, dict(imageMeter='2/4', imageKey='-1'))
        note, = system['notes']
        self.assertEqual((note['midi'], note['beats']), (70, 2))

    def test_top_of_shared_stem_chords(self):
        for ext in ("png", "jpg"):
            pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(chord_picture(ext)))
            system, = read_page(pix.samples, pix.width, 1, 1, 1, "4/4", 0)
            self.assertEqual([(n["midi"], n["beats"]) for n in system["notes"]],
                             [(74, 1), (71, 1), (76, 1), (72, 1), (79, 2), (76, 2)])

    def test_faded_lines_and_split_tie(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=360, height=300)
            for top, x in [(70, 305), (210, 75)]:
                for y in range(top, top+41, 10):
                    page.draw_line((20, y), (340, y), width=1, color=(.74,)*3)
                page.draw_oval((x, top+5, x+12, top+15), width=2)
                page.draw_line((x, top+10), (x, top+45))
            for x, y in [(315, 80), (56, 220)]:
                page.draw_bezier((x, y-7), (x+7, y-15), (x+18, y-15), (x+25, y-7), width=1.6)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(3, 3), colorspace=pymupdf.csGRAY)
        first, second = read_page(pix.samples, pix.width, 1, 1, 1, "2/4", 0)
        self.assertTrue(first["notes"][0]["tie_out"])
        self.assertTrue(second["notes"][0]["tie_in"])

    def test_piano_layout(self):
        for connected, mode in [(True, "auto"), (False, "upper")]:
            pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(piano_picture("png", connected)))
            system, = read_page(pix.samples, pix.width, 1, 1, 1, "2/4", 0, mode)
            self.assertEqual([n["midi"] for n in system["notes"]], [67]*4)
            self.assertFalse(any(n['tie_out'] for n in system['notes']))
            self.assertEqual(len(system["measures"]), 2)

    def test_whole_and_dotted_half_with_tie(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=360, height=220)
            for y in range(80, 121, 10):
                page.draw_line((20, y), (340, y), width=.8)
            page.draw_line((170, 80), (170, 120))
            page.draw_oval((90, 85, 106, 95), width=2.5)
            page.draw_oval((200, 85, 212, 95), width=2)
            page.draw_line((200, 90), (200, 125))
            page.draw_circle((220, 85), 1.7, fill=(0, 0, 0), width=.2)
            page.draw_bezier((98, 83), (120, 69), (180, 69), (206, 83), width=1.6)
            page.draw_oval((280, 95, 292, 105), fill=(0, 0, 0))
            page.draw_line((280, 100), (280, 135))
            doc.save(self.path)
        system, = extract_file(self.path, dict(imageMeter='4/4'))
        self.assertEqual([n["beats"] for n in system["notes"]], [4, 3, 1])
        self.assertTrue(system["notes"][0]["tie_out"])
        self.assertTrue(system["notes"][1]["tie_in"])

    def test_automatic_pdf_fallback_and_strict_mode(self):
        self.path.write_bytes(score(raster=True, count=2))
        with self.assertRaisesRegex(ValueError, '벡터 오선'):
            preview(self.path, {})
        result = preview(self.path, dict(pdfDraft='auto'))
        self.assertIn('그림 판독으로 다시'.encode(), result)
        self.assertIn('2/4박자'.encode(), result)
        state = json.loads(result.split(b'id="state">', 1)[1].split(b'</script>', 1)[0])
        pages = state['source']['pages']
        self.assertEqual(state['source']['points'][0][2:], [3, 2, 0])
        self.assertEqual(state['source']['staves']['1-1']['key'], 0)
        self.assertEqual(len(pages), 2)
        for page in pages:
            self.assertTrue(page['jpeg'].startswith('/9j/'))
            self.assertAlmostEqual(page['anchors']['1'][1], 100/220, delta=.02)

    def test_page_preview_failure_keeps_page_numbers_intact(self):
        def render(index, width, height):
            if index:
                raise ValueError('unreadable preview')
            return width, height, b'first'

        self.assertEqual(page_previews(2, render), [])

    def test_retry_only_faded_bar(self):
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(piano_picture('png')))
        pixels = bytearray(pix.samples)
        # Fade only the first note, leaving the staff and second bar intact.
        for y in range(140, 300):
            if any(abs(y-line) < 3 for line in range(180, 301, 30)):
                continue
            for x in range(180, 270):
                i = y*pix.width+x
                pixels[i] = max(190, pixels[i])
        system, = read_page(bytes(pixels), pix.width, 1, 1, 1, 'auto', 0)
        self.assertNotIn('correction', system)
        self.assertEqual(system['meter'], '2/4')
        self.assertEqual([b.get('retried', False) for b in system['measures']], [True, False])
        self.assertEqual([n['midi'] for n in system['notes']], [67]*4)

    def test_shadow_noise_and_tilt(self):
        for angle in (0, 3, -4, 6):
            with self.subTest(angle=angle):
                pix = shaded_photo(angle)
                system, = read_page(pix.samples, pix.width, 1, 1, 1, 'auto', 0)
                if angle or 'correction' in system:
                    self.assertAlmostEqual(system['correction'], angle, delta=.1)
                else:
                    # A level scan can now recover the faded bar on the
                    # fine-contrast retry, before full-page cleanup.
                    self.assertTrue(system['measures'][0]['retried'])
                    self.assertEqual(system['meter'], '2/4')
                self.assertEqual([(n['midi'], n['beats']) for n in system['notes']], [(67, 1)]*4)
                if angle:
                    clip = pymupdf.Pixmap(system['leveled_clip'])
                    self.assertGreater(clip.width, 900)

    def test_scan_cleanup_preview(self):
        self.path.write_bytes(shaded_pdf())
        self.assertIn('자동 보정'.encode(), preview(self.path, dict(pdfDraft='auto')))

    def test_denoise_preserves_line(self):
        from gyetojeong_file.scan_cleanup import despeckle
        white = b'\xff'*7
        black = b'\x00'*7
        data = white*2 + b'\xff'*3 + b'\x00' + b'\xff'*3 + white*2 + black + white
        self.assertEqual(despeckle(data, 7), white*5 + black + white)

    def test_wrong_meter_and_page_limit(self):
        self.path.write_bytes(score())
        with self.assertRaisesRegex(ValueError, '1쪽 1단 1마디에서 2박'):
            extract_file(self.path, dict(imageMeter='3/4'))
        self.path.write_bytes(score(count=11))
        with self.assertRaisesRegex(ValueError, '10쪽'):
            extract_file(self.path, dict(imageMeter='2/4'))


class PianoVoiceTests(unittest.TestCase):
    def test_dotted_quarter_and_sloping_sixteenths(self):
        # Losing the dot and the secondary beam together also adds to two beats.
        with pymupdf.open() as doc:
            page = doc.new_page(width=210, height=140)
            for y in range(50, 91, 10):
                page.draw_line((0, y), (210, y), width=.8)
            for x, y, tip in [(60, 90, 55), (136, 80, 45), (156, 75, 40)]:
                page.draw_oval((x-6, y-5, x+6, y+5), fill=(0, 0, 0), color=None)
                page.draw_line((x+6, y), (x+6, tip), width=1.2)
            page.draw_circle((73, 85), 3.6, color=None, fill=(.64,)*3)
            page.draw_circle((73, 85), 1.8, color=None, fill=(0, 0, 0))
            for y in [45, 52.5]:
                page.draw_line((142, y+2.5), (162, y-2.5), width=5)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        settings = dict(width=pix.width, top=5/14, gap=1/14, meter='2/4', key=0, bars=[[0, 1, 48, 2]])
        bar, = json.loads(read_region(pix.samples, settings))
        self.assertEqual([n['units'] for n in bar['notes']], [36, 6, 6])

    def test_crossed_heads_under_high_beam(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=340, height=170)
            for y in range(80, 121, 10):
                page.draw_line((0, y), (340, y), width=.8)
            for x, y in [(60, 50), (100, 70), (140, 90), (180, 60), (220, 55), (260, 65)]:
                page.draw_oval((x-6, y-5, x+6, y+5), fill=(0, 0, 0), color=None)
                page.draw_line((x+6, y), (x+6, 10), width=1.2)
            page.draw_rect((66, 10, 266, 15), fill=(0, 0, 0), color=None)
            for x, y in [(60, 100), (140, 80), (220, 100)]:
                page.draw_oval((x-6, y-5, x+6, y+5), fill=(0, 0, 0), color=None)
                page.draw_line((x-6, y), (x-6, y+35), width=1.2)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        settings = dict(width=pix.width, top=8/17, gap=1/17, meter='3/4', key=0, bars=[[0, 1, 72, 2]])
        bar, = json.loads(read_region(pix.samples, settings))
        self.assertEqual([n['pitch'] for n in bar['notes']], [88, 81, 74, 84, 86, 83])
        self.assertEqual([n['units'] for n in bar['notes']], [12]*6)

    def test_voice_onsets_must_agree(self):
        up = [dict(x=x, y=20, beats=1, stem='up') for x in (10, 30, 50)]
        down = [dict(x=x, y=40, beats=1, stem='down') for x in (10, 30, 50)]
        self.assertEqual(crossing_melody(up+down, 3, 10), up)
        self.assertIsNone(crossing_melody(up+down[:-1], 3, 10))
        down[1]['x'] += 9
        self.assertIsNone(crossing_melody(up+down, 3, 10))

    def test_crossing_requires_a_clear_upper_voice(self):
        up = [dict(x=x, y=20, beats=1, stem='up') for x in (10, 30, 50, 70)]
        down = [dict(x=x, y=y, beats=1, stem='down')
                for x, y in zip((10, 30, 50, 70), (40, 10, 10, 40))]
        self.assertIsNone(crossing_melody(up+down, 4, 10))
        down[1]['y'] = 40
        self.assertEqual(crossing_melody(up+down, 4, 10), up)
        down[0]['lyric'] = '봄'
        self.assertIsNone(crossing_melody(up+down, 4, 10))

    def test_interleaved_accompaniment_is_removed_only_on_piano(self):
        def read(connected, mode):
            pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(
                piano_picture('png', connected, accompaniment=True)))
            return read_page(pix.samples, pix.width, 3, 1, 1, '2/4', 0, mode)[0]

        for paired, mode in [(True, 'auto'), (False, 'upper')]:
            system = read(paired, mode)
            self.assertEqual([e['midi'] for e in system['notes']], [67]*4)
            self.assertIn('위 성부', system['notes'][0]['draft_review'])
            self.assertNotIn('draft_review', system['notes'][-1])
        self.assertIn('unread', read(False, 'solo')['measures'][0])
