"""Read a scanned PDF or photograph using OpenCV and Audiveris."""
import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageOps

from gyetojeong_file.gyetojeong import BASE
from gyetojeong_file.musicxml import generate
from gyetojeong_file.scan_score import prepare_xml, staff_boxes


def pages(path):
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as doc:
            for page in doc:
                pix = page.get_pixmap(dpi=330, colorspace=pymupdf.csGRAY)
                yield np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    else:
        with Image.open(path) as image:
            gray = ImageOps.exif_transpose(image).convert("RGBA")
            canvas = Image.new("L", gray.size, 255)
            canvas.paste(gray.convert("L"), mask=gray.getchannel("A"))
            yield np.asarray(canvas)


def deskew(gray):
    """Estimate rotation from the longest nearly horizontal line segments."""
    h, w = gray.shape
    small = cv2.resize(gray, (min(w, 1500), round(h*min(w,1500)/w)))
    width = small.shape[1]
    edges = cv2.Canny(small, 70, 160)
    lines = cv2.HoughLinesP(edges, 1, np.pi/1800, max(45, width//8),
                            minLineLength=width*.22, maxLineGap=width*.015)
    if lines is None:
        return gray
    angles = [np.degrees(np.arctan2(y2-y, x2-x)) for x, y, x2, y2 in lines.reshape(-1, 4)
              if x2 > x and abs(y2-y) < (x2-x)*.27]
    angle = float(np.median(angles)) if angles else 0
    if abs(angle) < .025:
        return gray
    rotation = cv2.getRotationMatrix2D((w/2, h/2), angle, 1)
    return cv2.warpAffine(gray, rotation, (w, h), borderValue=255)


def melody_strips(gray):
    """Find five equally spaced staff lines. A left join above means accompaniment."""
    ink = gray < 155
    for x, _, top, gap in staff_boxes(gray):
        bottom = top + round(4*gap)
        above = ink[max(0, top-int(gap*2)):top, x:x+int(gap)]
        if above.size and above.mean(axis=0).max() >= .8:
            continue
        # Exclude lyrics and most printed numbers while retaining note stems.
        strip = cv2.copyMakeBorder(
            gray[max(0, top-int(3*gap)):bottom+int(2.5*gap)],
            int(2*gap), int(2.5*gap), 0, 0, cv2.BORDER_CONSTANT, value=255)

        if gap < 15 or gap > 28:
            strip = cv2.resize(strip, None, fx=20/gap, fy=20/gap)
        yield strip


def prepare(gray):
    if gray.shape[1] > 3600:
        scale = 3000/gray.shape[1]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if np.count_nonzero((gray < 155).mean(axis=1) > .47) < 5:
        gray = deskew(gray)
    strips = list(melody_strips(gray))
    if not strips:
        raise ValueError("오선을 찾지 못했습니다. 그림자와 원근 왜곡이 적은 정면 사진을 사용하세요.")
    width = max(strip.shape[1] for strip in strips)
    return np.vstack([np.pad(strip, ((0, 0), (0, width-strip.shape[1])), constant_values=255)
                      for strip in strips]), len(strips)


def prepare_score(path, output, full_page=False):
    images = []
    for i, gray in enumerate(pages(path), 1):
        if full_page:
            images.append(Image.fromarray(deskew(gray)))
            continue
        strip, count = prepare(gray)
        print(f"{i}쪽 — 대금 오선 {count}개", flush=True)
        images.append(Image.fromarray(strip))
    if not images:
        raise ValueError("빈 악보입니다.")
    images[0].save(output, save_all=True, append_images=images[1:], compression="tiff_deflate")


def recognize(path, executable=None, full_page=False):
    program = executable or os.getenv("AUDIVERIS") or shutil.which("audiveris") or shutil.which("Audiveris")
    if not program:
        raise ValueError("Audiveris 실행 경로를 --audiveris 옵션 또는 AUDIVERIS 환경 변수에 지정하세요.")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        strips = work / "melody.tif"
        prepare_score(path, strips, full_page)
        log = path.with_suffix(".scan.log")
        with log.open("w", encoding="utf8") as out:
            result = subprocess.run([str(program), "-batch", "-export", "-output", str(work),
                                     "--", str(strips)], stdout=out, stderr=subprocess.STDOUT)
        scores = list(work.rglob("*.mxl"))
        if result.returncode or len(scores) != 1:
            raise ValueError(f"MusicXML {len(scores)}개 감지, Audiveris 종료 코드 {result.returncode}. {log} 확인")
        target = path.with_suffix(".scan.mxl")
        shutil.copyfile(scores[0], target)
        if full_page:
            return target, None
        output, source, corrections = prepare_xml(target, strips)
        print("붙임줄 보완 마디:", ", ".join(corrections) or "없음")
        return output, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--audiveris")
    parser.add_argument("--instrument", choices=BASE, default="정악")
    parser.add_argument("--shift", type=int, default=0)
    parser.add_argument("--title")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    try:
        target, source = recognize(args.file, args.audiveris)
        print(f"인식 결과 {target}")
        generate(target, instrument=args.instrument, shift=args.shift,
                 title=args.title or args.file.stem, pdf=not args.no_pdf, source=source)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
