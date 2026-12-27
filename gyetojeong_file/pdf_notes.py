"""디지털 악보의 최상단 높은음자리표에서 음높이와 리듬을 판독한다."""
import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path


from gyetojeong_file.pdf_symbols import family, recover_music_fonts, symbols_from_spans
from gyetojeong_file.pdf_rhythm import connect, tied, read_system, save_workbook, timeline


@dataclass(frozen=True)
class Staff:
    left: float
    right: float
    top: float
    gap: float
    accompaniment: bool = False


def staff_lines(rects):
    """Join staff segments emitted separately for each measure by MuseScore."""
    segments = sorted((r for r in rects if r.width > 5 and r.height < 1),
                      key=lambda r: (r.y0, r.x0))
    lines = []
    for r in segments:
        if lines and abs(r.y0-lines[-1].y0) < .1 and abs(r.x0-lines[-1].x1) < 1:
            prev = lines[-1]
            lines[-1] = type(r)(prev.x0, prev.y0, r.x1, r.y1)
        else:
            lines.append(r)
    return lines


def detect_staves(rects, width, glyphs=()):
    # A short last system can occupy a small fraction of the page.
    clefs = [(x, y) for x, y, c in glyphs if c in ("&", "?")]
    lines = [r for r in staff_lines(rects) if r.width > width * .45 or
             any(r.x0 <= x < r.x1 and abs(y-r.y0) < r.width/2 for x, y in clefs)]
    connectors = [r for r in rects if r.width < 2 and r.height > 0]
    i = 0
    while i + 4 < len(lines):
        group = lines[i:i+5]
        first = group[0]
        gap = (group[-1].y0 - first.y0) / 4
        if gap <= 0 or any(abs(r.y0 - first.y0 - j * gap) > gap * .08
                           or abs(r.x0 - first.x0) > gap
                           or abs(r.x1 - first.x1) > gap
                           for j, r in enumerate(group)):
            i += 1
            continue
        if first.width <= width*.45 and not any(
                first.x0 <= x < first.x0+4*gap and first.y0 <= y <= first.y0+4*gap
                for x, y in clefs):
            i += 1
            continue
        i += 5
        # 왼쪽 세로줄이 이 오선보다 위에서 시작하면 같은 단의 반주다.
        joined = any(abs(r.x0 - first.x0) < gap and r.y0 < first.y0 - gap
               and r.y1 >= first.y0 - gap / 2 for r in connectors)
        yield Staff(first.x0, first.x1, first.y0, gap, joined)


def page_spans(page):
    import pymupdf
    blocks = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT &
                           ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
    return [s for block in blocks for line in block.get("lines", []) for s in line["spans"]]


def symbols(page):
    return symbols_from_spans(page_spans(page))


def nearest_staff(staves, y):
    def distance(staff):
        return max(staff.top - y, y - staff.top - 4*staff.gap, 0)
    return min(staves, key=distance)


def staff_clefs(staff, glyphs):
    positions = {"&": 3, "?": 1}
    return sorted((x, c) for x, y, c in glyphs if c in positions
                  and staff.left <= x < staff.right
                  and abs((y-staff.top)/staff.gap-positions[c]) < .5)


def note_heads(staff, glyphs, staves=(), *, guitar=False):
    # 높은음자리표 아래 첫 줄은 E4. 반 칸마다 한 음계씩 이동한다.
    bottom = staff.top + 4 * staff.gap
    clefs = staff_clefs(staff, glyphs)
    for x, y, symbol in sorted(glyphs):
        if symbol not in ("œ", "˙", "w") or not staff.left <= x <= staff.right:
            continue
        # 덧줄에 놓인 반주 음이 위 성부의 낮은 음으로 중복 집계되지 않도록 한다.
        if staves and nearest_staff(staves, y) != staff:
            continue
        steps = (bottom - y) * 2 / staff.gap
        if not (-7 if guitar else -6) <= round(steps) <= 19:
            continue
        clef = next((c for pos, c in reversed(clefs) if pos <= x), "&")
        bottom_step = 2*7+4 if clef == "?" else 4*7+2  # G2 or E4
        octave, index = divmod(bottom_step + round(steps), 7)
        yield dict(x=round(x, 2), y=round(y, 2), symbol=symbol,
                   written="CDEFGAB"[index] + str(octave),
                   review=abs(steps - round(steps)) > .2)


