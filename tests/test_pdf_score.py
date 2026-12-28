import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook
from pymupdf import Rect

from gyetojeong_file.pdf_score import align_lyrics, lyric_tokens, mark_repeats, play_order
from gyetojeong_file.pdf_rhythm import save_workbook


class ScoreAssemblyTests(unittest.TestCase):
    def test_words_and_extension(self):
        text = "나ー비 wow"
        span = dict(font="Lyrics", origin=(0, 42), chars=[
            dict(c=c, bbox=(i*4, 38, i*4+4, 42)) for i, c in enumerate(text)])
        tokens = lyric_tokens([span], dict(gap=4, top=10))
        self.assertEqual(list(tokens), [(2, "나"), (10, "비"), (22, "wow")])

    def test_extended_english_lyric(self):
        notes = [dict(x=10, tie_in=False, tie_out=True), dict(x=32, tie_in=True)]
        align_lyrics(dict(notes=notes, staff=dict(gap=4)), [(20, "wow"), (35, "아")])
        self.assertEqual(notes[0]["lyric"], "wow")
        self.assertNotIn("lyric", notes[1])

    def test_dots_and_endings(self):
        bars = [dict(number=i+1, left=100*i, right=100*i+100) for i in range(4)]
        lines = [Rect(x, 40, x, 56) for x in (22, 25, 296, 299)]
        marks = [(x, y, "™") for x in (28, 293) for y in (46, 50)]
        labels = [(204, 20, 210, 26, "1."), (304, 20, 310, 26, "2.")]
        mark_repeats(dict(staff=dict(top=40, gap=4, left=0), measures=bars),
                     marks + [(103, 46, "™")], lines, labels)
        self.assertTrue(bars[0]["repeat_start"])
        self.assertTrue(bars[2]["repeat_end"])
        self.assertEqual(play_order(bars), [1, 2, 3, 1, 2, 4])

    def test_independent_repeats(self):
        bars = [dict(number=i) for i in range(7)]
        for i in (1, 4):
            bars[i]["repeat_start"] = True
            bars[i+1]["repeat_end"] = True
        self.assertEqual(play_order(bars), [0, 1, 2, 1, 2, 3, 4, 5, 4, 5, 6])

    def test_invalid_repeat(self):
        with self.assertRaises(ValueError):
            play_order([dict(number=1, repeat_start=True)])

    def test_repeated_lyrics_and_source(self):
        event = dict(measure=1, x=10, y=10, pitch="C4", offset=0, kind="note",
                     beats=4, written="C4", alter=0, lyric="봄")
        system = dict(page=1, system=1, staff=dict(top=20), notes=[event], rests=[],
                      meter="4/4", measures=[dict(number=1, beats=4, expected=4, rhythm="ok", left=0)])
        with tempfile.TemporaryDirectory() as d:
            book = load_workbook(save_workbook(Path(d)/"song.pdf", [system], [1, 1]))
            self.assertEqual([c.value for c in book.active["D"]], ["lyrics", "봄", "봄"])
            self.assertEqual(book["원본 대조"].max_row, 2)
            self.assertEqual(book["연주 순서"]["C3"].value, 2)

    def test_cross_bar_chain_preserves_positions_and_repeats(self):
        from gyetojeong_file.gyetojeong import read_score, timeline
        notes = [dict(measure=i, offset=0, x=10*i, y=20, kind='note', beats=4,
                      written='C4', midi=60, alter=0, tie_in=i>1, tie_out=i<3)
                 for i in (1, 2, 3)]
        bars = [dict(number=i, beats=4, expected=4, rhythm='ok', left=0) for i in (1, 2, 3)]
        system = dict(page=1, system=1, staff=dict(top=20), notes=notes, rests=[],
                      meter='4/4', measures=bars)
        locations = []
        with tempfile.TemporaryDirectory() as d:
            path = save_workbook(Path(d)/'song.pdf', [system], [1, 2, 3]*2, locations)
            events = read_score(path, 0)
        self.assertEqual([p[2] for p in locations], [10, 20, 30]*2)
        self.assertEqual([e.measure for e in events], ['1', '2', '3']*2)
        beats, labels, _ = timeline(events, 0, '4/4')
        self.assertEqual(list(labels.values()), ['1', '2', '3']*2)
        self.assertEqual([i for i, b in enumerate(beats) if b], [0, 1, 12, 13])
