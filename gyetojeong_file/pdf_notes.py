"""OpusStd 디지털 악보의 각 단 최상단 높은음자리표에서 음표 머리 추출."""
import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf


@dataclass(frozen=True)
class Staff:
    left: float
    right: float
    top: float
    gap: float
    accompaniment: bool = False


def detect_staves(rects, width):
    lines = sorted((r for r in rects if r.width > width * .45 and r.height < 1),
                   key=lambda r: r.y0)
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
        i += 5
        # 왼쪽 세로줄이 이 오선보다 위에서 시작하면 같은 단의 반주다.
        joined = any(abs(r.x0 - first.x0) < gap and r.y0 < first.y0 - gap
               and r.y1 >= group[-1].y0 - gap / 2 for r in connectors)
        yield Staff(first.x0, first.x1, first.y0, gap, joined)


def symbols(page):
    for block in page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT &
                              ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["font"].split("+")[-1] == "OpusStd":
                    for char in span["chars"]:
                        yield (*char["origin"], char["c"])


def nearest_staff(staves, y):
    def distance(staff):
        return max(staff.top - y, y - staff.top - 4*staff.gap, 0)
    return min(staves, key=distance)


def note_heads(staff, glyphs, staves=()):
    # 높은음자리표 아래 첫 줄은 E4. 반 칸마다 한 음계씩 이동한다.
    bottom = staff.top + 4 * staff.gap
    for x, y, symbol in sorted(glyphs):
        if symbol not in "œ˙w" or not staff.left <= x <= staff.right:
            continue
        # 덧줄에 놓인 반주 음이 위 성부의 낮은 음으로 중복 집계되지 않도록 한다.
        if staves and nearest_staff(staves, y) != staff:
            continue
        steps = (bottom - y) * 2 / staff.gap
        if not -6 <= steps <= 14:
            continue
        octave, index = divmod(4 * 7 + 2 + round(steps), 7)
        yield dict(x=round(x, 2), y=round(y, 2), symbol=symbol,
                   written="CDEFGAB"[index] + str(octave),
                   review=abs(steps - round(steps)) > .2)


def extract(path):
    systems = []
    with pymupdf.open(path) as doc:
        for page in doc:
            staves = list(detect_staves([d["rect"] for d in page.get_drawings()], page.rect.width))
            glyphs = list(symbols(page))
            melody = [s for s in staves if not s.accompaniment]
            if not melody:
                raise ValueError(f"{page.number+1}쪽에서 벡터 오선을 찾지 못했습니다.")
            for number, staff in enumerate(melody, 1):
                if not any(c == "&" and abs(y - staff.top - 3*staff.gap) < staff.gap/2
                           and staff.left <= x < staff.left + 4*staff.gap
                           for x, y, c in glyphs):
                    raise ValueError(f"{page.number+1}쪽 {number}단의 OpusStd 높은음자리표를 확인하세요.")
                systems.append(dict(page=page.number+1, system=number, staff=asdict(staff),
                                    notes=list(note_heads(staff, glyphs, staves))))
    if not any(s["notes"] for s in systems):
        raise ValueError("지원하는 음표 머리를 찾지 못했습니다.")
    return systems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    path = parser.parse_args().pdf
    try:
        systems = extract(path)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    output = path.with_suffix(".notes.json")
    output.write_text(json.dumps(systems, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"{len(systems)}단, 음표 머리 {sum(len(s['notes']) for s in systems)}개 — {output}")


if __name__ == "__main__":
    main()
