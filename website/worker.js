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

def process(data, settings):
    if settings is None:
        return edited_score(data)
    options = json.loads(settings)
    ext = options["ext"]
    if ext not in (".musicxml", ".xml", ".mxl", ".xlsx"):
        raise ValueError("MusicXML 또는 엑셀 악보를 선택하세요.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ("input" + ext)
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
  try {
    const py = await engine;
    py.globals.set('content', new Uint8Array(buffer));
    py.globals.set('settings', options ? JSON.stringify(options) : undefined);
    const result = py.runPython('process(content.to_py().tobytes(), settings)');
    const bytes = result.toJs();
    result.destroy();
    py.runPython('del content, settings');
    postMessage({bytes},[bytes.buffer]);
  } catch (err) {
    const reason = err.message.match(/ValueError: (.+)/);
    postMessage({error:reason?.[1] || '악보를 열 수 없습니다. 파일 형식과 네트워크 연결을 확인해 주세요.'});
  }
};
