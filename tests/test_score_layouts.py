import unittest

import pymupdf

from gyetojeong_file.pdf_notes import Staff, extract_pages, guitar_pro_symbols
from gyetojeong_file.pdf_pixels import melody_staves, repeated_pickup, tablature_below
from gyetojeong_file.pdf_score import annotate_system


class ScoreLayouts(unittest.TestCase):
    def test_voice_above_connected_piano(self):
        rows = [bytearray(400) for _ in range(470)]
        for y in (20, 130, 240, 380):
            for offset in range(0, 41, 10):
                rows[y+offset][20:380] = bytes([1])*360
        for row in rows[20:171]:
            row[20] = 1
        for row in rows[130:281]:
            row[379] = 1
        self.assertEqual([(staff.top, paired) for staff, paired in melody_staves(rows, 'auto')],
                         [(20, True), (380, False)])
        self.assertEqual(len(list(melody_staves(rows, 'solo'))), 4)

    def test_six_strings_below_staff(self):
        rows = [bytearray(400) for _ in range(250)]
        staff = Staff(20, 380, 20, 10)
        for y in range(130, 191, 15):
            rows[y][20:380] = bytes([1])*360
        self.assertFalse(tablature_below(rows, staff))
        rows[205][20:380] = bytes([1])*360
        self.assertTrue(tablature_below(rows, staff))

    def test_pickup_requires_repeated_suffix(self):
        bounds = [0, 100, 260]
        marks = [(60, 20, .5), (80, 25, .5), (120, 10, 2),
                 (220, 20, .5), (240, 25, .5)]
        rests = [(40, 20, 1), (200, 20, 1)]
        self.assertTrue(repeated_pickup(bounds, marks, rests, 10, 4))
        marks[-1] = (240, 30, .5)
        self.assertFalse(repeated_pickup(bounds, marks, rests, 10, 4))

    def test_guitar_pro_chord_with_tab_and_accidental(self):
        system = self.guitar_bar([('D', 90, 50), ('B', 100, 50), ('B', 100, 85),
                                  ('B', 170, 50), ('B', 240, 50), ('B', 310, 50)],
                                 [(x, 50, 110) for x in (100, 170, 240, 310)])
        self.assertTrue(system['guitar'])
        self.assertEqual(system['meter'], '4/4')
        self.assertEqual([n['midi'] for n in system['notes']], [78]*4)
        self.assertEqual(system['measures'][0]['rhythm'], 'ok')

    def guitar_bar(self, chars, stems, fills=()):
        drawings = []
        for y in [*range(50, 91, 10), *range(170, 246, 15)]:
            drawings.append(dict(type='s', rect=pymupdf.Rect(10, y, 390, y), items=[('l',)]))
        for x, top, bottom in [(10, 50, 245), *stems]:
            drawings.append(dict(type='s', rect=pymupdf.Rect(x, top, x, bottom), items=[('l',)]))
        for rect in fills:
            drawings.append(dict(type='f', rect=pymupdf.Rect(*rect), items=[('re',)]))
        spans = [dict(font='Guitar Pro 5', size=50, origin=(x, y),
                      chars=[dict(c=c, origin=(x, y))])
                 for c, x, y in [('4', 55, 60), ('4', 55, 80), *chars]]
        self.assertFalse(list(guitar_pro_symbols(spans, [Staff(10, 390, 50, 10)], drawings)))
        system, = extract_pages([(400, drawings, [], spans)], annotate_system)
        return system

    def test_guitar_low_e_anchors_upper_chord(self):
        bar = self.guitar_bar([('B', 100, 125), ('B', 100, 65), ('B', 200, 125)],
                              [(113, 25, 125), (213, 85, 125)])
        self.assertEqual([(n['written'], n['beats']) for n in bar['notes']],
                         [('C5', 1), ('E3', 1)])

    def test_guitar_displaced_muted_heads_share_one_stroke(self):
        bar = self.guitar_bar([('B', 100, 60), ('C', 200, 105), ('C', 200, 55),
                               ('C', 212, 50), ('C', 250, 80)],
                              [(100, 60, 100), (210, 15, 105), (261, 45, 80)])
        self.assertEqual([r['beats'] for r in bar['rests']], [1, 1])

    def test_guitar_dotted_half_rest_and_sixteenth(self):
        bar = self.guitar_bar([('R', 220, 60), ('B', 260, 70), ('M', 260, 110)],
                              [(260, 70, 110)], [(100, 65, 111, 70), (118, 65, 122, 69)])
        self.assertEqual([r['beats'] for r in bar['rests']], [3, .25])
        self.assertEqual(bar['notes'][0]['beats'], .25)
