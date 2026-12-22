"""Write a YOLO detection dataset, PDFs and a separate melody reference."""

import hashlib
import json
import platform
import random
from pathlib import Path

import cv2
import numpy as np
import PIL
import pymupdf

from .synthetic import CLASSES, compose, engrave

FAMILIES = ("Bravura", "Leland")
SPLITS = ("train", "val", "test")


def versions():
    return {
        "python": platform.python_version(),
        "pymupdf": pymupdf.VersionBind,
        "pillow": PIL.__version__,
        "opencv": cv2.__version__,
        "numpy": np.__version__,
    }


def variants(path, seed):
    rng = random.Random(seed)
    with pymupdf.open(path) as doc:
        page = doc[0]
        for kind, scale in (("clean", 2), ("small", 1), ("photo", 1.5)):
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
            w, h = pix.width, pix.height
            image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(h, w)
            angle = 0.0
            if kind == "photo":
                angle = rng.choice((-1, 1)) * rng.uniform(1.5, 4.5)
            matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
            if angle:
                # Expand the canvas instead of clipping edge symbols.
                dw, dh = np.ceil(np.abs(matrix[:, :2]) @ (w, h)).astype(int)
                matrix[:, 2] += ((dw - w) / 2, (dh - h) / 2)
                image = cv2.warpAffine(image, matrix, (dw, dh), borderValue=255)
                image = cv2.GaussianBlur(image, (3, 3), 0.65)
                shadow = np.linspace(0.60, 1.0, dw, dtype=np.float32)
                if rng.choice((True, False)):
                    shadow = shadow[::-1]
                image = (image * shadow).astype(np.uint8)
                noise = np.random.default_rng(seed)
                idx = noise.integers(0, image.size, image.size // 420)
                image.flat[idx] = noise.integers(0, 256, len(idx), dtype=np.uint8)
            matrix[:, :2] *= scale
            yield kind, image, matrix, angle, scale


def yolo(boxes, transform, width, height):
    """Apply the same affine map to all four corners of each printed object."""
    for name, (x, y, u, v) in boxes:
        corners = np.array([[x, y, 1], [u, y, 1], [x, v, 1], [u, v, 1]]) @ transform.T
        left, top = corners.min(axis=0)
        right, bottom = corners.max(axis=0)
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError(f"기호가 페이지를 벗어났습니다. {name} {left, top, right, bottom}")
        yield (
            f"{CLASSES.index(name)} {(left + right) / (2 * width):.8f} {(top + bottom) / (2 * height):.8f} "
            f"{(right - left) / width:.8f} {(bottom - top) / height:.8f}\n"
        )


def generate(root: Path, counts, seed, *, jazz=False):
    if root.exists() and any(root.iterdir()):
        raise ValueError("기존 자료를 보존하려면 출력 경로에 새 폴더 이름을 지정하세요.")
    if len(counts) != 3 or min(counts) < 0 or not sum(counts):
        raise ValueError("생성할 곡 수를 확인하세요.")
    root.mkdir(parents=True, exist_ok=True)
    fonts = FAMILIES + ("MuseJazz", "Petaluma") if jazz else FAMILIES
    config = {
        "fonts": fonts,
        "version": 1,
        "seed": seed,
        "counts": dict(zip(SPLITS, counts)),
        "versions": versions(),
    }
    (root / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    # Ultralytics resolves train/val/test from the YAML's parent when path is omitted.
    (root / "dataset.yaml").write_text(
        "".join(f"{s}: images/{s}\n" for s in SPLITS)
        + "names:\n"
        + "".join(f"  {i}: {name}\n" for i, name in enumerate(CLASSES)),
        encoding="utf-8",
    )
    seen = set()
    with (root / "manifest.jsonl").open("w", encoding="utf-8") as stream:
        for split, count in zip(SPLITS, counts):
            for folder in ("images", "labels", "pdf", "truth"):
                (root / folder / split).mkdir(parents=True)
            for index in range(count):
                piece = f"{split}-{index:05}"
                # Size changes to one split must not change the other splits.
                rng = random.Random(f"{seed}/{piece}")
                score = compose(rng.getrandbits(64), index)
                melody = [
                    [
                        (n["tones"][0]["midi"] if n["tones"] else None, n["units"])
                        for n in bar["melody"]
                    ]
                    for bar in score["bars"]
                ]
                fingerprint = hashlib.sha256(json.dumps(melody).encode()).hexdigest()
                if fingerprint in seen:
                    raise ValueError(f"중복 선율 {piece}. 다른 시드를 지정하세요.")
                seen.add(fingerprint)
                truth = f"truth/{split}/{piece}.json"
                (root / truth).write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8")
                for font in fonts:
                    stem = piece + "-" + font
                    gap = rng.choice((7, 8, 9, 10))
                    pdf = f"pdf/{split}/{stem}.pdf"
                    boxes = engrave(score, font, gap, root / pdf)
                    lines = [rect for kind, rect in boxes if kind == "barline"]
                    common = {
                        "top": lines[0][1],
                        "page_height": lines[0][3] + lines[0][1],
                        "boundaries": [round((r[0] - lines[0][0]) / gap, 5) for r in lines[1:-1]],
                        "split": split,
                        "piece": piece,
                        "melody_id": fingerprint,
                        "truth": truth,
                        "font": font,
                        "gap": gap,
                    }
                    stream.write(json.dumps(dict(common, kind="digital", file=pdf)) + "\n")
                    for kind, image, matrix, angle, scale in variants(
                        root / pdf, rng.getrandbits(64)
                    ):
                        name = stem + "-" + kind
                        h, w = image.shape
                        png = f"images/{split}/{name}.png"
                        labels = f"labels/{split}/{name}.txt"
                        (root / png).write_bytes(cv2.imencode(".png", image)[1].tobytes())
                        (root / labels).write_text(
                            "".join(yolo(boxes, matrix, w, h)), encoding="ascii"
                        )
                        stream.write(
                            json.dumps(
                                dict(
                                    common,
                                    kind=kind,
                                    file=png,
                                    labels=labels,
                                    width=w,
                                    height=h,
                                    angle=angle,
                                    scale=scale,
                                )
                            )
                            + "\n"
                        )
