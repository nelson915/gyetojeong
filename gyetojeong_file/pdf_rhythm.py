"""Opus 단선율의 길이와 붙임줄을 판독한다. 4분음표를 1로 센다."""
from math import isclose

RESTS = {"∑": 4, "Ó": 2, "Œ": 1, "‰": .5, "≈": .25}
FLAGS = {"j": 1, "J": 1, "k": 2, "K": 2}


def capacity(meter):
    if not meter:
        return None
    numerator, denominator = map(int, meter.split("/"))
    if numerator and denominator:
        return 4 * numerator / denominator
    return None


def stem_tip(note, stems, gap):
    """아래 기둥은 머리 왼쪽, 위 기둥은 오른쪽에서 출발한다."""
    x, y = note["x"], note["y"]
    for r in stems:
        if abs(r.x0-x) < .2*gap and abs(r.y0-y) < .35*gap:
            return r.x0, r.y1
        if abs(r.x0-x-1.3*gap) < .25*gap and abs(r.y1-y) < .35*gap:
            return r.x0, r.y0
    return None


def read_length(note, stems, beams, marks, gap):
    if note["symbol"] == "w":
        return 4
    if note["symbol"] == "˙":
        return 2
    tip = stem_tip(note, stems, gap)
    if not tip:
        note["review"] = True
        return None
    x, y = tip
    flags = max((FLAGS[c] for gx, gy, c in marks if c in FLAGS
                 and abs(gx-x) < .25*gap and abs(gy-y) < 1.6*gap), default=0)
    levels = sum(r.x0-.12*gap <= x <= r.x1+.12*gap and
                 r.y0-gap <= y <= r.y1+gap for r in beams)
    note.update(beams=levels, flags=flags)
    return 1 / 2**max(levels, flags)


def check_measure(bar, events, meter):
    total = 0
    for event in events:
        event["offset"] = total
        if total is None or event["beats"] is None:
            total = None
        else:
            total += event["beats"]
    target = capacity(meter)
    if total is None or target is None:
        status = "unknown"
    elif bar["number"] == 0 and 0 < total < target:
        status = "pickup"
    else:
        status = "ok" if isclose(total, target) else "mismatch"
    bar.update(beats=total, expected=target, rhythm=status)


def read_system(system, drawings, glyphs):
    staff = system["staff"]
    g, top = staff["gap"], staff["top"]
    stems, beams = [], []
    for d in drawings:
        r = d["rect"]
        if r.y1 < top-6*g or r.y0 > top+10*g:
            continue
        if d["type"] == "s" and r.width < .1*g and 1.8*g < r.height < 8*g:
            stems.append(r)
        if (d["type"] == "f" and r.width > .8*g and r.height >= .35*g
                and all(item[0] in ("l", "re") for item in d["items"])):
            beams.append(r)
    marks = [(x, y, c) for x, y, c in glyphs if top-4*g < y < top+8*g]
    # 반주나 다음 단에 속한 기호는 실제 오선 가까이 있는 것만 사용한다.
    rests = []
    for x, y, c in marks:
        if c not in RESTS or abs(y-top-2*g) > 1.6*g:
            continue
        for bar in system["measures"]:
            if bar["left"] <= x < bar["right"]:
                rests.append(dict(x=round(x, 2), y=round(y, 2), symbol=c,
                                  measure=bar["number"], kind="rest",
                                  beats=capacity(system["meter"]) if c == "∑" else RESTS[c]))
                break
    system["rests"] = rests
    for n in system["notes"]:
        n.update(kind="note", beats=read_length(n, stems, beams, marks, g))
    for bar in system["measures"]:
        events = sorted((n for n in system["notes"] + rests if n["measure"] == bar["number"]),
                        key=lambda n: n["x"])
        for i, n in enumerate(events):
            limit = events[i+1]["x"] if i+1 < len(events) else bar["right"]
            dots = [x for x, y, c in marks if c == "™" and 1.1*g < x-n["x"] < 2.65*g
                    and x < limit and abs(y-n["y"]) < .65*g]
            n["dotted"] = bool(dots)
            if dots and n["beats"] is not None:
                n["beats"] *= 1.5
        check_measure(bar, events, system["meter"])


def timeline(system):
    return sorted(system["notes"] + system["rests"], key=lambda e: e["x"])


