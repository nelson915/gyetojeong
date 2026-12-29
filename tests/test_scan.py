import unittest
from importlib.util import find_spec


@unittest.skipUnless(find_spec("cv2"), "requirements-scan.txt 설치 필요")
class ScanTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.page = np.full((570, 960), 255, dtype=np.uint8)
        for start in (100, 210, 400):
            for y in range(start, start+41, 10):
                self.page[y:y+2, 50:910] = 0
        self.page[100:251, 50:52] = 0

    def test_solo_and_joined(self):
        from gyetojeong_file.scan import prepare
        result, count = prepare(self.page)
        self.assertEqual(count, 2)
        self.assertGreater(result.shape[1], 960)

    def test_shadow_and_perspective(self):
        import cv2
        import numpy as np
        from gyetojeong_file.scan import prepare, photo_page
        corners = np.float32([[0,0],[959,0],[959,569],[0,569]])
        skewed = np.float32([[90,30],[1010,85],[1040,620],[30,650]])
        image = cv2.warpPerspective(self.page, cv2.getPerspectiveTransform(corners, skewed),
                                    (1080,700), borderValue=40)
        shaded = (image*np.linspace(.55,1,1080)).astype("uint8")
        self.assertEqual(prepare(photo_page(shaded))[1], 2)
        self.assertTrue(np.array_equal(photo_page(self.page), self.page))

    def test_skew(self):
        import cv2
        from gyetojeong_file.scan import prepare
        matrix = cv2.getRotationMatrix2D((480, 285), -3, 1)
        image = cv2.warpAffine(self.page, matrix, (960, 570), borderValue=255)
        self.assertEqual(prepare(image)[1], 2)

    def test_skewed_staff_is_not_a_tie(self):
        from gyetojeong_file.scan_score import tie_arc
        self.page[59:61, :70] = 0
        self.page[60:62, 70:] = 0
        self.assertFalse(tie_arc(self.page, 20, 120, 40, 20))

    def test_full_page_pdf_limits_oversized_sheets_only(self):
        import tempfile
        from pathlib import Path
        import pymupdf
        from gyetojeong_file.scan import pages
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "size.pdf"
            with pymupdf.open() as doc:
                doc.new_page(width=2400, height=3200)
                doc.new_page(width=72, height=144)
                doc.save(path)
            large, small = pages(path, full_page=True)
            self.assertEqual(large.shape, (3200, 2400))
            self.assertEqual(small.shape, (660, 330))

    def test_blank(self):
        from gyetojeong_file.scan import prepare
        self.page[:] = 255
        with self.assertRaisesRegex(ValueError, "오선"):
            prepare(self.page)

    def test_arc_vs_plain_staff(self):
        import cv2
        from gyetojeong_file.scan_score import tie_arc
        self.assertFalse(tie_arc(self.page, 100, 150, 110, 10))
        cv2.ellipse(self.page, (125, 116), (25, 7), 0, 0, 180, 0, 2)
        self.assertTrue(tie_arc(self.page, 100, 150, 110, 10))

    def test_scan_keeps_tied_head_at_new_bar(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from gyetojeong_file.scan_score import prepare_xml
        from gyetojeong_file.musicxml import generate
        from gyetojeong_file.gyetojeong import read_score

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.xml'
            path.write_text('<score-partwise><part id="P1">' + ''.join(
                f'<measure number="{i}" width="100"><attributes><divisions>1</divisions>'
                '<time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
                '<note default-x="12"><pitch><step>C</step><octave>4</octave></pitch>'
                f'<duration>4</duration><tie type="{mode}"/></note></measure>'
                for i, mode in enumerate(['start', 'stop'], 1)) + '</part></score-partwise>')
            with patch('gyetojeong_file.scan_score.strips', return_value=[('1-1', self.page, 100, 10)]):
                score, source, _ = prepare_xml(path, None)
            self.assertEqual(len(source['points']), 2)
            events = read_score(generate(score, pdf=False, source=source), 0)
            self.assertTrue(events[0].tie)
            self.assertEqual(events[0].tie, events[1].tie)

    def test_empty_sheet_divisions(self):
        from gyetojeong_file.musicxml import xml
        from gyetojeong_file.scan_score import normalize
        root = xml('<score-partwise><part><measure><attributes><divisions>0</divisions>'
                   '</attributes><note><rest measure="yes"/><duration>1</duration></note>'
                   '</measure></part></score-partwise>')
        normalize(root)
        self.assertEqual(root.findtext(".//divisions"), "1")
        self.assertEqual(root.findtext(".//duration"), "4")

    def test_reject_invalid_divisions(self):
        from gyetojeong_file.musicxml import xml
        from gyetojeong_file.scan_score import normalize
        root = xml('<score-partwise><part><measure><attributes><divisions>0</divisions>'
                   '</attributes><note><pitch/></note></measure></part></score-partwise>')
        with self.assertRaises(ValueError):
            normalize(root)


class ComparisonTests(unittest.TestCase):
    def test_separate_error_counts(self):
        import tempfile
        from pathlib import Path
        from gyetojeong_file.compare_scan import compare
        ref = [(1, [(60, 1, False), (None, 1, False)]), (2, [(71, 2, False)])]
        found = [[(61, 1, False), (None, 2, False)], [(71, 2, True)]]
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(compare(ref, found, Path(temp)/"test.csv"), (3, [1, 1, 1]))
