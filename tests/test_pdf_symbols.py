import unittest

import pymupdf

from gyetojeong_file.pdf_notes import detect_staves, header, page_drawings
from gyetojeong_file.pdf_symbols import music_span, symbols_from_spans


def span(font, text):
    return dict(font=font, chars=[dict(origin=(i, 20), c=c) for i, c in enumerate(text)])


def tokens(font, text):
    return [s for x, y, s in symbols_from_spans([span(font, text)])]


class ScoreFonts(unittest.TestCase):
    def test_standard_symbols_are_independent_of_family(self):
        for name in ('ABCDEF+Bravura', 'Leland', 'OpaqueSubset'):
            self.assertEqual(tokens(name, '\ue050\ue089\ue088\ue0a2\ue0a3\ue0a4\ue260\ue261\ue262'),
                             list('&98w˙œbn#'))
            self.assertEqual(tokens(name, '\ue1e7\ue240\ue243\ue245\ue4e8\ue883\ue043'),
                             ['™', 'j', 'K', 'L', '𝅀', 'triplet', 'repeatDots'])
            self.assertEqual(tokens(name, '𝄞♭𝅘𝄽'), list('&bœŒ'))

    def test_legacy_subset_names_and_lyrics(self):
        for name in ('ABCDEF+Helsinki Std', 'Inkpen2Std', 'RepriseStd', 'OpusStd-Regular'):
            self.assertEqual(tokens(name, '&œw'), list('&œw'))
        for name in ('Maestro', 'Jazz', 'Petrucci', 'EngraverFontSet', 'Broadway Copyist'):
            self.assertEqual(tokens(name, '\uf026\uf0ee.'), list('&Ó™'))
        for name in ('OpusChordsStd', 'JazzText', 'Arial', 'TimesNewRomanPSMT'):
            lyrics = span(name, '4 & w b œ #')
            self.assertFalse(music_span(lyrics))
            self.assertEqual(list(symbols_from_spans([lyrics])), [])

    def test_short_system_with_separate_strokes_and_piano_connector(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=800, height=400)
            shape = page.new_shape()
            for top in (60, 180):
                for y in range(top, top+41, 10):
                    for x in (40, 160):
                        shape.draw_line((x, y), (x+120, y))
            shape.draw_line((40, 60), (40, 180))
            shape.draw_line((40, 180), (40, 220))
            shape.finish()
            shape.commit()
            rects = [d['rect'] for d in page_drawings(page)]
        self.assertFalse(list(detect_staves(rects, 800)))
        marks = [(48, 90, '&'), (92, 80, 'common'), (48, 190, '?')]
        upper, lower = detect_staves(rects, 800, marks)
        self.assertEqual((upper.right, upper.gap, upper.accompaniment), (280, 10, False))
        self.assertTrue(lower.accompaniment)
        self.assertEqual(header(upper, marks, None), (0, '4/4', 92))
