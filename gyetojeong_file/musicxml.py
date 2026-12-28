"""단선율 MusicXML과 압축 MusicXML에서 연주 순서대로 정간보를 만든다."""
import argparse
from collections import Counter, defaultdict
from itertools import groupby
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook

from gyetojeong_file.gyetojeong import BASE, METERS, convert, parse_event
from gyetojeong_file.repeats import play_order


def xml(data):
    root = ET.fromstring(data)
    for element in root.iter():
        element.tag = element.tag.split("}")[-1]
    return root


def document(path):
    if path.suffix.lower() != ".mxl":
        return xml(path.read_bytes())
    with ZipFile(path) as archive:
        def read(name):
            if archive.getinfo(name).file_size > 32 * 1024 * 1024:
                raise ValueError("압축을 푼 XML이 32MB를 초과합니다.")
            return xml(archive.read(name))

        container = read("META-INF/container.xml")
        score = container.find(".//rootfile")
        if score is None:
            raise ValueError("MXL에 악보 경로가 없습니다.")
        return read(score.attrib["full-path"])


def parse_note(note, divisions, allow_chord=False, scale=4):
    if note.find("grace") is not None or (
            not allow_chord and note.find("chord") is not None):
        raise ValueError("단선율 화음과 독립 꾸밈음은 지원하지 않습니다.")
    ticks = Fraction(note.findtext("duration", "0")) * scale / divisions
    if ticks <= 0 or ticks.denominator != 1:
        raise ValueError("박 분할 단위를 확인하세요.")
    if note.find("rest") is not None:
        return ("쉼", None, ""), int(ticks), "", set()
    p = note.find("pitch")
    if p is None or p.findtext("step") not in list("CDEFGAB"):
        raise ValueError("음이름을 확인하세요.")
    name = "도레미파솔라시"["CDEFGAB".index(p.findtext("step"))]
    alter = Fraction(p.findtext("alter", "0"))
    if alter not in (-1, 0, 1):
        raise ValueError("겹임시표와 미분음은 지원하지 않습니다.")
    pitch = name, int(p.findtext("octave", ""))-3, {-1: "b", 0: "♮", 1: "#"}[alter]
    lyric = "".join(t.text or "" for t in note.findall("lyric[1]/text"))
    ties = {t.get("type") for t in note.findall("tie") + note.findall("notations/tied")}
    if "continue" in ties:
        ties.update(("start", "stop"))
    return pitch, int(ticks), lyric, ties


def musical_note(item, divisions, scale, chord=False):
    note = parse_note(item, divisions, allow_chord=chord, scale=scale)
    symbols = {"trill-mark": "트릴", "breath-mark": "숨표", "staccato": "끊기",
               "falloff": "퇴성", "scoop": "추성"}
    for mark in item.findall("notations/*/*"):
        if mark.tag in symbols:
            return (*note, symbols[mark.tag])
        if mark.tag == "other-ornament" and mark.text in ("농음", "추성", "퇴성"):
            return (*note, mark.text)
    return (*note, "")


def score_meter(part):
    time = part.find("measure/attributes/time")
    if time is None:
        return "4/4"
    return time.findtext("beats", "") + "/" + time.findtext("beat-type", "")


def select_melody(candidates, mode):
    """Prefer a sung line or a moving line under a repeated upper pedal."""
    pitches = defaultdict(list)
    lyrics = set()
    for midi, _, note, part in candidates:
        pitches[part].append(midi)
        if note[2]:
            lyrics.add(part)

    if mode and mode != "auto":
        return None
    if len(lyrics) == 1:
        return next(iter(lyrics))
    moving = [part for part, notes in pitches.items() if len(set(notes)) >= 3]
    if len(moving) == 1 and len(pitches) > 1 and all(
            len(set(notes)) == 1 for part, notes in pitches.items() if part != moving[0]):
        return moving[0]
    return None


