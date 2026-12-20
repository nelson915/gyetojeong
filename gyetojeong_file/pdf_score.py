"""디지털 PDF의 가사와 반복 구간을 읽고 연주 순서로 대금 정간보를 만든다."""
import argparse
import base64
import re
from pathlib import Path

import pymupdf

from gyetojeong_file.gyetojeong import BASE, METERS, convert
from gyetojeong_file.pdf_notes import extract, symbols
from gyetojeong_file.pdf_rhythm import save_workbook


def lyric_tokens(spans, staff):
    """한글은 음절, 영문은 단어 중심 좌표를 사용한다. 장음 기호는 건너뛴다."""
    gap = staff["gap"]
    bottom = staff["top"] + 4*gap
    for span in spans:
        if "Opus" in span["font"] or not 1.5*gap < span["origin"][1]-bottom < 5*gap:
            continue
        chars = span["chars"]
        text = "".join(c["c"] for c in chars)
        for match in re.finditer(r"[가-힣]|[A-Za-z]+(?:['’][A-Za-z]+)*", text):
            start = chars[match.start()]["bbox"][0]
            end = chars[match.end()-1]["bbox"][2]
            yield (start+end)/2, match.group()


def align_lyrics(system, tokens):
    notes = [n for n in system["notes"] if not n["tie_in"]]
    gap = system["staff"]["gap"]
    for center, word in sorted(tokens):
        if not notes:
            break
        def distance(n):
            return abs(n["x"] + .7*gap - center)

        nearest = min(notes, key=distance)
        # 붙임줄 아래 긴 영문은 단어 왼쪽 끝이 음표에 맞춰지기도 한다.
        tolerance = 2*gap if word.isascii() and nearest["tie_out"] else 1.5*gap
        if distance(nearest) <= tolerance:
            if "lyric" in nearest:
                raise ValueError(f"{nearest['measure']}마디에 가사가 겹칩니다. 한 줄 가사만 지원합니다.")
            nearest["lyric"] = word


def mark_repeats(system, glyphs, rects, words):
    """오선의 두 중간 칸에 세로로 놓인 점과 인접한 세로줄의 방향을 읽는다."""
    staff = system["staff"]
    top, gap = staff["top"], staff["gap"]
    bars = system["measures"]
    dots = [(x, (y-top)/gap) for x, y, c in glyphs if c == "™"]
    lines = [r.x0 for r in rects if r.width < .5*gap and abs(r.y0-top) < .05*gap
             and abs(r.y1-top-4*gap) < .05*gap]
    for x, row in dots:
        if abs(row-1.5) > .12 or not any(abs(x-u) < .12*gap and abs(v-2.5) < .12
                                         for u, v in dots):
            continue
        nearby = [u for u in lines if abs(u-x) < 2*gap]
        if not nearby:
            continue
        bar = next((b for b in bars if b["left"] <= x < b["right"]), None)
        if bar:
            bar["repeat_start" if min(nearby, key=lambda u: abs(u-x)) < x else "repeat_end"] = True
    for x, _, _, y, label, *_ in words:
        if label not in ("1.", "2.") or not gap < top-y < 8*gap:
            continue
        bar = min(bars, key=lambda b: abs(b["left"]-x))
        if abs(bar["left"]-x) < 2*gap or (bar is bars[0] and x < staff["left"]+12*gap):
            bar["ending"] = int(label[0])


def play_order(bars):
    """한 번 반복하며 둘째 연주에서는 첫째 괄호를 건너뛴다."""
    order = []
    start = ending = None
    for i, bar in enumerate(bars):
        if bar.get("repeat_start"):
            if start is not None:
                raise ValueError("중첩 도돌이표는 지원하지 않습니다.")
            start = i
        if bar.get("ending") == 1:
            ending = i
        if bar.get("ending") == 2 and (not i or not bars[i-1].get("repeat_end")):
            raise ValueError("2번 괄호 앞의 도돌이표를 확인하세요.")
        order.append(bar["number"])
        if bar.get("repeat_end"):
            left = start if start is not None else 0
            right = ending if ending is not None else i+1
            if right <= left:
                raise ValueError("반복 구간의 시작과 끝을 확인하세요.")
            order.extend(b["number"] for b in bars[left:right])
            start = ending = None
    if start is not None or ending is not None:
        raise ValueError("닫히지 않은 도돌이표 또는 1번 괄호가 있습니다.")
    return order


def annotate(path, systems):
    with pymupdf.open(path) as doc:
        for page in doc:
            blocks = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT &
                                   ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
            spans = [s for b in blocks for line in b.get("lines", []) for s in line["spans"]]
            rects = [d["rect"] for d in page.get_drawings()]
            glyphs, words = list(symbols(page)), page.get_text("words")
            for system in systems:
                if system["page"] == page.number+1:
                    align_lyrics(system, lyric_tokens(spans, system["staff"]))
                    mark_repeats(system, glyphs, rects, words)


def staff_images(path, systems, locations):
    """반복 구간은 같은 오선 이미지를 공유하고 각 음의 가로 위치만 기록한다."""
    images = {}
    positions = {}
    with pymupdf.open(path) as doc:
        for system in systems:
            page = doc[system["page"] - 1]
            staff = system["staff"]
            gap, top = staff["gap"], staff["top"]
            clip = pymupdf.Rect(staff["left"], top-5*gap, staff["right"], top+9*gap) & page.rect
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, colorspace=pymupdf.csGRAY)
            key = f"{system['page']}-{system['system']}"
            images[key] = base64.b64encode(image.tobytes("png")).decode("ascii")
            positions[key] = (clip.x0, clip.width, gap)
    points = []
    for page, number, x in locations:
        key = f"{page}-{number}"
        left, width, gap = positions[key]
        points.append([key, round(100*(x+.7*gap-left)/width, 3)])
    return dict(images=images, points=points)


def generate(path, instrument="정악", shift=0, title=None, pdf=True):
    systems = extract(path)
    bars = [bar for s in systems for bar in s["measures"]]
    meter = systems[0]["meter"]
    for s in systems:
        if meter not in METERS or s["meter"] != meter:
            raise ValueError("박자표를 확인하세요. 한 곡에 한 박자표를 지원합니다.")
        for bar in s["measures"]:
            if bar["review"] or bar["rhythm"] not in ("pickup", "ok"):
                raise ValueError(f"{s['page']}쪽 {bar['number']}마디 번호와 박자를 확인하세요.")
    annotate(path, systems)
    order = play_order(bars)
    locations = []
    book = save_workbook(path, systems, order, locations)
    pickup = bars[0]["beats"] if bars[0]["rhythm"] == "pickup" else 0
    if meter.endswith("/8"):
        pickup /= 1.5
    convert(book, meter=meter, instrument=instrument, shift=shift, title=title or path.stem,
            pdf=pdf, pickup=pickup, source=staff_images(path, systems, locations))
    print(f"{len(bars)}개 구간 → 연주 {len(order)-int(bool(pickup))}마디, 못갖춘마디 {pickup}박")
    return book


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--instrument", choices=BASE, default="정악")
    parser.add_argument("--shift", type=int, choices=range(-24, 25), metavar="N", default=0)
    parser.add_argument("--title")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    try:
        generate(args.pdf, args.instrument, args.shift, args.title, not args.no_pdf)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
