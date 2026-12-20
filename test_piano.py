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

    def test_hidden_tie_and_lyric(self):
        from gyetojeong_file.musicxml import xml
        root = xml("""<score-partwise><part><measure>
          <attributes><divisions>1</divisions></attributes>
          <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>
            <tie type="start"/><lyric><text>봄</text></lyric></note>
          <backup><duration>4</duration></backup><forward><duration>1</duration></forward>
          <note><pitch><step>G</step><octave>4</octave></pitch><duration>1</duration></note>
          </measure><measure>
          <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>
            <tie type="stop"/></note>
          </measure></part></score-partwise>""")
        rows, _ = parse_part(root, staff=1)
        self.assertEqual([(r[0], r[2], r[3]) for r in rows],
                         [("도", 1, "봄"), ("솔", 1, ""), ("도", 6, "")])
