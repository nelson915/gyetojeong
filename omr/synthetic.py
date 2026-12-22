"""Compose independent reference parts, then engrave them with SMuFL glyphs."""

from functools import cache
from pathlib import Path
from random import Random

import pymupdf
from PIL import ImageFont

FONTS = Path(__file__).with_name("fonts")
CLASSES = (
    "treble",
    "bass",
    "time_digit",
    "barline",
    "head_black",
    "head_half",
    "head_whole",
    "stem",
    "beam",
    "flag_eighth",
    "dot",
    "triplet",
    "rest_quarter",
    "rest_eighth",
    "sharp",
    "flat",
    "natural",
)
# Durations in 24ths of a quarter note. A group is beamed when possible.
BEATS = ((24,), (12, 12), (6, 6, 6, 6), (8, 8, 8))
METERS = ("4/4", "3/4", "4/4", "2/4", "4/4", "6/8")
LETTERS = "CDEFGAB"


def rhythm(rng, meter, bar):
    num = int(meter[0])
    if meter == "6/8":
        return [rng.choice(((12, 12, 12), (36,), (24, 12), (12, 24))) for _ in range(2)]
    if bar == 0:
        return [(24,)] * num
    if bar == 1:
        return [(12, 12)] + [rng.choice(BEATS[:2]) for _ in range(num - 1)]
    if bar == 2:
        return [rng.choice(BEATS[2:])] + [rng.choice(BEATS) for _ in range(num - 1)]
    if num == 4 and rng.random() < 0.25:
        return [(96,)]
    return [rng.choice(((48,), (36, 12)))] + [rng.choice(BEATS[:2]) for _ in range(num - 2)]


def key_alter(step, key):
    order = "FCGDAEB" if key > 0 else "BEADGCF"
    return (1 if key > 0 else -1) if LETTERS[step % 7] in order[: abs(key)] else 0


