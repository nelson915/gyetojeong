import unittest

from pymupdf import Rect

from gyetojeong_file.pdf_notes import Staff, apply_ottava, boundaries, split_barlines
from gyetojeong_file.pdf_rhythm import read_system


class PianoPDFTests(unittest.TestCase):
    def test_bar_must_reach_connected_lower_staff(self):
        upper = Staff(10, 400, 50, 5)
        lower = Staff(10, 400, 110, 5, True)
        lines = [Rect(x, 50, x, bottom) for x, bottom in [(100, 130), (200, 89), (300, 130)]]
        self.assertEqual(boundaries(upper, list(split_barlines([upper, lower], lines)), 40),
                         [10, 100, 300, 400])
        lower = Staff(10, 400, 110, 5)
        self.assertFalse(list(split_barlines([upper, lower], lines)))

    def test_chord_seconds_on_both_sides_and_long_stem(self):
        system = dict(staff=dict(gap=5, top=50), meter="6/8",
                      measures=[dict(number=2, left=10, right=160)],
                      notes=[dict(measure=2, x=x, y=y, symbol="œ") for x, y in
                             [(40, 37.5), (40, 47.5), (46, 50), (80, 60), (86, 57.5)]])
        stems = [dict(type="s", rect=Rect(x, y, x, end), items=[("l",)])
                 for x, y, end in [(46, 6, 49), (86, 40, 59)]]
        read_system(system, stems, [(54, 37.5, "™"), (94, 57.5, "™")])
        self.assertEqual([(n["y"], n["beats"]) for n in system["notes"]], [(37.5, 1.5), (57.5, 1.5)])
        self.assertEqual(system["measures"][0]["rhythm"], "ok")

    def test_nearby_independent_notes_do_not_merge(self):
        system = dict(staff=dict(gap=5, top=50), meter="2/4",
                      measures=[dict(number=2, left=10, right=160)],
                      notes=[dict(measure=2, x=x, y=y, symbol="œ") for x, y in
                             [(40, 55), (46, 57.5)]])
        stems = [dict(type="s", rect=Rect(x, y, x, y+15), items=[("l",)])
                 for x, y in [(40, 55), (46, 57.5)]]
        read_system(system, stems, [])
        self.assertEqual(len(system["notes"]), 2)

    def test_ottava_is_limited_by_extension(self):
        notes = [dict(x=x, written="A6") for x in (40, 80, 140)]
        apply_ottava(Staff(10, 200, 50, 5), notes, [(55, 25, '8va')], [Rect(70, 22, 120, 22)])
        self.assertEqual([n["written"] for n in notes], ["A6", "A7", "A6"])
