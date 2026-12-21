"""Normalize symbols before interpreting staff positions (SMuFL glyphnames.json)."""
import re

# The parser's internal tokens follow the original Opus reader. SMuFL maps by
# codepoint even when a PDF subset has an opaque or unfamiliar font name.
SMUFL = {
    0xE050: "&", 0xE062: "?", 0xE08A: "common",
    0xE0A2: "w", 0xE0A3: "˙", 0xE0A4: "œ",
    0xE260: "b", 0xE261: "n", 0xE262: "#",
    0xE044: "™", 0xE043: "repeatDots", 0xE1E7: "™",
    0xE883: "triplet",
    **{0xE080+i: str(i) for i in range(10)},
    **{0xE240+i: c for i, c in enumerate("jJkKlL")},
    **{0xE4E3+i: c for i, c in enumerate("∑ÓŒ‰≈𝅀")},
}
UNICODE = {
    "𝄞": "&", "𝄢": "?", "𝄴": "common", "𝄈": "repeatDots",
    "𝅘": "œ", "𝅗": "˙", "𝅝": "w", "𝅗𝅥": "˙", "𝅭": "™",
    "♭": "b", "♮": "n", "♯": "#",
    **{chr(0x1D13B+i): c for i, c in enumerate("∑ÓŒ‰≈𝅀")},
    **{chr(0x1D16E+i): c for i, c in enumerate("jkl")},
}

# Older Sibelius/Finale families use ordinary letters as glyphs. Never
# interpret these letters in a lyric or chord-symbol font.
SIBELIUS = {"opus", "opusspecial", "helsinki", "helsinkispecial", "inkpen2",
            "inkpen2special", "reprise", "reprisespecial"}
FINALE = {"maestro", "maestrowide", "petrucci", "jazz", "broadwaycopyist",
          "engraverfontset", "engravermt", "engraver"}
LEGACY = SIBELIUS | FINALE


def family(name):
    name = re.sub('[^a-z0-9]', '', name.split('+')[-1].lower())
    return re.sub(r'(regular|std|mt|psmt|plain|normal|bold|italic)+$', '', name)


def recover_music_fonts(spans):
    """Require both a clef and repeated legacy heads before trusting a Windows subset."""
    candidates = {}
    for span in spans:
        name = span['font']
        if re.fullmatch(r'tte[0-9a-f]{6,}t?00', family(name)):
            candidates.setdefault(name, []).extend(c['c'] for c in span['chars'])
    for name, chars in candidates.items():
        text = ''.join(bytes([ord(c)-0xF000]).decode('mac_roman')
                       if 0xF020 <= ord(c) <= 0xF0FF else c for c in chars)
        if '&' in text and text.count('œ') + text.count('˙') >= 3:
            for span in spans:
                if span['font'] == name:
                    span['font'] = 'OpusStd'


def music_span(span):
    return family(span['font']) in LEGACY or any(
        ord(c['c']) in SMUFL or c['c'] in UNICODE for c in span['chars'])


def symbols_from_spans(spans):
    for span in spans:
        font = family(span['font'])
        for char in span['chars']:
            c = char['c']
            code = ord(c)
            symbol = SMUFL.get(code) or UNICODE.get(c)
            if symbol is None and font in LEGACY:
                # Windows symbol fonts sometimes retain the original byte at F000.
                if 0xF020 <= code <= 0xF0FF:
                    c = bytes([code - 0xF000]).decode('mac_roman')
                symbol = "™" if c == "." and font in FINALE else c
                if (c == "√" and font == "maestro") or (c == "“" and font == "opusspecial"):
                    symbol = "8va"
            if symbol:
                yield (*char['origin'], symbol)
