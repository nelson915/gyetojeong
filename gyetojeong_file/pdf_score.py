"""디지털 PDF의 가사와 반복 구간을 읽고 연주 순서로 대금 정간보를 만든다."""
import argparse
import base64
import re
from pathlib import Path


from gyetojeong_file.repeats import play_order

from gyetojeong_file.gyetojeong import BASE, METERS, convert
from gyetojeong_file.pdf_notes import RecognitionError, extract, symbols, page_spans, page_drawings
from gyetojeong_file.pdf_symbols import music_span
from gyetojeong_file.pdf_rhythm import save_workbook


def lyric_tokens(spans, staff):
    """한글은 음절, 영문은 단어 중심 좌표를 사용한다. 장음 기호는 건너뛴다."""
    gap = staff["gap"]
    bottom = staff["top"] + 4*gap
    for span in spans:
        if music_span(span) or span["font"].endswith("OpusTextStd") or not 1.5*gap < span["origin"][1]-bottom < 5*gap:
            continue
        chars = span["chars"]
        text = "".join(c["c"] for c in chars)
        if re.fullmatch(r"(?:rit|rall|accel|dim|cresc)\.", text.strip(), re.I):
            continue
        for match in re.finditer(r"[가-힣]|[A-Za-z]+(?:['’][A-Za-z]+)*", text):
            start = chars[match.start()]["bbox"][0]
            end = chars[match.end()-1]["bbox"][2]
            yield (start+end)/2, match.group()


def align_lyrics(system, tokens):
    notes = [n for n in system["notes"] if not n["tie_in"]]
    gap = system["staff"]["gap"]
    for center, word in sorted(tokens):
        if not notes:
            break
        def distance(n):
            return abs(n["x"] + .7*gap - center)

        nearest = min(notes, key=distance)
        # 붙임줄 아래 긴 영문은 단어 왼쪽 끝이 음표에 맞춰지기도 한다.
        tolerance = 2*gap if word.isascii() and nearest["tie_out"] else 1.5*gap
        if distance(nearest) <= tolerance:
            if "lyric" in nearest:
                raise ValueError(f"{nearest['measure']}마디에 가사가 겹칩니다. 한 줄 가사만 지원합니다.")
            nearest["lyric"] = word


def mark_repeats(system, glyphs, rects, words):
    """오선의 두 중간 칸에 세로로 놓인 점과 인접한 세로줄의 방향을 읽는다."""
    staff = system["staff"]
    top, gap = staff["top"], staff["gap"]
    bars = system["measures"]
    dots = [(x, (y-top)/gap) for x, y, c in glyphs if c == "™"]
    for x, y, c in glyphs:
        if c == "repeatDots" and abs(y-top-2*gap) < .5*gap:
            dots.extend([(x, 1.5), (x, 2.5)])
    lines = [r.x0 for r in rects if r.width < .5*gap and abs(r.y0-top) < .08*gap
             and abs(r.y1-top-4*gap) < .08*gap]
    for x, row in dots:
        if abs(row-1.5) > .12 or not any(abs(x-u) < .12*gap and abs(v-2.5) < .12
                                         for u, v in dots):
            continue
        nearby = [u for u in lines if abs(u-x) < 2*gap]
        if not nearby:
            continue
        bar = next((b for b in bars if b["left"] <= x < b["right"]), None)
        if bar:
            bar["repeat_start" if min(nearby, key=lambda u: abs(u-x)) < x else "repeat_end"] = True
    for x, _, _, y, label, *_ in words:
        if (system.get("bitmap") and label in ("1", "2")
                and any(abs(r.x0-x) < 2*gap and r.width < gap*.2 and r.height > 3*gap
                        and abs(r.y1-top) < 2*gap and r.y0 < y < r.y1 for r in rects)):
            label += "."
            y = top-3*gap
        if label not in ("1.", "2.") or not gap < top-y < 8*gap:
            continue
        bar = min(bars, key=lambda b: abs(b["left"]-x))
        if abs(bar["left"]-x) < 2*gap or (bar is bars[0] and x < staff["left"]+12*gap):
            bar["ending"] = int(label[0])


