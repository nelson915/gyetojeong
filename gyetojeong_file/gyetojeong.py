"""대금용 단선율 엑셀을 정간보와 율명표로 변환한다."""
import argparse
import base64
import json
import shutil
from dataclasses import asdict, dataclass
from html import escape
from fractions import Fraction
from pathlib import Path

from openpyxl import load_workbook

# MIDI C4 = 60. 각 악기의 기본 황종에서 완전5도 위가 임종이다.
BASE = {"정악": 63, "산조": 66}
NAMES = "㑣侇㑲㒇㒣黃大太夾姑仲㽔林夷南無應潢汏汰浹㴌㳞㶋淋洟湳潕㶐㶂𣴘㳲㴺"
STEPS = dict(zip("도레미파솔라시", (0, 2, 4, 5, 7, 9, 11)))
SHARPS = "파도솔레라미시"
SIGNS = {"#": 1, "♯": 1, "1": 1, "b": -1, "♭": -1, "-1": -1,
         "♮": 0, "n": 0, "제자리": 0}


METERS = {"2/4": 2, "4/4": 4, "3/4": 3, "6/8": 2, "9/8": 3, "12/8": 4}
ORNAMENTS = ("농음", "추성", "퇴성", "숨표", "끊기", "트릴")


def beat_units(value):
    """Resolve Excel fractions and decimal approximations on a 24-unit beat."""
    try:
        units = Fraction(str(value)) * 24
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("박 길이는 숫자 또는 분수로 입력하세요.") from exc
    if abs(units - round(units)) > Fraction(1, 1000000):
        raise ValueError("박 길이는 1/8박 또는 1/6박 단위로 입력하세요.")
    return round(units)


@dataclass(frozen=True)
class Event:
    pitch: int | None
    ticks: float  # 기존 API의 1박 = 4 ticks
    lyric: str = ""
    measure: str = ""
    ornament: str = ""
    review: str = ""
    checked: bool = False
    tie: str = ""


def yul(pitch, instrument, shift=0):
    if pitch is None:
        return "△"
    index = pitch + shift - BASE[instrument] + 5
    if 0 <= index < len(NAMES):
        return NAMES[index]
    # Outside the supplied table, annotate the nearest matching register.
    if index < 0:
        distance = (-index + 11) // 12
        return NAMES[index % 12] + "↓" + (str(distance) if distance > 1 else "")
    distance = (index - len(NAMES)) // 12 + 1
    return NAMES[index - 12 * distance] + "↑" + (str(distance) if distance > 1 else "")


def parse_event(row, key):
    name = row["gyenames"]
    units = beat_units(row.get("beats") or 1)
    if not 0 < units <= 3072 or (units % 4 and units % 3):
        raise ValueError("1/8박 또는 1/6박 단위로 최대 128박까지 입력하세요.")
    ticks = units / 6
    ornament = row.get("ornament", "")
    if ornament and ornament not in ORNAMENTS:
        raise ValueError("시김새와 표현 기호를 확인하세요.")
    review = row.get("review", "")
    if name in ("쉼", "쉼표", "△", "R"):
        return Event(None, ticks, measure=row.get("measure", ""), review=review)
    if name not in STEPS:
        raise ValueError(f"계이름 '{name}'을 확인하세요.")
    octave = int(row.get("octave") or 1)
    sign = row.get("accidental") or row.get("natural") or row.get("nartual")
    if sign in (None, "", "0"):
        change = int(name in SHARPS[:key]) if key >= 0 else -int(name in SHARPS[key:])
    elif sign in SIGNS:
        change = SIGNS[sign]
    else:
        raise ValueError(f"임시표 '{sign}'을 확인하세요.")
    pitch = 60 + (octave - 1) * 12 + STEPS[name] + change
    if not 0 <= pitch <= 127:
        raise ValueError("옥타브 범위를 확인하세요.")
    return Event(pitch, ticks, row.get("lyrics", ""), row.get("measure", ""), ornament, review, tie=row.get("tie", ""))


def read_score(path, key, *, include_settings=False):
    meter, pickup = None, None
    if not -7 <= key <= 7:
        raise ValueError("조표는 -7부터 7까지입니다.")
    book = load_workbook(path, data_only=True, read_only=True)
    events = []
    try:
        rows = book.active.values
        headers = [str(v).strip() for v in next(rows, ())]
        if "gyenames" not in headers:
            raise ValueError("첫 행에 gyenames 열이 필요합니다.")
        for number, values in enumerate(rows, 2):
            row = {k: str(v).strip() for k, v in zip(headers, values) if v is not None}
            if not any(row.values()):
                continue
            try:
                if row.get("meter"):
                    if meter and meter != row["meter"]:
                        raise ValueError("곡 중간의 박자 변경은 지원하지 않습니다.")
                    meter = row["meter"]
                if row.get("pickup"):
                    pickup = row["pickup"]
                events.append(parse_event({"gyenames": "", **row}, key))
            except ValueError as exc:
                raise ValueError(f"엑셀 {number}행 — {exc}") from exc
    finally:
        book.close()
    if not events:
        raise ValueError("입력할 음표가 없습니다.")
    return (events, meter, pickup) if include_settings else events


