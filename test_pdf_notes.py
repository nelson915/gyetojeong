import tempfile
import unittest
from pathlib import Path

import pymupdf

from gyetojeong_file.pdf_notes import Staff, detect_staves, extract, note_heads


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
