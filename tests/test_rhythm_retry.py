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
