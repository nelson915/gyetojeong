import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path


@unittest.skipUnless(find_spec("cv2") and find_spec("PIL"), "requirements-scan.txt 필요")
class EngineCheckTests(unittest.TestCase):
    def test_no_file_or_broken_xml_does_not_earn_rest_credit(self):
        from omr.engine_check import assess
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "score.musicxml"
            for content in (None, "<score>"):
                if content:
                    path.write_text(content)
                result = assess(path, [[dict(midi=None, units=96)]], 1)
                self.assertFalse(result["xml"])
                self.assertEqual(result["first"]["f1"], 0)
                self.assertIn("error", result)

    def test_export_success_does_not_imply_correct_length(self):
        from omr.engine_check import assess
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "score.musicxml"
            path.write_text("""<score-partwise><part id="P1"/><part id="P2">
              <measure number="1"><attributes><divisions>1</divisions>
              <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
              <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure></part></score-partwise>""")
            result = assess(path, [[dict(midi=60, units=96)]], 2, "P2")
            self.assertEqual(result["first"]["exact"], 1)
            self.assertTrue(result["export"])
            self.assertFalse(result["count_ok"])
            self.assertEqual(list(path.parent.iterdir()), [path])