def connect(system, previous, curves):
    """동일 음 사이의 곡선을 연결하고 단 경계에서는 양쪽 곡선 조각을 확인한다."""
    events = timeline(system)
    if not events:
        return None
    g = system["staff"]["gap"]
    last = None
    for n in events:
        if n["kind"] == "note":
            n["tie_in"] = bool(last and last.get("midi") == n["midi"]
                               and n["pitch_source"] == "tie")
            n["tie_out"] = False
            if n["tie_in"]:
                last["tie_out"] = True
        last = n
    first = events[0]
    if (previous and first["kind"] == "note" and previous["written"] == first["written"]
            and ("accidental" not in first or first["midi"] == previous["midi"])):
        if any(r.x0 < first["x"] and abs(r.x1-first["x"]-.7*g) < g
               and abs(r.y0-first["y"]) < 2*g for r in curves):
            first.update(tie_in=True, pitch_source="tie", midi=previous["midi"],
                         pitch=previous["pitch"], alter=previous["alter"])
            previous["tie_out"] = True
    if last["kind"] == "note" and any(
            abs(r.x0-last["x"]-.7*g) < g and abs(r.y0-last["y"]) < 2*g
            and abs(r.x1-system["staff"]["right"]) < g for r in curves):
        return last
    return None


def save_workbook(path, systems, order=None, locations=None):
    """첫 시트에는 연주할 길이를, 두 번째 시트에는 원본 기호를 보존한다."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    score = book.active
    score.title = "정간보 입력"
    score.append(["gyenames", "octave", "beats", "lyrics", "accidental", "measure", "meter", "pickup", "review"])
    detail = book.create_sheet("원본 대조")
    detail.append(["쪽", "단", "마디", "시작 박(0 기준)", "음", "길이(박)", "붙임줄 연결", "X", "Y"])
    checks = book.create_sheet("마디 검사")
    checks.append(["쪽", "단", "마디", "박자표", "합계", "기준", "판정", "왼쪽 X", "오선 Y"])
    by_bar = {}
    for s in systems:
        for b in s["measures"]:
            by_bar[b["number"]] = []
            checks.append([s["page"], s["system"], b["number"], s["meter"], b["beats"],
                           b["expected"], b["rhythm"], b["left"], s["staff"]["top"]])
        for event in timeline(s):
            detail.append([s["page"], s["system"], event["measure"], event["offset"],
                           event.get("pitch", "쉼"), event["beats"], event.get("tie_in", False),
                           event["x"], event["y"]])
            by_bar[event["measure"]].append((s, event))
    expanded = order is not None
    if expanded:
        sequence = book.create_sheet("연주 순서")
        sequence.append(["연주 마디", "원본 마디", "반복 차수"])
        counts = {}
        for i, number in enumerate(order, start=int(order[0] != 0)):
            counts[number] = counts.get(number, 0) + 1
            sequence.append([i, number, counts[number]])
    previous = None
    for number in order if expanded else by_bar:
        for system, event in by_bar[number]:
            meter = system["meter"]
            factor = 1.5 if meter and meter.endswith("/8") else 1
            length = event["beats"]/factor if event["beats"] is not None else None
            tied = (event.get("tie_in") and previous and previous.get("tie_out")
                    and event["midi"] == previous["midi"])
            previous = event
            review = "음표 중심이 오선 기준 위치에서 벗어났습니다." if event.get("review") else None
            if tied:
                if review:
                    score.cell(score.max_row, 9, review)
                duration = score.cell(score.max_row, 3)
                if duration.value is None or event["beats"] is None:
                    raise ValueError("붙임줄의 길이를 확인할 수 없습니다.")
                duration.value += length
                continue
            if locations is not None:
                locations.append((system["page"], system["system"], event["x"]))
            if event["kind"] == "rest":
                name, octave, sign = "쉼", None, None
            else:
                written = event["written"]
                name = "도레미파솔라시"["CDEFGAB".index(written[0])]
                octave = int(written[1:])-3
                sign = {-1: "b", 0: "♮", 1: "#"}[event["alter"]]
            first = systems[0]["measures"][0]
            pickup = first["beats"]/factor if score.max_row == 1 and first["rhythm"] == "pickup" else None
            score.append([name, octave, length, event.get("lyric", ""), sign, event["measure"],
                          meter, pickup, review])
    for sheet in book:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            sheet.column_dimensions[get_column_letter(cell.column)].width = 18
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="18544C")
    output = path.with_suffix(".play.xlsx" if expanded else ".rhythm.xlsx")
    book.save(output)
    return output
