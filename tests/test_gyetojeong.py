import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

from gyetojeong_file.gyetojeong import Event, convert, layout, parse_event, render, yul


class ScoreTests(unittest.TestCase):
    def test_instruments(self):
        self.assertEqual(yul(70, "정악"), "林")
        self.assertEqual(yul(73, "산조"), "林")
        self.assertEqual(yul(70, "산조", 3), "林")
        self.assertEqual(yul(67, "정악"), "姑")
        self.assertEqual(yul(79, "정악"), "㴌")
        self.assertEqual(yul(63, "정악", -1), "㒣")

    def test_registers(self):
        names = "㑣侇㑲㒇㒣黃大太夾姑仲㽔林夷南無應潢汏汰浹㴌㳞㶋淋洟湳潕㶐㶂𣴘㳲㴺"
        for instrument, low in [("정악", 58), ("산조", 61)]:
            self.assertEqual("".join(yul(low+i, instrument) for i in range(33)), names)
            self.assertEqual(yul(low-1, instrument), "㽔↓")
            self.assertEqual(yul(low+33, instrument), "㴌↑")

    def test_key(self):
        self.assertEqual(parse_event({"gyenames": "파"}, 1).pitch, 66)
        self.assertEqual(parse_event({"gyenames": "시"}, -1).pitch, 70)
        self.assertEqual(parse_event({"gyenames": "시", "accidental": "♮"}, -1).pitch, 71)
        with self.assertRaises(ValueError):
            parse_event({"gyenames": "라", "beats": ".3"}, 0)

    def test_hold(self):
        note, rest = Event(70, 12), Event(None, 4)
        self.assertEqual(layout([note, rest]), [{0: note}, {0: "－"}, {}, {0: rest}])

    def test_pickup_and_subdivision(self):
        a, b = Event(70, 2), Event(72, 1)
        beats = layout([a, a, b, b], .5)
        self.assertEqual(beats[15], {2: a})
        self.assertEqual(beats[16], {0: a, 2: b, 3: b})

    def test_page_break(self):
        html = render([Event(70, 4)] * 129, "<test>", "정악", 0)
        self.assertEqual(html.count("<article>"), 2)
        self.assertEqual(html.count('class="beat"'), 256)
        self.assertIn("&lt;test&gt;", html)

    def test_legacy_excel(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song.xlsx"
            book = Workbook()
            book.active.append(["gyenames", "octave", "nartual"])
            book.active.append(["시", 1, 0])
            book.save(path)
            convert(path, key=-1, pdf=False)
            result = load_workbook(path.with_name("song_hanja.xlsx"))
            self.assertEqual(result.active["D2"].value, "林")
            self.assertTrue(path.with_name("song_정간보.html").exists())

    def test_tied_measure_and_repeat(self):
        events = [Event(70, 18, "꿈", "104"), Event(72, 14, "길", "89")]
        html = render(events, "반복", "정악", 0)
        self.assertIn('<sup>104</sup>', html)
        self.assertIn('<sup>89</sup>', html)
        self.assertIn("data:font/otf;base64,T1RU", html)

    def test_sixteenths_share_lyric_column(self):
        events = [Event(79, 2, "가"), Event(75, 1, "나"), Event(77, 1, "다")]
        html = render(events, "분할", "정악", 0)
        self.assertIn("<small><i>나</i><i>다</i></small>", html)