SEMITONES = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
SIGNS = {"b": -1, "n": 0, "#": 1}
# 높은음자리표의 맨 위 선에서 아래 방향으로 센 반 칸 수
KEY_ROWS = {"b": [4, 1, 5, 2, 6, 3, 7], "#": [0, 3, -1, 2, 5, 1, 4]}


def header(staff, glyphs, meter, clef="&", clef_x=None):
    gap = staff.gap
    marks = sorted((x, (y-staff.top)*2/gap, c) for x, y, c in glyphs
                   if staff.left <= x < staff.left + 18*gap and -2 <= (y-staff.top)*2/gap <= 9
                   and c not in (" ", "&", "?"))
    key = 0
    end = (staff.left if clef_x is None else clef_x) + 3*gap
    for x, row, c in marks:
        if (c not in KEY_ROWS or abs(key) == 7 or key * SIGNS[c] < 0
                or abs(row - KEY_ROWS[c][abs(key)] - (2 if clef == "?" else 0)) > .25 or x-end > 2*gap):
            break
        key += SIGNS[c]
        end = x
    for x, row, c in marks:
        if c == "common" and abs(row-4) < .5 and x > end:
            return key, "4/4", x
    digits = [(x, row, c) for x, row, c in marks if x > end and c.isdecimal()]
    if digits:
        parts = ["".join(c for _, row, c in digits if abs(row-r) < .25) for r in (2, 6)]
        if all(parts):
            meter = "/".join(parts)
            end = digits[-1][0]
    return key, meter, end


def meter_at(staff, glyphs, left):
    digits = [(x, (y-staff.top)/staff.gap, c) for x, y, c in glyphs
              if left <= x <= left+3*staff.gap and c.isdecimal()]
    for x, row, num in digits:
        if abs(row-1) < .15:
            for u, line, den in digits:
                if abs(x-u) < .35*staff.gap and abs(line-3) < .15 and den in ('4', '8'):
                    return num+'/'+den
    return None


def split_barlines(staves, rects):
    """Include the upper segment of a barline spanning a piano staff pair."""
    for upper, lower in zip(staves, staves[1:]):
        if not lower.accompaniment or upper.accompaniment:
            continue
        for r in rects:
            if (r.width < .5*upper.gap and abs(r.y0-upper.top) < .08*upper.gap
                    and abs(r.y1-lower.top-4*lower.gap) < .08*lower.gap):
                yield type(r)(r.x0, upper.top, r.x1, upper.top+4*upper.gap)


def boundaries(staff, rects, start, glyphs=()):
    gap = staff.gap
    # A beamed stem can span exactly all five lines. Check the attachment
    # side at each endpoint before treating it as a measure boundary.
    heads = [(x, y) for x, y, c in glyphs if c in ("œ", "˙")
             and min(abs(y-staff.top), abs(y-staff.top-4*gap)) < .12*gap]

    def attached(x):
        return any((abs(y-staff.top) < .12*gap and abs(x-u) < .2*gap)
                   or (abs(y-staff.top-4*gap) < .12*gap and 1.05*gap < x-u < 1.55*gap)
                   for u, y in heads)

    bars = sorted(r.x0 for r in rects if r.width < .5*gap
                  and abs(r.y0-staff.top) < .08*gap
                  and abs(r.y1-staff.top-4*gap) < .08*gap
                  and start + 3*gap < r.x0 < staff.right-1.5*gap and not attached(r.x0))
    result = [staff.left]
    for x in bars:
        if x-result[-1] > gap:
            result.append(x)
    return result + [staff.right]


def printed_numbers(staff, bounds, words):
    labels = {}
    for x0, _, x1, y, text, *_ in words:
        if text.isdecimal() and staff.gap < staff.top-y < 4*staff.gap:
            center = (x0+x1)/2
            i = min(range(len(bounds)-1), key=lambda j: abs(bounds[j]-center))
            if abs(bounds[i]-center) < 2*staff.gap:
                labels[i] = int(text)
    return labels


