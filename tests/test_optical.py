"""Exercise shipped weights, reference-free decoding and dataset boundaries."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from gyetojeong_file.optical import MODEL, XS, YS, Detector, classify
from gyetojeong_file.pdf_notes import Staff
from gyetojeong_file.pdf_pixels import read_page, repeated_signature
from gyetojeong_file.pdf_rhythm import timeline


def example(font="Bravura"):
    """Two compound bars, F sharp, a shared stem and a rest."""
    from omr.synthetic import engrave, tone

    def event(group, length, *pitches):
        return {"group": group, "units": length, "tones": [tone(p, int(p == 3)) for p in pitches]}

    bars = [
        {"melody": [event(0, 12, 3), event(0, 12, 5), event(0, 12, 7, 5), event(1, 36, 8)]},
        {"melody": [event(0, 24), event(0, 12, 3), event(1, 36, 5)]},
    ]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "meter.pdf"
        engrave({"meter": "6/8", "key": 1, "piano": False, "bars": bars}, font, 9, path)
        with pymupdf.open(path) as doc:
            return doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)


class OpticalTests(unittest.TestCase):
    def test_header_exclusion_requires_ordered_signs(self):
        detector = Detector(b"", 400, Staff(0, 400, 40, 10))
        signs = {(40, 40)}
        detector.at = lambda x, y, **kw: (1., "sharp" if (x, y) in signs else "background")
        self.assertEqual(detector.signature_span(150), (1, None))
        signs.add((52, 55))
        key, end = detector.signature_span(150)
        self.assertEqual(key, 2)
        self.assertTrue(52 < end < 62)

    def test_repeated_key_requires_two_votes_and_a_majority(self):
        self.assertEqual(repeated_signature([3, 3, 0]), 3)
        self.assertEqual(repeated_signature([-2, -2]), -2)
        for votes in ([], [1], [2, 0], [1, 1, -1, -1], [0, 0, 1]):
            self.assertEqual(repeated_signature(votes), 0)

    @unittest.skipUnless(find_spec("cv2") and find_spec("PIL"), "requirements-scan.txt")
    def test_jazz_digits_fit_and_share_one_reference(self):
        from omr.dataset import generate

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, [1, 0, 0], 101, jazz=True)
            records = [json.loads(r) for r in (root / "manifest.jsonl").read_text().splitlines()]
            self.assertEqual(len(records), 16)
            self.assertEqual(len({r["melody_id"] for r in records}), 1)
            clean = [r for r in records if r["kind"] == "clean"]
            self.assertEqual(
                {r["font"] for r in clean}, {"MuseJazz", "Petaluma", "Leland", "Bravura"}
            )
            for row in clean:
                boxes = (root / row["labels"]).read_text().splitlines()
                digits = [list(map(float, b.split())) for b in boxes if b.startswith("2 ")]
                a, b = digits
                self.assertLessEqual(a[2] + a[4] / 2, b[2] - b[4] / 2 + 0.001)

    def test_packaged_network_and_edge_padding(self):
        model = json.loads(MODEL.read_text())
        self.assertEqual(len(model["layers"][0]["weights"][0]), len(XS) * len(YS))
        self.assertEqual(len(model["classes"]), len(model["layers"][1]["bias"]))
        self.assertEqual(classify([0.0] * (len(XS) * len(YS)))[1], "background")
        d = Detector(bytes([0]) * 10000, 100, Staff(0, 100, 12, 10))
        for point in [(0, 50), (99, 50), (50, 0), (50, 99)]:
            self.assertEqual(d.at(*point), (0.0, "background"))

    @unittest.skipUnless(find_spec("PIL"), "Pillow required for engraving")
    def test_time_signature_key_chord_rest_and_manual_override(self):
        for font in ("Bravura", "Leland", "Petaluma", "MuseJazz"):
            pix = example(font)

            def read(meter, key, pix=pix):
                (system,) = read_page(pix.samples, pix.width, 1, 1, 1, meter, key)
                return system

            system = read("auto", None)
            self.assertEqual((system["meter"], system["key"]), ("6/8", 1))
            self.assertTrue(all(bar.get("model") for bar in system["measures"]))
            self.assertEqual(
                [(n.get("midi"), n["beats"]) for n in timeline(system)],
                [(66, 0.5), (69, 0.5), (72, 0.5), (74, 1.5), (None, 1), (66, 0.5), (69, 1.5)],
            )
            override = read("3/4", 0)
            self.assertEqual((override["meter"], override["key"]), ("3/4", 0))
            self.assertEqual(override["notes"][0]["midi"], 65)

    @unittest.skipUnless(find_spec("cv2") and find_spec("PIL"), "requirements-scan.txt")
    def test_training_uses_only_train_and_inverse_rotates_centres(self):
        from omr.dataset import generate
        from omr.train import anchors, dataset

        with TemporaryDirectory() as temp:
            root = Path(temp)
            generate(root, [1, 1, 1], 719)
            records = list(map(json.loads, (root / "manifest.jsonl").read_text().splitlines()))
            clean, photo = records[1], records[3]
            for (x, y, k), (a, b, label) in zip(
                anchors(root, clean), anchors(root, photo), strict=True
            ):
                self.assertEqual(k, label)
                self.assertAlmostEqual(x, a, delta=0.05)
                self.assertAlmostEqual(y, b, delta=0.05)
            for row in records:
                if row["split"] != "train":
                    row["file"] = "must-not-load.png"
                    row["truth"] = "must-not-load.json"
            (root / "manifest.jsonl").write_text("".join(json.dumps(row) + "\n" for row in records))
            x, y, pages, songs = dataset(root, 721)
            self.assertEqual((pages, songs), (6, 1))
            self.assertEqual(x.shape, (len(y), len(XS) * len(YS)))
            self.assertIn("head_black", y)
            self.assertIn("background", y)
