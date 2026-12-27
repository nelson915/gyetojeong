"""Small staff-relative symbol detector. Inference uses only the standard library."""

import json
import math
from functools import lru_cache
from pathlib import Path

MODEL = Path(__file__).with_name("symbols.json")
# Sample more densely near the head than at the tips of tall accidentals.
XS = tuple((i - 5.5) / 6 for i in range(12))
YS = (
    -1.5,
    -1.24,
    -1.0,
    -0.79,
    -0.61,
    -0.45,
    -0.32,
    -0.19,
    -0.08,
    0.08,
    0.19,
    0.32,
    0.45,
    0.61,
    0.79,
    1.0,
    1.24,
    1.5,
)

try:
    from math import sumprod
except ImportError:  # Python 3.9–3.11

    def sumprod(a, b):
        return sum(x * y for x, y in zip(a, b))


@lru_cache(maxsize=1)
def network():
    data = json.loads(MODEL.read_text(encoding="utf-8"))
    first, last = data["layers"]
    # Fold the light-to-ink conversion into the input weights.
    hidden = [([v / 255 for v in w], b) for w, b in zip(first["weights"], first["bias"])]
    output = list(zip(last["weights"], last["bias"], data["classes"]))
    return hidden, output


def classify(patch):
    hidden, output = network()
    values = [max(0.0, sumprod(row, patch) + bias) for row, bias in hidden]
    logits = [(sumprod(row, values) + bias, k) for row, bias, k in output]
    best, kind = max(logits)
    if kind == "background":
        return 0.0, kind
    return 1 / sum(math.exp(n - best) for n, k in logits), kind