def annotate_system(system, spans, glyphs, rects, words):
    align_lyrics(system, lyric_tokens(spans, system["staff"]))
    mark_repeats(system, glyphs, rects, words)


def annotate(path, systems):
    import pymupdf
    with pymupdf.open(path) as doc:
        for page in doc:
            spans = page_spans(page)
            rects = [d["rect"] for d in page_drawings(page)]
            glyphs, words = list(symbols(page)), page.get_text("words")
            for system in systems:
                if system["page"] == page.number+1:
                    annotate_system(system, spans, glyphs, rects, words)


def page_previews(count, render, systems=()):
    """Bound total embedded JPEG size, keeping every page or none on failure."""
    pages = []
    for index in range(count):
        try:
            width, height, jpeg = render(index, 1600, 2200)
            if len(jpeg) > 20_000_000 // count:
                width, height, jpeg = render(index, 1000, 1400)
            if not jpeg or len(jpeg) > 20_000_000 // count:
                return []
            anchors = {}
            for system in systems:
                if system['page'] == index+1:
                    staff = system['staff']
                    anchors[str(system['system'])] = [
                        staff['left']/width, (staff['top']+2*staff['gap'])/height,
                        (staff['right']-staff['left'])/width,
                        staff['gap']/height, system.get('correction', 0), width/height]
            pages.append(dict(jpeg=base64.b64encode(jpeg).decode('ascii'), anchors=anchors))
        except Exception:
            # A preview renderer failure must not discard the recognized music.
            return []
    return pages


def manual_score(pages, options):
    """Start from page images only. The layout tool supplies the actual measures."""
    from gyetojeong_file.gyetojeong import Event, render

    meter = options['manualMeter']
    if meter not in METERS:
        raise ValueError("박자표를 확인하세요.")
    if not pages:
        raise ValueError("원본을 표시할 수 없어요. 쪽을 나누거나 이미지로 다시 열어 주세요.")
    source = dict(setup=True, pages=pages, detect=options.get("detectLayout") == "1")
    return render([Event(None, METERS[meter]*4, measure="1")],
                  options.get("title") or "연습곡", options.get("instrument", "정악"),
                  int(options.get("shift", 0)), source=source,
                  meter=meter).encode()


def document_previews(doc, systems=()):
    import pymupdf

    def render(index, max_width, max_height):
        page = doc[index]
        w, h = page.rect.width, page.rect.height
        scale = min(max_width/w, max_height/h)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
        return w, h, pix.tobytes('jpeg', jpg_quality=86)

    return page_previews(len(doc), render, systems)


def staff_images(path, systems, locations):
    """반복 구간은 같은 오선 이미지를 공유하고 각 음의 가로 위치만 기록한다."""
    import pymupdf
    images = {}
    positions = {}
    with pymupdf.open(path) as doc:
        for system in systems:
            page = doc[system["page"] - 1]
            staff = system["staff"]
            if 'leveled_clip' in system:
                key = f"{system['page']}-{system['system']}"
                images[key] = base64.b64encode(system.pop('leveled_clip')).decode('ascii')
                positions[key] = (staff['left'], staff['right']-staff['left'], staff['gap'])
                continue
            gap, top = staff["gap"], staff["top"]
            clip = pymupdf.Rect(staff["left"], top-5*gap, staff["right"], top+9*gap) & page.rect
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, colorspace=pymupdf.csGRAY)
            key = f"{system['page']}-{system['system']}"
            images[key] = base64.b64encode(image.tobytes("png")).decode("ascii")
            positions[key] = (image.x/2, image.width/2, gap, (top-image.y/2)*2/image.height,
                              gap*2/image.height)
        source = source_points(images, positions, locations, systems)
        source['pages'] = document_previews(doc, systems)
        return source


