"""Benchmark the shared recognition engine before transposition or tie merging."""

import hashlib
import json
from collections import Counter, defaultdict
from itertools import zip_longest

from PIL import Image

from gyetojeong_file.pdf_draft import prepare_draft
from gyetojeong_file.pdf_notes import extract
from gyetojeong_file.pdf_pixels import extract_file, read_page
from gyetojeong_file.pdf_rhythm import timeline
from gyetojeong_file.pdf_score import annotate_system, needs_piano_draft, read_pdf

from .dataset import versions


def recognize(path, settings=None):
    if path.suffix == ".pdf":
        systems = read_pdf(
            lambda: extract(path, annotate_system),
            lambda options: extract_file(path, options),
            auto=True,
        )
        route = "fallback" if systems[0].get("fallback") else "digital"
        if needs_piano_draft(systems):
            prepare_draft(systems)
            route = "draft"
        return systems, route
    with Image.open(path) as image:
        # Same size caps as website/worker.js. Pillow's resampler may differ.
        scale = min(3, 2400 / image.width, 3200 / image.height)
        size = tuple(round(d * scale) for d in image.size)
        gray = image.convert("L").resize(size, Image.Resampling.BILINEAR)
        meter, key = settings or ("auto", None)
        return read_page(gray.tobytes(), gray.width, 1, 1, 1, meter, key), "raster"


def reference(score):
    return [
        [
            {
                "midi": n["tones"][0]["midi"] if n["tones"] else None,
                "units": n["units"],
                "chord": len(n["tones"]) > 1,
                "accidental": n.get("accidental"),
            }
            for n in bar["melody"]
        ]
        for bar in score["bars"]
    ]


def prediction(systems):
    for system in systems:
        events = timeline(system)
        for bar in system["measures"]:
            # A silent placeholder for an unread bar must never earn rest credit.
            yield [
                {
                    "midi": n.get("midi"),
                    "units": round(n["beats"] * 24),
                    "tie": n.get("tie_in", False),
                    "accidental": {"#": 1, "n": 0, "b": -1}.get(n.get("accidental")),
                }
                for n in events
                if n["measure"] == bar["number"] and not n.get("missing")
            ]


def onsets(notes):
    result = {}
    t = 0
    for n in notes:
        if n["units"] <= 0:
            raise ValueError("음 길이는 양수여야 합니다.")
        result[t] = n
        t += n["units"]
    return result


def compare(expected, actual, piano=False):
    """Match only within a measure at the same tick, resetting at each barline."""
    c, errors = Counter(), []
    for bar, (written, heard) in enumerate(zip_longest(expected, actual), 1):
        c["bars"] += written is not None
        c["extra_bars"] += written is None
        a, b = onsets(written or []), onsets(heard or [])
        c["events"] += len(a)
        c["predicted"] += len(b)
        exact = bool(a) and len(a) == len(b)
        for t in sorted(a.keys() | b.keys()):
            ref, pred = a.get(t), b.get(t)
            if ref is None:
                reason = "추가"
            else:
                pitch = pred is not None and ref["midi"] == pred["midi"]
                duration = pred is not None and ref["units"] == pred["units"]
                c["duration_ok"] += duration
                if ref["midi"] is None:
                    c["rests"] += 1
                    c["rest_ok"] += pitch
                else:
                    c["notes"] += 1
                    c["pitch_ok"] += pitch
                    if piano:
                        c["piano_notes"] += 1
                        c["piano_ok"] += pitch
                    if ref.get("chord"):
                        c["chords"] += 1
                        c["chord_ok"] += pitch
                    if ref.get("accidental") is not None:
                        c["accidentals"] += 1
                        c["accidental_ok"] += pitch and pred.get("accidental") == ref["accidental"]
                if pred is None:
                    reason = "누락"
                else:
                    reason = "·".join(
                        k
                        for k, wrong in (
                            ("음높이/쉼", not pitch),
                            ("길이", not duration),
                            ("붙임줄", pred.get("tie")),
                        )
                        if wrong
                    )
            if reason:
                exact = False
                errors.append(
                    {"bar": bar, "onset": t, "reason": reason, "expected": ref, "actual": pred}
                )
            else:
                c["correct"] += 1
        c["bar_ok"] += exact
    return c, errors


def geometry(systems, sample):
    """Compare output melody staff and inner bar lines in staff-space units."""
    if len(systems) != 1:
        return False, False
    staff = systems[0]["staff"]
    # Coordinates of a straightened photo refer to the padded canvas.
    if sample["kind"] == "digital":
        scale = 1
        height = sample["page_height"]
    else:
        scale = min(3, 2400 / sample["width"], 3200 / sample["height"])
        height = round(sample["height"] * scale)
        scale *= sample["scale"]
    gap = sample["gap"] * scale
    expected = height / 2 + (sample["top"] - sample["page_height"] / 2) * scale
    staff_ok = abs(staff["top"] - expected) <= gap * 0.5 and abs(staff["gap"] - gap) < 0.15 * gap
    boundaries = [(b["right"] - staff["left"]) / gap for b in systems[0]["measures"][:-1]]
    edges = sample["boundaries"]
    ok = len(edges) == len(boundaries) and all(abs(x - y) < 0.6 for x, y in zip(edges, boundaries))
    return staff_ok, staff_ok and ok


def evaluate(root, split, guided=False):
    groups = defaultdict(Counter)
    identity = hashlib.sha256()
    rows = []
    with (root / "manifest.jsonl").open(encoding="utf-8") as manifest:
        for line in manifest:
            sample = json.loads(line)
            kind = sample["kind"]
            if sample["split"] != split or (guided and kind == "digital"):
                continue
            raw = (root / sample["truth"]).read_bytes()
            score = json.loads(raw)
            identity.update(line.encode())
            identity.update(raw)
            path = root / sample["file"]
            if not path.is_file():
                raise FileNotFoundError(path)
            settings = (score["meter"], score["key"]) if guided else None
            failure = ""
            try:
                systems, route = recognize(path, settings)
            except ValueError as error:
                systems, route, failure = [], "failed", str(error)
            actual = list(prediction(systems))
            c, errors = compare(reference(score), actual, score["piano"])
            c["files"] = 1
            c["failures"] = int(not systems)
            c["staff_ok"], c["layout_ok"] = geometry(systems, sample)
            c["meter_ok"] = bool(systems) and all(s["meter"] == score["meter"] for s in systems)
            c["file_ok"] = (
                not errors and c["layout_ok"] and c["meter_ok"] and c["bars"] == len(actual)
            )
            for name in (
                "all",
                kind,
                sample["font"],
                score["meter"],
                "piano" if score["piano"] else "solo",
            ):
                groups[name].update(c)
            rows.append(
                {
                    "file": sample["file"],
                    "truth": sample["truth"],
                    "route": route,
                    "failure": failure,
                    "detected_meter": systems[0]["meter"] if systems else None,
                    "counts": c,
                    "errors": errors,
                }
            )
    if not rows:
        raise ValueError("평가할 파일이 없습니다.")
    summary = {
        "version": 1,
        "split": split,
        "guided": guided,
        "corpus": identity.hexdigest(),
        "versions": versions(),
        "groups": dict(groups),
    }
    return summary, rows
