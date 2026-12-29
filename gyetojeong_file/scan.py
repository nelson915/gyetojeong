"""Read a scanned PDF or photograph using OpenCV and Audiveris."""
import argparse
from math import ceil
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


# Audiveris 5.11 rejects a sheet larger than 20 megapixels.
MAX_SHEET_PIXELS = 20_000_000


def pages(path, full_page=False):
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as doc:
            for page in doc:
                rect = page.rect
                # Limit before rendering to avoid allocating huge scans at 330 dpi.
                if full_page and ceil(rect.width*330/72) * ceil(rect.height*330/72) > MAX_SHEET_PIXELS:
                    scale = min(2400/rect.width, 3200/rect.height)
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                                          colorspace=pymupdf.csGRAY)
                else:
                    pix = page.get_pixmap(dpi=330, colorspace=pymupdf.csGRAY)
                yield np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    else:
        with Image.open(path) as image:
            gray = ImageOps.exif_transpose(image).convert("RGBA")
            if full_page and gray.width * gray.height > MAX_SHEET_PIXELS:
                gray.thumbnail((2400, 3200), Image.Resampling.LANCZOS)
            canvas = Image.new("L", gray.size, 255)
            canvas.paste(gray.convert("L"), mask=gray.getchannel("A"))
            yield np.asarray(canvas)


def photo_page(gray):
    """Rectify a light sheet on a dark surface, then flatten uneven lighting."""
    h, w = gray.shape
    corners = [gray[y, x] for y in (0, -1) for x in (0, -1)]
    paper = np.percentile(gray[h//3:2*h//3, w//3:2*w//3], 80)
    background = np.median(corners)
    if paper - background > 60:
        mask = cv2.threshold(gray, float(background + .35*(paper-background)),
                             255, cv2.THRESH_BINARY)[1]
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            edge = max(contours, key=cv2.contourArea)
            poly = cv2.approxPolyDP(edge, .015*cv2.arcLength(edge, True), True)
            if (len(poly) == 4 and cv2.isContourConvex(poly)
                    and .35*w*h < cv2.contourArea(poly) < .99*w*h):
                pts = poly[:, 0].astype(np.float32)
                left, right = np.split(pts[pts[:, 0].argsort()], 2)
                tl, bl = left[left[:, 1].argsort()]
                tr, br = right[right[:, 1].argsort()]
                width = round(max(np.linalg.norm(tr-tl), np.linalg.norm(br-bl)))
                height = round(max(np.linalg.norm(bl-tl), np.linalg.norm(br-tr)))
                target = np.float32([[0,0], [width-1,0], [width-1,height-1], [0,height-1]])
                transform = cv2.getPerspectiveTransform(np.float32([tl,tr,br,bl]), target)
                gray = cv2.warpPerspective(gray, transform, (width,height), borderValue=255)
    # Estimate the surrounding paper brightness at low resolution.
    small = cv2.resize(gray, (96, 96), interpolation=cv2.INTER_AREA)
    light = cv2.dilate(small, np.ones((5,5), np.uint8))
    if np.percentile(light, 10) < 230:
        field = cv2.resize(light, gray.shape[::-1], interpolation=cv2.INTER_LINEAR)
        gray = cv2.divide(gray, np.maximum(field, 1), scale=255)
    return gray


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
    for i, gray in enumerate(pages(path, full_page), 1):
        if path.suffix.lower() != ".pdf":
            gray = photo_page(gray)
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
