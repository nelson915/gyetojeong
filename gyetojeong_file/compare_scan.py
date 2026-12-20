"""Compare an image-only recognition run to a separate digital score, by printed bar."""
import argparse
import csv
from itertools import zip_longest
from pathlib import Path

from gyetojeong_file.musicxml import document, parse_note
from gyetojeong_file.gyetojeong import parse_event
from gyetojeong_file.pdf_notes import extract
from gyetojeong_file.pdf_rhythm import timeline


def recognized(path):
    divisions = 0
    for m in document(path).findall("part/measure"):
        divisions = int(m.findtext("attributes/divisions", str(divisions)))
        events = []
        for note in m.findall("note"):
            (name, octave, sign), ticks, _, ties = parse_note(note, divisions)
            pitch = parse_event(dict(gyenames=name, octave=octave, accidental=sign), 0).pitch
            events.append((pitch, ticks/4, "stop" in ties))
        yield events


def reference(path):
    for s in extract(path):
        for b in s["measures"]:
            yield b["number"], [(n.get("midi"), n["beats"], n.get("tie_in", False))
                                for n in timeline(s) if n["measure"] == b["number"]]


def compare(expected, actual, output):
    errors = [0, 0, 0]
    count = 0
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["마디", "순번", "기준 MIDI", "인식 MIDI", "기준 박", "인식 박",
                         "기준 붙임줄", "인식 붙임줄", "일치"])
        for bar, heard in zip_longest(expected, actual):
            number, written = bar or ("추가", [])
            for i, (a, b) in enumerate(zip_longest(written, heard or []), 1):
                a = a or ("누락",)*3
                b = b or ("누락",)*3
                count += 1
                for j in range(3):
                    errors[j] += a[j] != b[j]
                writer.writerow([number, i, *[v for pair in zip(a, b) for v in pair], a == b])
    return count, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("digital", type=Path)
    parser.add_argument("scan_xml", type=Path)
    args = parser.parse_args()
    output = args.scan_xml.with_suffix(".comparison.csv")
    count, errors = compare(reference(args.digital), recognized(args.scan_xml), output)
    print(f"{count}개 대조, 음높이 또는 쉼표 오류 {errors[0]}, 길이 오류 {errors[1]}, "
          f"붙임줄 오류 {errors[2]} — {output}")