def piano_line(measure, divisions, staff, voice, scale, capacity):
    """Choose a line, then preserve its onsets across overlapping voices."""
    cursor = end = 0
    onset = None
    candidates = []
    grace_positions = set()
    for item in measure:
        if item.tag not in ("note", "backup", "forward"):
            continue
        if item.find("grace") is not None:
            if item.findtext("staff", "1") == str(staff):
                grace_positions.add(cursor)
            continue
        length = Fraction(item.findtext("duration", "0")) * scale / divisions
        if length <= 0 or length.denominator != 1:
            raise ValueError("박 분할 단위를 확인하세요.")
        ticks = int(length)
        if item.tag != "note":
            cursor += ticks if item.tag == "forward" else -ticks
            onset = None
        else:
            if item.find("chord") is None:
                onset = cursor
                cursor += ticks
            if onset is None or onset + ticks > capacity:
                raise ValueError("화음 위치나 마디 길이를 확인하세요.")
            end = max(end, onset + ticks)
            if (item.findtext("staff", "1") == str(staff)
                    and (voice in (None, "", "auto", "highest") or item.findtext("voice", "1") == voice)
                    and item.find("rest") is None):
                note = musical_note(item, divisions, scale, chord=True)
                name, octave, sign = note[0]
                midi = parse_event(dict(gyenames=name, octave=str(octave), accidental=sign), 0).pitch
                candidates.append((midi, onset, note, item.findtext("voice", "1")))
        if not 0 <= cursor <= capacity:
            raise ValueError("성부의 박자 위치를 확인하세요.")
        end = max(end, cursor)

    preferred = select_melody(candidates, voice)
    slots = [None] * end
    alternatives = [set() for _ in range(end)]
    for event in candidates:
        midi, onset, note, part = event
        for pos in range(onset, onset + note[1]):
            alternatives[pos].add(midi)
            if preferred is not None and part != preferred:
                continue
            current = slots[pos]
            if current is None or midi > current[0]:
                slots[pos] = event

    result = []
    pos = 0
    for event, group in groupby(slots):
        duration = len(list(group))
        others = set().union(*alternatives[pos:pos+duration])
        if event is None:
            reason = "선택 성부의 쉼 구간에 다른 성부가 있습니다." if others else ""
            result.append((("쉼", None, ""), duration, "", set(), "", reason))
        else:
            midi, onset, (pitch, length, lyric, ties, ornament), part = event
            reason = ""
            if others and max(others) > midi:
                high = max(others)
                name = ("C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B")[high % 12]
                reason = f"{part}성부를 선택했습니다. 원곡의 {name}{high//12-1} 음과 겹칩니다."
            elif pos != onset or pos + duration != onset + length:
                reason = "다른 음과 겹쳐 지속음이 나뉘었습니다."
            # A higher voice can hide either end of a sustained note.
            if pos != onset:
                lyric = ornament = ""
                ties = ties - {"stop"}
            if pos + duration != onset + length:
                ties = ties - {"start"}
            result.append((pitch, duration, lyric, ties, ornament, reason))
        if any(pos <= tick < pos+duration for tick in grace_positions):
            *values, reason = result[-1]
            result[-1] = (*values, (reason + " 꾸밈음을 생략했습니다.").strip())
        pos += duration
    return result


