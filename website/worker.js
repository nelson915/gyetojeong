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
    if options.get("task") == "region":
        from gyetojeong_file.pdf_pixels import read_region
        return read_region(data, options)
    ext = options["ext"]
    if ext not in (".musicxml", ".xml", ".mxl", ".xlsx", ".pdf", ".jpg", ".jpeg", ".png", ".webp"):
        raise ValueError("이미지, PDF, MusicXML 또는 엑셀 악보를 선택하세요.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ("input" + ext)
        if ext in (".pdf", ".jpg", ".jpeg", ".png", ".webp"):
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
// Render one photo in the worker. The parser reuses the grayscale pixels for source excerpts.
async function openImage(buffer, options) {
  const header = new Uint8Array(buffer);
  const jpeg = header[0]===255 && header[1]===216 && header[2]===255;
  const png = [137,80,78,71,13,10,26,10].every((byte,i)=>header[i]===byte);
  const webp = String.fromCharCode(...header.subarray(0,4)) === 'RIFF' &&
               String.fromCharCode(...header.subarray(8,12)) === 'WEBP';
  if (!jpeg && !png && !webp) throw Error('ValueError: JPG, PNG 또는 WebP 이미지가 맞는지 확인해 주세요.');
  const bitmap = await createImageBitmap(new Blob([buffer]));
  try {
    const ratio = Math.min(3, 2400/bitmap.width, 3200/bitmap.height);
    let width = Math.round(bitmap.width*ratio), height = Math.round(bitmap.height*ratio);
    if (width<120 || height<80) throw Error('ValueError: 이미지가 너무 작거나 좁아요. 오선 전체가 보이는 이미지를 선택하세요.');
    const canvas = new OffscreenCanvas(width,height);
    const ctx = canvas.getContext('2d',{willReadFrequently:true});
    ctx.fillStyle='white';
    ctx.fillRect(0,0,width,height);
    ctx.drawImage(bitmap,0,0,width,height);
    const rgba=ctx.getImageData(0,0,width,height).data;
    let pixels=new Uint8Array(width*height);
    for(let i=0,j=0;i<pixels.length;i++,j+=4)
      pixels[i]=(77*rgba[j]+150*rgba[j+1]+29*rgba[j+2])>>8;
    const corners=options.photoCorrection!==false && paperCorners(pixels,width,height);
    if (corners) {
      ({pixels,width,height}=rectifyPhoto(pixels,width,corners));
      options.rectified=true;
      // The editor and the recognizer must use the same coordinate frame.
      canvas.width=width;
      canvas.height=height;
      const page=ctx.createImageData(width,height);
      for (let i=0,j=0;i<pixels.length;i++,j+=4) {
        page.data[j]=page.data[j+1]=page.data[j+2]=pixels[i];
        page.data[j+3]=255;
      }
      ctx.putImageData(page,0,0);
    }
    // Retain a bounded, correctly oriented preview, without EXIF data.
    const reader = {count:()=>1, raster:()=>({pixels,width,scale:1})};
    try {
      const blob = await canvas.convertToBlob({type:'image/jpeg', quality:.88});
      const jpegBytes = new Uint8Array(await blob.arrayBuffer());
      reader.preview = ()=>({width,height,jpeg:jpegBytes});
    } catch {
      // The grayscale raster is still usable if the browser cannot encode JPEG.
    }
    return reader;
  } finally {bitmap.close();}
}

const engine = init();
onmessage = async ({data:{buffer, options}}) => {
  let reader, py, result;
  const pdf = options?.ext === '.pdf';
  const image = ['.jpg','.jpeg','.png','.webp'].includes(options?.ext);
  try {
    py = await engine;
    if (image) {
      reader = await openImage(buffer, options);
    } else if (pdf) {
      if (options.mode !== 'solo') throw Error('ValueError: PDF는 단선율로 열어 주세요.');
      const {openScorePDF} = await import('./pdf-reader.js');
      reader = openScorePDF(buffer);
      if (options.pdfDraft === 'auto') {
        const raster = reader.raster;
        reader.raster = index => {
          postMessage({progress:`그림 판독으로 다시 읽고 있어요… ${index+1}/${reader.count()}쪽`});
          return raster(index);
        };
      }
    }
    py.globals.set('reader', reader);
    py.globals.set('content', reader ? undefined : new Uint8Array(buffer));
    py.globals.set('settings', options ? JSON.stringify(options) : undefined);
    result = py.runPython('process(None if reader is not None else content.to_py().tobytes(), settings, reader)');
    const bytes = result.toJs();
    postMessage({bytes},[bytes.buffer]);
  } catch (err) {
    const reason = [...err.message.matchAll(/(?:ValueError|RecognitionError): (.+)/g)].pop();
    const fallback = image ? '이미지를 읽지 못했어요. 선명한 JPG, PNG 또는 WebP로 다시 시도하세요.' : pdf ? 'PDF를 읽지 못했어요. SMuFL·OpusStd·Maestro 등으로 만든 디지털 악보와 네트워크 연결을 확인해 주세요.'
                         : '악보를 열 수 없습니다. 파일 형식과 네트워크 연결을 확인해 주세요.';
    const detail=reason?.[1];
    postMessage({error:pdf && options.pdfDraft !== 'auto' && detail?.includes('벡터 오선') ?
      '오선을 찾지 못했어요. 표지를 제외한 디지털 악보를 선택하세요. 단선율은 그림 판독을 선택하거나 설치판에서 열어 주세요.' :
      detail || fallback});
  } finally {
    result?.destroy();
    for (const key of ['reader','content','settings']) if (py?.globals.has(key)) py.globals.delete(key);
    reader?.close?.();
  }
};
