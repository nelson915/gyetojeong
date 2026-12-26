// Read the whole strip for symbol context, but only propose the requested bars.
const region = $('#region'), regionRows = $('#regionRows'), regionApply = $('#regionApply');
const regionStatus = $('#regionStatus');
const canRead = hosted || (location.protocol==='blob:' && location.origin.startsWith('http'));
$('#readBar').hidden = $('#readStaff').hidden = !canRead;
$('#readBar').onclick = ()=>previewRegion(false);
$('#readStaff').onclick = ()=>previewRegion(true);
$('#regionClose').onclick = ()=>region.close();
region.onclose = ()=>{
  regionRows.replaceChildren();
  regionStatus.textContent = '';
  regionApply.onclick = null;
};

async function scanStrip(key,staff,bars) {
  const image = new Image();
  image.src = 'data:image/png;base64,'+source.images[key];
  await image.decode();
  const canvas = document.createElement('canvas');
  const scale = Math.min(3,24/(image.height*staff.gap),3600/image.width,1100/image.height);
  const width = canvas.width = Math.round(image.width*scale);
  const stripHeight = Math.round(image.height*scale);
  // The compact editor strip can cut through the beams of high notes.
  // Extend it from the original page only for unrotated manual layouts.
  const [page,system] = key.split('-');
  const original = source.manual && source.pages?.[page-1];
  const anchor = original?.anchors?.[system];
  const pad = anchor ? Math.min(1100-stripHeight,Math.round(3*staff.gap*stripHeight)) : 0;
  const height = canvas.height = stripHeight+pad;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = 'white';
  ctx.fillRect(0,0,width,height);
  if (pad) {
    const full = new Image();
    full.src = 'data:image/jpeg;base64,'+original.jpeg;
    await full.decode();
    const [x,center,span,gap] = anchor;
    ctx.drawImage(full,x*full.width,(center-10*gap)*full.height,span*full.width,3*gap*full.height,
      0,0,width,pad);
  }
  ctx.drawImage(image,0,pad,width,stripHeight);
  const rgba = ctx.getImageData(0,0,width,height).data;
  const gray = new Uint8Array(width*height);
  for (let i=0; i<gray.length; i++)
    gray[i] = (rgba[4*i]*3+rgba[4*i+1]*6+rgba[4*i+2])/10;
  const settings = {width,top:(pad+staff.top*stripHeight)/height,
    gap:staff.gap*stripHeight/height,key:staff.key??0,meter:state.meter,bars};
  if (hosted) return parent.readRegion(gray.buffer,settings);
  const res = await fetch(location.origin+'/region?settings='+encodeURIComponent(JSON.stringify(settings)),
    {method:'POST',headers:{'X-Score':'1'},body:gray});
  if (!res.ok) throw Error(await res.text());
  return res.json();
}

async function previewRegion(whole) {
  stopPractice();
  const ordinal = workspace.bar, bars = scoreBars(), current = bars[ordinal];
  const key = source.points[current.index][0], staff = source.staves[key];
  const fallback = staff.bottom ?? source.points.find(p=>p[0]===key && p[3]!=null)?.[3] ?? 2;
  const selected = [], seen = new Set();
  bars.forEach((bar,id)=>{
    if (id!==ordinal && (!whole || bar.number===current.number || seen.has(bar.number))) return;
    if (source.points[bar.index][0]!==key || !staff.bars[bar.number]) return;
    seen.add(bar.number);
    const points = source.points.slice(bar.index,bar.index+bar.notes.length);
    const bottom = points.find(p=>p[3]!=null)?.[3] ?? fallback;
    selected.push({bar,id,bottom});
  });
  regionApply.disabled = $('#regionClose').disabled = true;
  region.oncancel = e=>e.preventDefault();
  regionStatus.textContent = '원본 오선에서 '+selected.length+'개 마디를 다시 읽고 있어요…';
  region.showModal();
  try {
    const results = await scanStrip(key,staff,selected.map(({bar,id,bottom})=>
      [...staff.bars[bar.number],originalUnits(id),bottom]));
    const choices = [];
    const updateChoice = ()=>{regionApply.disabled = !choices.some(c=>c.check.checked)};
    const describe = (pitch,units)=>(pitch===null?'쉼':pitchName(pitch+shift))+' '+beatText(units)+'박';
    selected.forEach(({bar,id,bottom},i)=>{
      const row = element(regionRows,'label');
      const {notes,unread} = results[i];
      if (!notes) {
        row.textContent = bar.number+'마디 · '+beatText(unread)+'박 감지 / 목표 '+beatText(originalUnits(id))+'박 · 원본 유지';
        return;
      }
      const check = element(row,'input');
      check.type = 'checkbox';
      const edited = bar.notes.some(n=>n.checked || n.lyric || n.ornament) ||
        !same(bar.notes.map(pair),state.recognized[id]);
      check.checked = !edited && bar.notes.every(isMissing);
      check.onchange = updateChoice;
      element(row,'strong',bar.number+'마디'+(edited?' · 편집 내용 있음':''));
      element(row,'p','현재　'+bar.notes.map(n=>isMissing(n)?gapName:describe(...pair(n))).join(' · '));
      element(row,'div','후보　'+notes.map(n=>describe(n.pitch,n.units)).join(' · '));
      choices.push({check,bar,bottom,notes});
    });
    regionStatus.textContent = selected.length+'개 중 '+choices.length+'개 마디의 박자가 맞아요. '+
      (choices.length ? '빈 마디만 미리 선택했어요. 음높이와 붙임줄을 확인하세요. 선택한 마디의 가사와 시김새도 지워집니다.' :
        '오선 위치와 마디선, 박자를 확인하거나 직접 입력하세요.');
    updateChoice();
    regionApply.onclick = ()=>{
      const undo = [];
      // Replace from right to left. Restore from left to right at the original offsets.
      for (const {check,bar,bottom,notes} of choices.slice().reverse()) {
        if (!check.checked) continue;
        const next = notes.map(n=>({pitch:n.pitch,ticks:n.units/6,measure:bar.number,
          checked:false,lyric:'',ornament:'',review:regionReview}));
        const points = notes.map(n=>[key,n.x,n.step,bottom,n.alter]);
        const oldPoints = source.points.splice(bar.index,bar.notes.length,...points);
        events.splice(bar.index,bar.notes.length,...next);
        undo.unshift(()=>{
          source.points.splice(bar.index,next.length,...oldPoints);
          events.splice(bar.index,next.length,...bar.notes);
        });
      }
      historyStack.push({restore(){undo.forEach(fn=>fn()); workspace.bar=ordinal; tool='select';}});
      region.close();
      tool = 'select';
      redraw();
    };
  } catch (error) {
    regionStatus.textContent = '재인식 실패 · '+error.message;
  } finally {
    region.oncancel = null;
    $('#regionClose').disabled = false;
  }
}
