"""Build editable tables from the same beat slots used by the HTML editor."""
from copy import deepcopy
from io import BytesIO
from math import lcm
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

from lxml import etree as ET

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
WIDTHS = [1700] + [3400, 2300] * 8 + [2100, 2100]
BEAT_HEIGHT = 4392
HEADER_HEIGHT = 2000


def style_copy(parent):
    item = deepcopy(parent[0])
    item.set("id", str(len(parent)))
    parent.append(item)
    parent.set("itemCnt", str(len(parent)))
    return item


def styles(header):
    for face in header.iter(HH + "fontface"):
        font = deepcopy(face[1])
        font.attrib.update(dict(id="2", face="Gyetojeong Yul"))
        face.append(font)
        face.set("fontCnt", "3")
    paragraph = style_copy(header.find(".//" + HH + "paraProperties"))
    paragraph.find(HH + "align").set("horizontal", "CENTER")
    for spacing in paragraph.iter(HH + "lineSpacing"):
        spacing.set("value", "110")
    chars = header.find(".//" + HH + "charProperties")
    ids = {}
    for kind, size, ratio in (("note", 1500, 100), ("pair", 1100, 100),
                              ("small", 750, 75), ("word", 1100, 60),
                              ("words", 750, 55), ("label", 900, 100), ("mark", 620, 55), ("tiny", 550, 65)):
        char = style_copy(chars)
        char.set("height", str(size))
        ids[kind] = char.get("id")
        for tag, value in (("fontRef", 2 if kind in ("note", "pair", "small", "tiny") else 1),
                           ("ratio", ratio)):
            node = char.find(HH + tag)
            for key in node.keys():
                node.set(key, str(value))
    return paragraph.get("id"), ids


def fill_table(table, slots, title, para, chars, page, column):
    # Merge physical rows across columns with different subdivisions.
    spans = [lcm(*(len(slots[c*column+r]) for c in range(8))) for r in range(column)]
    row_count = 1 + sum(spans)
    table.attrib.update(dict(rowCnt=str(row_count), colCnt="19", pageBreak="NONE",
                             id=str(10000 + page)))
    table.find(HP + "sz").attrib.update(dict(width=str(sum(WIDTHS)),
                                            height=str(HEADER_HEIGHT + column*BEAT_HEIGHT)))
    for key in ("left", "right", "top", "bottom"):
        table.find(HP + "inMargin").set(key, "0")
    template = table.find("./" + HP + "tr/" + HP + "tc")
    for row in table.findall(HP + "tr"):
        table.remove(row)
    rows = [ET.SubElement(table, HP + "tr") for _ in range(row_count)]

    def put(r, c, text, kind="label", across=1, down=1, height=BEAT_HEIGHT):
        cell = deepcopy(template)
        rows[r].append(cell)
        cell.find(HP + "cellAddr").attrib.update(dict(rowAddr=str(r), colAddr=str(c)))
        cell.find(HP + "cellSpan").attrib.update(dict(colSpan=str(across), rowSpan=str(down)))
        cell.find(HP + "cellSz").attrib.update(dict(width=str(sum(WIDTHS[c:c+across])),
                                                   height=str(height)))
        p = cell.find(".//" + HP + "p")
        p.set("id", str(100000 + page*10000 + r*19 + c))
        p.set("paraPrIDRef", para)
        p.find(HP + "run").set("charPrIDRef", chars[kind])
        p.find(".//" + HP + "t").text = text
        return p

    put(0, 0, "박", height=HEADER_HEIGHT)
    for i in range(8):
        put(0, 1+2*i, str(8-i), across=2, height=HEADER_HEIGHT)
    put(0, 17, str(page+1), across=2, height=HEADER_HEIGHT)
    row = 1
    for beat, span in enumerate(spans):
        put(row, 0, str(beat+1), down=span)
        for i in range(8):
            lines = slots[(7-i)*column + beat]
            down = span // len(lines)
            height = BEAT_HEIGHT // len(lines)
            for part, line in enumerate(lines):
                r = row + part*down
                notes = "".join(n for n, _, _ in line)
                words = "".join(w or "　" for _, w, _ in line)
                if len(line) == 1:
                    notes, words = notes.strip(), words.strip()
                kind = "note" if len(notes) == 1 else "pair"
                if len(lines) >= 3 or len(notes)>2:
                    kind = "small"
                if len(lines) >= 4:
                    kind = "tiny"
                p = put(r, 1+2*i, notes, kind, down=down, height=height)
                if any(mark for _, _, mark in line):
                    p.remove(p.find(HP+"run"))
                    for note, _, mark in line:
                        for value, style in ((note, "tiny"), (mark, "mark")):
                            if value:
                                run = ET.SubElement(p, HP+"run", charPrIDRef=chars[style])
                                ET.SubElement(run, HP+"t").text = value
                word_style = "words" if len(words)>2 or len(lines)>=3 else "word"
                put(r, 2+2*i, words, word_style, down=down, height=height)
        row += span
    put(1, 17, title, across=2, down=row_count-1, height=column*BEAT_HEIGHT)


def make_hwpx(slots, title, instrument, shift, meter, column):
    with ZipFile(Path(__file__).with_name("blank.hwpx")) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    header = ET.fromstring(files["Contents/header.xml"])
    section = ET.fromstring(files["Contents/section0.xml"])
    package = ET.fromstring(files["Contents/content.hpf"])
    package.find(".//{*}title").text = title
    para, chars = styles(header)
    margin = section.find(".//" + HP + "pagePr/" + HP + "margin")
    margin.attrib.update(dict(left="3500", right="3500", top="3000", bottom="3000",
                              header="0", footer="0"))
    template = section[-1]
    section.remove(template)
    label = f"{title} · {instrument}대금 · {shift:+d} · {meter}"
    capacity = column*8
    for page, start in enumerate(range(0, len(slots), capacity)):
        chunk = slots[start:start+capacity]
        chunk.extend([[("","","")]] for _ in range(capacity-len(chunk)))
        paragraph = deepcopy(template)
        paragraph.set("id", str(20000+page))
        paragraph.set("pageBreak", "1" if page else "0")
        section.append(paragraph)
        fill_table(paragraph.find(".//" + HP + "tbl"), chunk, label, para, chars, page, column)
    for path, root in (("header.xml", header), ("section0.xml", section), ("content.hpf", package)):
        files["Contents/"+path] = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    files["Preview/PrvText.txt"] = label.encode()
    files.pop("Preview/PrvImage.png", None)
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data, ZIP_STORED if name == "mimetype" else ZIP_DEFLATED)
    return output.getvalue()