def assign_pitches(notes, signs, key, curves, gap):
    defaults = {letter: 1 if key > 0 else -1
                for letter in ("FCGDAEB" if key > 0 else "BEADGCF")[:abs(key)]}
    active = {}
    previous = None
    for n in notes:
        name = n["written"]
        if not previous or previous["measure"] != n["measure"]:
            active.clear()
        matches = [(x, c) for x, y, c in signs if 0 < n["x"]-x < 2*gap
                   and abs(y-n["y"]) < gap*.25 and x >= n["bar_start"]
                   and (not previous or x > previous["x"])]
        source = "measure" if name in active else "key"
        alteration = active.get(name, defaults.get(name[0], 0))
        if matches:
            _, mark = max(matches)
            n["accidental"] = mark
            active[name] = alteration = SIGNS[mark]
            source = "explicit"
        elif tied(previous, n, curves, gap):
            # 마디를 넘는 붙임줄의 끝 음에만 앞 음의 임시표를 유지한다.
            alteration = previous["alter"]
            source = "tie"
        midi = 12*(int(name[1:])+1) + SEMITONES[name[0]] + alteration
        n.update(alter=alteration, pitch=name[0]+{-1:"b", 0:"", 1:"#"}[alteration]+name[1:],
                 midi=midi, pitch_source=source)
        previous = n


def page_drawings(page):
    """Split independent stroked lines packed into one PDF path."""
    import pymupdf
    resources = page.get_images()
    masks = {xref: mask for xref, mask, *_ in resources if mask}
    remaining = 4_000_000
    # Avoid hashing whole-page scans when there are no symbol-sized resources.
    has_tiles = any(4 <= w <= 256 and 4 <= h <= 256 for _, _, w, h, *_ in resources)
    for image in page.get_image_info(xrefs=True) if has_tiles else ():
        w, h = image['width'], image['height']
        if image['xref'] and 4 <= w <= 256 and 4 <= h <= 256:
            if w*h > remaining:
                break
            mask = masks.get(image['xref'])
            pix = pymupdf.Pixmap(page.parent, mask or image['xref'])
            if (mask or pix.alpha) and (pix.width, pix.height) == (w, h):
                remaining -= w*h
                yield dict(type='image', rect=pymupdf.Rect(image['bbox']), items=[],
                           mask=(w, h, pix.samples[pix.n-1::pix.n]))
    for drawing in page.get_drawings():
        items = drawing["items"]
        if drawing["type"] == "s" and len(items) > 1 and all(i[0] == "l" for i in items):
            for item in items:
                yield dict(type="s", items=[item], rect=pymupdf.Rect(item[1], item[2]).normalize())
        else:
            yield drawing


def apply_ottava(staff, notes, glyphs, rects):
    """Read a Maestro 8va with a horizontal extension above this staff."""
    g = staff.gap
    for x, y, symbol in glyphs:
        if symbol != "8va" or not 2*g < staff.top-y < 10*g:
            continue
        ends = [r.x1 for r in rects if r.height < .1*g and r.width > g
                and x+g < r.x0 < x+5*g and abs(r.y0-y) < 1.5*g]
        if ends:
            for note in notes:
                if x <= note["x"] <= max(ends):
                    note["written"] = note["written"][0] + str(int(note["written"][1:])+1)


def extract(path, on_system=None):
    import pymupdf
    with pymupdf.open(path) as doc:
        pages = ((page.rect.width, list(page_drawings(page)), page.get_text("words"),
                  page_spans(page)) for page in doc)
        return extract_pages(pages, on_system)


class RecognitionError(ValueError):
    """A different reader may recover missing notation."""


def guitar_pro_symbols(spans, staves, drawings):
    """Guitar Pro 5 prints the treble clef only once, then repeats the TAB pair."""
    chars = [ch for span in spans if family(span["font"]) == "guitarpro5"
             for ch in span["chars"]]
    if not any(c["c"] in ("A", "B", "=") for c in chars) or not staves or len(staves) % 2:
        return
    pairs = list(zip(staves[::2], staves[1::2]))
    if not all(not upper.accompaniment and tab.accompaniment and
               1.25 < tab.gap/upper.gap < 2 for upper, tab in pairs):
        return
    mapping = {"A": "˙", "B": "œ", "D": "#", "G": "n", "=": "w", "R": "≈", "M": "K"}
    for staff, _ in pairs:
        g = staff.gap
        yield staff.left, staff.top+3*g, "&"
        for drawing in drawings:
            r = drawing['rect']
            if (drawing['type'] == 'f' and 1 < r.width/g < 1.25
                    and .4 < r.height/g < .6):
                if abs(r.y1-staff.top-2*g) < .1*g:
                    yield r.x0, r.y1, "Ó"
                elif abs(r.y0-staff.top-g) < .1*g:
                    yield r.x0, r.y0, "∑"
        for char in chars:
            x, y = char["origin"]
            c = char["c"]
            step = round(2*(y-staff.top)/g)
            if not -11 <= step <= 15:
                continue
            if c == "C":
                yield x, staff.top+step*g/2, "mute"
            if c in mapping or c in "2346":
                yield x, staff.top+step*g/2, mapping.get(c, c)


