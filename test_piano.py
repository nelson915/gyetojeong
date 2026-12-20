import unittest
from pathlib import Path

from gyetojeong_file.musicxml import document, parse_part

PIANO = Path(__file__).parent / "examples" / "두손.musicxml"


class PianoTests(unittest.TestCase):
    def test_chords_and_rearticulation(self):
        rows, pickup = parse_part(document(PIANO), staff=1)
        self.assertEqual(pickup, 0)
        self.assertEqual([(r[0], r[2]) for r in rows], [("솔", 2), ("라", 1), ("라", 1)])

    def test_hand_and_voice(self):
        root = document(PIANO)
        self.assertEqual(parse_part(root, staff=2)[0][0][:3], ["도", 0, 4])
        self.assertEqual(parse_part(root, staff=1, voice="2")[0][0][:3], ["도", 1, 4])
        with self.assertRaisesRegex(ValueError, "음표가 없습니다"):
            parse_part(root, staff=1, voice="5")

    def test_forward_and_rest(self):
        root = document(PIANO)
        root.find(".//note").tag = "forward"
        measure = root.find("part/measure")
        measure.remove(measure.find("note"))
        rows, _ = parse_part(root, staff=1, voice="1")
        self.assertEqual(rows[0][:3], ["쉼", None, 2])
