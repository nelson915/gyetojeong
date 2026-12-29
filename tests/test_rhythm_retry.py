"""Small synthetic crops for the secondary raster pass, without user scores."""
import unittest

from PIL import Image, ImageDraw

from gyetojeong_file.pdf_notes import Staff
from gyetojeong_file.pdf_pixels import read_marks, read_symbols


class RhythmRetryTests(unittest.TestCase):
    def setUp(self):
        self.staff = Staff(20, 480, 100, 20)
        self.image = Image.new('L', (500, 300))
        self.draw = ImageDraw.Draw(self.image)
        for y in range(100, 181, 20):
            self.draw.line((20, y, 480, y), fill=1, width=2)

    def rows(self):
        data = self.image.tobytes()
        return [data[i:i+500] for i in range(0, len(data), 500)]

    def test_short_secondary_beam_near_stem(self):
        for x in (160, 225):
            self.draw.ellipse((x-24, 150, x, 170), fill=1)
            self.draw.line((x, 90, x, 160), fill=1, width=2)
        self.draw.rectangle((160, 90, 225, 99), fill=1)
        self.draw.rectangle((160, 105, 172, 114), fill=1)
        _, notes = read_marks(self.rows(), self.staff, detail=True)
        self.assertEqual([n[2] for n in notes], [.25, .5])

    def test_chord_above_half_rest(self):
        self.draw.rectangle((212, 130, 236, 140), fill=1)
        self.draw.rectangle((210, 52, 227, 80), fill=1)
        rests, _ = read_symbols(self.rows(), self.staff, [], detail=True)
        self.assertEqual([r[2] for r in rests], [2])

    def test_crowded_barline_beside_beamed_stem(self):
        self.draw.line((250, 100, 250, 180), fill=1, width=2)
        for x in (205, 237):
            self.draw.line((x, 110, x, 180), fill=1, width=2)
            self.draw.ellipse((x-24, 170, x, 190), fill=1)
        self.draw.rectangle((205, 110, 237, 119), fill=1)
        bounds, _ = read_marks(self.rows(), self.staff)
        self.assertEqual(len(bounds), 3)
        self.assertAlmostEqual(bounds[1], 250, delta=1)

    def test_whole_above_lower_voice_needs_rest(self):
        self.draw.ellipse((134, 80, 166, 100), fill=1)
        self.draw.ellipse((144, 82, 156, 98), fill=0)
        for x in (260, 360):
            self.draw.line((x, 130, x, 200), fill=1, width=2)
            self.draw.ellipse((x, 120, x+24, 140), fill=1)
        def lengths():
            _, notes = read_marks(self.rows(), self.staff, directions={}, detail=True, paired=True)
            return [n[2] for n in notes]
        self.assertEqual(lengths(), [1, 1])
        self.draw.rectangle((137, 190, 163, 200), fill=1)
        self.assertEqual(lengths(), [4])

    def test_dotted_sixteenth_needs_third_hook_for_32nd(self):
        for x in (155, 215):
            self.draw.ellipse((x, 100, x+24, 120), fill=1)
            self.draw.line((x, 110, x, 225), fill=1, width=2)
        for base in (225, 210):
            self.draw.rectangle((155, base-10, 215, base), fill=1)
        self.draw.ellipse((187, 106, 194, 113), fill=1)

        def lengths():
            return [n[2] for n in read_marks(self.rows(), self.staff)[1]]

        self.assertEqual(lengths(), [.375, .25])
        self.draw.rectangle((195, 185, 215, 195), fill=1)
        self.assertEqual(lengths(), [.375, .125])

    def test_rest_under_chord_label_requires_matching_classifier(self):
        from unittest.mock import Mock
        from gyetojeong_file.pdf_pixels import recover_rests
        self.draw.line([(209, 113), (221, 131), (210, 145), (222, 166)], fill=1, width=7)
        self.draw.rectangle((198, 58, 231, 77), fill=1)
        rows = self.rows()
        rests, _ = read_symbols(rows, self.staff, [])
        self.assertEqual(rests, [])
        detector = Mock()
        detector.at.return_value = (.999, 'head_half')
        recover_rests(rows, self.staff, [], rests, detector)
        self.assertEqual(rests, [])
        detector.at.return_value = (.999, 'rest_quarter')
        for _ in range(2):
            recover_rests(rows, self.staff, [], rests, detector)
        self.assertEqual([r[2] for r in rests], [1])

    def test_dense_chords_choose_top_edge_and_ignore_nearby_beam(self):
        for x, heads in [(135, [140, 160, 180]), (240, [150, 170]), (360, [160])]:
            for y in heads:
                self.draw.ellipse((x-25, y-11, x, y+11), fill=1)
            self.draw.line((x, 80, x, heads[-1]), fill=1, width=2)
        self.draw.rectangle((335, 80, 360, 89), fill=1)
        _, marks = read_marks(self.rows(), self.staff)
        self.assertEqual([(y, beats) for _, y, beats in marks], [(140, 1), (150, 1), (160, .5)])
