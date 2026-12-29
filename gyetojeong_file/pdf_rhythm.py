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
    width = 1.1 if note.get("symbol") == "mute" else 1.3
    for r in stems:
        if abs(r.x0-x) < .2*gap and abs(r.y0-y) < .35*gap:
            return r.x0, r.y1
        if abs(r.x0-x-width*gap) < .25*gap and abs(r.y1-y) < .35*gap:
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
    groups = set()
    for x0, y0, x1, y1, label, *_ in words:
        if label != "3" or not top-6*gap < (y0+y1)/2 < top+10*gap:
            continue
        center = (x0+x1)/2 - center_offset
        candidates = []
        for i in range(len(events)-2):
            a, b, c = events[i:i+3]
            if not (a["beats"] == b["beats"] == c["beats"] and a["beats"] in (.25, .5, 1)):
                continue
            # Numerals above an up-stem beam can be centered on the
            # stems, a full notehead to the right of the written origins.
            if not a["x"] < center < c["x"] + 1.5*gap:
                continue
            distance = abs(b["x"]-center) if center < c["x"] else gap
            if all(e.get("stem") == "up" and e.get("beams") for e in (a, b, c)):
                beam_center = (a["x"]+c["x"])/2 + 1.3*gap
                if abs(beam_center-(x0+x1)/2) < .55*gap:
                    distance = min(distance, abs(beam_center-(x0+x1)/2))
            if distance < gap:
                candidates.append((distance, i))
        candidates.sort()
        if candidates and (len(candidates) == 1 or candidates[1][0]-candidates[0][0] > .4*gap):
            groups.add(candidates[0][1])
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
                or a["symbol"] not in ("œ", "˙", "mute") or any(n["symbol"] != a["symbol"] for n in left+right)
                or not any(.4*gap < abs(u["y"]-v["y"]) < .6*gap for u in left for v in right)):
            continue
        top = min(n["y"] for n in left+right)
        bottom = max(n["y"] for n in left+right)
        # Narrow cross heads may overhang their shared stem.
        tolerance = .22 if a["symbol"] == "mute" else .15
        if not any(abs(r.x0-b["x"]) < tolerance*gap and
                   ((abs(r.y0-top) < .35*gap and r.y1 > bottom+gap)
                    or (abs(r.y1-bottom) < .35*gap and r.y0 < top-gap))
                   for r in stems):
            continue
        for note in left+right:
            note["dot_origin"] = b["x"]
        for note in right:
            note["x"] = a["x"]


def crossing_melody(events, target, gap):
    """Follow stems through a crossing only when both voices span the bar."""
    if not target or any(not e.get('beats') or e.get('grace') for e in events):
        return None
    up = [e for e in events if e.get('stem') == 'up']
    down = [e for e in events if e.get('stem') == 'down']
    if min(len(up), len(down)) < 2 or len(up)+len(down) != len(events):
        return None
    if any(e.get('lyric') for e in down):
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
    above = sum(high[t]['y']+.75*gap <= low[t]['y'] for t in common)
    if above < 2 or above*2 <= len(common):
        return None
    return up


def piano_notes(system, marks, gap):
    """Check independent stems before reducing simultaneous heads to chords."""
    by_bar = {bar["number"]: [] for bar in system["measures"]}
    for note in system["notes"]:
        by_bar[note["measure"]].append(note)
    silent = {r["measure"] for r in system["rests"]}
    result = []
    for bar in system["measures"]:
        notes = by_bar[bar["number"]]
        # Dots are resolved after chord reduction. Never infer two complete
        # voices while an augmentation or a rest remains unassigned.
        if (bar["number"] not in silent and len(notes) >= 4 and
                not any(c == "™" and bar["left"] <= x < bar["right"] for x, _, c in marks)):
            target = capacity(bar.get("meter", system["meter"]))
            melody = crossing_melody(notes, target, gap)
            if melody:
                for note in melody:
                    note["voice_review"] = "기둥이 위로 향한 성부를 선택했어요. 원본과 대조하세요."
                notes = melody
        result.extend(notes)
    return result


def highest_notes(notes, gap):
    """Keep the upper note of a vertical chord and share the stem duration."""
    result = []
    for note in notes:
        if result and abs(note["x"]-result[-1]["x"]) < .1*gap and note["measure"] == result[-1]["measure"]:
            high, low = sorted((result[-1], note), key=lambda n: n["y"])
            if high["beats"] is None and high["symbol"] == low["symbol"]:
                high["beats"] = low["beats"]
                for field in ("stem", "beams", "flags"):
                    if field in low:
                        high[field] = low[field]
            high["chord"] = True
            result[-1] = high
        else:
            result.append(note)
    return result


