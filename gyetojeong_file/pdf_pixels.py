"""Read straight, single-staff melodies from grayscale PDF renderings."""
import re
from dataclasses import asdict

from gyetojeong_file.pdf_notes import Staff, assign_pitches, note_heads
from gyetojeong_file.pdf_rhythm import check_measure

INK = bytes(int(i < 170) for i in range(256))
RUN = re.compile(b'\x01+')


def staves(rows):
    # A staff line spans most of the printed area. Collapse its thickness.
    lines = []
    for y, row in enumerate(rows):
        if row.count(1) < len(row)*.45:
            continue
        run = max(RUN.finditer(row), key=lambda m: len(m[0]))
        if len(run[0]) < len(row)*.4:
            continue
        if lines and y == lines[-1][1]+1:
            lines[-1][1] = y
        else:
            lines.append([y, y, run.start(), run.end()])
    for i in range(len(lines)-4):
        group = lines[i:i+5]
        centers = [(a+b)/2 for a, b, _, _ in group]
        gap = (centers[4]-centers[0])/4
        if not 9 <= gap <= 100 or any(abs(y-centers[0]-j*gap) > gap*.1
                                     for j, y in enumerate(centers)):
            continue
        left = max(line[2] for line in group)
        right = min(line[3] for line in group)
        if right-left > 9*gap:
            yield Staff(left, right, centers[0], gap)


def verticals(rows, staff):
    g, top = staff.gap, staff.top
    y0 = max(0, round(top-6*g))
    strip = rows[y0:round(top+10*g)]
    width = len(rows[0])
    data = b''.join(strip)
    groups = []
    for x in range(staff.left, staff.right):
        for run in RUN.finditer(data[x::width]):
            if len(run[0]) < 2.55*g:
                continue
            a, b = y0+run.start(), y0+run.end()-1
            if groups and x == groups[-1][1]+1 and abs(a-groups[-1][2]) < g:
                groups[-1][1] = x
            else:
                groups.append([x, x, a, b])
    for left, right, a, b in groups:
        if right-left < .5*g:
            yield (left+right)/2, a, b


def read_marks(rows, staff):
    g, top = staff.gap, staff.top
    bars, notes = [staff.left], []

    def density(x, y, w, h):
        left, right = max(0, round(x-w*g/2)), round(x+w*g/2)
        total = size = 0
        for j in range(max(0, round(y-h*g/2)), min(len(rows), round(y+h*g/2))):
            row = (j-top)/g
            if 0 <= round(row) <= 4 and abs(row-round(row)) < .1:
                continue
            band = rows[j][left:right]
            total += band.count(1)
            size += len(band)
        return total/max(1, size)

    for x, a, b in verticals(rows, staff):
        if x < staff.left+3*g:
            continue
        if (abs(a-top) < .2*g and abs(b-top-4*g) < .2*g
                and max(density(x-.58*g, b, .9, .9), density(x+.58*g, a, .9, .9)) < .3):
            if bars[-1]+g < x < staff.right-g:
                bars.append(x)
            continue
        if not 2.55*g <= b-a <= 6.5*g:
            continue
        # A rising stem ends on the right of a head, a falling one on the left.
        choices = []
        for side, end, tip in ((-1, b, a), (1, a, b)):
            center = x+side*.58*g
            for offset in (-.25, 0, .25):
                y = top+round(((end-top)/g+offset)*2)*g/2
                fill = density(center, y, .94, .86)
                if fill < .32:
                    continue
                outside = density(center+side*.94*g, y, .36, .7)
                score = fill-outside
                choices.append((score, center, y, tip, side))
        if not choices:
            continue
        score, cx, cy, tip, side = max(choices)
        if score < .3:
            continue
        # Antialiasing can darken the opening in a low-resolution half note.
        hollow = density(cx, cy, .44, .38) < .6
        # A connecting beam continues to one side beyond the stem.
        beam = any(density(x+d*.55*g, tip-side*.22*g, .72, .36) > .58
                   for d in (-1, 1))
        beats = 2 if hollow else .5 if beam else 1
        notes.append((cx-.6*g, cy, beats))
    return bars+[staff.right], sorted(notes)


def read_page(pixels, width, scale, page, first, meter, key):
    if meter not in ('2/4', '3/4', '4/4') or not -7 <= key <= 7:
        raise ValueError('그림 판독의 박자와 조표를 확인하세요.')
    ink = pixels.translate(INK)
    rows = [ink[i:i+width] for i in range(0, len(ink), width)]
    systems = []
    for number, staff in enumerate(staves(rows), 1):
        if number > 40:
            raise ValueError('그림 판독은 한 쪽에 40단까지 지원합니다.')
        bounds, marks = read_marks(rows, staff)
        notes, measures = [], []
        for left, right in zip(bounds, bounds[1:]):
            bar = dict(number=first, left=left/scale, right=right/scale, review=False)
            events = []
            for x, y, beats in marks:
                if not left <= x < right:
                    continue
                head = next(note_heads(staff, [(x, y, '˙' if beats == 2 else 'œ')]), None)
                if head:
                    head.update(x=x/scale, y=y/scale, measure=first, kind='note',
                                bar_start=left/scale, beats=beats, tie_in=False, tie_out=False,
                                estimated=True)
                    events.append(head)
            check_measure(bar, events, meter)
            if bar['rhythm'] != 'ok':
                raise ValueError(f"{page}쪽 {number}단 {first}마디에서 {bar['beats']:g}박을 읽었습니다. "
                                 f"{meter}박자와 원본을 확인하거나 설치판 스캔 인식을 이용하세요.")
            notes.extend(events)
            measures.append(bar)
            first += 1
        assign_pitches(notes, [], key, [], staff.gap/scale)
        original = Staff(staff.left/scale, staff.right/scale, staff.top/scale, staff.gap/scale)
        systems.append(dict(page=page, system=number, staff=asdict(original), key=key,
                            meter=meter, measures=measures, notes=notes, rests=[]))
    if not systems:
        raise ValueError(f'{page}쪽에서 수평 오선을 찾지 못했습니다. 기울기와 해상도를 확인하세요.')
    return systems


def extract_images(count, render, options, capture=None):
    if not 1 <= count <= 10:
        raise ValueError('그림 판독은 암호가 없는 PDF 1~10쪽까지 지원합니다.')
    systems = []
    first = 1
    for index in range(count):
        for system in read_page(*render(index), index+1, first, options['imageMeter'],
                                int(options.get('imageKey', 0))):
            first += len(system['measures'])
            systems.append(system)
            if capture:
                capture(system)
    return systems


def extract_file(path, options):
    import pymupdf
    with pymupdf.open(path) as doc:
        def render(index):
            page = doc[index]
            scale = min(4, 2400/page.rect.width, 3200/page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
            return pix.samples, pix.width, scale
        return extract_images(-1 if doc.needs_pass else len(doc), render, options)
