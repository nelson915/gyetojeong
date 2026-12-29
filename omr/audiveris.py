"""Compare a first printed system with a manually checked melody, before tie merging."""
import argparse
import json
from fractions import Fraction
from pathlib import Path

from gyetojeong_file.gyetojeong import METERS, parse_event
from gyetojeong_file.musicxml import document, piano_line, score_meter
from .evaluate import compare, prediction, recognize


def first_system(root, part_id=None):
    """Read Audiveris in printed order. Keep invalid bars as empty slots."""
    parts = [p for p in root.findall("part") if part_id is None or p.get("id") == part_id]
    if len(parts) != 1:
        raise ValueError("비교할 파트 하나를 --part로 지정하세요.")
    part = parts[0]
    meter = score_meter(part)
    if meter not in METERS:
        raise ValueError(f"지원하지 않는 박자 {meter}")
    scale = 16 if meter.endswith("/8") else 24
    divisions = 0
    bars, rejected = [], []
    for m in part.findall("measure"):
        if bars and any(p.get(k) == "yes" for p in m.findall("print")
                        for k in ("new-system", "new-page")):
            break
        divisions = Fraction(m.findtext("attributes/divisions", str(divisions)))
        try:
            if divisions <= 0:
                raise ValueError("divisions 누락")
            notes = piano_line(m, divisions, 1, "highest", scale, METERS[meter] * 24)
            bar = []
            for (name, octave, sign), units, *_ in notes:
                pitch = parse_event(dict(gyenames=name, octave=str(octave),
                                         accidental=sign), 0).pitch
                bar.append(dict(midi=pitch, units=units))
        except ValueError as exc:
            rejected.append((len(bars) + 1, str(exc)))
            bar = []
        bars.append(bar)
    return bars, rejected


def metrics(reference, result):
    # Score noteheads as printed, including tie continuations, without grading slurs.
    heard = [[dict(midi=n["midi"], units=n["units"]) for n in bar] for bar in result]
    c, errors = compare(reference, heard)
    total = c["events"] + c["predicted"]
    return dict(expected=c["events"], detected=c["predicted"], correct=c["correct"],
                f1=round(200*c["correct"]/total, 1) if total else None,
                bars=c["bars"], exact=c["bar_ok"], extra=c["extra_bars"],
                differences=sorted({e["bar"] for e in errors}))


def benchmark(pdf, xml, reference, part_id=None):
    systems, route = recognize(pdf)
    native = list(prediction(systems[:1]))
    scan, rejected = first_system(document(xml), part_id)
    return dict(route=route, native=metrics(reference, native),
                audiveris=metrics(reference, scan), rejected=rejected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("xml", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--part", help="Audiveris MusicXML 파트 ID")
    args = parser.parse_args()
    bars = json.loads(args.reference.read_text(encoding="utf8"))
    print(json.dumps(benchmark(args.pdf, args.xml, bars, args.part), ensure_ascii=False, indent=2))
