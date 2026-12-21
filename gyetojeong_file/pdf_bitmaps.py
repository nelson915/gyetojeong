"""Recover bitmap notation from PDFs with separate vector staves and stems."""
import re


def components(image):
    """Some masks contain several symbols separated by transparent columns."""
    r = image['rect']
    width, height, data = image['mask']
    # One mask may contain a rest and a notehead, or a sharp and its note.
    cols = bytes(bool(any(data[x::width])) for x in range(width))
    runs = list(re.finditer(b'\x01+', cols))
    if len(runs) > 12:
        return
    for run in runs:
        left, right = run.span()
        ys = [i for i in range(height) if any(data[i*width+left:i*width+right])]
        top, bottom = ys[0], ys[-1]+1
        center = (top+bottom)//2*width + (left+right)//2
        yield (r.x0+left*r.width/width, r.y0+(top+bottom)*r.height/(2*height),
               (right-left)*r.width/width, (bottom-top)*r.height/height, not data[center])


def bitmap_symbols(staff, images, rects):
    g, top = staff.gap, staff.top
    boxes = [(x, y, w/g, h/g, hollow) for image in images
             if top-5*g < image['rect'].y0 < top+7*g
             for x, y, w, h, hollow in components(image)
             if staff.left <= x < staff.right and top-3*g < y < top+6.5*g]
    clef = next((x for x, y, w, h, _ in boxes if x < staff.left+4*g
                 and 2.3 < w < 3.4 and 6.6 < h < 8.4 and abs(y-top-2*g) < g), None)
    if clef is None or not any(1.15 < w < 1.8 and .9 < h < 1.2 for _, _, w, h, _ in boxes):
        return []
    marks = [(clef, top+3*g, '&')]
    for x, y, w, h, hollow in boxes:
        row = (y-top)/g
        if 1.14 < w < 1.86 and .89 < h < 1.21:
            symbol = 'w' if w > 1.5 else '˙' if hollow else 'œ'
        elif .31 < w < .55 and .31 < h < .55:
            # A repeat sign has vertically aligned dots beside a bar line.
            if (abs(row-1.5) < .18 or abs(row-2.5) < .18) and any(
                    abs(x-u) < .12*g and abs(abs(y-v)-g) < .1*g and .3 < a < .55 and .3 < b < .55
                    for u, v, a, b, _ in boxes) and any(
                    r.width < .5*g and abs(x-r.x0) < 2*g and r.height >= 3.9*g
                    and abs(r.y0-top) < .1*g for r in rects):
                if row > 2:
                    continue
                symbol, y = 'repeatDots', top+2*g
            else:
                symbol = '™'
        elif .84 < w < 1.1 and 2.6 < h < 2.93:
            symbol = '#'
        elif .53 < w < .85 and 2.86 < h < 3.3:
            symbol = 'n'
        elif 1.45 < w < 1.85 and 1.8 < h < 2.25 and abs(row-2) < .25 and x < clef+15*g:
            symbol = 'common'
        elif .88 < w < 1.17 and 2.86 < h < 3.12 and abs(row-2) < .2:
            symbol = 'Œ'
        elif .95 < w < 1.2 and 1.7 < h < 2.05 and abs(row-2) < .2:
            symbol = '‰'
        elif 1.12 < w < 1.4 and .4 < h < .61 and abs(row-1.75) < .15:
            symbol = 'Ó'
        elif .95 < w < 1.3 and 3.03 < h < 3.5:
            symbol = 'j'
        else:
            continue
        marks.append((x, y, symbol))
    return marks
