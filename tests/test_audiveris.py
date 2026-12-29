import unittest
from importlib.util import find_spec
from xml.etree import ElementTree as ET


@unittest.skipUnless(find_spec("cv2") and find_spec("PIL"), "requirements-scan.txt 필요")
class AudiverisBenchmarkTests(unittest.TestCase):
    def test_invalid_bar_does_not_shift_next_chord_or_include_next_system(self):
        from omr.audiveris import first_system, metrics
        root = ET.fromstring("""<score-partwise><part>
          <measure><attributes><divisions>2</divisions></attributes>
            <note><rest/><duration>10</duration></note></measure>
          <measure>
            <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>
            <note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration></note>
          </measure>
          <measure><print new-system="yes"/></measure>
        </part></score-partwise>""")
        heard, rejected = first_system(root)
        self.assertEqual([i for i, _ in rejected], [1])
        upper = [{"midi": 64, "units": 24}]
        self.assertEqual(heard, [[], upper])
        result = metrics([[{"midi": None, "units": 96}], upper], heard)
        self.assertEqual(result["differences"], [1])
        self.assertEqual(result["f1"], 66.7)

    def test_extra_bar_counts_and_tie_mark_is_ignored(self):
        from omr.audiveris import metrics
        rest = [{"midi": None, "units": 96}]
        note = [{"midi": 60, "units": 24, "tie": True}]
        result = metrics([note], [note, rest])
        self.assertEqual((result["extra"], result["exact"], result["detected"]), (1, 1, 2))
