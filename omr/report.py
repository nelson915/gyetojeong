"""Machine-readable counts, failure examples and a portable Korean report."""

import base64
import csv
import json
from html import escape
from io import BytesIO

from PIL import Image

TITLES = {
    "all": "전체",
    "digital": "디지털 PDF",
    "clean": "선명한 PNG",
    "small": "저해상도 PNG",
    "photo": "기울기·그림자·잡음",
    "solo": "단선율",
    "piano": "피아노",
}
METRICS = {
    "음·쉼 F1": ("correct", "events"),
    "음높이": ("pitch_ok", "notes"),
    "길이": ("duration_ok", "events"),
    "쉼표": ("rest_ok", "rests"),
    "임시표": ("accidental_ok", "accidentals"),
    "화음 최고음": ("chord_ok", "chords"),
    "피아노 선율": ("piano_ok", "piano_notes"),
    "오선": ("staff_ok", "files"),
    "마디선": ("layout_ok", "files"),
    "박자표": ("meter_ok", "files"),
    "완전 일치 마디": ("bar_ok", "bars"),
    "완전 일치 파일": ("file_ok", "files"),
}


def fraction(counts, metric):
    num, den = METRICS[metric]
    if metric == "음·쉼 F1":
        return 2 * counts.get(num, 0), counts[den] + counts.get("predicted", 0)
    return counts.get(num, 0), counts.get(den, 0)


def percent(counts, metric):
    n, d = fraction(counts, metric)
    return 100 * n / d if d else None


def table(summary, previous=None):
    if previous and any(
        summary[k] != previous[k] for k in ("corpus", "guided", "version", "split")
    ):
        raise ValueError("동일한 데이터와 평가 방식의 기준값만 비교할 수 있습니다.")
    lines = [["구분", "파일", "실패", *METRICS]]
    order = (
        "all",
        "digital",
        "clean",
        "small",
        "photo",
        "solo",
        "piano",
        "Bravura",
        "Leland",
        "MuseJazz",
        "Petaluma",
        "2/4",
        "3/4",
        "4/4",
        "6/8",
    )
    for key in sorted(summary["groups"], key=order.index):
        c = summary["groups"][key]
        row = [TITLES.get(key, key), str(c["files"]), str(c.get("failures", 0))]
        for name in METRICS:
            rate = percent(c, name)
            value = f"{rate:.1f}%" if rate is not None else "—"
            if previous and rate is not None:
                old = percent(previous["groups"][key], name)
                if old is not None and abs(rate - old) >= 0.05:
                    value += f" ({rate - old:+.1f}p)"
            row.append(value)
        lines.append(row)
    return lines


def describe(n):
    if n is None:
        return "—"
    midi = n["midi"]
    return (
        ("쉼" if midi is None else str(midi))
        + f" / {n['units']}"
        + (" 붙임줄" if n.get("tie") else "")
    )


def samples(root, rows):
    """Embed representative misses, one per input kind, without external resources."""
    used = set()
    for row in rows:
        if not row["errors"]:
            continue
        name = row["file"].split("/")[-1]
        kind = "digital" if name.endswith(".pdf") else name.rsplit("-", 1)[1][:-4]
        if kind in used:
            continue
        used.add(kind)
        path = root / row["file"]
        if kind == "digital":
            path = root / "images" / path.parent.name / (path.stem + "-clean.png")
        stream = BytesIO()
        with Image.open(path) as im:
            im.thumbnail((1240, 600))
            im.save(stream, format="PNG")
        src = base64.b64encode(stream.getvalue()).decode()
        msg = escape(row["failure"]) or "첫 불일치부터 최대 5개를 표시합니다."
        items = "".join(
            f"<li>{e['bar']}마디 · 위치 {e['onset']} · {e['reason']} "
            f"&nbsp; {describe(e['expected'])} → {describe(e['actual'])}</li>"
            for e in row["errors"][:5]
        )
        yield (
            f"<article><h3>{TITLES[kind]} · {escape(name)}</h3><p>{msg}</p>"
            f'<img alt="합성 악보" src="data:image/png;base64,{src}"><ul>{items}</ul></article>'
        )