def tone(step, alter):
    midi = 60 + 12 * (step // 7) + (0, 2, 4, 5, 7, 9, 11)[step % 7] + alter
    return {"step": step, "alter": alter, "midi": midi}


def compose(seed, index):
    """Generate pitches without reading the PDF or invoking the recognizer."""
    rng = Random(seed)
    meter = METERS[index % len(METERS)]
    key = (0, 1, -1, 0, 2, 0, 0, -2)[index // 2 % 8]
    piano = index % 4 in (1, 2)
    bars = []
    step = rng.randint(3, 9)
    patterns = [0, 1, 2, 3]
    if index % 5 == 0:
        patterns = [0, 0, 1, 3]
    elif index % 5 == 1:
        patterns = [0, 1, 1, 2]
    rng.shuffle(patterns)
    for bar in patterns:
        active = {}
        melody, bass = [], []
        for group, durations in enumerate(rhythm(rng, meter, bar)):
            for j, length in enumerate(durations):
                event = {"units": length, "group": group, "tones": []}
                melody.append(event)
                if bar == 1 and (group, j) == (0, 0) and length in (12, 24):
                    continue
                if bar == 1 and group == 1 and length == 24 and meter != "6/8":
                    continue
                step = max(2, min(11, step + rng.choice((-3, -2, -1, 1, 2, 3))))
                if bar == 1 and group == 0 and j == 1 and key:
                    # Cancel a real key signature, not a redundant natural.
                    step = 3 if key > 0 else 6
                sign = active.get(step, key_alter(step, key))
                if bar == 1 and group == 0 and j == 1:
                    sign = 0 if sign else rng.choice((-1, 1))
                    active[step] = sign
                    event["accidental"] = sign
                event["tones"].append(tone(step, sign))
                if piano and (bar == 0 and group % 2 == 0 or bar in (2, 3) and rng.random() < 0.15):
                    low = step - 2
                    event["tones"].append(tone(low, key_alter(low, key)))
        if piano:
            beat = 36 if meter == "6/8" else 24
            for i in range(sum(n["units"] for n in melody) // beat):
                low = rng.randint(-9, -4)
                bass.append({"units": beat, "group": i, "tones": [tone(low, key_alter(low, key))]})
        bars.append({"melody": melody, "bass": bass})
    return {"meter": meter, "key": key, "piano": piano, "bars": bars}


@cache
def glyph_bounds(font, code):
    # Measure isolated ink at high resolution. PDF text bboxes include
    # ascenders/descenders of the entire font and are unsuitable as labels.
    face = ImageFont.truetype(FONTS / (font + ".otf"), 400)
    mask, (x, y) = face.getmask2(chr(code), anchor="ls")
    x0, y0, x1, y1 = mask.getbbox()
    return (x + x0) / 100, (y + y0) / 100, (x + x1) / 100, (y + y1) / 100


class Engraver:
    """Coordinates in staff spaces. Each recorded box encloses one printed object."""

    def __init__(self, page, font, gap):
        self.page, self.font, self.gap = page, font, gap
        self.boxes = []
        page.insert_font(fontname="Music", fontfile=str(FONTS / (font + ".otf")))

    def box(self, kind, x0, y0, x1, y1):
        self.boxes.append((kind, tuple(v * self.gap for v in (x0, y0, x1, y1))))

    def glyph(self, kind, code, x, y):
        a, b, c, d = glyph_bounds(self.font, code)
        # Some SMuFL time digits span almost four spaces on their own.
        # Keep numerator and denominator separate, including in the labels.
        scale = 2 / (d - b) if kind == "time_digit" and d - b > 2.15 else 1
        self.page.insert_text(
            (x * self.gap, y * self.gap), chr(code), fontsize=4 * scale * self.gap, fontname="Music"
        )
        a, b, c, d = (v * scale for v in (a, b, c, d))
        self.box(kind, x + a, y + b, x + c, y + d)
        return c

    def line(self, x0, y0, x1, y1, width=0.1, kind=None):
        self.page.draw_line(
            (x0 * self.gap, y0 * self.gap), (x1 * self.gap, y1 * self.gap), width=width * self.gap
        )
        if kind:
            self.box(
                kind, min(x0, x1) - width / 2, min(y0, y1), max(x0, x1) + width / 2, max(y0, y1)
            )

    def staff(self, top, width, score, bass):
        for i in range(5):
            self.line(2, top + i, width - 2, top + i)
        self.glyph(
            "bass" if bass else "treble", 0xE062 if bass else 0xE050, 2.5, top + (1 if bass else 3)
        )
        key = score["key"]
        for i, row in enumerate(((0, 1.5) if key > 0 else (2, 0.5))[: abs(key)]):
            self.glyph(
                "sharp" if key > 0 else "flat",
                0xE262 if key > 0 else 0xE260,
                6 + i * 1.35,
                top + row + int(bass),
            )
        for dy, digit in zip((1, 3), score["meter"].split("/")):
            self.glyph("time_digit", 0xE080 + int(digit), 6.5 + 1.35 * abs(key), top + dy)

    def group(self, notes, top, bass):
        # E4 and G2 are the bottom lines of the two clefs.
        bottom = -10 if bass else 2
        rows = [[top + 4 - (t["step"] - bottom) / 2 for t in n["tones"]] for x, n in notes]
        beam = len(notes) > 1 and all(rows) and all(n["units"] <= 12 for x, n in notes)
        tips = []
        for (x, n), ys in zip(notes, rows):
            length = n["units"]
            if not ys:
                kind, code = ("rest_quarter", 0xE4E5) if length == 24 else ("rest_eighth", 0xE4E6)
                self.glyph(kind, code, x, top + 2)
                continue
            if "accidental" in n:
                a = n["accidental"]
                self.glyph(("flat", "natural", "sharp")[a + 1], 0xE261 + a, x - 1.35, ys[0])
            style = 2 if length == 96 else 1 if length == 48 else 0
            for y in ys:
                if y <= top - 1 or y >= top + 5:
                    line_y = top - 1 if y < top else top + 5
                    self.line(x - 0.25, line_y, x + 1.7, line_y, 0.15)
                w = self.glyph(
                    ("head_black", "head_half", "head_whole")[style], 0xE0A4 - style, x, y
                )
            if length == 36:
                y = ys[0] - 0.5 if ys[0] % 1 == 0 else ys[0]
                self.glyph("dot", 0xE1E7, x + w + 0.38, y)
            if length == 96:
                continue
            group_y = [y for chord in rows for y in chord] if beam else ys
            up = (max(group_y) + min(group_y)) / 2 > top + 2
            stem = x + w - 0.055 if up else x + 0.055
            tip = min(group_y) - 3.5 if up else max(group_y) + 3.5
            self.line(stem, max(ys) if up else min(ys), stem, tip, 0.11, "stem")
            if beam:
                tips.append(stem)
            elif length == 12:
                self.glyph("flag_eighth", 0xE240 if up else 0xE241, stem - 0.05, tip)
        if beam:
            for level in range(2 if length == 6 else 1):
                y = tip + (0.75 * level if up else -0.75 * level - 0.5)
                rect = (tips[0] - 0.055, y, tips[-1] + 0.055, y + 0.5)
                self.page.draw_rect(tuple(v * self.gap for v in rect), color=None, fill=(0, 0, 0))
                self.box("beam", *rect)
            if length == 8:
                self.glyph(
                    "triplet", 0xE883, (tips[0] + tips[-1]) / 2 - 0.6, tip + (-0.4 if up else 1.9)
                )


def engrave(score, font, gap, path):
    sizes = [max(18, 4 + len(b["melody"]) * 4.1) for b in score["bars"]]
    edges = [11 + abs(score["key"]) * 1.35]
    for size in sizes:
        edges.append(edges[-1] + size)
    width = edges[-1] + 2
    top = 10
    height = 24 + 13 * int(score["piano"])
    with pymupdf.open() as doc:
        page = doc.new_page(width=width * gap, height=height * gap)
        pen = Engraver(page, font, gap)
        for x in [2] + edges[1:]:
            pen.line(x, top, x, height - 10, 0.14, "barline")
        for bass in range(1 + int(score["piano"])):
            y = top + 13 * bass
            pen.staff(y, width, score, bass)
            for bar, start, size in zip(score["bars"], edges, sizes):
                part = bar["bass" if bass else "melody"]
                groups = {}
                # Both hands share beat positions, including unequal subdivisions.
                lengths = [max(16, min(28, n["units"])) for n in bar["melody"]]
                onsets = [sum(lengths[:i]) for i in range(len(lengths))]
                times = [sum(n["units"] for n in bar["melody"][:i]) for i in range(len(lengths))]
                t = 0
                for n in part:
                    i = max(i for i, onset in enumerate(times) if onset <= t)
                    offset = onsets[i] + lengths[i] * (t - times[i]) / bar["melody"][i]["units"]
                    x = start + 2 + (size - 3) * offset / sum(lengths)
                    groups.setdefault(n["group"], []).append((x, n))
                    t += n["units"]
                for group in groups.values():
                    pen.group(group, y, bass)
        # Subsetting Petaluma can corrupt its CFF charstrings.
        if font != "Petaluma":
            doc.subset_fonts()
        doc.save(path, garbage=4, deflate=True, no_new_id=True)
        return pen.boxes
