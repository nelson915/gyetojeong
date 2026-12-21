"""Mixed vector and image notation. No external fonts or scores required."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from gyetojeong_file.pdf_notes import extract
from gyetojeong_file.pdf_pixels import extract_file
from gyetojeong_file.pdf_rhythm import timeline


def bitmap_score():
    with pymupdf.open() as doc:
        page = doc.new_page(width=360, height=220)
        page.insert_text((45, 30), "Song", fontname="times-roman")
        for y in range(80, 121, 10):
            page.draw_line((20, y), (340, y), width=.8)

        def mask(x, y, width, height, parts):
            pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, width, height), True)
            pix.clear_with()
            for box in parts:
                pix.set_rect(box, (0, 0, 0, 255))
            page.insert_image((x, y, x+width, y+height), pixmap=pix)

        mask(30, 62, 28, 76, [(0, 0, 28, 76)])  # treble
        mask(70, 66, 10, 28, [(0, 0, 10, 28)])  # F sharp
        mask(92, 90, 16, 20, [(0, 0, 16, 20)])  # common time
        # Quarter rest and a head in one transparent image.
        mask(120, 85, 63, 35, [(0, 0, 10, 30), (50, 25, 63, 35)])
        for x in (220, 270):
            mask(x, 110, 13, 10, [(0, 0, 13, 10)])
        for x in (170, 220, 270):
            page.draw_line((x+12, 115), (x+12, 80))
        return doc.tobytes()


def outline_score(double=True):
    """Six beamed notes, two quarters and an eighth, followed by a clean bar."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=620, height=220)
        for y in range(80, 121, 10):
            page.draw_line((20, y), (600, y), width=.8)
        for x in (390, 600):
            page.draw_line((x, 80), (x, 120))
        for x in [90, 120, 150, 180, 210, 240, 280, 320, 360, 430, 475, 520, 565]:
            page.draw_oval((x-12, 105, x, 115), fill=(0, 0, 0), width=.5)
            page.draw_line((x, 110), (x, 75))
        page.draw_rect((90, 75, 240, 80), color=None, fill=(0, 0, 0))
        if double:
            page.draw_rect((90, 82.5, 240, 87.5), color=None, fill=(0, 0, 0))
        page.draw_rect((360, 75, 370, 80), color=None, fill=(0, 0, 0))
        return doc.tobytes()


class BitmapReaderTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/'input.pdf'

    def test_mask_components_and_key(self):
        self.path.write_bytes(bitmap_score())
        system, = extract(self.path)
        self.assertEqual((system['meter'], system['key']), ('4/4', 1))
        self.assertEqual([(n.get('midi'), n['beats']) for n in timeline(system)],
                         [(None, 1), (66, 1), (66, 1), (66, 1)])

    def test_double_beams(self):
        self.path.write_bytes(outline_score())
        system, = extract_file(self.path, dict(imageMeter='auto'))
        self.assertEqual([n['beats'] for n in system['notes'][:6]], [.25]*6)
        self.assertFalse(system['rests'])

    def test_unread_bar_preserves_later_music(self):
        self.path.write_bytes(outline_score(False))
        system, = extract_file(self.path, dict(imageMeter='auto'))
        self.assertEqual(system['measures'][0]['unread'], 5.5)
        self.assertEqual([(r['beats'], r['measure']) for r in system['rests']], [(4, 1)])
        self.assertEqual([n['measure'] for n in system['notes']], [2]*4)
