"""Train a compact symbol detector on labelled staff-relative image patches."""

import argparse
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from gyetojeong_file.optical import XS, YS

from .synthetic import CLASSES

SYMBOLS = {
    "head_black",
    "head_half",
    "head_whole",
    "rest_quarter",
    "rest_eighth",
    "sharp",
    "flat",
    "natural",
    "triplet",
    "time_digit",
}


def anchors(root, item):
    """Transform YOLO centres to staff notation anchors before sampling."""
    angle = np.radians(item["angle"])
    c, s = np.cos(angle), np.sin(angle)
    width, height = item["width"], item["height"]
    gap = item["scale"] * item["gap"]
    top = (item["top"] - item["page_height"] / 2) / item["gap"]
    digits = iter(json.loads((root / item["truth"]).read_text())["meter"].split("/") * 2)
    for line in (root / item["labels"]).read_text().splitlines():
        code, x, y, _, _ = map(float, line.split())
        name = CLASSES[int(code)]
        u, v = (x - 0.5) * width / gap, (y - 0.5) * height / gap
        x, y = u * c - v * s, u * s + v * c
        if name == "time_digit":
            name = "time_" + next(digits)
        elif name == "flat":
            y += 0.54
        elif name.startswith("rest_"):
            y = top + 2
        yield x, y, name


def patches(root, item, rng):
    """Draw positives, near misses and negatives on other printed strokes."""
    gray = cv2.imread(str(root / item["file"]), cv2.IMREAD_GRAYSCALE)
    if gray is None or gray.shape != (item["height"], item["width"]):
        raise ValueError(item["file"])
    if item["kind"] == "photo":
        paper = np.percentile(gray[::6], 85, axis=0)
        gray = np.minimum(gray * (255 / np.maximum(120, paper)), 255).astype(np.uint8)
    if rng.random() < 0.45:
        gray = cv2.GaussianBlur(gray, (5, 5), rng.uniform(0.5, 1.05))
    boxes = list(anchors(root, item))
    targets = [(x, y, k) for x, y, k in boxes if k in SYMBOLS or k.startswith("time_")]
    points = []
    negatives = []
    for x, y, k in targets:
        for _ in range(2 if k == "head_black" else 5):
            points.append((x + rng.uniform(-0.14, 0.14), y + rng.uniform(-0.10, 0.1), k))
        for sign in (-1, 1):
            negatives.append((x + rng.uniform(-0.15, 0.15), y + sign * rng.uniform(0.4, 0.64)))
            negatives.append((x + sign * rng.uniform(0.38, 0.75), y + rng.uniform(-0.2, 0.2)))
    for x, y, k in boxes:
        if k not in SYMBOLS:
            for _ in range(2):
                negatives.append((x + rng.uniform(-0.5, 0.5), y + rng.uniform(-1.6, 1.6)))
    for x, y in negatives:
        if not any(abs(a - x) < 0.34 and abs(b - y) < 0.33 for a, b, _ in targets):
            points.append((x, y, "background"))
    x, y, names = zip(*points)
    # Inverse resampling corrects rotation without smoothing out small symbols.
    angle = np.radians(item["angle"])
    gap = item["scale"] * item["gap"]
    c, s = np.cos(angle) * gap, np.sin(angle) * gap
    scales = rng.uniform(0.94, 1.06, (len(x), 1))
    u = np.array(x)[:, None] + scales * np.tile(XS, len(YS))
    v = np.array(y)[:, None] + scales * np.repeat(YS, len(XS))
    h, w = gray.shape
    features = cv2.remap(
        gray,
        (u * c + v * s + w / 2 - 0.5).astype("f"),
        (v * c - u * s + h / 2 - 0.5).astype("f"),
        cv2.INTER_LINEAR,
        borderValue=255,
    )
    return 255 - features, names


def dataset(root, seed):
    rng = np.random.default_rng(seed)
    images = []
    labels = []
    entries = []
    with (root / "manifest.jsonl").open(encoding="utf-8") as src:
        for line in src:
            item = json.loads(line)
            if item["split"] != "train" or item["kind"] == "digital":
                continue
            x, y = patches(root, item, rng)
            images.append(x)
            labels.extend(y)
            entries.append(item["melody_id"])
    if not images:
        raise ValueError("train 이미지가 없습니다.")
    return np.concatenate(images), np.array(labels), len(entries), len(set(entries))


def train(root, output, seed=915, epochs=24, hidden=48):
    import sklearn
    from sklearn.neural_network import MLPClassifier
    from threadpoolctl import threadpool_limits

    cv2.setNumThreads(1)
    x, y, pages, songs = dataset(root, seed)
    print(songs, pages, Counter(y.tolist()), flush=True)
    model = MLPClassifier(
        hidden_layer_sizes=(hidden,), random_state=seed, batch_size=512, learning_rate_init=0.003
    )
    x = x.astype("f") / 255
    classes = np.unique(y)
    if "background" not in classes or len(classes) < 3:
        raise ValueError("학습 자료에 기호가 부족합니다.")
    with threadpool_limits(limits=1):
        for epoch in range(epochs):
            model.partial_fit(x, y, classes=classes)
            print(epoch + 1, model.loss_, flush=True)
    info = {
        "version": 1,
        "seed": seed,
        "epochs": epochs,
        "sklearn": sklearn.__version__,
        "songs": songs,
        "images": pages,
        "examples": dict(Counter(y.tolist())),
        "classes": classes.tolist(),
        "layers": [
            {
                "weights": np.round(w.T.astype(float), 6).tolist(),
                "bias": np.round(b.astype(float), 6).tolist(),
            }
            for w, b in zip(model.coefs_, model.intercepts_)
        ],
    }
    output.write_text(json.dumps(info, separators=(",", ":")) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=915)
    parser.add_argument("--epochs", type=int, default=24)
    parser.add_argument("--hidden", type=int, default=48, help="은닉층 유닛 수")
    args = parser.parse_args()
    if args.hidden < 1:
        parser.error("은닉층 유닛 수는 1 이상이어야 합니다.")
    if args.epochs < 1:
        parser.error("학습 횟수는 1 이상이어야 합니다.")
    train(args.folder, args.output, args.seed, args.epochs, args.hidden)
