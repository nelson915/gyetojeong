import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from gyetojeong_file.musicxml import document, generate, parse_part, xml
from gyetojeong_file.gyetojeong import read_score

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "봄길.musicxml"


class MusicXMLTests(unittest.TestCase):
    def test_pickup_tie_repeat_and_pitch(self):
        rows, pickup = parse_part(document(EXAMPLE))
        self.assertEqual(pickup, .5)
        self.assertEqual(rows[1:7], rows[7:])
        self.assertEqual(rows[4], ["미", 2, 3, "가", "b", "1"])
        self.assertEqual(rows[6][0], "쉼")

    def test_compressed_namespace(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song.mxl"
            with ZipFile(path, "w") as arc:
                arc.writestr("META-INF/container.xml", '<container xmlns="urn:test"><rootfiles>'
                             '<rootfile full-path="part.xml"/></rootfiles></container>')
                arc.write(EXAMPLE, "part.xml")
            book = generate(path, pdf=False)
            self.assertEqual(read_score(book, 0)[1].pitch, 70)
            tied = [n for n in read_score(book, 0) if n.tie]
            self.assertEqual([(n.measure, n.ticks) for n in tied], [("1", 8), ("2", 4)]*2)
            self.assertEqual(tied[0].tie, tied[1].tie)
            self.assertNotEqual(tied[1].tie, tied[2].tie)
            self.assertTrue(path.with_suffix(".xml_정간보.html").exists())

    def test_part_selection(self):
        root = xml('<score-partwise><part id="P1"/><part id="P2"><measure>'
                   '<attributes><divisions>1</divisions></attributes><note><rest/>'
                   '<duration>4</duration></note></measure></part></score-partwise>')
        self.assertEqual(parse_part(root, "P2")[0][0][0], "쉼")
        with self.assertRaises(ValueError):
            parse_part(root, "P3")

    def test_reject_chord_and_wrong_meter(self):
        for a, b in [("<note>", "<note><chord/>"), ("<beats>4", "<beats>3")]:
            with self.assertRaises(ValueError):
                parse_part(xml(EXAMPLE.read_text().replace(a, b)))
