"""Read level staff lines and melody notes from grayscale scores."""
import json
import re
from collections import Counter
from dataclasses import asdict

from gyetojeong_file.optical import Detector
from gyetojeong_file.pdf_draft import separated_melody
from gyetojeong_file.pdf_notes import RecognitionError, Staff, assign_pitches, note_heads
from gyetojeong_file.gyetojeong import METERS
from gyetojeong_file.pdf_rhythm import capacity, check_measure

INK = bytes(int(i < 170) for i in range(256))
RUN = re.compile(b'\x01+')


def staves(rows, repaired=False):
    # A staff line spans most of the printed area. Collapse its thickness.
    lines = []
    for y, row in enumerate(rows):
        if row.count(1) < len(row)*.45:
            continue
        if repaired:
            # A rotated line can step between adjacent rows. Combine the
            # band before estimating its extent, not the first faint edge.
            band = 0
            for neighbor in rows[max(0, y-2):y+3]:
                band |= int.from_bytes(neighbor, 'little')
            line = re.sub(b'(?<=\x01)\x00{1,10}(?=\x01)', lambda m: b'\x01'*len(m[0]),
                          band.to_bytes(len(row), 'little'))
        else:
            # Bridge small breaks from JPEG compression.
            line = re.sub(b'(?<=\x01)\x00{1,5}(?=\x01)', lambda m: b'\x01'*len(m[0]), row)
        run = max(RUN.finditer(line), key=lambda m: len(m[0]))
        if len(run[0]) < len(row)*.4:
            continue
        if lines and y == lines[-1][1]+1:
            lines[-1][1] = y
            # The faint outer row of an antialiased line may only cover half a bar.
            if len(run[0]) > lines[-1][3]-lines[-1][2]:
                lines[-1][2:] = [run.start(), run.end()]
        else:
            lines.append([y, y, run.start(), run.end()])
    for i in range(len(lines)-4):
        group = lines[i:i+5]
        centers = [(a+b)/2 for a, b, _, _ in group]
        gap = (centers[4]-centers[0])/4
        if not 9 <= gap <= 100 or any(abs(y-centers[0]-j*gap) > gap*.1
                                     for j, y in enumerate(centers)):
            continue
        # A single broken line must not crop the opening or closing measures.
        left = sorted(line[2] for line in group)[2]
        right = sorted(line[3] for line in group)[2]
        if right-left > 9*gap:
            yield Staff(left, right, centers[0], gap)


def shared_barlines(rows, staff, end):
    """Thin vertical strokes crossing a piano system, including the white gap."""
    g = staff.gap
    first, last = round(staff.top+.2*g), round(end)
    if last > len(rows) or last-first < 7*g:
        return []
    # Check the inter-staff whitespace first to avoid scanning every column.
    strokes = []
    for x in range(staff.left+round(4*g), staff.right-round(1.5*g)):
        if not any(rows[y][x] for y in range(round(staff.top+5*g), round(staff.top+6*g))):
            continue
        if sum(row[x] for row in rows[first:last]) < .92*(last-first):
            continue
        if strokes and x-strokes[-1][1] < .5*g:
            strokes[-1][1] = x
        else:
            strokes.append([x, x])
    return [(a+b)/2 for a, b in strokes if b-a < .5*g]


def melody_staves(rows, mode, repaired=False):
    found = list(staves(rows, repaired))
    if mode == 'upper':
        if len(found) % 2:
            raise RecognitionError('피아노 위·아래 오선이 모두 보이도록 하거나 자동 선택을 사용하세요.')
        yield from ((staff, True) for staff in found[::2])
        return

    def connected(upper, lower):
        g = upper.gap
        if abs(lower.gap-g) > .15*g:
            return False
        between = rows[round(upper.top+4.2*g):round(lower.top-.2*g)]
        if not between or len(between) > 18*g:
            return False
        # A broken horizontal line can shorten the detected staff. Use
        # the outer margin of the pair, never an interior bar line.
        for edge in (min(upper.left, lower.left), max(upper.right, lower.right)):
            for x in range(max(0, edge-round(g)), min(len(rows[0]), edge+round(g))):
                if sum(row[x] for row in between) >= .9*len(between):
                    return True
        # A faded brace or clipped margin can leave only internal bar lines.
        # Require two independent strokes spanning both staves.
        shared = shared_barlines(rows, upper, lower.top+3.8*lower.gap)
        return len(shared) >= 2

    i = 0
    while i < len(found):
        first = i
        i += 1
        # A vocal line and the two piano staves form one connected system.
        while mode == 'auto' and i < len(found) and connected(found[i-1], found[i]):
            i += 1
        yield found[first], i-first > 1


def tablature_below(rows, staff):
    """Six wider-spaced strings below a conventional five-line guitar staff."""
    g = staff.gap
    lines = []
    for y in range(round(staff.top+6*g), min(len(rows), round(staff.top+30*g))):
        if rows[y].count(1) > .5 * len(rows[y]):
            if not lines or y-lines[-1] > .5*g:
                lines.append(y)
            if len(lines) == 6:
                step = (y-lines[0])/5
                return 1.25*g < step < 2*g and all(
                    abs(pos-lines[0]-i*step) < .18*g for i, pos in enumerate(lines))
    return False


def verticals(rows, staff, guitar=False, extended=False):
    g, top = staff.gap, staff.top
    y0 = max(0, round(top-(8 if extended else 6)*g))
    strip = rows[y0:round(top+(16 if guitar else 10)*g)]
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
                groups[-1][2] = min(groups[-1][2], a)
                groups[-1][3] = max(groups[-1][3], b)
            else:
                groups.append([x, x, a, b])
    for left, right, a, b in groups:
        if right-left < .5*g:
            yield (left+right)/2, a, b


