import unittest

from pymupdf import Rect

from gyetojeong_file.pdf_notes import Staff, note_heads, symbols_from_spans
from gyetojeong_file.pdf_rhythm import apply_triplets, highest_notes, read_length
from gyetojeong_file.pdf_score import lyric_tokens


class MaestroTests(unittest.TestCase):
    def test_marks_only_in_music_fonts(self):
        chars = [dict(origin=(x, 20), c=c) for x, c in enumerate("œ.\uf0ee")]
        spans = [dict(font=f, chars=chars) for f in ("ABC+Maestro", "Helvetica")]
        self.assertEqual(list(symbols_from_spans(spans)),
                         [(0, 20, "œ"), (1, 20, "™"), (2, 20, "Ó")])

    def test_high_ledger_note(self):
        staff = Staff(0, 100, 50, 4)
        notes = list(note_heads(staff, [(25, 34, "œ")]))
        self.assertEqual(notes[0]["written"], "G6")

    def test_third_beam(self):
        stem = Rect(20, 20, 20, 40)
        beams = [Rect(20, y, 50, y+2) for y in (39, 36, 33)]
        self.assertEqual(read_length(dict(x=20, y=20, symbol="œ"), [stem], beams, [], 4), .125)

    def test_triplets_require_number_and_consistent_meter(self):
        events = [dict(x=i*10+20, beats=.5) for i in range(6)]
        labels = [(28, 37, 32, 42, "3"), (58, 37, 62, 42, "3")]
        apply_triplets(events, labels[:1], 10, 4, '2/4')
        apply_triplets(events, labels, 10, 4, '3/4')
        self.assertEqual([n["beats"] for n in events], [.5]*6)
        apply_triplets(events, labels, 10, 4, '2/4')
        self.assertEqual([n["beats"] for n in events], [1/3]*6)

    def test_chord_uses_shared_stem_and_marks_selection(self):
        high = dict(x=20, y=18, measure=2, symbol="œ", beats=None)
        low = dict(high, y=26, beats=1)
        next_note = dict(low, x=26)
        self.assertEqual(highest_notes([high, low, next_note], 4), [high, next_note])
        self.assertTrue(high["chord"])
        self.assertEqual(high["beats"], 1)

    def test_tempo_not_lyrics(self):
        span = dict(font="Times", origin=(10, 35), chars=[dict(c=c) for c in 'rit.'])
        self.assertEqual(list(lyric_tokens([span], dict(top=10, gap=4))), [])
