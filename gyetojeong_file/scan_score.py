"""Validate Audiveris output against the raster staves, in printed order."""
import base64
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image

from gyetojeong_file.musicxml import document


def tie_arc(image, left, right, y, gap):
    """Check for a shallow bow between consecutive unisons, ignoring staff lines."""
    if not 1.8*gap < right-left < 9*gap:
        return False
    t = np.linspace(.09, .91, 36)
    xs = np.rint(left+(right-left)*t).astype(int)
    if xs.min() < 0 or xs.max() >= image.shape[1]:
        return False
    region = image[:, xs] < 150
    # Allow one pixel of residual skew after deskewing a photo.
    rules = cv2.dilate(region.astype(np.uint8), np.ones((3, 1), np.uint8))
    region[rules.mean(axis=1) > .93] = False
    for side in (-1, 1):
        for depth in (.45, .65, .85):
            curve = y + side*gap*(.7 + depth*4*t*(1-t))
            band = np.abs(np.arange(image.shape[0])[:, None] - curve) < .16*gap
            hits = (region & band).any(axis=0)
            if all(chunk.mean() >= .58 for chunk in np.split(hits, 3)):
                return True
    return False


def staff_boxes(image):
    ink = image < 155
    rows = np.flatnonzero(ink.mean(axis=1) > .47)
    groups = np.split(rows, np.where(np.diff(rows) > 1)[0]+1)
    lines = [round(group.mean()) for group in groups if group.size]
    for i in range(len(lines)-4):
        staff = lines[i:i+5]
        top, bottom = staff[0], staff[-1]
        gap = (bottom-top)/4
        if gap < 5 or max(abs(np.diff(staff)-gap)) > max(1, gap*.15):
            continue
        columns = np.flatnonzero(ink[staff].sum(axis=0) >= 4)
        if columns.size:
            yield int(columns[0]), int(columns[-1]), top, gap


def strips(path):
    with Image.open(path) as pages:
        for page in range(pages.n_frames):
            pages.seek(page)
            gray = np.asarray(pages)
            for i, (x, end, y, gap) in enumerate(staff_boxes(gray)):
                top = max(0, y-round(4*gap))
                strip = gray[top:y+round(8*gap), x:end+1]
                yield f"{page+1}-{i+1}", strip, y-top, gap


def normalize(root):
    """Keep printed bars and restore full rests on empty sheets with zero divisions."""
    groups = []
    if len(root.findall("part")) != 1:
        raise ValueError("대금 단선율 한 파트만 지원합니다.")
    zero = False
    numerator, denominator = 4, 4
    for m in root.findall("part/measure"):
        if not groups or any(p.get("new-system") == "yes" or p.get("new-page") == "yes"
                             for p in m.findall("print")):
            groups.append([])
        groups[-1].append(m)
        for line in m.findall("barline"):
            for mark in line.findall("repeat") + line.findall("ending"):
                line.remove(mark)
        time = m.find("attributes/time")
        if time is not None:
            numerator = int(time.findtext("beats"))
            denominator = int(time.findtext("beat-type"))
        divisions = m.find("attributes/divisions")
        if divisions is not None:
            zero = divisions.text == "0"
            if zero:
                divisions.text = str(denominator // 4)
        if zero:
            notes = m.findall("note")
            if len(notes) != 1 or notes[0].find("rest[@measure='yes']") is None:
                raise ValueError(f"{m.get('number')}마디의 박자 단위를 확인하세요.")
            notes[0].find("duration").text = str(numerator)
    return groups


def pitch_key(n):
    if n.find("pitch") is None:
        return None
    return (n.findtext("pitch/step"), int(n.findtext("pitch/octave")),
            float(n.findtext("pitch/alter", "0")))


def prepare_xml(mxl, tiff):
    root = document(mxl)
    groups = normalize(root)
    source = dict(images={}, points=[], reviews={})
    corrections = []
    for row, measures in zip(strips(tiff), groups, strict=True):
        key, strip, y, gap = row
        preview = cv2.resize(strip, (1050, round(1050*strip.shape[0]/strip.shape[1])))
        source["images"][key] = base64.b64encode(cv2.imencode(".png", preview)[1]).decode("ascii")
        scale = strip.shape[1] / sum(float(m.get("width")) for m in measures)
        left = 0
        previous = None
        for m in measures:
            for position, n in enumerate(m.findall("note")):
                x = left + scale*(float(n.get("default-x", "0"))+6)
                pitch = pitch_key(n)
                if (pitch and previous and pitch == pitch_key(previous[0])
                        and not n.findall("tie") and not previous[0].findall("tie")):
                    step, octave, _ = pitch
                    height = y+(5*7+3 - octave*7-"CDEFGAB".index(step))*gap/2
                    if tie_arc(strip, previous[1], x, height, gap):
                        for target, mode in [(previous[0], "start"), (n, "stop")]:
                            target.insert(list(target).index(target.find("duration"))+1,
                                          ET.Element("tie", type=mode))
                        corrections.append(m.get("number"))
                        source["reviews"][len(source["points"])-1] = "이미지 곡선을 근거로 붙임줄을 보완했습니다."
                # Preserve the first printed position even on a tied continuation.
                stops = n.findall("tie") + n.findall("notations/tied")
                if position == 0 or not any(t.get("type") in ("stop", "continue") for t in stops):
                    source["points"].append([key, round(100*x/strip.shape[1], 3)])
                previous = n, x
            left += scale*float(m.get("width"))
    output = Path(mxl).with_suffix(".musicxml")
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)
    return output, source, corrections
