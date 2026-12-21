"""Build a self-contained GitHub Pages tree from the editor and pinned runtime."""
import hashlib
import shutil
import sys
import tarfile
from pathlib import Path
from urllib.request import urlretrieve
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP = ROOT / "gyetojeong_file"
OUT = Path(sys.argv[1]).resolve()
RUNTIME = OUT / "runtime"
RUNTIME.mkdir(parents=True, exist_ok=True)
for line in (HERE / "runtime.lock").read_text().splitlines():
    digest, url = line.split()
    dest = RUNTIME / url.split("/")[-1]
    if not dest.exists():
        urlretrieve(url, dest)
    if hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
        raise ValueError(f"checksum mismatch: {dest}")

# Extract only named runtime assets from the verified npm package.
with tarfile.open(RUNTIME / "mupdf-1.28.6.tgz") as archive:
    for name in ("mupdf.js", "mupdf-wasm.js", "mupdf-wasm.wasm"):
        (RUNTIME / name).write_bytes(archive.extractfile("package/dist/" + name).read())
    (RUNTIME / "MuPDF-LICENSE.txt").write_bytes(archive.extractfile("package/LICENSE").read())
shutil.copy(HERE / "pdf-reader.js", OUT)

with ZipFile(OUT / "engine.zip", "w", ZIP_DEFLATED) as bundle:
    for name in ("browser_pdf.py", "pdf_pixels.py", "pdf_symbols.py", "pdf_notes.py", "pdf_draft.py", "pdf_rhythm.py", "pdf_score.py",
                 "web.py", "gyetojeong.py", "musicxml.py", "repeats.py", "hwpx_export.py",
                 "blank.hwpx", "BLANK-LICENSE.txt", "FONT-LICENSE.txt", "score.html",
                 "practice.js", "fingering.js", "yul.otf"):
        bundle.write(APP / name, "gyetojeong_file/" + name)
    for pattern in ("openpyxl-*.whl", "et_xmlfile-*.whl"):
        with ZipFile(next(RUNTIME.glob(pattern))) as wheel:
            for name in wheel.namelist():
                bundle.writestr(name, wheel.read(name))

for name in ("yul.otf", "landscape.svg", "FONT-LICENSE.txt", "BLANK-LICENSE.txt"):
    shutil.copy(APP / name, OUT)
shutil.copy(HERE / "worker.js", OUT)
shutil.copy(ROOT / "examples/두손.musicxml", OUT / "demo.musicxml")
(OUT / ".nojekyll").touch()
html = (APP / "upload.html").read_text().replace('data-static="no"', 'data-static="yes"')
(OUT / "index.html").write_text(html)
