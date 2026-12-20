"""단선율 MusicXML과 압축 MusicXML에서 연주 순서대로 정간보를 만든다."""
import argparse
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook

from gyetojeong_file.gyetojeong import BASE, convert
from gyetojeong_file.pdf_score import play_order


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


def parse_note(note, divisions):
    if any(note.find(tag) is not None for tag in ("chord", "grace", "time-modification")):
        raise ValueError("화음, 꾸밈음, 잇단음표는 지원하지 않습니다.")
    ticks = Fraction(note.findtext("duration", "0")) * 4 / divisions
    if ticks <= 0 or ticks.denominator != 1:
        raise ValueError("16분음표 단위 길이가 필요합니다.")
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


def parse_part(root, part_id=None):
    if root.tag != "score-partwise":
        raise ValueError("score-partwise MusicXML만 지원합니다.")
    part = next((p for p in root.findall("part") if not part_id or p.get("id") == part_id), None)
    if part is None:
        raise ValueError("파트 ID를 확인하세요.")
    bars, divisions, pickup = [], None, 0
    measures = part.findall("measure")
    for i, m in enumerate(measures):
        number = m.get("number", str(i+1))
        bar = dict(number=i, label=number, notes=[])
        for element in m:
            if element.tag == "attributes":
                divisions = Fraction(element.findtext("divisions", str(divisions or 0)))
                time = element.find("time")
                if time is not None and (time.findtext("beats"), time.findtext("beat-type")) != ("4", "4"):
                    raise ValueError(f"{number}마디 — 4/4박자만 지원합니다.")
                if element.find("transpose") is not None:
                    raise ValueError("이조 악기는 실음으로 내보내 주세요.")
            elif element.tag in ("backup", "forward"):
                raise ValueError(f"{number}마디 — 단선율 파트를 선택하세요.")
            elif element.tag == "note":
                if not divisions or divisions < 0:
                    raise ValueError(f"{number}마디 — divisions가 필요합니다.")
                bar["notes"].append(parse_note(element, divisions))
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
        total = sum(n[1] for n in bar["notes"])
        if i == 0 and 0 < total < 16:
            pickup = total/4
        elif total != 16 and not (i == len(measures)-1 and total == 16-pickup*4):
            raise ValueError(f"{number}마디 — 합계 {total/4}박을 확인하세요.")
        bars.append(bar)

    rows, pending = [], None
    for index in play_order(bars):
        for pitch, ticks, lyric, ties in bars[index]["notes"]:
            if ("stop" in ties) != (pending is not None) or (pending and pending != pitch):
                raise ValueError(f"{bars[index]['label']}마디 붙임줄을 확인하세요.")
            if pending:
                rows[-1][2] += ticks/4
            else:
                name, octave, sign = pitch
                rows.append([name, octave, ticks/4, lyric, sign, bars[index]["label"]])
            pending = pitch if "start" in ties else None
    if pending or not rows:
        raise ValueError("음표 또는 마지막 붙임줄을 확인하세요.")
    return rows, pickup


def generate(path, part=None, instrument="정악", shift=0, title=None, pdf=True, source=None):
    root = document(path)
    rows, pickup = parse_part(root, part)
    if source and len(source["points"]) != len(rows):
        raise ValueError("음표와 원본 위치 수가 다릅니다. MusicXML을 확인하세요.")
    book = Workbook()
    sheet = book.active
    sheet.append(["gyenames", "octave", "beats", "lyrics", "accidental", "measure"])
    for row in rows:
        sheet.append(row)
        for col in (4, 6):
            sheet.cell(sheet.max_row, col).data_type = "s"
    sheet.freeze_panes = "A2"
    for col in "ABCDEF":
        sheet.column_dimensions[col].width = 16
    output = path.with_suffix(".xml.xlsx")
    book.save(output)
    title = title or root.findtext("work/work-title") or root.findtext("movement-title") or path.stem
    convert(output, instrument=instrument, shift=shift, title=title, pdf=pdf, pickup=pickup, source=source)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--part", help="파트 ID (기본은 첫 번째 파트)")
    parser.add_argument("--instrument", choices=BASE, default="정악")
    parser.add_argument("--shift", type=int, default=0)
    parser.add_argument("--title")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    try:
        generate(args.file, args.part, args.instrument, args.shift, args.title, not args.no_pdf)
    except (OSError, ValueError, KeyError, ZeroDivisionError, BadZipFile, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