def write_report(root, summary, rows, previous=None):
    lines = table(summary, previous)
    out = root / (summary["split"] + ("-guided" if summary["guided"] else "-auto"))
    out.mkdir(exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (out / "errors.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "입력",
                "판독 경로",
                "실패 사유",
                "마디",
                "위치 (4분음표=24)",
                "차이",
                "정답 MIDI / 길이",
                "인식 MIDI / 길이",
            ]
        )
        for row in rows:
            counts = row["counts"]
            if row["route"] != "failed":
                for field, issue in (
                    ("meter_ok", "박자표"),
                    ("staff_ok", "오선"),
                    ("layout_ok", "마디선 또는 오선"),
                ):
                    if not counts[field] and not (field == "layout_ok" and not counts["staff_ok"]):
                        writer.writerow([row["file"], row["route"], "", "", "", issue, "", ""])
            for e in row["errors"]:
                writer.writerow(
                    [
                        row["file"],
                        row["route"],
                        row["failure"],
                        e["bar"],
                        e["onset"],
                        e["reason"],
                        describe(e["expected"]),
                        describe(e["actual"]),
                    ]
                )
    (out / "cases.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )
    header, *body = lines
    thead = "".join(f"<th>{name}</th>" for name in header)
    tbody = "".join(
        "<tr>" + "".join(f"<td>{escape(v)}</td>" for v in row) + "</tr>" for row in body
    )
    c = summary["groups"]["all"]
    label = "PNG · 원본 박자와 조표 제공" if summary["guided"] else "자동 판독 · 박자와 조표 추정"
    delta = " 괄호는 기준값에서 달라진 퍼센트포인트입니다." if previous else ""
    page = f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>계투정 · 악보 인식 평가</title>
<style>
body{{max-width:1320px;margin:auto;padding:3vw;font:15px/1.6 system-ui;color:#143b35;background:#f5f8f6}}
h1{{margin:0}}h3{{overflow-wrap:anywhere}}article,.wrap{{background:white;padding:16px;border-radius:12px;
margin-bottom:16px;overflow:auto}}table{{width:100%;white-space:nowrap;font:13px system-ui}}
th,td{{text-align:right;padding:8px 5px;border-bottom:1px solid #e1e9e5}}td:first-child,th:first-child{{text-align:left;position:sticky;left:0;background:#fff}}
tbody tr:first-child,tbody tr:first-child td:first-child{{background:#d6f4e7;font-weight:bold}}img{{width:100%}}li{{font-variant-numeric:tabular-nums}}
</style><h1>계투정 · 악보 인식 평가</h1>
<p>합성 악보 {summary["split"]} · {label} · {c["files"]}개 파일 · {c["bars"]}마디</p>
<h2>음표·쉼표 F1 {percent(c, "음·쉼 F1"):.1f}% · {c["bar_ok"]}마디 일치</h2>
<p>정답 {c["events"]}개 · 인식 {c["predicted"]}개 · 일치 {c["correct"]}개 · 판독 실패 {c.get("failures", 0)}개 파일 포함.
같은 곡의 글꼴과 화질을 바꾼 결과이며 실제 악보의 정확도와 다를 수 있습니다.</p>
<div class="wrap"><table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table></div>
<p>음·쉼 F1은 같은 마디와 시작 위치에서 음높이 또는 쉼, 길이, 붙임줄이 모두 맞아야 인정합니다.
누락과 추가 인식을 모두 반영합니다. 음표·쉼표가 전부 맞은 마디를 일치로 셉니다. 파일 전체가 일치하려면 오선, 마디선, 박자표도 맞아야 합니다. 항목별 비율은 각 정답 수가 기준입니다.
오선과 마디선은 최종 출력의 선율 오선과 내부 마디선 위치를 파일 단위로 확인합니다.{delta}</p>
<h2>입력 유형별 오류 예시</h2><p>위치와 길이는 4분음표를 24로 계산합니다. 위치 0은 마디 시작입니다.
음은 정답에서 인식 결과 순서로 MIDI 번호와 길이를 표시합니다. 전체 내역은 errors.csv에서 확인하세요.</p>
{"".join(samples(root, rows))}</html>"""
    (out / "report.html").write_text(page, encoding="utf-8")
    return "\n".join(
        "| " + " | ".join(line) + " |" for line in [header, ["---"] * len(header), *body]
    )