def record_graces(events, selected):
    """Keep the omitted pitches on the following principal note for review."""
    notes = [n for n in selected if n["kind"] == "note"]
    for grace in events:
        if grace.get("grace") and notes:
            main = next((n for n in notes if n["x"] > grace["x"]), notes[-1])
            main.setdefault("grace_pitches", []).append(grace["pitch"])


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
    if system.get("guitar"):
        # Cross heads are muted strums. Keep the shared stem duration
        # as one silence, never as the pitch of a fretted note.
        muted = []
        for x, y, c in sorted(marks):
            if c != "mute":
                continue
            bar = next((b for b in system["measures"] if b["left"] <= x < b["right"]), None)
            if bar:
                hit = dict(x=x, y=y, measure=bar["number"], symbol="mute")
                hit["beats"] = read_length(hit, stems, beams, marks, g)
                muted.append(hit)
        align_seconds(muted, stems, g)
        for hit in highest_notes(muted, g):
            rests.append(dict(x=hit["x"], y=hit["y"], measure=hit["measure"], kind="rest",
                              beats=hit["beats"], symbol="mute", estimated=True))
        dots = [d["rect"] for d in drawings if d["type"] == "f"
                and .34*g < d["rect"].width < .5*g and .34*g < d["rect"].height < .5*g]
        for rest in rests:
            if rest["symbol"] == "Ó" and any(
                    1.4*g < r.x0-rest["x"] < 2.3*g and abs(r.y1-rest["y"]) < .55*g for r in dots):
                rest["beats"] *= 1.5
    system["rests"] = rests
    for n in system["notes"]:
        n.update(kind="note", beats=read_length(n, stems, beams, marks, g))
        if system.get("guitar") and n["beats"] and any(
                1.4*g < r.x0-n["x"] < 2.3*g and abs(r.y1-n["y"]) < .55*g for r in dots):
            n["beats"] *= 1.5
    align_seconds(system["notes"], stems, g)
    if system.get("paired") and not system.get("guitar"):
        system["notes"] = piano_notes(system, marks, g)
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
        offset = .65*g if system.get("bitmap") else 0
        # A lower voice can hide a complete triplet in the piano draft.
        # Retain only nearby numerals for a second pass after voice selection.
        if system.get("paired"):
            labels = [w for w in words if w[4] == "3" and bar["left"] <= w[0] < bar["right"]
                      and top-6*g < (w[1]+w[3])/2 < top+10*g]
            if labels:
                bar["triplet_labels"] = labels
        normal = [n for n in events if not n.get("grace")]
        if len(normal) < len(events) and any(n["kind"] == "note" for n in normal):
            apply_triplets(normal, words, top, g, meter, offset)
            if (capacity(meter) and all(n["beats"] for n in normal)
                    and isclose(sum(n["beats"] for n in normal), capacity(meter))):
                record_graces(events, normal)
                system["notes"] = [n for n in system["notes"]
                                   if n["measure"] != bar["number"] or not n.get("grace")]
                events = normal
        apply_triplets(events, words, top, g, meter, offset)
        check_measure(bar, events, meter)


def timeline(system):
    return sorted(system["notes"] + system["rests"], key=lambda e: e["x"])


def tied(prev, note, curves, gap):
    if not prev or prev["written"] != note["written"]:
        return False
    return any(abs(r.x0-prev["x"]-.7*gap) < gap and abs(r.x1-note["x"]-.7*gap) < gap
               and min(abs(r.y0-note["y"]), abs(r.y1-note["y"])) < 1.5*gap
               for r in curves)


def connect(system, previous, curves):
    """동일 음 사이의 곡선을 연결하고 단 경계에서는 양쪽 곡선 조각을 확인한다."""
    events = timeline(system)
    if not events:
        return None
    g = system["staff"]["gap"]
    last = previous
    for n in events:
        if n["kind"] != "note":
            last = None
            continue
        n.update(tie_in=False, tie_out=False)
        if (last and n["written"] == last["written"]
                and ("accidental" not in n or n["midi"] == last["midi"])):
            if last is previous:
                linked = any(r.x0 < n["x"] and abs(r.x1-n["x"]-.7*g) < g
                             and abs(r.y0-n["y"]) < 2*g for r in curves)
            else:
                # Chord reduction can make upper heads adjacent for the first time.
                linked = n["pitch_source"] == "tie" or tied(last, n, curves, g)
            if linked:
                n.update(tie_in=True, pitch_source="tie", midi=last["midi"],
                         pitch=last["pitch"], alter=last["alter"])
                last["tie_out"] = True
        last = n
    if last and any(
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
    score.append(["gyenames", "octave", "beats", "lyrics", "accidental", "measure", "meter", "pickup", "review", "tie"])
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
            if event.get("symbol") == "mute":
                review = "기타 뮤트를 쉼표로 바꿨어요. 원본에서 길이를 확인하세요."
            elif event.get("estimated"):
                review = "그림에서 추정한 음높이와 길이입니다. 원본을 확인하세요."
            if event.get("chord"):
                review = "화음에서 가장 높은 음을 선택했습니다. 원본을 확인하세요."
            if event.get("voice_review"):
                review = event["voice_review"]
            if event.get("draft_review"):
                review = event["draft_review"]
            if event.get("grace_pitches"):
                detail = "꾸밈음 생략 (" + " → ".join(event["grace_pitches"]) + ")"
                review = detail + (" · " + review if review else " — 원본과 대조하세요.")
            if tied and (event.get("draft_review") or previous.get("draft_review")):
                tied = False
            # Keep both printed positions at a barline. A chain ID belongs
            # to this occurrence only, even when the score repeats.
            chain = None
            if tied and previous["measure"] != number:
                origin = score.cell(score.max_row, 10)
                chain = origin.value or str(score.max_row)
                origin.value = chain
            previous = event
            if tied and not chain:
                if review:
                    score.cell(score.max_row, 9, review)
                duration = score.cell(score.max_row, 3)
                if duration.value is None or event["beats"] is None:
                    raise ValueError("붙임줄의 길이를 확인할 수 없습니다.")
                duration.value += length
                continue
            if locations is not None:
                locations.append((system["page"], system["system"], event["x"],
                                  event["y"], event.get("written"), event.get("alter", 0)))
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
                          meter, pickup, review, chain])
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
