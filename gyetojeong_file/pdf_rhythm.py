"""디지털 악보에서 단선율의 길이와 붙임줄을 판독한다. 4분음표를 1로 센다."""
from math import isclose

RESTS = {"∑": 4, "Ó": 2, "Œ": 1, "‰": .5, "≈": .25, "𝅀": .125}
FLAGS = {"j": 1, "J": 1, "k": 2, "K": 2, "l": 3, "L": 3}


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
    note["stem"] = "up" if y < note["y"] else "down"
    flags = max((FLAGS[c] for gx, gy, c in marks if c in FLAGS
                 and abs(gx-x) < .25*gap and abs(gy-y) < 1.6*gap), default=0)
    # A third beam sits further from the stem tip. Count it only if
    # consecutive beams connect it to the outer beam at this stem.
    distances = sorted(max(0, r.y0-y, y-r.y1) / gap for r in beams
                       if r.x0-.12*gap <= x <= r.x1+.12*gap)
    levels = 0
    for distance in distances:
        if distance > (1 if levels < 2 else 1.65):
            break
        levels += 1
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


def apply_triplets(events, words, top, gap, meter, center_offset=0):
    """Use a centered numeral and a complete bar to confirm equal-note triplets."""
    target = capacity(meter)
    if not target or any(e["beats"] is None for e in events):
        return
    total = sum(e["beats"] for e in events)
    if total <= target:
        return
    groups = []
    for x0, y0, x1, y1, label, *_ in words:
        if label != "3" or not top-6*gap < (y0+y1)/2 < top+10*gap:
            continue
        center = (x0+x1)/2 - center_offset
        candidates = []
        for i in range(len(events)-2):
            a, b, c = events[i:i+3]
            if not (a["beats"] == b["beats"] == c["beats"] and a["beats"] in (.25, .5, 1)):
                continue
            if a["x"] < center < c["x"] and abs(b["x"]-center) < gap:
                candidates.append(i)
        if len(candidates) == 1:
            groups.append(candidates[0])
    indices = {j for i in groups for j in range(i, i+3)}
    if len(indices) == 3*len(groups) and isclose(total-sum(events[i]["beats"] for i in groups), target):
        for j in indices:
            events[j]["beats"] *= 2/3
            events[j]["triplet"] = True


def align_seconds(notes, stems, gap):
    """Seconds in a chord can straddle a single stem. Verify both endpoints."""
    columns = []
    for note in notes:
        if (not columns or note["measure"] != columns[-1][0]["measure"]
                or note["x"]-columns[-1][0]["x"] > .1*gap):
            columns.append([])
        columns[-1].append(note)
    for left, right in zip(columns, columns[1:]):
        a, b = left[0], right[0]
        if (a["measure"] != b["measure"] or not 1.05*gap < b["x"]-a["x"] < 1.4*gap
                or a["symbol"] not in ("œ", "˙") or any(n["symbol"] != a["symbol"] for n in left+right)
                or not any(.4*gap < abs(u["y"]-v["y"]) < .6*gap for u in left for v in right)):
            continue
        top = min(n["y"] for n in left+right)
        bottom = max(n["y"] for n in left+right)
        if not any(abs(r.x0-b["x"]) < .15*gap and
                   ((abs(r.y0-top) < .35*gap and r.y1 > bottom+gap)
                    or (abs(r.y1-bottom) < .35*gap and r.y0 < top-gap))
                   for r in stems):
            continue
        for note in left+right:
            note["dot_origin"] = b["x"]
        for note in right:
            note["x"] = a["x"]


def highest_notes(notes, gap):
    """Keep the upper note of a vertical chord and share the stem duration."""
    result = []
    for note in notes:
        if result and abs(note["x"]-result[-1]["x"]) < .1*gap and note["measure"] == result[-1]["measure"]:
            high, low = sorted((result[-1], note), key=lambda n: n["y"])
            if high["beats"] is None and high["symbol"] == low["symbol"]:
                high["beats"] = low["beats"]
            high["chord"] = True
            result[-1] = high
        else:
            result.append(note)
    return result


def read_system(system, drawings, glyphs, words=()):
    staff = system["staff"]
    g, top = staff["gap"], staff["top"]
    stems, beams = [], []
    for d in drawings:
        r = d["rect"]
        if r.y1 < top-6*g or r.y0 > top+10*g:
            continue
        if d["type"] == "s" and r.width < .1*g and 1.8*g < r.height < 14*g:
            stems.append(r)
        if (d["type"] == "f" and r.width > .8*g and .35*g <= r.height < 6*g
                and all(item[0] in ("l", "re") for item in d["items"])):
            beams.append(r)
    marks = [(x, y, c) for x, y, c in glyphs if top-6*g < y < top+8*g]
    # 반주나 다음 단에 속한 기호는 실제 오선 가까이 있는 것만 사용한다.
    rests = []
    words = list(words) + [(x, y, x+g, y, "3") for x, y, c in marks if c == "triplet"]
    for x, y, c in marks:
        if c not in RESTS or abs(y-top-2*g) > 1.6*g:
            continue
        for bar in system["measures"]:
            if bar["left"] <= x < bar["right"]:
                rests.append(dict(x=round(x, 2), y=round(y, 2), symbol=c,
                                  measure=bar["number"], kind="rest",
                                  beats=capacity(bar.get("meter", system["meter"])) if c == "∑" else RESTS[c]))
                break
    system["rests"] = rests
    for n in system["notes"]:
        n.update(kind="note", beats=read_length(n, stems, beams, marks, g))
    align_seconds(system["notes"], stems, g)
    system["notes"] = highest_notes(system["notes"], g)
    for bar in system["measures"]:
        events = sorted((n for n in system["notes"] + rests if n["measure"] == bar["number"]),
                        key=lambda n: n["x"])
        for i, n in enumerate(events):
            limit = events[i+1]["x"] if i+1 < len(events) else bar["right"]
            origin = n.get("dot_origin", n["x"])
            dots = [x for x, y, c in marks if c == "™" and 1.1*g < x-origin < 2.65*g
                    and x < limit and abs(y-n["y"]) < .65*g]
            n["dotted"] = bool(dots)
            if dots and n["beats"] is not None:
                n["beats"] *= 1.5
        meter = bar.get("meter", system["meter"])
        # Bitmap note positions refer to the left edge of each head.
        apply_triplets(events, words, top, g, meter, .65*g if system.get("bitmap") else 0)
        check_measure(bar, events, meter)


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
            review = "음표 중심이 오선 기준 위치에서 벗어났습니다." if event.get("review") else None
            if event.get("estimated"):
                review = "그림에서 추정한 음높이와 길이입니다. 원본을 확인하세요."
            if event.get("chord"):
                review = "화음에서 가장 높은 음을 선택했습니다. 원본을 확인하세요."
            if event.get("draft_review"):
                review = event["draft_review"]
            if tied and (event.get("draft_review") or previous.get("draft_review")):
                tied = False
            previous = event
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