def extract_pages(pages, on_system=None):
    systems = []
    meter = None
    next_bar = 1
    previous = None
    for page_number, (width, drawings, words, spans) in enumerate(pages, 1):
        images = [d for d in drawings if d['type'] == 'image']
        drawings = [d for d in drawings if d['type'] != 'image']
        rects = [d["rect"] for d in drawings]
        curves = [d["rect"] for d in drawings if any(i[0] == "c" for i in d["items"])]
        if any("tte" in span["font"].lower() for span in spans):
            recover_music_fonts(spans, list(detect_staves(rects, width)))
        if images:
            curves.extend(d['rect'] for d in drawings if d['type'] == 'f'
                          and len(d['items']) >= 6 and d['rect'].width > d['rect'].height)
        glyphs = list(symbols_from_spans(spans))
        staves = list(detect_staves(rects, width, glyphs))
        guitar = list(guitar_pro_symbols(spans, staves, drawings))
        if guitar:
            glyphs = guitar
        rects += list(split_barlines(staves, rects))
        paired = {a for a, b in zip(staves, staves[1:]) if b.accompaniment}
        melody = [s for s in staves if not s.accompaniment]
        if not melody:
            raise RecognitionError(f"{page_number}쪽에서 벡터 오선을 찾지 못했습니다.")
        for number, staff in enumerate(melody, 1):
            bitmap = []
            if images and not staff_clefs(staff, glyphs):
                from gyetojeong_file.pdf_bitmaps import bitmap_symbols
                bitmap = bitmap_symbols(staff, images, rects)
                glyphs.extend(bitmap)
            clefs = staff_clefs(staff, glyphs)
            if not clefs or clefs[0][0] >= staff.left + 4*staff.gap:
                raise RecognitionError(
                    f"{page_number}쪽 {number}단에서 음자리표를 읽지 못했습니다. "
                    "오선 왼쪽이 잘렸는지 확인하거나 그림 판독에서 원본 박자와 조표를 선택하세요.")
            key, meter, end = header(staff, glyphs, meter, clefs[0][1], clefs[0][0] if bitmap else None)
            if guitar:
                meter = meter_at(staff, glyphs, staff.left) or meter
            bounds = boundaries(staff, rects, end, glyphs)
            # A courtesy time signature at the right edge belongs to the next system.
            if (len(bounds) > 2 and bounds[-1]-bounds[-2] < 4*staff.gap
                    and meter_at(staff, glyphs, bounds[-2])
                    and not any(x >= bounds[-2] and c in ("œ", "˙", "w")
                                and abs(y-staff.top) < 7*staff.gap for x, y, c in glyphs)):
                del bounds[-2]
            labels = printed_numbers(staff, bounds, words)
            if not systems and labels.get(1) == 1 and 0 not in labels:
                next_bar = 0
            notes = list(note_heads(staff, glyphs, staves, guitar=bool(guitar)))
            small = {(round(c["origin"][0], 2), round(c["origin"][1], 2))
                     for span in spans if 0 < span.get("size", 0) < 2.7*staff.gap
                     for c in span["chars"]}
            for note in notes:
                if (note["x"], note["y"]) in small:
                    note["grace"] = True
            apply_ottava(staff, notes, glyphs, rects)
            initial_meter = meter
            measures = []
            for i, (left, right) in enumerate(zip(bounds, bounds[1:])):
                bar = next_bar + i
                if i:
                    meter = meter_at(staff, glyphs, left) or meter
                measures.append(dict(number=bar, meter=meter, left=round(left, 2), right=round(right, 2),
                                     printed=labels.get(i), review=labels.get(i, bar) != bar))
                for n in notes:
                    if left <= n["x"] < right:
                        n.update(measure=bar, bar_start=left)
            signs = [(x, y, c) for x, y, c in glyphs if x > end and c in SIGNS]
            assign_pitches(notes, signs, key, curves, staff.gap)
            next_bar += len(measures)
            systems.append(dict(page=page_number, system=number, staff=asdict(staff), paired=staff in paired,
                                key=key, meter=initial_meter, measures=measures, notes=notes))
            if guitar:
                systems[-1]['guitar'] = True
            if bitmap:
                systems[-1]['bitmap'] = True
            read_system(systems[-1], drawings, glyphs, words)
            previous = connect(systems[-1], previous, curves)
            if on_system:
                on_system(systems[-1], spans, glyphs, rects, words)
    if not any(s["notes"] for s in systems):
        raise RecognitionError("지원하는 음표 머리를 찾지 못했습니다.")
    return systems