def timeline(events, pickup, meter):
    if meter not in METERS:
        raise ValueError("지원 박자 " + ", ".join(METERS))
    column = 15 if METERS[meter] == 3 else 16
    lead = beat_units(pickup)
    if not 0 <= lead < METERS[meter]*24:
        raise ValueError("못갖춘마디 길이를 확인하세요.")
    time = column*24 - lead if lead else 0
    beats, labels = [], {}
    previous = None
    for event in events:
        continued = (event.tie and previous and event.tie == previous.tie
                     and event.pitch is not None and event.pitch == previous.pitch)
        end = time + round(event.ticks*6)
        while len(beats)*24 < end:
            beats.append({})
        index, offset = divmod(time, 24)
        if not continued:
            beats[index][offset] = event
            sustain = index + 1
        if event.measure and (not lead or index >= column):
            labels.setdefault(index - index % METERS[meter], event.measure)
        if event.pitch is not None and end > sustain*24:
            beats[sustain][0] = "－"
        previous = event
        time = end
    return beats, labels, column


def layout(events, pickup=0, meter="4/4"):
    beats, _, _ = timeline(events, pickup, meter)
    return [{k/6: v for k, v in b.items()} for b in beats]


def groups(beat):
    """One line per half or third, with paired notes read left to right."""
    size = next(n for n in (1, 2, 3, 4, 6, 8, 12, 24) if all(i % (24//n) == 0 for i in beat))
    step = 24//size
    width = 2 if size >= 4 else 1
    result = []
    for start in range(0, 24, step*width):
        offsets = [start]
        if width == 2 and start+step in beat:
            offsets.append(start+step)
        result.append(offsets)
    return result


def cell(beat, label=""):
    def mark(offset):
        item = beat.get(offset, "")
        if isinstance(item, str):
            return f"<span>{item}</span>"
        if item.pitch is None:
            return "<span>△</span>"
        return f'<span data-note="{item.pitch}"></span>'

    def line(offsets):
        notes = "".join(mark(i) for i in offsets)
        lyrics = "".join(
            f"<i>{escape(getattr(beat.get(i), 'lyric', ''))}</i>" for i in offsets
        )
        return f"<div><div>{notes}</div><small>{lyrics}</small></div>"

    content = "".join(line(offsets) for offsets in groups(beat))
    number = f"<sup>{escape(label)}</sup>" if label else ""
    return f'<div class="beat">{number}{content}</div>'


def render(events, title, instrument, shift, pickup=0, source=None, meter="4/4"):
    beats, labels, column = timeline(events, pickup, meter)
    if source and source.get("draft"):
        labels = {}
        units = column*24-beat_units(pickup) if pickup else 0
        previous = None
        for event in events:
            if event.measure != previous:
                labels[units//24] = event.measure
                previous = event.measure
            units += round(event.ticks*6)
    capacity = column * 8
    pages = []
    for start in range(0, len(beats), capacity):
        chunk = beats[start:start+capacity]
        chunk.extend({} for _ in range(capacity - len(chunk)))
        columns = []
        for col in range(8):
            cells = "".join(cell(chunk[i], labels.get(start+i, ""))
                            for i in range(col*column, (col+1)*column))
            columns.append(f'<section><header>{col+1}</header>{cells}</section>')
        numbers = "".join(f"<div>{i}</div>" for i in range(1, column+1))
        pages.append(f"""<article><aside><h1>{escape(title)}</h1>
            <b class="flute"></b><b class="key"></b><b>{meter}</b><b>6관청</b>
            <b>{len(pages)+1} / {(len(beats)+capacity-1)//capacity}</b></aside>
            {''.join(columns)}<footer><header>박</header>{numbers}</footer></article>""")
    # 미리보기와 엑셀에서 동일한 율명표를 사용한다.
    tables = {name: [yul(p, name) for p in range(-24, 152)] for name in BASE}
    template = Path(__file__).with_name("score.html").read_text(encoding="utf8")
    folder = Path(__file__).parent
    font = base64.b64encode((folder / "yul.otf").read_bytes()).decode("ascii")
    license_text = (folder / "FONT-LICENSE.txt").read_text(encoding="utf8")
    layout = (folder / "layout.html").read_text(encoding="utf8") if source and source.get("setup") else ""
    if layout:
        layout = layout.replace("@DETECT_LAYOUT@", (folder / "detect-layout.js").read_text(encoding="utf8"))
    template = template.replace("@LAYOUT@", layout)
    template = template.replace("@FONT@", font).replace("@LICENSE@", license_text)
    template = template.replace("@COLUMN@", str(column)).replace("@BAR@", str(METERS[meter]))
    state = dict(workspace={"mode": "auto", "bar": None}, meter=meter, column=column,
                 ornaments=ORNAMENTS, lowest={name: base-5 for name, base in BASE.items()},
                 events=[asdict(e) for e in events], labels=labels, pickup=beat_units(pickup)/24,
                 instrument=instrument, shift=shift, source=source,
                 total=sum(e.ticks for e in events))
    # 악보의 가사나 제목이 script 요소를 닫지 못하도록 한다.
    payload = json.dumps(state, ensure_ascii=False).replace("<", r"\u003c")
    template = template.replace("@FINGERING@", (folder / "fingering.js").read_text(encoding="utf8"))
    template = template.replace("@PRACTICE@", (folder / "practice.js").read_text(encoding="utf8"))
    template = template.replace("@VIEWER@", (folder / "viewer.js").read_text(encoding="utf8"))
    template = template.replace("@NOTATION@", (folder / "notation.js").read_text(encoding="utf8"))
    template = template.replace("@REGION@", (folder / "region.js").read_text(encoding="utf8"))
    template = template.replace("@WORKSPACE@", (folder / "workspace.js").read_text(encoding="utf8"))
    template = template.replace("@CORRECTIONS@", (folder / "corrections.js").read_text(encoding="utf8"))
    return (template.replace("@TABLES@", json.dumps(tables, ensure_ascii=False))
            .replace("@STATE@", payload)
            .replace("@PAGES@", "".join(pages)))


def export_hwpx(events, title, instrument, shift, pickup, meter="4/4"):
    if __package__:
        from .hwpx_export import make_hwpx
    else:
        from hwpx_export import make_hwpx

    slots = []
    beats, _, column = timeline(events, pickup, meter)
    for beat in beats:
        marks = {}
        for offset, event in beat.items():
            if isinstance(event, str):
                marks[offset] = ("-", "", "")
            else:
                marks[offset] = (yul(event.pitch, instrument, shift), event.lyric, event.ornament)
        slots.append([[marks.get(i, ("　", "", "")) for i in group] for group in groups(beat)])
    return make_hwpx(slots, title, instrument, shift, meter, column)


def convert(path, key=0, instrument="정악", shift=0, title=None, pdf=True, pickup=None, source=None, meter=None):
    if instrument not in BASE or not -24 <= shift <= 24:
        raise ValueError("악기 또는 이조 범위를 확인하세요.")
    events, sheet_meter, sheet_pickup = read_score(path, key, include_settings=True)
    meter = meter or sheet_meter or "4/4"
    if pickup is None:
        pickup = sheet_pickup or 0
    html = path.with_name(path.stem + "_정간보.html")
    html.write_text(render(events, title or path.stem, instrument, shift, pickup, source, meter), encoding="utf8")
    book = load_workbook(path)
    sheet = book.active
    column = sheet.max_column + 1
    sheet.cell(1, column, "hanja")
    items = iter(events)
    for row in sheet.iter_rows(min_row=2, max_col=column-1):
        if any(c.value is not None and str(c.value).strip() for c in row):
            sheet.cell(row[0].row, column, yul(next(items).pitch, instrument, shift))
    book.save(path.with_name(path.stem + "_hanja.xlsx"))
    html.with_suffix(".hwpx").write_bytes(
        export_hwpx(events, title or path.stem, instrument, shift, pickup, meter))
    print(html)
    if pdf:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page()
            page.set_content(html.read_text(encoding="utf8"))
            page.wait_for_selector("body.ready")
            page.evaluate("document.fonts.ready")
            if not page.evaluate("document.fonts.check('15pt Yul', '㴌')"):
                raise RuntimeError("율명 글꼴을 불러오지 못했습니다.")
            page.pdf(path=str(html.with_suffix(".pdf")), prefer_css_page_size=True,
                     print_background=True)
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?")
    parser.add_argument("--key", type=int, help="조표 수, 샵은 양수, 플랫은 음수")
    parser.add_argument("--instrument", choices=BASE, default="정악")
    parser.add_argument("--shift", type=int, default=0, help="반음 단위 이조 (-24~24)")
    parser.add_argument("--meter", choices=METERS)
    parser.add_argument("--pickup", type=str, help="못갖춘마디 길이 (박)")
    parser.add_argument("--title")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    path = Path(args.file or input("엑셀 파일명 입력: ").strip())
    if path.suffix.lower() != ".xlsx":
        path = Path(str(path) + ".xlsx")
    try:
        key = args.key
        if key is None:
            key = 0 if args.file else int(input("조표 수 (샵 +, 플랫 -, 기본 0): ").strip() or 0)
        convert(path, key, args.instrument, args.shift, args.title, not args.no_pdf, args.pickup, meter=args.meter)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