def source_points(images, positions, locations, systems=()):
    points = []
    staves, tops = {}, {}
    for system in systems:
        key = f"{system['page']}-{system['system']}"
        top, gap = positions[key][3:] or (5/14, 1/14)
        tops[key] = system['staff']['top']
        staves[key] = dict(top=top, gap=gap, key=system['key'])
    for page, number, x, *notation in locations:
        key = f"{page}-{number}"
        left, width, gap = positions[key][:3]
        points.append([key, round(100*(x+.7*gap-left)/width, 3)])
        if notation and notation[1]:
            y, written, alter = notation
            # Diatonic index from C4, independent of clef and playback transposition.
            step = (int(written[1:])-4)*7 + 'CDEFGAB'.index(written[0])
            bottom = step - round(2*(4-(y-tops[key])/gap))
            points[-1].extend([step, bottom, alter])
    source = dict(images=images, points=points, staves=staves)
    for system in systems:
        key = f"{system['page']}-{system['system']}"
        staff = staves[key]
        left, width = positions[key][:2]
        staff['bars'] = {}
        for bar in system["measures"]:
            number = str(bar["number"])
            bounds = [max(0, (bar["left"]-left)/width), min(1, (bar["right"]-left)/width)]
            staff['bars'][number] = bounds
            meter = bar.get('meter') or system.get('meter')
            if meter and meter != systems[0].get('meter'):
                source.setdefault('meters', {})[number] = meter
            if "unread" in bar:
                source.setdefault("repair", {})[number] = dict(
                    left=bounds[0], right=bounds[1], top=staff['top'], gap=staff['gap'], key=staff['key'])
    return source


def needs_piano_draft(systems):
    """Only relax timing checks for connected piano staves with readable meters."""
    if not systems or systems[0]["meter"] not in ("2/4", "3/4", "4/4"):
        return False
    bars = [b for s in systems for b in s["measures"]]
    return (all(s.get("paired") for s in systems)
            and all(b["meter"] in ("2/4", "3/4", "4/4", "6/4") for b in bars)
            and any(b["meter"] != systems[0]["meter"] or b["rhythm"] not in ("ok", "pickup")
                    for b in bars))


def read_pdf(digital, raster, auto):
    """Retry recognition only, never export errors or an explicit reader choice."""
    systems = None
    try:
        systems = digital()
        if auto and not needs_piano_draft(systems):
            validate_score(systems, systems[0]['meter'])
        return systems
    except RecognitionError as error:
        if not auto:
            raise
        options = dict(imageMeter='auto', imageKey='auto')
        if systems:
            # Do not discard a known meter, key change or printed order.
            meters = {b.get('meter', s['meter']) for s in systems for b in s['measures']}
            keys = {s['key'] for s in systems}
            if (len(meters) != 1 or not meters <= METERS.keys() or len(keys) != 1
                    or any(b.get('review') for s in systems for b in s['measures'])):
                raise
            options.update(imageMeter=meters.pop(), imageKey=keys.pop())
        try:
            recovered = raster(options)
        except ValueError as retry:
            raise ValueError(f'{error} 그림 판독도 실패했어요. {retry}') from retry
        if systems:
            def layout(score):
                return [(s['page'], len(s['measures'])) for s in score]
            if layout(recovered) != layout(systems):
                raise ValueError(f'{error} 그림 판독에서 단이나 마디 수가 달라 원본 확인이 필요합니다.') from error
        recovered[0]['fallback'] = True
        return recovered


def generate(path, instrument="정악", shift=0, title=None, pdf=True, draft=False, auto=False):
    from gyetojeong_file.pdf_pixels import extract_file
    systems = read_pdf(lambda: extract(path, annotate_system),
                       lambda options: extract_file(path, options), auto and not draft)
    return assemble(path, systems, lambda locations: staff_images(path, systems, locations),
                    instrument, shift, title, pdf, draft, auto)


def validate_score(systems, meter):
    for s in systems:
        if meter not in METERS or any(b.get("meter", s["meter"]) != meter for b in s["measures"]):
            raise ValueError("박자표가 바뀌거나 지원 범위를 벗어납니다. PDF 판독 방식에서 피아노 초안을 선택해 보세요.")
        for bar in s["measures"]:
            location = f"{s['page']}쪽 {s['system']}단 {bar['number']}마디"
            if bar["review"]:
                raise ValueError(f"{location}에서 인쇄된 마디 번호 {bar['printed']}와 순서가 다릅니다.")
            if bar["rhythm"] not in ("pickup", "ok"):
                if bar["beats"] is None:
                    raise RecognitionError(f"{location}에서 음표 길이를 읽지 못했습니다. 화음이 겹치면 피아노 초안을 선택해 보세요.")
                raise RecognitionError(f"{location}의 {meter}박자에서 4분음표 기준 "
                                 f"{bar['expected']:g}박 중 {bar['beats']:g}박을 읽었습니다. 피아노 초안을 시도해 보세요.")


