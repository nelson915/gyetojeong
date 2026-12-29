"""Check exported MusicXML against a first-system reference and try a full-page export."""
import argparse
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from gyetojeong_file.musicxml import document, generate
from .audiveris import first_system, metrics


def assess(path, reference, expected_bars, part_id=None):
    if not reference or not all(reference) or expected_bars < len(reference):
        raise ValueError("첫 단과 전체 마디 수를 확인하세요.")
    report = dict(xml=False, measures=None, export=False, count_ok=False,
                  first=metrics(reference, []))
    if not path.is_file():
        return dict(report, error="MusicXML 없음")
    try:
        root = document(path)
        part = next((p for p in root.findall("part") if not part_id or p.get("id") == part_id), None)
        if part is None:
            raise ValueError("파트 없음")
        count = len(part.findall("measure"))
        report.update(xml=True, part=part.get("id"), measures=count, count_ok=count == expected_bars)
        bars, rejected = first_system(root, part.get("id"))
        report.update(first=metrics(reference, bars), rejected=rejected)
        # Do not overwrite files alongside the external engine's MusicXML.
        with TemporaryDirectory() as folder:
            copy = Path(folder) / path.name
            copy.write_bytes(path.read_bytes())
            with redirect_stdout(sys.stderr):
                book = generate(copy, part=part.get("id"), staff=1, voice="highest", pdf=False)
            report["export"] = all(book.with_name(book.stem + "_정간보" + ext).is_file()
                                   for ext in (".html", ".hwpx"))
    except (ValueError, ParseError, BadZipFile, KeyError, ArithmeticError) as exc:
        report["error"] = str(exc)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("bars", type=int, help="첫 쪽에 인쇄된 전체 마디 수")
    parser.add_argument("scores", nargs="+", type=Path)
    parser.add_argument("--part", help="비교할 파트 ID (기본은 첫 파트)")
    args = parser.parse_args()
    ref = json.loads(args.reference.read_text(encoding="utf8"))
    results = {str(p): assess(p, ref, args.bars, args.part) for p in args.scores}
    print(json.dumps(results, ensure_ascii=False, indent=2))
