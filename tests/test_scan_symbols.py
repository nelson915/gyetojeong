"""Raster scores drawn without a music font."""
import unittest

import pymupdf

from gyetojeong_file.pdf_pixels import read_page


def scan(meter, draw, png=False):
    with pymupdf.open() as doc:
        p = doc.new_page(width=420, height=200)
        for y in range(80, 121, 10):
            p.draw_line((10, y), (410, y), width=.8)
        for x in (210, 410):
            p.draw_line((x, 80), (x, 120))
        draw(p)
        pix = p.get_pixmap(matrix=pymupdf.Matrix(3, 3), colorspace=pymupdf.csGRAY)
        if png:
            return pix.tobytes()
        return read_page(pix.samples, pix.width, 3, 1, 1, meter, 0)[0]


def note(p, x):
    p.draw_oval((x, 100, x+12, 110), fill=(0, 0, 0), color=None)
    p.draw_line((x+12, 105), (x+12, 70))


def block(p, x, y):
    p.draw_rect((x, y, x+12, y+5), color=None, fill=(0, 0, 0))


def compound(p):
    note(p, 80)
    block(p, 145, 95)
    block(p, 300, 90)


class ScanSymbols(unittest.TestCase):
    def test_compound_meter(self):
        system = scan('6/8', compound)
        self.assertEqual([(r['beats'], r['offset']) for r in system['rests']], [(2, 1), (3, 0)])
        self.assertTrue(all(b['rhythm'] == 'ok' for b in system['measures']))

    def test_unread_bar_preserves_compound_duration(self):
        for meter, duration in [('9/8', 4.5), ('12/8', 6)]:
            def draw(p):
                for x in range(60, 180, 30):
                    note(p, x)
                if duration == 6:
                    block(p, 180, 95)
                else:
                    p.draw_circle((177, 96), 2.6, fill=(0, 0, 0))
                    p.draw_line((175, 96), (184, 93), width=1.5)
                    p.draw_line((184, 93), (179, 110), width=1.5)
            system = scan(meter, draw)
            self.assertEqual(system['rests'][-1]['beats'], duration)
            self.assertTrue(system['rests'][-1]['missing'])

    def test_accidentals(self):
        def draw(p):
            for x in (74, 126, 178, 240, 310, 370):
                note(p, x)
            for x, natural in ((60, False), (167, True)):
                w = 6 if natural else 9
                p.draw_line((x+1, 91), (x+1, 112 if natural else 119), width=1.5)
                p.draw_line((x+w-1, 98 if natural else 91), (x+w-1, 119), width=1.5)
                for y in (101, 111):
                    p.draw_line((x, y), (x+w, y-2), width=2.5)
            p.draw_line((298, 87), (298, 111), width=1.5)
            p.draw_oval((298, 101, 305, 110), width=2)
        system = scan('auto', draw)
        self.assertEqual([n['pitch'] for n in system['notes']],
                         ['A#4', 'A#4', 'A4', 'A4', 'Ab4', 'Ab4'])
        self.assertEqual(system['notes'][3]['pitch_source'], 'key')

    def test_short_rests_between_notes(self):
        def draw(p):
            note(p, 60)
            note(p, 185)
            for x, double in ((90, False), (125, True), (155, True)):
                p.draw_circle((x, 96), 2.6, fill=(0, 0, 0))
                p.draw_line((x, 96), (x+7, 93), width=1.5)
                p.draw_line((x+7, 93), (x-1 if double else x+2, 120 if double else 110), width=1.5)
                if double:
                    p.draw_circle((x-3, 106), 2.6, fill=(0, 0, 0))
                    p.draw_line((x-3, 106), (x+4, 103), width=1.5)
            block(p, 300, 90)
        system = scan('auto', draw)
        self.assertEqual(system['meter'], '3/4')
        self.assertEqual([r['beats'] for r in system['rests']], [.5, .25, .25, 3])
        self.assertEqual(system['notes'][1]['offset'], 2)
