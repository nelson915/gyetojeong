import unittest

from pymupdf import Rect

from gyetojeong_file.pdf_rhythm import check_measure, connect, read_length, read_system


def note(x):
    return dict(x=x, y=20, symbol="œ", written="C5", pitch="C5", midi=72,
                measure=1, kind="note", pitch_source="key", alter=0)


def system(*notes):
    return dict(staff=dict(top=10, gap=4, right=100), notes=list(notes), rests=[],
                meter="4/4", measures=[dict(number=1, left=0, right=100)])


class RhythmTests(unittest.TestCase):
    def test_beams_and_flag(self):
        stems = [Rect(20, 20, 20, 34), Rect(40, 20, 40, 34)]
        beams = [Rect(20, 32, 40, 34), Rect(35, 30, 40, 32)]
        self.assertEqual(read_length(note(20), stems, beams, [], 4), .5)
        self.assertEqual(read_length(note(40), stems, beams, [], 4), .25)
        self.assertEqual(read_length(note(20), stems, [], [(20, 31, "J")], 4), .5)

    def test_dotted_note_and_rests(self):
        s = system(note(20))
        read_system(s, [dict(type="s", rect=Rect(20, 20, 20, 34))],
                    [(28, 20, "™"), (40, 18, "‰"), (70, 18, "Ó")])
        self.assertEqual(s["notes"][0]["beats"], 1.5)
        self.assertEqual([r["offset"] for r in s["rests"]], [1.5, 2])
        self.assertEqual(s["measures"][0]["rhythm"], "ok")

    def test_whole_bar_rest(self):
        s = system()
        s["meter"] = "3/4"
        read_system(s, [], [(25, 18, "∑")])
        self.assertEqual(s["rests"][0]["beats"], 3)

    def test_missing_stem_not_assumed_quarter(self):
        s = system(note(20))
        read_system(s, [], [])
        self.assertTrue(s["notes"][0]["review"])
        self.assertEqual(s["measures"][0]["rhythm"], "unknown")

    def test_mismatch_and_pickup(self):
        for number, status in [(0, "pickup"), (1, "mismatch")]:
            bar = dict(number=number)
            check_measure(bar, [dict(beats=.5)], "4/4")
            self.assertEqual(bar["rhythm"], status)
            self.assertEqual(bar["beats"], .5)

    def test_cross_system_tie(self):
        a, b = note(90), note(20)
        prev = connect(system(a), None, [Rect(93, 15, 99, 17)])
        connect(system(b), prev, [Rect(10, 15, 23, 17)])
        self.assertTrue(a["tie_out"] and b["tie_in"])

    def test_rest_breaks_tie(self):
        a, b = note(20), note(60)
        b["pitch_source"] = "tie"
        s = system(a, b)
        s["rests"] = [dict(x=40, kind="rest")]
        connect(s, None, [])
        self.assertFalse(b["tie_in"])
        self.assertFalse(a["tie_out"])

    def test_graces_preserve_pitch_order_without_consuming_beats(self):
        a, b, main = note(10), note(18), note(30)
        a.update(grace=True, pitch="D5")
        b.update(grace=True, pitch="Eb5")
        main["symbol"] = "w"
        s = system(a, b, main)
        read_system(s, [], [])
        self.assertEqual(s["notes"], [main])
        self.assertEqual(main["grace_pitches"], ["D5", "Eb5"])
        self.assertEqual((main["offset"], main["beats"]), (0, 4))

    def test_uncertain_grace_not_removed_from_incomplete_measure(self):
        a, b = note(10), note(30)
        a["grace"] = True
        b["symbol"] = "˙"
        s = system(a, b)
        read_system(s, [], [])
        self.assertEqual(len(s["notes"]), 2)
        self.assertEqual(s["measures"][0]["rhythm"], "unknown")

    def test_chord_tie_chain_carries_until_explicit_natural(self):
        a, b, c, d = [note(x) for x in (10, 30, 50, 70)]
        a.update(chord=True, midi=73, pitch="C#5", alter=1)
        b.update(chord=True, measure=2)
        c.update(chord=True, measure=3)
        d.update(chord=True, measure=3, accidental="n")
        connect(system(a, b, c, d), None, [Rect(x+3, 15, x+23, 17) for x in (10, 30, 50)])
        self.assertEqual([n["midi"] for n in (a, b, c, d)], [73, 73, 73, 72])
        self.assertTrue(a["tie_out"] and b["tie_in"] and b["tie_out"] and c["tie_in"])
        self.assertFalse(c["tie_out"] or d["tie_in"])

    def test_split_tie_continues_inside_next_system(self):
        a, b, c = note(90), note(20), note(40)
        a.update(midi=73, pitch="C#5", alter=1)
        prev = connect(system(a), None, [Rect(93, 15, 99, 17)])
        connect(system(b, c), prev, [Rect(10, 15, 23, 17), Rect(23, 15, 43, 17)])
        self.assertEqual((b["midi"], c["midi"]), (73, 73))
        self.assertTrue(b["tie_in"] and b["tie_out"] and c["tie_in"])

    def test_piano_crossing_preserves_up_stems_before_chord_reduction(self):
        def read(paired, incomplete=False):
            voices, lines = [], []
            for x, high, low in [(10, 12, 24), (30, 14, 22), (50, 20, 12), (70, 14, 22)]:
                voices.extend([dict(note(x), y=y) for y in sorted([high, low])])
                lines.append(dict(type='s', rect=Rect(x+5.2, high-14, x+5.2, high)))
                if x != 70 or not incomplete:
                    lines.append(dict(type='s', rect=Rect(x, low, x, low+14)))
            score = dict(system(*voices), paired=paired)
            read_system(score, lines, [])
            return score['notes']

        chosen = read(True)
        self.assertEqual([n['y'] for n in chosen], [12, 14, 20, 14])
        self.assertTrue(all('기둥' in n['voice_review'] for n in chosen))
        self.assertEqual([n['beats'] for n in chosen], [1]*4)
        for fallback in [read(False), read(True, incomplete=True)]:
            self.assertEqual([n['y'] for n in fallback], [12, 14, 12, 14])
