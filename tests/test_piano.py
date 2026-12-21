import unittest
from pathlib import Path

from gyetojeong_file.musicxml import document, parse_part

PIANO = Path(__file__).resolve().parents[1] / "examples" / "두손.musicxml"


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

    def test_inner_melody_under_repeated_high_notes(self):
        from gyetojeong_file.musicxml import xml

        def line(voice, steps):
            return "".join(f"<note><pitch><step>{step}</step><octave>4</octave></pitch>"
                           f"<duration>1</duration><voice>{voice}</voice></note>" for step in steps)

        root = xml('<score-partwise><part><measure><attributes><divisions>1</divisions>'
                   '</attributes>' + line(1, "AAAA") + '<backup><duration>4</duration></backup>'
                   + line(2, "CDEF") + '</measure></part></score-partwise>')
        reviews = {}
        rows, _ = parse_part(root, staff=1, reviews=reviews)
        self.assertEqual([row[0] for row in rows], list("도레미파"))
        self.assertEqual(len(reviews), 4)
        for voice in ("highest", "1"):
            rows, _ = parse_part(root, staff=1, voice=voice)
            self.assertEqual([row[0] for row in rows], ["라"]*4)

    def test_sung_voice_and_grace_review(self):
        from gyetojeong_file.musicxml import xml
        root = xml("""<score-partwise><part><measure><attributes><divisions>8</divisions>
            <time><beats>2</beats><beat-type>4</beat-type></time></attributes>
            <note><pitch><step>A</step><octave>4</octave></pitch><duration>16</duration>
            <voice>1</voice></note><backup><duration>16</duration></backup>
            <note><grace/><pitch><step>D</step><octave>4</octave></pitch><voice>2</voice></note>
            <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration>
            <voice>2</voice><lyric><text>봄</text></lyric></note>
            <note><pitch><step>E</step><octave>4</octave></pitch><duration>15</duration>
            <voice>2</voice></note></measure></part></score-partwise>""")
        reviews = {}
        rows, _ = parse_part(root, staff=1, reviews=reviews)
        self.assertEqual(rows[0][:4], ["도", 1, .125, "봄"])
        self.assertIn("꾸밈음", reviews[0])
        self.assertEqual(rows[1][2], 1.875)
