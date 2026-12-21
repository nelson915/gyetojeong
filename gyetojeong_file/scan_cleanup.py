"""Bounded grayscale scan corrections, also usable in browser Python."""
import struct
import zlib
from functools import lru_cache
from math import atan, degrees


@lru_cache(maxsize=256)
def _levels(black, paper):
    return bytes(min(255, max(0, (v-black)*255//(paper-black))) for v in range(256))


def normalize(data, width):
    """Estimate paper per tile and ink contrast across the whole page."""
    height = len(data)//width
    tile = max(48, min(width, height)//16)
    tiles = []
    contrasts = []
    for y in range(0, height, tile):
        for x in range(0, width, tile):
            end = min(x+tile, width)
            sample = sorted(b''.join(data[i*width+x:i*width+end:3]
                                     for i in range(y, min(y+tile, height), 3)))
            paper = sample[len(sample)*4//5]
            contrast = paper-sample[len(sample)//50]
            if contrast > 18:
                contrasts.append(contrast)
            tiles.append((x, end, y, paper))
    if not contrasts:
        return data
    # Background tiles have few dark points. Use the stronger text tiles
    # to avoid amplifying faint paper texture into false music symbols.
    contrasts.sort()
    span = max(42, contrasts[len(contrasts)*4//5])
    if span > 180 and min(t[-1] for t in tiles) >= 245:
        return data
    result = bytearray(data)
    for x, end, y, paper in tiles:
        if paper < 48:
            continue
        levels = _levels(max(0, paper-span), paper)
        for i in range(y*width, min((y+tile)*width, len(data)), width):
            result[i+x:i+end] = data[i+x:i+end].translate(levels)
    return bytes(result)


def despeckle(data, width):
    """Remove isolated dark pixels and fill pinholes, leaving thin lines intact."""
    # Use a byte per mask element and parallel bit operations across each row.
    dark = bytes(255 if v < 145 else 0 for v in range(256))
    light = bytes(255 if v > 205 else 0 for v in range(256))
    result = bytearray(data)
    prev = current = None
    for i in range(0, len(data), width):
        row = data[i:i+width]
        following = tuple(int.from_bytes(row.translate(t), 'little') for t in (dark, light))
        if prev is not None:
            black, white = current
            holes = white & prev[0] & following[0] & (black << 8) & (black >> 8)
            spots = black & prev[1] & following[1] & (white << 8) & (white >> 8)
            if holes or spots:
                value = int.from_bytes(data[i-width:i], 'little')
                result[i-width:i] = ((value | spots) & ~holes).to_bytes(width, 'little')
        prev, current = current, following
    return bytes(result)


def slope(data, width):
    """Find the rise across the page that best aligns long ink runs."""
    height = len(data)//width
    ink = bytes(int(v < 212) for v in range(256))
    # With <= 96 columns, byte lanes in this sum cannot overflow.
    columns = [(x, int.from_bytes(data[x::width].translate(ink), 'little'))
               for x in range(0, width, (width+95)//96)]
    if not any(bits for _, bits in columns):
        return 0
    limit = round(width*.14)
    weights = bytes(min(255, max(0, i-len(columns)//4)**2//16) for i in range(256))

    def score(rise):
        projection = sum(bits << (8*(limit-round(rise*x/width))) for x, bits in columns)
        return sum(projection.to_bytes(height+2*limit, 'little').translate(weights))

    step = max(1, width//600)
    best = max(range(-limit, limit+1, step), key=score)
    best = max(range(max(-limit, best-step), min(limit, best+step)+1), key=score)
    if abs(best) < 2 or score(best) <= max(50, score(0)*1.15):
        return 0
    return best/width


@lru_cache(maxsize=17)
def _weights(weight):
    return bytes(i*weight//16 for i in range(256))


def straighten(data, width, tilt):
    """Level the staff, then restore upright stems on the same canvas."""
    height = len(data)//width

    def move(line, offset):
        if offset > 0:
            return line[offset:] + b'\xff'*min(offset, len(line))
        if offset < 0:
            return b'\xff'*min(-offset, len(line)) + line[:offset]
        return line

    def shift(line, offset):
        low = int(offset // 1)
        weight = round((offset-low)*16)
        a = move(line, low).translate(_weights(16-weight))
        b = move(line, low+1).translate(_weights(weight))
        return (int.from_bytes(a, 'little') + int.from_bytes(b, 'little')).to_bytes(len(line), 'little')

    result = bytearray(len(data))
    for x in range(width):
        result[x::width] = shift(data[x::width], (x-width/2)*tilt)
    for y in range(height):
        i = y*width
        result[i:i+width] = shift(result[i:i+width], (height/2-y)*tilt/(1+tilt*tilt))
    return bytes(result)


def correct(data, width):
    cleaned = despeckle(normalize(data, width), width)
    tilt = slope(cleaned, width)
    if tilt:
        cleaned = straighten(cleaned, width, tilt)
        data = straighten(data, width, tilt)
    return cleaned, data, round(degrees(atan(tilt)), 2)


def image_clip(data, stride, left, top, right, bottom):
    """Encode a grayscale staff crop, padding outside the photo to keep coordinates."""
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload
                + struct.pack(">I", zlib.crc32(name+payload)))

    width, height = right-left, bottom-top
    white = bytes([255])*width
    rows = []
    for y in range(top, bottom):
        offset = y*stride+left
        rows.append(b'\0' + (data[offset:offset+width] if 0 <= offset < len(data) else white))
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))
