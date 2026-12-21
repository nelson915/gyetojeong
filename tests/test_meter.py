import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from gyetojeong_file.gyetojeong import Event, groups, read_score, timeline
from gyetojeong_file.musicxml import generate, parse_part, xml

WAVE = Path(__file__).resolve().parents[1] / "examples" / "물결.musicxml"


class MeterTests(unittest.TestCase):
    def test_meter_lengths(self):
        for meter, length, beats in [("2/4", 8, 2), ("3/4", 12, 3), ("4/4", 16, 4), ("6/8", 12, 2),
                                     ("9/8", 18, 3), ("12/8", 24, 4)]:
            top, bottom = meter.split("/")
            root = xml(f"""<score-partwise><part><measure>
              <attributes><divisions>4</divisions><time><beats>{top}</beats>
              <beat-type>{bottom}</beat-type></time></attributes>
              <note><pitch><step>F</step><octave>4</octave></pitch>
              <duration>{length}</duration></note></measure></part></score-partwise>""")
            for staff in (None, 1):
                rows, pickup = parse_part(root, staff=staff)
                self.assertEqual((rows[0][2], pickup), (beats, 0))

    def test_triplet_timing_and_pickup(self):
        root = xml("""<score-partwise><part><measure><attributes><divisions>3</divisions>
            <time><beats>3</beats><beat-type>4</beat-type></time></attributes>
            <note><rest/><duration>1</duration><time-modification>
            <actual-notes>3</actual-notes><normal-notes>2</normal-notes>
            </time-modification></note></measure></part></score-partwise>""")
        rows, pickup = parse_part(root)
        self.assertEqual(pickup, 1/3)
        note = Event(70, rows[0][2]*4)
        beats, _, _ = timeline([note]*10, pickup, "3/4")
        self.assertEqual(beats[14], {16:note})
        self.assertEqual(len(beats), 18)
        self.assertEqual(groups(beats[15]), [[0], [8], [16]])

    def test_compound_score_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"wave.musicxml"
            path.write_bytes(WAVE.read_bytes())
            book = generate(path, pdf=False)
            events, meter, pickup = read_score(book, 0, include_settings=True)
            beats, labels, column = timeline(events, pickup, meter)
            self.assertEqual((meter, len(beats), column), ("9/8", 24, 15))
            self.assertEqual(labels[15], "6")
            self.assertEqual(groups(beats[3]), [[0,4], [8,12], [16,20]])
            self.assertEqual(beats[7], {0:"－"})
            self.assertIsNone(beats[8][0].pitch)
            with ZipFile(path.with_suffix(".xml_정간보.hwpx")) as archive:
                section = ET.fromstring(archive.read("Contents/section0.xml"))
                text = "".join(section.itertext())
                for word in ["농음", "추성", "퇴성", "숨표", "트릴", "끊기", "9/8"]:
                    self.assertIn(word, text)
                table = section.find(".//{*}tbl")
                covered = set()
                for cell in table.iterfind(".//{*}tc"):
                    address, span = cell.find("{*}cellAddr"), cell.find("{*}cellSpan")
                    x, y = int(address.get("colAddr")), int(address.get("rowAddr"))
                    for row in range(y, y+int(span.get("rowSpan"))):
                        for col in range(x, x+int(span.get("colSpan"))):
                            self.assertNotIn((row,col), covered)
                            covered.add((row,col))
                self.assertEqual(len(covered), int(table.get("rowCnt"))*19)
