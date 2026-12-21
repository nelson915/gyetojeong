importScripts('runtime/pyodide.js');
async function init() {
  const indexURL = new URL('runtime/', self.location).href;
  const py = await loadPyodide({indexURL});
  const bundle = await fetch('engine.zip');
  if (!bundle.ok) throw Error('변환 도구를 불러오지 못했습니다.');
  py.unpackArchive(await bundle.arrayBuffer(), 'zip');
  await py.loadPackage('lxml');
  py.runPython(`
from gyetojeong_file.web import preview, edited_score, Path, tempfile, json
from zipfile import ZipFile

def process(data, settings, reader):
    if settings is None:
        return edited_score(data)
    options = json.loads(settings)
    ext = options["ext"]
    if ext not in (".musicxml", ".xml", ".mxl", ".xlsx", ".pdf"):
        raise ValueError("PDF, MusicXML 또는 엑셀 악보를 선택하세요.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ("input" + ext)
        if ext == ".pdf":
            from gyetojeong_file.browser_pdf import convert_pdf
            return convert_pdf(reader, path, options)
        path.write_bytes(data)
        if ext in (".xlsx", ".mxl"):
            with ZipFile(path) as archive:
                if sum(f.file_size for f in archive.infolist()) > 64 * 1024**2:
                    raise ValueError("압축 해제 후 64MB 이하의 악보를 사용하세요.")
        return preview(path, options)
`);
  return py;
}
const engine = init();
onmessage = async ({data:{buffer, options}}) => {
  let reader, py, result;
  const pdf = options?.ext === '.pdf';
  try {
    py = await engine;
    if (pdf) {
      if (options.mode !== 'solo') throw Error('ValueError: PDF는 단선율로 열어 주세요.');
      const {openScorePDF} = await import('./pdf-reader.js');
      reader = openScorePDF(buffer);
    }
    py.globals.set('reader', reader);
    py.globals.set('content', pdf ? undefined : new Uint8Array(buffer));
    py.globals.set('settings', options ? JSON.stringify(options) : undefined);
    result = py.runPython('process(None if reader is not None else content.to_py().tobytes(), settings, reader)');
    const bytes = result.toJs();
    postMessage({bytes},[bytes.buffer]);
  } catch (err) {
    const reason = err.message.match(/ValueError: (.+)/);
    const fallback = pdf ? 'PDF를 읽지 못했어요. SMuFL·OpusStd·Maestro 등으로 만든 디지털 악보와 네트워크 연결을 확인해 주세요.'
                         : '악보를 열 수 없습니다. 파일 형식과 네트워크 연결을 확인해 주세요.';
    const detail=reason?.[1];
    postMessage({error:pdf && detail?.includes('벡터 오선') ?
      '오선을 찾지 못했어요. 표지를 제외한 디지털 악보를 선택하세요. 단선율은 그림 판독을 선택하거나 설치판에서 열어 주세요.' :
      detail || fallback});
  } finally {
    result?.destroy();
    for (const key of ['reader','content','settings']) py?.globals.delete(key);
    reader?.close();
  }
};