def read_marks(rows, staff, stem_rows=None, repaired=False, directions=None, detector=None,
               start=None, detail=False, paired=False, independent=False):
    if independent and directions is None:
        directions = {}
    guitar = tablature_below(rows, staff)
    tips = {}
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

    def head_score(center, y, side):
        fill = density(center, y, .94, .86)
        if fill < .15:
            return 0
        outside = density(center+side*.94*g, y, .36, .7)
        # A hollow head can have more ink at the rim than in the middle.
        balance = min(density(center, y+d*.43*g, .65, .24) for d in (-1, 1))
        if fill < .45:
            balance = max(min(density(center, y+(shift+d*.46)*g, .65, .24)
                              for d in (-1, 1)) for shift in (-.08, 0, .08))
        if fill < .45 and balance < .18:
            return 0
        return fill-outside+.4*balance

    def whole_note(left, right):
        # Search the empty portion of the measure. A whole note is a wide
        # oval with white space in its centre, including across a staff line.
        start = round(max(left+.3*g, staff.left+4*g))
        stop = round(right-.3*g)
        for step in range(-4, 13):
            y = top+step*g/2
            if y < g or y+g >= len(rows):
                continue
            for x in range(start, stop, max(1, round(g/6))):
                if (density(x, y, .5, .5) < .42
                        and all(max(density(x+d*r*g, y, .22, .55) for r in (.57, .72)) > .53 for d in (-1, 1))
                        and all(density(x, y+d*.86*g, 1.6, .28) < .28 for d in (-1, 1))
                        and all(density(x+d*g, y, .24, .7) < .2 for d in (-1, 1))):
                    return x-.8*g, y, 4
        return None

    max_stem = (16 if guitar else 8.5)*g
    previous_x = None
    for x, a, b in verticals(stem_rows or rows, staff, guitar, detail):
        # A final up-stem sixteenth can end less than one space before
        # the barline. Its head overlaps the left-hand exclusion window.
        crowded = (previous_x is not None and .42*g < x-previous_x < .9*g
                   and abs(a-top) < .13*g and abs(b-top-4*g) < .13*g
                   and density(x-.2*g, top+3.9*g, .2, .3) < .22
                   and density(x+.55*g, top+.2*g, .7, .32) < .25)
        previous_x = x
        if detector and x < start:
            continue
        hit = detector.heads(x, a, b) if detector and 2.7*g <= b-a <= max_stem else None
        if x < staff.left+3.3*g or (x < staff.left+6.25*g and abs(a-top) < .25*g and abs(b-top-4*g) < .25*g):
            continue
        if crowded or not hit and (top-.65*g < a < top+.2*g and b >= top+3.8*g
                and ((not guitar and b > top+7*g) or (b < top+4.2*g and
                     max(density(x-.55*g, top+3.8*g, .7, .32),
                         density(x+.55*g, top+.2*g, .7, .32),
                         density(x+.55*g, a, .7, .5) if a < top-.2*g else 0) < .58))):
            if bars[-1]+g < x < staff.right-1.5*g:
                bars.append(x)
            continue
        if not 2.7*g <= b-a <= max_stem:
            continue
        if detector:
            if not hit:
                continue
            _, cx, cy, tip, side, kind = hit
            hollow = kind == "head_half"
        else:
            # A rising stem ends on the right of a head, a falling one on the left.
            choices = []
            for side, end, tip in ((-1, b, a), (1, a, b)):
                if guitar and side == -1 and b > top+7*g:
                    continue
                center = x+side*.58*g
                for offset in ((-.65, -.35, 0, .35, .65) if repaired else (-.35, 0, .35)):
                    y = top+round(((end-top)/g+offset)*2)*g/2
                    score = head_score(center, y, side)
                    choices.append((score, center, y, tip, side))
            if not choices:
                continue
            score, cx, cy, tip, side = max(choices)
            if score < .3:
                continue
            # On an up-stem chord the bottom head anchors the stem. Search
            # upwards on the staff grid, leaving room for the flag at the tip.
            if side == -1:
                bottom = cy
                for step in range(2, 14):
                    y = bottom-step*g/2
                    if y < tip+1.65*g:
                        break
                    # A crossing voice can have its own stem on this head.
                    # Keep the anchor when the upper head is already accounted for.
                    if (independent and notes and directions.get(notes[-1]) == 'down'
                            and abs(notes[-1][0]+.6*g-cx) < .4*g and notes[-1][1] == y):
                        break
                    candidate = head_score(cx, y, side)
                    if (candidate >= .28 and
                            candidate > head_score(cx, y+.5*g, side)):
                        cy = y
            # Antialiasing can darken the opening in a low-resolution half note.
            hollow = density(cx, cy, .44, .38) < .6
        if (detail and paired and side == -1 and not hollow
                and density(cx, cy-.78*g, .58, .28) > .7
                and density(cx, cy-1.24*g, .55, .28) < .25
                and density(cx+.82*g, cy, .38, .38) > .7):
            # A second voice can touch the right edge of the upper head.
            cy -= .5*g
        # A connecting beam continues to one side beyond the stem.
        beam = any(density(x+d*.55*g, tip-side*.22*g, .72, .36) > .58
                   for d in (-1, 1))
        flag = any(density(x+.58*g, tip-side*d*g, .36, .55) > .43 for d in (.85, 1.25, 1.65))
        if not flag:
            flag = (density(x+.35*g, tip-side*.85*g, .3, .45) > .5
                    and density(x+.75*g, tip-side*1.25*g, .3, .45) > .5)
        # Look for two parallel stripes extending away from the same stem.
        # A single flag curves back and should not fill both sample columns.
        distances = (.55, 1.1) if detector else (.5, .95)
        double = beam and any(
            all(density(x+d*dx*g, tip-side*dy*g, .36, .28) > .65
                for dx in distances for dy in (.24, 1.0))
            for d in (-1, 1))
        if (detail or beam) and not hollow and not double:
            # Probe both stripes close to the stem. A partial beam may
            # stop before the next note, or slope through a staff line.
            def paired_strokes(direction, dx):
                col = round(x+direction*dx*g)
                if not 0 <= col < len(rows[0]):
                    return False
                strip = bytes(rows[tip-side*j][col] for j in range(round(2.2*g)))
                runs = [run for run in RUN.finditer(strip) if len(run[0]) >= .3*g]
                if len(runs) < 2:
                    return False
                first, second = runs[:2]
                return (first.start() < .8*g and first.end() <= 1.2*g
                        and .55*g < second.start()-first.start() < 1.1*g
                        and .08*g < second.start()-first.end() < .6*g)
            double = any(all(paired_strokes(d, dx) for dx in (.28, .42)) for d in (-1, 1))

        beats = 2 if hollow else .25 if double else .5 if beam or flag else 1
        dot_y = cy-.5*g if abs((cy-top)/g-round((cy-top)/g)) < .1 else cy

        def isolated_dot(dx):
            # The two vertically aligned dots before a repeat barline
            # must not lengthen the preceding note.
            if (detail and dx > staff.right-2.3*g
                    and all(density(dx, top+dy*g, .24, .24) > .5 for dy in (1.5, 2.5))):
                return False
            # Handwritten fonts can use a broad, slanted augmentation dot.
            if (detector and density(dx, dot_y, .28, .28) > .78
                    and density(dx, dot_y, 1., 1.) < .44
                    and all(density(dx, dot_y+d*g, .46, .16) < .2
                            and density(dx+d*g, dot_y, .16, .46) < .2 for d in (-.46,.46))):
                return True
            return (density(dx, dot_y, .24, .24) > .55
                    and density(dx, dot_y, .8, .78) < .38
                    and all(density(dx, dot_y+d*g, .42, .18) < .25
                            and density(dx+d*g, dot_y, .18, .42) < .25 for d in (-.36, .36)))

        reach = 285 if detail and hollow else 185
        if any(isolated_dot(cx+d*g/100) for d in range(95, reach+1, 15)):
            beats *= 1.5
        # Stacked heads can form a second vertical along the opposite rim.
        mark = (cx-.6*g, cy, beats)
        if beam:
            tips[mark] = (x, tip, side)
        if directions is not None:
            directions[mark] = 'up' if side == -1 else 'down'
        if (notes and abs(notes[-1][0]-mark[0]) < .35*g
                and not (independent and directions[notes[-1]] != directions[mark])):
            if cy < notes[-1][1]:
                notes[-1] = mark
        else:
            notes.append(mark)
    bars.append(staff.right)
    for left, right in zip(bars, bars[1:]):
        inside = [n for n in notes if left <= n[0] < right]
        if not inside:
            whole = whole_note(left, right)
            if whole:
                notes.append(whole)
        elif (detail and paired and directions and sum(n[2] for n in inside) == 2
              and all(directions.get(n) == 'down' for n in inside)):
            # A displaced half rest below the staff belongs to the lower
            # voice. Require the whole note above it and a full lower part.
            whole = whole_note(left, inside[0][0]-g)
            if whole and whole[1] <= min(n[1] for n in inside):
                center = whole[0]+.8*g
                rest_y = top+4.72*g
                if (density(center, rest_y, 1., .38) > .88
                        and all(density(center+d*1.15*g, rest_y, .24, .35) < .25 for d in (-1, 1))
                        and density(center, rest_y-.53*g, 1., .2) < .25):
                    notes = [n for n in notes if not left <= n[0] < right]
                    notes.append(whole)
    notes.sort()
    # A short secondary beam beside a dotted eighth often extends less
    # than one staff space. Require both a common beam and a distinct hook.
    for i, note in enumerate(notes):
        if note[2] not in (.5, .25) or note not in tips:
            continue
        x, tip, side = tips[note]
        for d in (-1, 1):
            if not 0 <= i+d < len(notes):
                continue
            other = notes[i+d]
            if other[2] != note[2]*1.5 or other not in tips:
                continue
            end, height, direction = tips[other]
            if (side != direction or abs(height-tip) > g or abs(end-x) < 1.5*g
                    or any(min(end,x) < b < max(end,x) for b in bars)):
                continue
            def stripe(dx, dy):
                ratio = dx*g/abs(end-x)
                return density(x+d*dx*g, tip+(height-tip)*ratio-side*dy*g, .2, .22)
            if note[2] == .25:
                # A dotted sixteenth and a 32nd share two beams. The
                # third hook can overlap a staff line, so require ink
                # above and below that line, with a gap to beam two.
                hook = (all(stripe(dx, dy) > .65 for dx in (.35, .65)
                            for dy in (.24, 1., 1.63, 1.93))
                        and stripe(.45, 1.38) < .45
                        and stripe(abs(end-x)/g-.5, 1.76) < .45)
            else:
                hook = (all(stripe(dx, .24) > .65 for dx in (.4, .95))
                        and all(stripe(dx, 1.) > .65 for dx in (.25, .48))
                        and stripe(.4, .63) < .4 and stripe(1.05, 1.) < .35)
            if hook:
                notes[i] = (*note[:2], note[2]/2)
                if directions is not None:
                    directions[notes[i]] = directions[note]
                break
    if detector:
        detector.triplets(notes, tips, bars, directions)
    return bars, notes


