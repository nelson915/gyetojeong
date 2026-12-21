import tempfile
import unittest
from pathlib import Path

import pymupdf

from gyetojeong_file.pdf_notes import (Staff, assign_pitches, boundaries, detect_staves,
                                       extract, header, note_heads, printed_numbers)


class PdfTests(unittest.TestCase):
    def test_joined_and_solo(self):
        lines = [pymupdf.Rect(10, y, 490, y) for top in (50, 100, 220)
                 for y in range(top, top+21, 5)]
        lines.append(pymupdf.Rect(10, 50, 10, 120))
        staves = list(detect_staves(lines, 500))
        self.assertEqual([s.accompaniment for s in staves], [False, True, False])

    def test_accompaniment_ledger_line(self):
        upper = Staff(10, 490, 50, 4)
        lower = Staff(10, 490, 88, 4, True)
        self.assertEqual(list(note_heads(upper, [(20, 78, "w")], [upper, lower])), [])

    def test_order_and_scale(self):
        for gap in (4, 7):
            staff = Staff(0, 300, 10, gap)
            glyphs = [(80, 10, "˙"), (50, 10+5*gap, "œ"), (90, 10, "Œ")]
            self.assertEqual([n["written"] for n in note_heads(staff, glyphs)], ["C4", "F5"])

    def test_empty_page(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "empty.pdf"
            with pymupdf.open() as doc:
                doc.new_page()
                doc.save(pdf)
            with self.assertRaisesRegex(ValueError, "오선"):
                extract(pdf)


class MeasureTests(unittest.TestCase):
    def test_header_meter_and_key(self):
        staff = Staff(0, 500, 10, 4)
        glyphs = [(17, 18, 'b'), (21, 12, 'b'), (28, 14, '3'), (28, 22, '4')]
        self.assertEqual(header(staff, glyphs, None), (-2, '3/4', 28))
        self.assertEqual(header(staff, [(17, 10, '#')], '3/4'), (1, '3/4', 17))

    def test_stem_and_double_bar(self):
        staff = Staff(0, 500, 10, 4)
        lines = [pymupdf.Rect(x, 10, x, 26) for x in (30, 100, 102, 300, 499)]
        lines.append(pymupdf.Rect(60, 10.6, 60, 26))
        bounds = boundaries(staff, lines, 23)
        self.assertEqual(bounds, [0, 100, 300, 500])
        self.assertEqual(printed_numbers(staff, bounds, [(98, -6, 102, 2, '1')]), {1: 1})

    def test_full_height_stems_attached_to_outer_noteheads(self):
        staff = Staff(0, 500, 10, 10)
        lines = [pymupdf.Rect(x, 10, x, 50) for x in (80, 150, 210, 300)]
        glyphs = [(79.5, 10, "œ"), (138, 50, "œ"), (210, 20, "œ"), (299, 50, "œ")]
        self.assertEqual(boundaries(staff, lines, 20, glyphs), [0, 210, 300, 500])

    def test_octave_and_reset(self):
        notes = [dict(written=name, measure=m, x=x, y=y, bar_start=0)
                 for name, m, x, y in [('B4', 1, 20, 18), ('B4', 1, 40, 18),
                                       ('B5', 1, 60, 4), ('B4', 2, 80, 18)]]
        assign_pitches(notes, [(16, 18, 'n')], -3, [], 4)
        self.assertEqual([n['midi'] for n in notes], [71, 71, 82, 70])

    def test_tie_carries_only_once(self):
        notes = [dict(written='G4', measure=m, x=x, y=22, bar_start=0)
                 for m, x in [(1, 20), (2, 40), (2, 60)]]
        assign_pitches(notes, [(16, 22, '#')], 0, [pymupdf.Rect(23, 25, 43, 29)], 4)
        self.assertEqual([n['pitch'] for n in notes], ['G#4', 'G#4', 'G4'])
