import unittest

from gyetojeong_file.pdf_score import needs_piano_draft
from gyetojeong_file.pdf_draft import prepare_draft, estimate, upper_voice
from gyetojeong_file.pdf_notes import Staff, header, meter_at, note_heads
from gyetojeong_file.pdf_symbols import recover_music_fonts, symbols_from_spans


class DraftTests(unittest.TestCase):
    def test_bass_clef_changes_and_flat_key(self):
        staff = Staff(10, 300, 80, 10)
        marks = [(12, 90, '?'), (45, 110, 'b'), (56, 95, 'b'), (100, 120, 'œ'),
                 (150, 110, '&'), (180, 120, 'œ')]
        self.assertEqual(header(staff, marks, '3/4', '?')[:2], (-2, '3/4'))
        self.assertEqual([n['written'] for n in note_heads(staff, marks)], ['G2', 'E4'])
        digits = [(204, 90, '2'), (203, 110, '4')]
        self.assertEqual(meter_at(staff, digits, 200), '2/4')
        self.assertIsNone(meter_at(staff, digits, 100))

    def test_anonymous_subset_needs_music_evidence(self):
        def span(text):
            return dict(font='TTEABCDEF0t00', chars=[dict(c=c, origin=(0, 0)) for c in text])
        lyrics = [span('A & B')]
        recover_music_fonts(lyrics)
        self.assertFalse(list(symbols_from_spans(lyrics)))
        score = [span('&'), span('œœ˙')]
        recover_music_fonts(score)
        self.assertEqual([c for _, _, c in symbols_from_spans(score)], list('&œœ˙'))

    def test_anonymous_legacy_encodings(self):
        for text, expected in [('&ÏÏúÎ', '&œœ˙Œ'), ('&œœ˙Ó', '&œœ˙Ó'),
                               ('\uf026\uf0cf\uf0cf\uf0fa', '&œœ˙'), ('&\uf09c\uf09c\uf09c', '&œœœ')]:
            with self.subTest(text=text):
                spans = [dict(font='ABCDEF+TTEABCDEF0t00',
                              chars=[dict(c=c, origin=(20, 30)) for c in text])]
                recover_music_fonts(spans)
                self.assertEqual(''.join(c for _, _, c in symbols_from_spans(spans)), expected)

    def test_sparse_subset_requires_staff_positions(self):
        staff = Staff(10, 300, 80, 10)
        spans = [dict(font='TTE123456t00', chars=[dict(c='&', origin=(15, 110)),
                                                 dict(c='w', origin=(70, 105))])]
        recover_music_fonts(spans)
        self.assertFalse(list(symbols_from_spans(spans)))
        recover_music_fonts(spans, [staff])
        self.assertEqual(list(symbols_from_spans(spans)), [(15, 110, '&'), (70, 105, 'w')])

    def test_automatic_draft_only_for_connected_staff_timing_issues(self):
        bar = dict(meter='3/4', rhythm='ok')
        system = dict(paired=True, meter='3/4', measures=[bar])
        self.assertFalse(needs_piano_draft([system]))
        bar['meter'] = '2/4'
        self.assertTrue(needs_piano_draft([system]))
        bar.update(meter='3/4', rhythm='mismatch')
        self.assertTrue(needs_piano_draft([system]))
        self.assertFalse(needs_piano_draft([dict(system, paired=False)]))
        bar['meter'] = '6/8'
        self.assertFalse(needs_piano_draft([system]))

    def test_voice_reduction_and_time_change(self):
        def note(x, length, up=True, measure=1):
            return dict(kind='note', x=x, y=10 if up else 20, measure=measure,
                        stem='up' if up else 'down', beats=length, symbol='œ')
        bars = [dict(number=1, meter='3/4', expected=3, rhythm='mismatch', review=False),
                dict(number=2, meter='2/4', expected=2, rhythm='unknown', review=False)]
        system = dict(meter='3/4', measures=bars, rests=[],
                      notes=[note(10, 1), note(16, .5, False), note(20, 1), note(30, 1),
                             note(40, None, measure=2), note(50, 1, measure=2)])
        prepare_draft([system])
        self.assertEqual([e['beats'] for e in system['notes']], [1]*5)
        self.assertIn('위 성부', system['notes'][0]['draft_review'])
        self.assertIn('리듬 추정', system['notes'][-1]['draft_review'])
        self.assertEqual([b['beats'] for b in bars], [3, 2])

    def test_fast_passages_keep_positive_lengths(self):
        for count in (5, 11, 64):
            events = [dict(beats=.125) for _ in range(count)]
            estimate(events, 3)
            self.assertTrue(all(e['beats'] >= .125 for e in events))
            self.assertAlmostEqual(sum(e['beats'] for e in events), max(3, count/8))


class MelodyTests(unittest.TestCase):
    def test_mixed_stems_with_interleaved_accompaniment(self):
        def note(x, y, stem, beats):
            return dict(kind='note', symbol='œ', x=x, y=y, stem=stem, beats=beats)
        notes = [note(10, 10, 'down', 1), note(40, 15, 'up', 1),
                 note(60, 50, 'down', .5), note(80, 20, 'up', 1),
                 note(100, 50, 'down', .5)]
        melody = [notes[i] for i in (0, 1, 3)]
        self.assertEqual(upper_voice(notes, 3, 10), melody)
        rest = dict(kind='rest', x=0, beats=1)
        self.assertEqual(upper_voice([rest]+notes, 4, 10), [rest]+melody)
        notes[2]['lyric'] = '봄'
        self.assertEqual(upper_voice(notes, 3, 10), notes)

    def test_chords_can_carry_melody_even_with_down_stems(self):
        notes = [dict(kind='note', symbol='œ', x=i*30, y=y, stem='down', beats=1)
                 for i, y in enumerate((10, 15, 50))]
        self.assertEqual(upper_voice(notes, 2, 10), notes)
        for n in notes[:2]:
            n['chord'] = True
        self.assertEqual(upper_voice(notes, 2, 10), notes[:2])
        notes[-1]['y'] = 20
        self.assertEqual(upper_voice(notes, 2, 10), notes)

    def test_upper_triplet_centered_on_beam_with_duplicate_labels(self):
        def make(x, y, length, stem):
            return dict(kind='note', x=x, y=y, beats=length, stem=stem, beams=1,
                        symbol='˙' if length == 2 else 'œ', measure=1)
        notes = [make(10, 10, 2, None), make(20, 40, .5, 'down')]
        notes += [make(x, 15, .5, 'up') for x in (40, 65, 90)]
        bar = dict(number=1, meter='3/4', expected=3, rhythm='mismatch', review=False,
                   triplet_labels=[(75, 0, 81, 10, '3')]*2)
        system = dict(staff=dict(top=20, gap=10), meter='3/4', measures=[bar], rests=[], notes=notes)
        prepare_draft([system])
        self.assertEqual([e['beats'] for e in system['notes']], [2, 1/3, 1/3, 1/3])
        self.assertNotIn('리듬 추정', system['notes'][0]['draft_review'])