def read_symbols(rows, staff, marks, detail=False):
    """Project ink between staff lines to isolate rests and accidentals."""
    g, top = staff.gap, staff.top
    left, right = round(staff.left+3.3*g), round(staff.right)
    band = [y for y in range(max(0, round(top-3*g)), min(len(rows), round(top+7*g)))
            if min(abs(y-top-i*g) for i in range(5)) > .13*g]
    if detail:
        # Ignore chord labels and lyrics aligned vertically with rests.
        band = [y for y in band if top < y < top+4*g]
    projection = 0
    for y in band:
        projection |= int.from_bytes(rows[y][left:right], 'little')
    rests, signs = [], []
    # Removing a staff line can split the thin neck of a flat.
    spans = []
    for run in RUN.finditer(projection.to_bytes(right-left, 'little')):
        if (spans and spans[-1][1]-spans[-1][0] < .48*g
                and run.start()-spans[-1][1] < .29*g and run.end()-spans[-1][0] < 1.1*g):
            spans[-1][1] = run.end()
        else:
            spans.append([run.start(), run.end()])
    for start, stop in spans:
        a, b = left+start, left+stop
        w = (b-a)/g
        if not .47 <= w <= 1.65:
            continue
        ink = [y for y in band if 1 in rows[y][a:b]]
        lo, hi = ink[0], ink[-1]
        h = (hi-lo+1)/g
        x, y = (a+b)/2, (lo+hi)/2
        center = (y-top)/g
        visible = [rows[j][a:b] for j in band if lo <= j <= hi]
        density = sum(r.count(1) for r in visible)/len(visible)/(b-a)
        if .26 <= h <= .62 and .9 <= w <= 1.6 and density > .82:
            # Whole rests hang from line two, half rests sit on line three.
            if abs(center-1.33) < .14:
                rests.append((x, y, None))
            elif abs(center-1.67) < .14:
                rests.append((x, y, 2))
            continue
        if not 1.35 <= h <= 3.35 or not .17 <= density <= .72:
            continue
        columns = [sum(col)/len(visible) for col in zip(*visible)]
        mid = len(columns)//2
        l, r = max(columns[:mid]), max(columns[mid:])
        # A flat has one tall stroke and a bulb below the midpoint.
        # Naturals have staggered strokes, sharps have two full strokes.
        sign = None
        if 1.95 <= h <= 2.8 and w <= 1.08 and l > .88 and r < .61:
            sign = 'b'
        elif 2.25 <= h and min(l, r) > .84 and .81 <= w <= 1.25:
            sign = '#'
        elif 2.2 <= h and .6 < min(l, r) and max(l, r) < .92 and w <= .8:
            sign = 'n'
        if sign:
            target = y + (.54*g if sign == 'b' else 0)
            if any(0 < nx-x < 2*g and abs(ny-target) < .25*g for nx, ny, _ in marks):
                signs.append((x, target, sign))
            continue
        if any(a-.2*g < nx+.6*g < b+.2*g for nx, _, _ in marks):
            continue
        if max(l, r) > .94:
            continue
        # A quarter rest zigzags across the middle line. Shorter rests
        # start with a heavy hook and finish with a thin diagonal tail.
        q = max(1, len(visible)//4)
        hook = sum(row.count(1) for row in visible[:q])
        tail = sum(row.count(1) for row in visible[-q:])
        if 2.55 <= h and .74 <= w <= 1.32 and abs(center-2) < .28 and density > .27:
            rests.append((x, y, 1))
        elif hook > 1.45*tail and w >= .78:
            if h <= 2.05 and abs(center-2.1) < .28:
                rests.append((x, y, .5))
            elif 2.35 <= h <= 3.1 and abs(center-2.6) < .28 and w >= 1.05:
                rests.append((x, y, .25))
    if detail:
        for i, (x, y, length) in enumerate(rests):
            if length not in (1, .5):
                continue
            for a, b in spans:
                if not .23*g <= b-a <= .55*g or not .7*g < left+(a+b)/2-x < 1.6*g:
                    continue
                ink = [j for j in band if 1 in rows[j][left+a:left+b]]
                if (.22*g < ink[-1]-ink[0]+1 < .57*g and
                        abs((ink[0]+ink[-1])/2-top-1.5*g) < .2*g):
                    rests[i] = x, y, length*1.5
                    break
    return rests, signs


def recover_rests(rows, staff, marks, rests, detector):
    """Confirm rests obscured in projection by lyrics or chord names."""
    inside, _ = read_symbols(rows, staff, marks, detail=True)
    g = staff.gap
    for x, y, duration in inside:
        if duration not in (1, .5) or any(abs(x-u) < g for u, _, _ in rests):
            continue
        expected = "rest_quarter" if duration == 1 else "rest_eighth"
        for offset in (0, -.15, .15):
            probability, kind = detector.at(x+offset*g, staff.top+2*g)
            if kind == expected and probability > .98:
                rests.append((x, y, duration))
                break


def exclude_sign_stems(marks, signs, gap):
    # Long strokes of a sharp can look like two stems with hollow heads.
    return [(x, y, length) for x, y, length in marks
            if not any(abs(x+.6*gap-sx) < 1.05*gap and abs(y-sy) < 1.7*gap
                       for sx, sy, _ in signs)]


def tie_arc(rows, staff, left, right, y):
    """Look for a thin arc between two equal pitches, ignoring staff lines."""
    g = staff.gap
    if not 1.8*g < right-left < 18*g:
        return False
    for direction in (-1, 1):
        samples = []
        for i in range(-4, 5):
            x = round((left+right)/2 + i*(right-left)*.09)
            offsets = []
            for k in range(round(.65*g), round(2.2*g)):
                j = round(y)+direction*k
                row = (j-staff.top)/g
                if 0 <= round(row) <= 4 and abs(row-round(row)) < .12:
                    continue
                if 0 <= j < len(rows) and rows[j][x]:
                    offsets.append(k/g)
            # A barline or stem may cross the tie at one sample.
            if offsets and offsets[-1]-offsets[0] < .4:
                samples.append((i, (offsets[0]+offsets[-1])/2))
        if len(samples) < 6:
            continue
        for rise in (.15, .3, .45, .6):
            heights = [h+rise*(i/4)**2 for i, h in samples]
            center = sorted(heights)[len(heights)//2]
            if center > .8 and sum(abs(h-center) < .15 for h in heights) >= 6:
                return True
    return False


def read_page(pixels, width, scale, page, first, meter, key, mode="auto"):
    args = width, scale, page, first, meter, key, mode
    partial = None
    try:
        partial = _read_page(pixels, *args)
        if not any(r.get('missing') for s in partial for r in s['rests']):
            return partial
    except RecognitionError as original:
        # Release the failed pass and its page-sized buffers before retrying.
        reason = str(original)

    from gyetojeong_file.scan_cleanup import correct, image_clip
    cleaned, reference, angle = correct(pixels, width)
    try:
        systems = _read_page(cleaned, *args, repaired=True)
    except RecognitionError as retry:
        if partial:
            return partial
        raise RecognitionError(f'{reason} 자동 보정 후에도 판독하지 못했어요.') from retry
    if partial:
        def layout(score):
            return [len(s['measures']) for s in score]

        def missing(score):
            return sum(1 for s in score for r in s['rests'] if r.get('missing'))

        if (layout(partial) != layout(systems) or partial[0]['meter'] != systems[0]['meter']
                or missing(systems) >= missing(partial)):
            return partial
    for system in systems:
        system['correction'] = angle
        if angle:
            # Both PDF and photo viewers need coordinates in the leveled
            # frame. Keep the original shading for visual comparison.
            staff = system['staff']
            top, gap = staff['top'], staff['gap']
            system['leveled_clip'] = image_clip(
                reference, width, round(staff['left']*scale), round((top-5*gap)*scale),
                round(staff['right']*scale), round((top+9*gap)*scale))
    return systems


def repeated_pickup(bounds, marks, rests, gap, target):
    """Confirm a short opening by matching the end of the next complete bar."""
    if len(bounds) < 3:
        return False
    timeline = sorted([(x, round(y*2/gap), beats) for x,y,beats in marks]
                      + [(x, None, beats) for x,_,beats in rests])
    first, second = [[(y, b) for x, y, b in timeline if left <= x < right]
                     for left, right in zip(bounds[:2], bounds[1:3])]
    return (len(first) >= 3 and first[0][0] is None and len(second) > len(first)
            and sum(y is not None for y, _ in first) >= 2
            and all(b for _, b in first+second)
            and sum(b for _, b in first) <= target/2
            and sum(b for _, b in second) == target and second[-len(first):] == first)


def repeated_signature(repeated):
    """Recover a missed key only from a consistent majority of later staves."""
    if len(repeated) >= 2:
        key, votes = Counter(repeated).most_common(1)[0]
        if key and votes >= 2 and votes * 2 > len(repeated):
            return key
    return 0


def crossing_melody(events, target, gap):
    """Follow stems through a crossing only when both voices span the bar."""
    up = [e for e in events if e['stem'] == 'up']
    down = [e for e in events if e['stem'] == 'down']
    if min(len(up), len(down)) < 2 or len(up)+len(down) != len(events):
        return None
    # Check the printed positions of simultaneous onsets as well as duration.
    # Reject an extra stem, two unrelated fragments, or a duplicated unison.
    def onsets(part):
        time, starts = 0, {}
        for note in part:
            starts[time] = note
            time += note['beats']
        return starts if abs(time-target) < 1e-6 else {}

    high, low = onsets(up), onsets(down)
    common = high.keys() & low.keys()
    if len(common) < 2 or any(abs(high[t]['x']-low[t]['x']) > .5*gap for t in common):
        return None
    if sum(high[t]['y']+.75*gap <= low[t]['y'] for t in common) < 2:
        return None
    return up


def _read_page(pixels, width, scale, page, first, meter, key, mode, repaired=False, region=None):
    if (meter != 'auto' and meter not in METERS) or (key is not None and not -7 <= key <= 7):
        raise ValueError('그림 판독의 박자와 조표를 확인하세요.')
    def raster(threshold):
        ink = pixels.translate(threshold)
        return [ink[i:i+width] for i in range(0, len(ink), width)]

    rows = raster(INK)
    stem_rows = None
    staff_rows = rows
    # Compression can fade thin lines while the noteheads remain dark.
    # Separate line detection from note density to preserve hollow heads.
    dark_staves = list(staves(rows, repaired))
    if repaired or not dark_staves or (not region and mode != 'solo'):
        # Deskewing fades thin lines. Prefer the wider complete staff, but
        # keep the first mask when raising the threshold merges lines.
        lighter = raster(bytes(int(i < 210) for i in range(256)))
        light_staves = list(staves(lighter, repaired))
        if light_staves and (repaired or len(light_staves) > len(dark_staves)):
            staff_rows = lighter
            stem_rows = raster(bytes(int(i < 200) for i in range(256)))
    if not any(staves(staff_rows, repaired)):
        staff_rows = raster(bytes(int(i < 232) for i in range(256)))
        stem_rows = staff_rows
        rows = raster(bytes(int(i < 215) for i in range(256)))
    # Infer from the page, not just the first bar. A tie in the vote
    # needs an explicit meter rather than a guess at missing notes.
    layouts = []
    printed = Counter()
    repeats = []
    neural_rows = None

    def read_staff(staff, detector=None, start=None):
        nonlocal neural_rows
        directions = {}
        stems = stem_rows
        if detector:
            if neural_rows is None:
                neural_rows = raster(bytes(int(i < 198) for i in range(256)))
            stems = neural_rows
        limits, marks = read_marks(rows, staff, stems, repaired, directions, detector, start)
        symbols, signs = read_symbols(rows, staff, marks)
        if detector:
            symbols, signs = detector.symbols(start, marks, symbols, signs)
        return limits, exclude_sign_stems(marks, signs, staff.gap), symbols, signs, directions

    counts = Counter()
    voice_votes = Counter()
    layouts_in = [(region[0], True)] if region else melody_staves(staff_rows, mode, repaired)
    for staff, paired in layouts_in:
        if len(layouts) >= 40:
            raise ValueError('그림 판독은 한 쪽에 40단까지 지원합니다.')
        detector = Detector(pixels, width, staff)
        start, printed_meter = detector.meter()
        if key is None and printed_meter:
            detected = detector.signature(start)
            if detected:
                key = detected
        if printed_meter:
            printed[printed_meter] += 1
            primary = read_staff(staff, detector, start)
        else:
            primary = read_staff(staff)
        bounds, marks, symbols, signs, directions = primary
        if not printed_meter:
            vote = key is None and len(repeats) < 4
            # Sharp strokes can look like stems with hollow noteheads.
            suspect = any(x < staff.left+10*staff.gap and beats == 2 for x, _, beats in marks)
            if vote or (suspect and not region):
                detected, end = detector.signature_span(staff.left+15*staff.gap)
                if vote:
                    repeats.append(detected)
                if end and not region:
                    start = end
                    marks[:] = [n for n in marks if n[0]+.6*staff.gap >= start]
            if not region:
                recover_rests(rows, staff, marks, symbols, detector)
        if paired and not region:
            for x in shared_barlines(staff_rows, staff, staff.top+9*staff.gap):
                if all(abs(x-b) > 1.5*staff.gap for b in bounds):
                    bounds.append(x)
            bounds.sort()
        layouts.append((staff, paired, primary, start, printed_meter))
        if meter == 'auto':
            for left, right in zip(bounds, bounds[1:]):
                total = sum(beats for x, _, beats in marks + symbols if left <= x < right and beats is not None)
                if total in (2, 3, 4):
                    counts[int(total)] += 1
                if paired and total > 2:
                    notes = [dict(x=x, y=y, beats=d, stem=directions.get((x, y, d)))
                             for x, y, d in marks if left <= x < right]
                    silence = sum(d for x, _, d in symbols if left <= x < right and d)
                    choices = [n for n in (2, 3, 4) if n < total and
                               separated_melody(notes, n-silence, staff.gap)]
                    if len(choices) == 1:
                        voice_votes[choices[0]] += 1
    if key is None:
        key = repeated_signature(repeats)
    if meter == 'auto' and len(printed) == 1:
        meter = next(iter(printed))
    if meter == 'auto' and layouts:
        # Prefer the original meter vote. Use a separated voice only to
        # break a tie among the leaders, or if every bar overflowed.
        if not counts:
            counts = voice_votes
        elif len(counts) > 1:
            leaders = [n for n in counts if counts[n] == max(counts.values())]
            if len(leaders) > 1:
                counts = Counter({n: counts[n]+voice_votes[n] for n in leaders})
        votes = counts.most_common(2)
        if len(votes) == 2 and votes[0][1] == votes[1][1]:
            raise RecognitionError(f'{page}쪽에서 박자를 구분하기 어려워요. 그림 판독에서 원본 박자를 지정하세요.')
        if votes:
            meter = f'{votes[0][0]}/4'

    alternatives = {}
    systems = []
    previous_staff = None
    for number, (staff, paired, primary, start, printed_meter) in enumerate(layouts, 1):
        bounds, marks, symbols, signs, directions = primary
        notes, measures, rests, used_signs = [], [], [], []
        retries = {}
        # Apply the same header exclusion to every contrast retry.
        skip_header = not region and not printed_meter and start > staff.left+3.3*staff.gap
        # On later systems a time signature is usually absent. Preserve
        # complete bars and use the other reader for unresolved bars only.
        passes = (None, 'other', 155, 185, 135, 208) if repaired else (None, 'other', 135, 208)
        passes += ('detail', 'fine', 'voices')
        if paired and stem_rows is not None:
            passes += ('thin', 'faint')
        windows = region[1] if region else ((l, r, None, 2) for l, r in zip(bounds, bounds[1:]))
        for left, right, target, bottom in windows:
            bar = dict(number=first, left=left/scale, right=right/scale, review=False)
            for threshold in passes:
                if threshold == 'voices' and meter == 'auto':
                    continue
                candidates, silence, accidentals, stems = marks, symbols, signs, directions
                if threshold is not None:
                    if threshold not in retries:
                        if threshold in ('detail', 'fine', 'voices', 'thin', 'faint'):
                            # A darker mask separates touching stems and dots. Probe
                            # both beams on that same mask, including sloped hooks.
                            ink, mask = rows, stem_rows
                            if threshold in ('thin', 'faint'):
                                # Upscaling faint stems can join one to a neighboring
                                # staff line. Vary only the stem mask, keeping heads dark.
                                level = 202 if threshold == 'thin' else 214
                                if level not in alternatives:
                                    alternatives[level] = raster(bytes(int(i < level) for i in range(256)))
                                mask = alternatives[level]
                            elif threshold != 'detail':
                                if 155 not in alternatives:
                                    alternatives[155] = raster(bytes(int(i < 155) for i in range(256)))
                                ink = mask = alternatives[155]
                            directions_at_level = {}
                            limits, found = read_marks(ink, staff, mask, repaired,
                                                       directions_at_level, detail=True, paired=paired,
                                                       independent=threshold == 'voices')
                            # Include discarded lower-voice heads so their ink cannot become rests.
                            extra, _ = read_symbols(ink, staff, [*found, *directions_at_level], detail=True)
                            proposal = (exclude_sign_stems(found, signs, staff.gap), extra,
                                        signs, directions_at_level)
                        elif threshold == 'other':
                            alternate = None if printed_meter else Detector(pixels, width, staff)
                            limits, *proposal = read_staff(staff, alternate, start)
                        else:
                            if threshold not in alternatives:
                                alternatives[threshold] = raster(bytes(int(i < threshold) for i in range(256)))
                            alternate = alternatives[threshold]
                            mask = (stem_rows or rows) if repaired or threshold < 170 else alternate
                            directions_at_level = {}
                            limits, found = read_marks(alternate, staff, mask, repaired, directions_at_level)
                            proposal = (exclude_sign_stems(found, signs, staff.gap), symbols,
                                        signs, directions_at_level)
                        aligned = len(limits) == len(bounds) and all(
                            abs(x-y) < .4*staff.gap for x, y in zip(limits, bounds))
                        retries[threshold] = proposal if region or aligned or (paired and all(
                            any(abs(x-b) < .4*staff.gap for b in bounds) for x in limits)) else None
                    if retries[threshold] is None:
                        continue
                    candidates, silence, accidentals, stems = retries[threshold]
                events = []
                for x, y, beats in candidates:
                    if not left <= x < right or (skip_header and x+.6*staff.gap < start):
                        continue
                    head = next(note_heads(staff, [(x, y, '˙' if beats == 2 else 'œ')]), None)
                    if head:
                        if bottom != 2:
                            octave, degree = divmod(bottom + round(2*(4-(y-staff.top)/staff.gap)), 7)
                            head['written'] = 'CDEFGAB'[degree] + str(octave+4)
                        head.update(x=x/scale, y=y/scale, measure=first, kind='note',
                                    bar_start=left/scale, beats=beats, tie_in=False, tie_out=False,
                                    stem=stems.get((x, y, beats)), estimated=True)
                        events.append(head)
                bar_rests = [dict(kind='rest', x=x/scale, y=y/scale, measure=first,
                                  beats=beats or target or (capacity(meter) if meter != 'auto' else None), estimated=True)
                             for x, y, beats in silence if left <= x < right]
                if any(r['beats'] is None for r in bar_rests):
                    raise RecognitionError('전마디 쉼표의 길이를 정하려면 원본 박자를 지정하세요.')
                total = sum(e['beats'] for e in events + bar_rests)
                if threshold is None:
                    original_beats = total
                if meter == 'auto':
                    if total not in (2, 3, 4):
                        continue
                    meter = f'{int(total)}/4'
                if threshold == 'voices':
                    melody = crossing_melody(events, target or capacity(meter), staff.gap/scale)
                    if not melody or bar_rests:
                        continue
                    events = melody
                    for event in events:
                        event['draft_review'] = '겹친 두 성부 중 위로 향하는 기둥을 따라 읽었어요. 원본과 대조하세요.'
                elif paired and total > (target or capacity(meter)):
                    remaining = (target or capacity(meter)) - sum(r['beats'] for r in bar_rests)
                    melody = separated_melody(events, remaining, staff.gap/scale)
                    if melody:
                        events = melody
                        for event in events:
                            event['draft_review'] = '반주와 구분해 위 성부를 선택했어요. 원본과 대조하세요.'
                check_measure(bar, sorted(events + bar_rests, key=lambda e: e['x']), meter)
                if region:
                    bar['rhythm'] = 'ok' if abs(bar['beats']-target) < 1e-6 else 'mismatch'
                elif (page == number == first == 1 and threshold is None
                        and bar['rhythm'] == 'mismatch' and total < capacity(meter)
                        and repeated_pickup(bounds, marks, symbols, staff.gap, capacity(meter))):
                    bar['rhythm'] = 'pickup'
                    for event in events + bar_rests:
                        event['draft_review'] = '다음 마디와 같은 선율로 시작해 못갖춘마디로 읽었어요. 원본과 대조하세요.'
                if bar['rhythm'] in ('ok', 'pickup'):
                    rests.extend(bar_rests)
                    used_signs.extend(s for s in accidentals if left <= s[0] < right)
                    if threshold is not None:
                        bar['retried'] = True
                    if (threshold is None and printed_meter) or (threshold == 'other' and not printed_meter):
                        bar['model'] = True
                    break
            else:
                expected = '박자' if meter == 'auto' else meter+'박자'
                message = (f"{page}쪽 {number}단 {first}마디에서 {original_beats:g}박을 읽었습니다. "
                           f"{expected}와 원본을 확인해 주세요.")
                if meter == 'auto':
                    raise RecognitionError(message)
                # An unresolved measure is silent. Never stretch the detected
                # notes or shift all later onsets to force the bar to fit.
                events = []
                gap = dict(kind='rest', measure=first, x=(left+right)/2/scale,
                           y=(staff.top+2*staff.gap)/scale, beats=capacity(meter),
                           draft_review=message, missing=True)
                rests.append(gap)
                bar['unread'] = original_beats
                check_measure(bar, [gap], meter)
            notes.extend(events)
            measures.append(bar)
            first += 1
        assign_pitches(notes, [(x/scale, y/scale, c) for x, y, c in used_signs], key, [], staff.gap/scale)
        timeline = sorted(notes + rests, key=lambda e: e['x'])
        for a, b in zip(timeline, timeline[1:]):
            if a['kind'] == 'rest' or b['kind'] == 'rest':
                continue
            if b["measure"]-a["measure"] <= 1 and a["midi"] == b["midi"] and tie_arc(rows, staff, a["x"]*scale+.6*staff.gap,
                                                   b["x"]*scale+.6*staff.gap, a["y"]*scale):
                a["tie_out"] = b["tie_in"] = True
        # A tie split at a system break has an arc at both margins.
        if previous_staff and previous_end['kind'] == timeline[0]['kind'] == 'note':
            a, b = systems[-1]['notes'][-1], notes[0]
            end = previous_staff.right
            start = b['x']*scale + .6*staff.gap
            if (b['measure'] == a['measure']+1 and a['midi'] == b['midi']
                    and end - a['x']*scale < 7*previous_staff.gap
                    and start - staff.left < 9*staff.gap
                    and tie_arc(rows, previous_staff, end-2.5*previous_staff.gap, end, a['y']*scale)
                    and tie_arc(rows, staff, start-2.5*staff.gap, start, b['y']*scale)):
                a['tie_out'] = b['tie_in'] = True
        previous_end = timeline[-1]
        previous_staff = staff
        original = Staff(staff.left/scale, staff.right/scale, staff.top/scale, staff.gap/scale)
        systems.append(dict(page=page, system=number, staff=asdict(original), key=key,
                            meter=meter, measures=measures, notes=notes, rests=rests))
    if not systems:
        raise RecognitionError(f'{page}쪽에서 수평 오선을 찾지 못했습니다. 기울기와 해상도를 확인하세요.')
    if not region and not any(s['notes'] for s in systems):
        raise RecognitionError(next((r['draft_review'] for s in systems for r in s['rests']
                                     if r.get('missing')), '이 쪽에서 선율 음표를 찾지 못했어요.'))
    return systems


def extract_images(count, render, options, capture=None):
    if not 1 <= count <= 10:
        raise ValueError('그림 판독은 암호가 없는 PDF 1~10쪽까지 지원합니다.')
    systems = []
    first = 1
    meter = options['imageMeter']
    key = options.get('imageKey', 'auto')
    key = None if key == 'auto' else int(key)
    for index in range(count):
        for system in read_page(*render(index), index+1, first, meter,
                                key, options.get('imageStaff', 'auto')):
            if key is None:
                key = system['key']
            system['inferred_meter'] = options['imageMeter'] == 'auto'
            system['inferred_key'] = options.get('imageKey', 'auto') == 'auto'
            meter = system['meter']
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


def read_region(data, options):
    """Use the editor's fixed staff and bar boundaries, including pickups."""
    try:
        width, meter, key = options['width'], options['meter'], options['key']
        height, extra = divmod(len(data), width)
        gap, top = float(options['gap'])*height, float(options['top'])*height
        bars = options['bars']
        if (type(width) is not int or not 64 <= width <= 4096 or extra or
                not 32 <= height <= 1200 or len(data) > 4*1024**2 or
                not 4 <= gap <= 80 or not 0 <= top <= height-4*gap or
                meter not in METERS or type(key) is not int or not -7 <= key <= 7 or
                not 1 <= len(bars) <= 64):
            raise ValueError
        factor = 16 if meter.endswith('/8') else 24
        windows = []
        for left, right, units, bottom in bars:
            if not (0 <= left < right <= 1 and type(units) is int and
                    0 < units <= 384 and type(bottom) is int and -17 <= bottom <= 9):
                raise ValueError
            windows.append((left*width, right*width, units/factor, bottom))
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError):
        raise ValueError('오선 크기와 마디 범위, 박자를 확인하세요.') from None

    staff = Staff(0, width-1, top, gap)
    system, = _read_page(data, width, 1, 1, 1, meter, key, 'solo', region=(staff, windows))
    result = []
    for bar, (left, right, units, bottom) in zip(system['measures'], bars):
        notes = []
        if 'unread' not in bar:
            for event in sorted(system['notes']+system['rests'], key=lambda e: e['x']):
                if event['measure'] != bar['number']:
                    continue
                step = None
                if 'written' in event:
                    name = event['written']
                    step = (int(name[1:])-4)*7 + 'CDEFGAB'.index(name[0])
                x = min(right, (event['x']+.6*gap)/width)
                notes.append(dict(pitch=event.get('midi'), units=round(event['beats']*factor),
                                  x=x*100, step=step, alter=event.get('alter', 0)))
        if sum(n['units'] for n in notes) != units or any(
                n['units'] % 4 and n['units'] % 3 or n['units'] < 3 for n in notes):
            result.append(dict(unread=round(bar.get('unread', bar['beats'])*factor)))
        else:
            result.append(dict(notes=notes))
    return json.dumps(result).encode()