class Detector:
    def __init__(self, pixels, width, staff):
        self.pixels = pixels
        self.width = width
        self.staff = staff
        self.g = staff.gap
        self.dx = [round(x * self.g) for x in XS]
        self.dy = [round(y * self.g) * width for y in YS]
        self.cache = {}

    def at(self, x, y, *, trim_clef=False):
        """Classify a candidate in page coordinates, without crossing page edges."""
        x, y = round(x), round(y)
        if (
            x + self.dx[0] < 0
            or x + self.dx[-1] >= self.width
            or y * self.width + self.dy[0] < 0
            or y * self.width + self.dy[-1] >= len(self.pixels)
        ):
            return 0.0, "background"
        center = y * self.width + x
        if trim_clef:
            # The tail of the clef can touch the first flat. Mask just the
            # left quarter of its window without changing ordinary scores.
            return classify(
                [
                    0.0 if i < 3 else 255.0 - self.pixels[center + j + offset]
                    for j in self.dy
                    for i, offset in enumerate(self.dx)
                ]
            )
        if center not in self.cache:
            xs = [center + i for i in self.dx]
            self.cache[center] = classify([255.0 - self.pixels[j + i] for j in self.dy for i in xs])
        return self.cache[center]

    def meter(self):
        """Require both stacked digits and a supported time signature."""
        staff, g = self.staff, self.g
        choices = []
        for i in range(16, min(68, int(5 * (staff.right - staff.left) / g))):
            x = staff.left + i * g / 5
            p, a = self.at(x, staff.top + g)
            if p < 0.9 or not a.startswith("time_"):
                continue
            q, b = self.at(x, staff.top + 3 * g)
            if q < 0.9 or not b.startswith("time_"):
                continue
            name = a[-1] + "/" + b[-1]
            if name in ("2/4", "3/4", "4/4", "6/8"):
                choices.append((min(p, q), x, name))
        if choices:
            _, x, name = max(choices)
            return x + g, name
        return staff.left + 3.3 * g, None

    def signature(self, start):
        return self.signature_span(start)[0]

    def signature_span(self, start):
        """Check for an ordered run of key signs between clef and time digits."""
        from gyetojeong_file.pdf_notes import KEY_ROWS

        g = self.g
        results = []
        for symbol, kind, sign in [("#", "sharp", 1), ("b", "flat", -1)]:
            x = self.staff.left + 2.8 * g
            count = 0
            for index, step in enumerate(KEY_ROWS[symbol]):
                y = self.staff.top + step * g / 2
                limit = min(start - 1.8 * g, x + (3.2 if index == 0 else 1.35) * g)
                # Tight kerning can leave only one or two good pixel columns.
                # Check the nearest staff position before trying a small offset.
                found = None
                for shift in (0, -0.1, 0.1):
                    for col in range(round(x), round(limit), max(1, round(g / 17))):
                        probability, name = self.at(col, y + shift * g)
                        if probability > 0.995 and name == kind:
                            found = col
                            break
                    if found is not None:
                        break
                if found is None and not index and kind == "flat":
                    stop = min(limit, self.staff.left + 4.3 * g)
                    for col in range(round(x), round(stop)):
                        p, name = self.at(col, y, trim_clef=True)
                        if name == kind and p > 0.995:
                            found = col
                            break
                if found is None:
                    break
                count += 1
                x = found + 0.78 * g
            if count:
                results.append((sign * count, x))
        value, end = results[0] if len(results) == 1 else (0, None)
        # A single accidental could belong to the first note.
        return value, end if abs(value) >= 2 else None

    def heads(self, x, a, b):
        g, top = self.g, self.staff.top
        hits = []
        for side, end, tip in [(-1, b, a), (1, a, b)]:
            cx = x + side * 0.56 * g
            for step in range(-1, 3):
                pos = round(2 * (end - top) / g) + step * side
                y = top + pos * 0.5 * g
                if (y - tip) * side > -1.7 * g:
                    continue
                p, k = self.at(cx, y)
                if k in ("head_black", "head_half") and p > 0.9:
                    hits.append((p, cx, y, tip, side, k))
        if not hits:
            return None
        # Both sides of a shared stem can score almost 1. Keep the
        # highest printed pitch among strong detections on that stem.
        best = max(hits)
        p, cx, cy, tip, side, k = min(
            (h for h in hits if h[4] == best[4] and h[0] >= best[0] - 0.05),
            key=lambda h: (h[2], -h[0]),
        )
        if side == -1:
            y = cy - g
            while y > tip + 1.65 * g:
                prob, kind = self.at(cx, y)
                if kind == k and prob > 0.96:
                    cy = y
                y -= g * 0.5
        return p, cx, cy, tip, side, k

    def symbols(self, start, marks, rests, signs):
        """Scan the middle space for rests, and the left of each head for accidentals."""
        g, staff = self.g, self.staff
        mid = staff.top + 2 * g
        result = [r for r in rests if r[0] >= start and r[2] not in (1, 0.5)]
        for x in range(round(start), round(staff.right), max(1, round(g * 0.22))):
            if any(abs(x - u - 0.6 * g) < 0.85 * g for u, _, _ in marks):
                continue
            p, k = self.at(x, mid)
            if p < 0.98 or not k.startswith("rest_"):
                continue
            if all(abs(x - u) > 0.75 * g for u, _, _ in result):
                result.append((x, mid, 1 if k == "rest_quarter" else 0.5))
        accidentals = [s for s in signs if s[0] >= start]
        for x, y, _ in marks:
            options = []
            for i in range(3, 10):
                cx = x - i * g * 0.2
                if cx < start:
                    break
                p, k = self.at(cx, y)
                if p > 0.99 and k in ("sharp", "flat", "natural"):
                    options.append((p, cx, k))
            if options:
                _, cx, k = max(options)
                accidentals = [
                    s for s in accidentals if abs(s[0] - cx) > g or abs(s[1] - y) > g * 0.25
                ]
                accidentals.append((cx, y, {"sharp": "#", "flat": "b", "natural": "n"}[k]))
        return sorted(result), accidentals

    def triplets(self, notes, tips, bars, directions):
        """Require a printed 3 on the common beam of three adjacent eighth notes."""
        g = self.g
        for i in range(1, len(notes) - 1):
            group = notes[i - 1 : i + 2]
            if not all(n[2] == 0.5 and n in tips for n in group):
                continue
            if any(group[0][0] < x < group[2][0] for x in bars):
                continue
            (xa, ya, d), (x, y, e), (xb, yb, f) = [tips[n] for n in group]
            if not d == e == f or abs(x - (xa + xb) / 2) > 0.65 * g or abs(ya - yb) > 0.6 * g:
                continue
            if any(
                p > 0.97 and k == "triplet"
                for p, k in (self.at((xa + xb) / 2, y + d * h * g) for h in (1.1, 1.0, 1.25, 1.3, 1.35))
            ):
                for j, n in enumerate(group, i - 1):
                    notes[j] = (n[0], n[1], 1 / 3)
                    directions[notes[j]] = directions[n]
