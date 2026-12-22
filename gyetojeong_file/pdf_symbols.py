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


def legacy_char(c, raw=False):
    """A PDF may expose the original music-font byte as Latin-1 or Windows PUA."""
    code = ord(c)
    if 0xF020 <= code <= 0xF0FF:
        code -= 0xF000
    elif not raw or not 0x80 <= code <= 0xFF:
        return c
    return bytes([code]).decode("mac_roman")


def recover_music_fonts(spans, staves=()):
    """Decode anonymous Windows subsets only when clef and note evidence agree."""
    candidates = {}
    for span in spans:
        name = span["font"]
        if re.fullmatch(r"tte[0-9a-f]{6,}(?:t?00)?", family(name)):
            candidates.setdefault(name, []).append(span)
    for group in candidates.values():
        chars = [char for span in group for char in span["chars"]]
        decoded = [legacy_char(char["c"]) for char in chars]
        clefs = [char["origin"] for char, c in zip(chars, decoded) if c in ("&", "?")]
        if not clefs:
            continue
        # Keep real Unicode intact. Only convert high bytes when the PDF
        # exposes MacRoman character codes (e.g. CF for a black notehead).
        if not any(c in ("œ", "˙") for c in decoded):
            # A raw WinAnsi 0x9C also encodes œ. Do not decode it as
            # MacRoman ú when it is the only notehead encoding.
            codes = [ord(char["c"]) for char in chars]
            if any(c in (0x9C, 0xF09C) for c in codes) and 0xCF not in codes:
                decoded = ["œ" if c in (0x9C, 0xF09C) else value
                           for c, value in zip(codes, decoded)]
            else:
                decoded = [legacy_char(char["c"], True) for char in chars]
        heads = [char["origin"] for char, c in zip(chars, decoded) if c in ("œ", "˙", "w")]
        if not heads:
            continue
        if len(heads) < 3 or all(c not in ("œ", "˙") for c in decoded):
            # Sparse pages can contain a single whole note. Require a clef
            # at the staff start and at least one head on that same staff.
            if not any(any(s.left <= x < s.left+4*s.gap and
                           min(abs(y-s.top-k*s.gap) for k in (1, 3)) < .5*s.gap
                           for x, y in clefs)
                       and any(s.left+4*s.gap < x < s.right and -5 < (y-s.top)/s.gap < 7
                               for x, y in heads) for s in staves):
                continue
        for span in group:
            span["font"] = "OpusStd"
        for char, c in zip(chars, decoded):
            char["c"] = c


def music_span(span):
    name = family(span['font'])
    return name == 'guitarpro5' or name in LEGACY or any(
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
                c = legacy_char(c)
                symbol = "™" if c == "." and font in FINALE else c
                if (c == "√" and font == "maestro") or (c == "“" and font == "opusspecial"):
                    symbol = "8va"
            if symbol:
                yield (*char['origin'], symbol)