def assemble(path, systems, make_source, instrument, shift, title, pdf=False, draft=False, auto=False):
    bars = [bar for s in systems for bar in s["measures"]]
    draft = draft or (auto and needs_piano_draft(systems))
    if draft:
        from gyetojeong_file.pdf_draft import prepare_draft
        prepare_draft(systems)
        title = (title or path.stem) + " · 초안"
    meter = systems[0]["meter"]
    if not draft:
        validate_score(systems, meter)
    order = play_order(bars)
    locations = []
    book = save_workbook(path, systems, order, locations)
    pickup = bars[0]["beats"] if bars[0]["rhythm"] == "pickup" else 0
    if meter.endswith("/8"):
        pickup /= 1.5
    source = make_source(locations)
    missing = [str(b['number']) for b in bars if 'unread' in b]
    if missing:
        source['missing'] = missing
    if any(s.get('guitar') for s in systems):
        source['notice'] = ('Guitar Pro 오선의 기보음에서 화음의 가장 높은 음을 선택했어요. '
                            '뮤트는 쉼표로 처리했어요. 변박과 추정 리듬을 원본과 대조하세요.')
    if any(s.get('bitmap') for s in systems):
        source['notice'] = '그림으로 저장된 음표와 오선의 위치를 함께 읽었어요. 율명을 눌러 원본과 대조하세요.'
    if systems[0].get('fallback') or systems[0].get('inferred_key') or systems[0].get('inferred_meter'):
        key = systems[0]['key']
        signature = ('♯' if key > 0 else '♭') + str(abs(key)) + '개' if key else '조표 없음'
        prefix = '그림 판독으로 다시 읽었어요. ' if systems[0].get('fallback') else ''
        source['notice'] = (f"{prefix}{meter}박자, {signature} 기준입니다. "
                            "원본과 다르면 그림 판독에서 박자와 조표를 지정하세요.")
    if any(b.get('model') for b in bars):
        source['notice'] = (source.get('notice', '') +
                            ' AI가 읽은 음표와 쉼표를 원본과 대조해 주세요.').strip()
    corrected = [s['correction'] for s in systems if 'correction' in s]
    if corrected:
        kind = '기울기와 명암' if any(corrected) else '명암과 잡음'
        source['notice'] = (source.get('notice', '') +
                            f' {kind}을 자동 보정했어요. 율명을 눌러 원본과 비교하세요.').strip()
    elif any(b.get('retried') for b in bars):
        source['notice'] = (source.get('notice', '') +
                            ' 다시 판독한 마디가 있어요. 인식 확인에서 원본과 대조하세요.').strip()
    if systems[0].get("rectified"):
        source["notice"] = ("사진의 원근과 밝기를 자동 보정했어요. " + source.get("notice", "")).strip()
    if draft:
        source["draft"] = True
        # Keep playback ranges aligned with the printed measures in mixed meter.
        offsets = [0]
        lengths = {b["number"]: b["beats"] for b in bars}
        for number in order:
            offsets.append(offsets[-1]+round(lengths[number]*24))
        source["starts"] = offsets
    convert(book, meter=meter, instrument=instrument, shift=shift, title=title or path.stem,
            pdf=pdf, pickup=pickup, source=source)
    print(f"{len(bars)}개 구간 → 연주 {len(order)-int(bool(pickup))}마디, 못갖춘마디 {pickup}박")
    return book


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--instrument", choices=BASE, default="정악")
    parser.add_argument("--shift", type=int, choices=range(-24, 25), metavar="N", default=0)
    parser.add_argument("--title")
    parser.add_argument("--draft", action="store_true", help="피아노 위 성부와 리듬을 추정한 검토용 초안")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    try:
        generate(args.pdf, args.instrument, args.shift, args.title, not args.no_pdf, args.draft)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
