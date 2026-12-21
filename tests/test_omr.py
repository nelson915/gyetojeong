"""Regressions for generated supervision and benchmark scoring."""

import json
import math
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(find_spec("cv2") and find_spec("PIL"), "requirements-scan.txt 설치 필요")
class DatasetTests(unittest.TestCase):
    def test_reference_meter_pitches_and_repeatability(self):
        from omr.synthetic import compose, tone

        self.assertEqual(tone(0, 1)["midi"], 61)
        self.assertEqual(tone(-1, -1)["midi"], 58)
        for i in range(48):
            score = compose(i, i)
            self.assertEqual(score, compose(i, i))
            num, den = map(int, score["meter"].split("/"))
            for bar in score["bars"]:
                for name in ("melody", "bass") if score["piano"] else ("melody",):
                    self.assertEqual(sum(n["units"] for n in bar[name]), 96 * num // den)
                for note in bar["melody"]:
                    pitches = [t["midi"] for t in note["tones"]]
                    self.assertEqual(pitches, sorted(pitches, reverse=True))

    def test_group_split_and_label_alignment(self):
        from PIL import Image

        from omr.dataset import generate
        from omr.synthetic import CLASSES

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, [1, 1, 1], 915)
            with self.assertRaises(ValueError):
                generate(root, [1, 1, 1], 916)
            records = [
                json.loads(line) for line in (root / "manifest.jsonl").read_text().splitlines()
            ]
            self.assertEqual(len(records), 24)
            self.assertEqual(len({r["melody_id"] for r in records}), 3)
            for split in ("train", "val", "test"):
                rows = [r for r in records if r["split"] == split]
                self.assertEqual(len({r["melody_id"] for r in rows}), 1)
                self.assertEqual(len({r["font"] for r in rows}), 2)
                for row in rows:
                    if row["kind"] == "digital":
                        continue
                    with Image.open(root / row["file"]) as img:
                        self.assertEqual(img.size, (row["width"], row["height"]))
                        for line in (root / row["labels"]).read_text().splitlines():
                            k, x, y, w, h = map(float, line.split())
                            self.assertIn(int(k), range(len(CLASSES)))
                            self.assertTrue(0 <= x - w / 2 < x + w / 2 <= 1)
                            self.assertTrue(0 <= y - h / 2 < y + h / 2 <= 1)
                            box = (
                                (x - w / 2) * img.width,
                                (y - h / 2) * img.height,
                                (x + w / 2) * img.width,
                                (y + h / 2) * img.height,
                            )
                            pixels = tuple(map(math.floor, box[:2])) + tuple(
                                map(math.ceil, box[2:])
                            )
                            self.assertLess(img.crop(pixels).getextrema()[0], 170, line)

    def test_failed_files_and_unread_bars_count_as_misses(self):
        from omr.dataset import generate
        from omr.evaluate import evaluate, prediction
        from omr.report import percent, write_report

        placeholder = {
            "notes": [],
            "rests": [{"x": 1, "measure": 1, "missing": True, "beats": 4}],
            "measures": [{"number": 1}],
        }
        self.assertEqual(list(prediction([placeholder])), [[]])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, [0, 1, 0], 915)
            with patch("omr.evaluate.recognize", side_effect=ValueError("인식 실패")):
                summary, rows = evaluate(root, "val")
            c = summary["groups"]["all"]
            self.assertEqual(c["failures"], 8)
            self.assertEqual(c["bars"], 32)
            self.assertEqual(percent(c, "음·쉼 F1"), 0)
            write_report(root, summary, rows)
            self.assertIn("인식 실패", (root / "val-auto/report.html").read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                write_report(root, summary, rows, dict(summary, guided=True))

    def test_scoring_uses_onsets_and_penalizes_extra_events(self):
        from omr.evaluate import compare
        from omr.report import percent

        a = {"midi": 60, "units": 24}
        b = {"midi": 61, "units": 24, "accidental": 1}
        rest = {"midi": None, "units": 24}
        c, errors = compare([[a, b, rest], [a]], [[dict(a, units=48), rest], [a, b]])
        self.assertEqual(c["correct"], 2)
        self.assertEqual(c["rest_ok"], 1)
        self.assertEqual(c["accidental_ok"], 0)
        self.assertEqual(percent(c, "음·쉼 F1"), 50)
        self.assertEqual([e["reason"] for e in errors], ["길이", "누락", "추가"])
        c, _ = compare([[a]], [[a, b]])
        self.assertAlmostEqual(percent(c, "음·쉼 F1"), 200 / 3)
        self.assertFalse(c["bar_ok"])
