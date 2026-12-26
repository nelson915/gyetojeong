"""개인용 로컬 악보 변환 서버."""
import argparse
import json
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from gyetojeong_file import musicxml
from gyetojeong_file.gyetojeong import BASE, ORNAMENTS, Event, convert, export_hwpx

FOLDER = Path(__file__).parent
EXTENSIONS = {".xml", ".musicxml", ".mxl", ".xlsx", ".pdf", ".jpg", ".jpeg", ".png"}


def preview(path, options):
    suffix = path.suffix
    mode = options.get("mode", "solo")
    piano = mode in ("1", "2")
    settings = dict(title=options.get("title") or "연습곡", pdf=False,
                    instrument=options.get("instrument", "정악"), shift=int(options.get("shift", 0)))
    if options.get("manualMeter") and suffix in (".pdf", ".jpg", ".jpeg", ".png"):
        import pymupdf
        from gyetojeong_file.pdf_score import manual_score, document_previews
        with pymupdf.open(path) as doc:
            if doc.needs_pass or not 1 <= len(doc) <= 30:
                raise ValueError("암호가 없는 1~30쪽 악보를 선택하세요.")
            return manual_score(document_previews(doc), options)
    source = None
    if suffix == ".xlsx":
        if mode != "solo":
            raise ValueError("엑셀은 단선율 엑셀 모드로 열어 주세요.")
        convert(path, **settings)
        book = path
    elif suffix == ".pdf" and mode == "solo":
        from gyetojeong_file import pdf_score
        if options.get("imageMeter"):
            from gyetojeong_file.pdf_pixels import extract_file
            systems = extract_file(path, options)
            book = pdf_score.assemble(path, systems, lambda loc: pdf_score.staff_images(path, systems, loc),
                                      **settings)
        else:
            book = pdf_score.generate(path, draft=options.get("pdfDraft") == "1",
                                      auto=options.get("pdfDraft") == "auto", **settings)
    else:
        if suffix in (".pdf", ".jpg", ".jpeg", ".png"):
            try:
                from gyetojeong_file.scan import recognize
            except ImportError as exc:
                raise ValueError("이미지 인식에는 requirements-scan.txt와 Audiveris가 필요합니다.") from exc
            import pymupdf
            from gyetojeong_file.pdf_score import document_previews
            original = path
            path, source = recognize(path, full_page=piano)
            with pymupdf.open(original) as doc:
                source = dict(source or {}, pages=document_previews(doc))
        book = musicxml.generate(path, part=options.get("part") or None, source=source,
                                 staff=int(mode) if piano else None,
                                 voice=options.get("voice") if piano else None, **settings)
    return book.with_name(book.stem + "_정간보.html").read_bytes()


def edited_score(data):
    state = json.loads(data)
    instrument, shift = state["instrument"], state["shift"]
    if instrument not in BASE or type(shift) is not int or abs(shift) > 24:
        raise ValueError("악기와 이조 값을 확인하세요.")
    events = []
    total = 0
    for row in state["events"]:
        event = Event(**row)
        if type(event.ticks) not in (int, float) or not 0 < event.ticks <= 512:
            raise ValueError("음표 길이를 확인하세요.")
        units = round(event.ticks*6)
        if not units or abs(event.ticks*6-units)>1e-6 or (units%4 and units%3):
            raise ValueError("음표 길이를 확인하세요.")
        if event.pitch is not None and (type(event.pitch) is not int or not 0 <= event.pitch <= 127):
            raise ValueError("음높이를 확인하세요.")
        if event.ornament and event.ornament not in ORNAMENTS:
            raise ValueError("표현 기호를 확인하세요.")
        total += event.ticks
        events.append(event)
    if not events or total > 51200:
        raise ValueError("한 번에 100쪽 분량까지 저장할 수 있습니다.")
    return export_hwpx(events, state["title"], instrument, shift, state["pickup"], state.get("meter","4/4"))


class Handler(BaseHTTPRequestHandler):
    def reply(self, content, status=200, mime="text/html"):
        self.send_response(status)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path == "/":
            self.reply((FOLDER / "upload.html").read_bytes())
        elif self.path == "/landscape.svg":
            self.reply((FOLDER / "landscape.svg").read_bytes(), mime="image/svg+xml")
        elif self.path == "/yul.otf":
            self.reply((FOLDER / "yul.otf").read_bytes(), mime="font/otf")
        elif self.path == "/demo":
            self.reply((FOLDER.parent / "examples/두손.musicxml").read_bytes(), mime="application/xml")
        else:
            self.send_error(404)

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path not in ("/convert", "/hwpx", "/region") or self.headers.get("X-Score") != "1":
            return self.send_error(403)
        try:
            options = dict(parse_qsl(url.query))
            suffix = options.get("ext", "")
            size = int(self.headers.get("Content-Length", "0"))
            if url.path == "/region":
                from gyetojeong_file.pdf_pixels import read_region
                if not 0 < size <= 4 * 1024**2:
                    raise ValueError("오선 이미지 크기를 확인하세요.")
                settings = json.loads(options.get("settings", ""))
                return self.reply(read_region(self.rfile.read(size), settings), mime="application/json")
            if url.path == "/hwpx" and 0 < size <= 4 * 1024**2:
                return self.reply(edited_score(self.rfile.read(size)), mime="application/hwp+zip")
            if suffix not in EXTENSIONS or not 0 < size <= 32 * 1024**2:
                raise ValueError("지원하는 형식의 32MB 이하 파일을 선택하세요.")
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / ("input" + suffix)
                path.write_bytes(self.rfile.read(size))
                result = preview(path, options)
        except (ValueError, ParseError, BadZipFile) as exc:
            return self.reply(str(exc).encode(), 400, "text/plain")
        except Exception:
            return self.reply("악보 형식과 파트, 인식 방식을 확인하세요.".encode(), 422, "text/plain")
        self.reply(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