def parse_part(root, part_id=None, staff=None, voice=None, *, reviews=None, chains=None):
    if root.tag != "score-partwise":
        raise ValueError("score-partwise MusicXML만 지원합니다.")
    part = next((p for p in root.findall("part") if not part_id or p.get("id") == part_id), None)
    if part is None:
        raise ValueError("파트 ID를 확인하세요.")
    if voice and not staff:
        raise ValueError("성부를 선택하려면 오선 번호를 지정하세요.")
    meter = score_meter(part)
    if meter not in METERS:
        raise ValueError("지원 박자 " + ", ".join(METERS))
    capacity = METERS[meter]*24
    scale = 16 if meter.endswith("/8") else 24
    bars, divisions, pickup = [], None, 0
    measures = part.findall("measure")
    for i, m in enumerate(measures):
        number = m.get("number", str(i+1))
        bar = dict(number=i, label=number, notes=[])
        for element in m:
            if element.tag == "attributes":
                divisions = Fraction(element.findtext("divisions", str(divisions or 0)))
                time = element.find("time")
                if time is not None and (time.findtext("beats"), time.findtext("beat-type")) != tuple(meter.split("/")):
                    raise ValueError(f"{number}마디 — 곡 중간의 박자 변경은 지원하지 않습니다.")
                if element.find("transpose") is not None:
                    raise ValueError("이조 악기는 실음으로 내보내 주세요.")
            elif staff and element.tag in ("backup", "forward", "note"):
                continue
            elif element.tag in ("backup", "forward"):
                raise ValueError(f"{number}마디 — 단선율 파트를 선택하세요.")
            elif element.tag == "note":
                if not divisions or divisions < 0:
                    raise ValueError(f"{number}마디 — divisions가 필요합니다.")
                bar["notes"].append((*musical_note(element, divisions, scale), ""))
            elif element.tag == "barline":
                repeat = element.find("repeat")
                if repeat is not None:
                    if repeat.get("times", "2") != "2":
                        raise ValueError("2회 연주 도돌이표만 지원합니다.")
                    bar["repeat_start" if repeat.get("direction") == "forward" else "repeat_end"] = True
                ending = element.find("ending")
                if ending is not None and ending.get("type") == "start":
                    bar["ending"] = int(ending.get("number", "0"))
                    if bar["ending"] not in (1, 2):
                        raise ValueError("1·2번 괄호만 지원합니다.")
        if staff:
            if not divisions or divisions < 0:
                raise ValueError(f"{number}마디 — divisions가 필요합니다.")
            try:
                bar["notes"] = piano_line(m, divisions, staff, voice, scale, capacity)
            except ValueError as exc:
                raise ValueError(f"{number}마디 — {exc}") from exc
        total = sum(n[1] for n in bar["notes"])
        if i == 0 and 0 < total < capacity:
            pickup = total
        elif total != capacity and not (i == len(measures)-1 and total == capacity-pickup):
            raise ValueError(f"{number}마디 — 합계 {total/24:g}박을 확인하세요.")
        bars.append(bar)

    if staff and not any(n[0][0] != "쉼" for bar in bars for n in bar["notes"]):
        raise ValueError("선택한 오선과 성부에 음표가 없습니다.")
    rows, pending = [], None
    for index in play_order(bars):
        for position, (pitch, ticks, lyric, ties, ornament, reason) in enumerate(bars[index]["notes"]):
            # An omitted chord tone may carry the other end of a tie.
            if staff and ("stop" not in ties or pending != pitch):
                pending = None
            if not staff and (("stop" in ties) != (pending is not None) or (pending and pending != pitch)):
                raise ValueError(f"{bars[index]['label']}마디 붙임줄을 확인하세요.")
            split = pending and chains is not None and position == 0
            if split:
                chain = chains.setdefault(len(rows)-1, str(len(rows)))
                chains[len(rows)] = chain
            if pending and not split:
                rows[-1][2] += ticks
            else:
                name, octave, sign = pitch
                row = [name, octave, ticks, lyric, sign, bars[index]["label"]]
                if ornament:
                    row.append(ornament)
                rows.append(row)
            if reviews is not None and reason:
                reviews[len(rows)-1] = reason
            pending = pitch if "start" in ties else None
    if (pending and not staff) or not rows:
        raise ValueError("음표 또는 마지막 붙임줄을 확인하세요.")
    for row in rows:
        row[2] /= 24
    return rows, pickup/24


def generate(path, part=None, instrument="정악", shift=0, title=None, pdf=True, source=None,
             staff=None, voice=None):
    root = document(path)
    reviews = {}
    chains = {}
    rows, pickup = parse_part(root, part, staff, voice, reviews=reviews, chains=chains)
    if source:
        reviews.update(source.get("reviews", {}))
    if source and "points" in source and len(source["points"]) != len(rows):
        raise ValueError("음표와 원본 위치 수가 다릅니다. MusicXML을 확인하세요.")
    selected = next(p for p in root.findall("part") if not part or p.get("id") == part)
    meter = score_meter(selected)
    book = Workbook()
    sheet = book.active
    sheet.append(["gyenames", "octave", "beats", "lyrics", "accidental", "measure", "ornament", "meter", "pickup", "review", "tie"])
    for index, row in enumerate(rows):
        sheet.append(row[:6] + [row[6] if len(row)>6 else None, meter,
                                pickup if index == 0 else None, reviews.get(index), chains.get(index)])
        for col in (4, 6):
            sheet.cell(sheet.max_row, col).data_type = "s"
    sheet.freeze_panes = "A2"
    for col in "ABCDEF":
        sheet.column_dimensions[col].width = 16
    output = path.with_suffix(".xml.xlsx")
    book.save(output)
    title = title or root.findtext("work/work-title") or root.findtext("movement-title") or path.stem
    convert(output, instrument=instrument, shift=shift, title=title, pdf=pdf, pickup=pickup, source=source, meter=meter)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--part", help="파트 ID (기본은 첫 번째 파트)")
    parser.add_argument("--staff", type=int, choices=(1, 2), help="피아노 오선 번호")
    parser.add_argument("--voice", help="auto(기본), highest(최고음) 또는 성부 번호")
    parser.add_argument("--instrument", choices=BASE, default="정악")
    parser.add_argument("--shift", type=int, default=0)
    parser.add_argument("--title")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    try:
        generate(args.file, args.part, args.instrument, args.shift, args.title, not args.no_pdf,
                 staff=args.staff, voice=args.voice)
    except (OSError, ValueError, KeyError, ZeroDivisionError, BadZipFile, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
