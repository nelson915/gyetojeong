"""Bridge the browser's PDF reader and the shared notation parser."""
import base64
import json
import struct
import zlib
from typing import NamedTuple

from gyetojeong_file.pdf_notes import extract_pages
from gyetojeong_file.pdf_score import annotate_system, assemble, read_pdf, source_points


class Box(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0


def pages(reader):
    count = reader.count()
    if count < 0:
        raise ValueError("암호가 걸리지 않은 PDF를 선택하세요.")
    if not 1 <= count <= 30:
        raise ValueError("PDF는 한 번에 1~30쪽까지 읽을 수 있습니다.")
    for index in range(count):
        page = json.loads(reader.read(index))
        drawings = [dict(type=kind, rect=Box(*bounds), items=[("c" if curved else "l",)])
                    for kind, curved, *bounds in page["drawings"]]
        yield page["width"], drawings, page["words"], page["spans"]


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


def convert_pdf(reader, path, options):
    images, positions = {}, {}
    photo = None

    def capture(system, spans, glyphs, rects, words):
        annotate_system(system, spans, glyphs, rects, words)
        capture_image(system)

    def capture_image(system):
        staff = system["staff"]
        gap, top = staff["gap"], staff["top"]
        key = f"{system['page']}-{system['system']}"
        left, right = staff["left"], staff["right"]
        if len(images) >= 200:
            raise ValueError("오선이 200단을 넘습니다. PDF를 나눠서 선택하세요.")
        if photo is not None:
            start, end = round(top-5*gap), round(top+9*gap)
            png = image_clip(*photo, round(left), start, round(right), end)
        else:
            png = reader.clip(left, top-5*gap, right, top+9*gap).to_py()
        images[key] = base64.b64encode(png).decode("ascii")
        positions[key] = (left, right-left, gap)

    def raster_score(settings):
        images.clear()
        positions.clear()
        from gyetojeong_file.pdf_pixels import extract_images

        def render(index):
            nonlocal photo
            raster = reader.raster(index)
            data = bytes(raster.pixels.to_py())
            if options.get("ext") in (".jpg", ".jpeg", ".png", ".webp"):
                photo = data, raster.width
            return data, raster.width, raster.scale

        return extract_images(reader.count(), render, settings, capture_image)

    if options.get("imageMeter"):
        systems = raster_score(options)
    else:
        systems = read_pdf(lambda: extract_pages(pages(reader), capture), raster_score,
                           options.get("pdfDraft") == "auto")
    book = assemble(path, systems, lambda points: source_points(images, positions, points),
                    options["instrument"], int(options["shift"]), options["title"],
                    draft=options.get("pdfDraft") == "1", auto=options.get("pdfDraft") == "auto")
    return book.with_name(book.stem + "_정간보.html").read_bytes()