def save_review(path, systems, rhythm=False):
    import pymupdf
    """원본은 보존하고 각 단 위에 실음 이름을 표시한다."""
    colors = {"explicit": (.8, .13, .03), "measure": (.8, .13, .03),
              "tie": (.42, .16, .68), "key": (0, .35, .37)}
    with pymupdf.open(path) as doc:
        for system in systems:
            page = doc[system["page"]-1]
            staff = system["staff"]
            top, gap = staff["top"], staff["gap"]
            for bar in system["measures"]:
                page.draw_line((bar["left"], top), (bar["left"], top + 4*gap),
                               color=(0, .5, .5), width=.7)
            # 반복 구간의 1·2번 괄호와 겹치지 않도록 표시 줄을 올린다.
            ending = any(w[4] in ("1.", "2.") and top-8*gap < w[3] < top-3*gap
                         for w in page.get_text("words"))
            baseline = max(2*gap, top - ((8 if ending else 5) + (1.35 if rhythm else 0))*gap)
            if rhythm:
                for bar in system["measures"]:
                    if bar["rhythm"] not in ("ok", "pickup"):
                        page.draw_rect((bar["left"], top, bar["right"], top+4*gap),
                                       color=(.9, 0, 0), width=1)
            for note in timeline(system) if rhythm else system["notes"]:
                label = note.get("pitch", "R")
                size = 1.1*gap
                width = pymupdf.get_text_length(label, fontname="hebo", fontsize=size)
                center = note["x"]+.7*gap
                color = colors.get(note.get("pitch_source"), (.3, .3, .3))
                page.insert_text((center-width/2, baseline), label, fontsize=size,
                                 fontname="hebo", color=color)
                if rhythm:
                    length = "?" if note["beats"] is None else f"{note['beats']:g}"
                    if note.get("tie_in"):
                        length = "~" + length
                    size = min(gap, 4*gap/len(length))
                    width = pymupdf.get_text_length(length, fontname="hebo", fontsize=size)
                    page.insert_text((center-width/2, baseline+1.35*gap), length,
                                     fontsize=size, fontname="hebo", color=color)
        doc.save(path.with_suffix(".rhythm.pdf" if rhythm else ".pitch.pdf"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--review", action="store_true", help="음이름 확인용 PDF 저장")
    parser.add_argument("--rhythm", action="store_true", help="박자 확인 PDF와 엑셀 저장")
    args = parser.parse_args()
    path = args.pdf
    try:
        systems = extract(path)
        if args.review:
            save_review(path, systems)
        if args.rhythm:
            save_review(path, systems, rhythm=True)
            problems = [(s, b) for s in systems for b in s["measures"]
                        if b["rhythm"] not in ("ok", "pickup")]
            if not problems:
                save_workbook(path, systems)
            else:
                print("박자 확인이 필요해 엑셀을 생성하지 않았습니다.")
                for s, b in problems:
                    print(f"{s['page']}쪽 {s['system']}단 {b['number']}마디 "
                          f"x={b['left']} y={s['staff']['top']:.2f} "
                          f"{b['beats']} / {b['expected']}박")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    output = path.with_suffix(".notes.json")
    output.write_text(json.dumps(systems, ensure_ascii=False, indent=2), encoding="utf8")
    bars = [b for s in systems for b in s["measures"]]
    print(f"{len(systems)}단, {bars[0]['number']}~{bars[-1]['number']}마디, 번호 확인 필요 {sum(b['review'] for b in bars)}개")
    print(f"음표 머리 {sum(len(s['notes']) for s in systems)}개, "
          f"쉼표 {sum(len(s['rests']) for s in systems)}개 — {output}")
    if args.rhythm and problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
