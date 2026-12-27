// Only the event and its source point are persistent. Reopen in selection mode.
let tool = 'select';
const toolHint = $('#toolHint');
const durationOf = notes => notes.reduce((sum,n)=>sum+Math.round(n.ticks*6),0);
const originalUnits = ordinal => state.recognized[ordinal].reduce((sum,n)=>sum+n[1],0);

// Keep the original pickup, ties and mixed meters when lengths are unchanged.
// During an incomplete edit, follow actual event boundaries for range playback.
function editedTiming(begin) {
  starts = state.source?.starts;
  if (!source?.staves || !state.recognized) return state.labels;
  const bars = scoreBars();
  if (bars.every((b,i)=>durationOf(b.notes) === originalUnits(i))) return state.labels;
  starts = [0];
  const labels = {};
  for (const bar of bars) {
    labels[Math.floor((begin+starts.at(-1))/24)] = bar.number;
    starts.push(starts.at(-1)+durationOf(bar.notes));
  }
  return labels;
}

// Convert between a staff (fraction of width, gaps below the top line) and
// the displayed image. Reverse scan_cleanup.straighten for the original page.
function staffFrame(key) {
  const staff = source.staves[key];
  const [page, system] = key.split('-');
  const full = workspace.fullPage;
  const a = full && source.pages[workspace.page].anchors[system];
  if (full && (!a || Number(page)!==workspace.page+1)) return null;
  const gap = full ? a[3] : staff.gap;
  const top = full ? a[1]-2*gap : staff.top;
  const left = full ? a[0] : 0, width = full ? a[2] : 1;
  const tilt = full ? Math.tan(a[4]*Math.PI/180) : 0;
  const vertical = full ? tilt*a[5] : 0;
  const horizontal = full ? tilt/((1+tilt*tilt)*a[5]) : 0;
  return {
    gap,
    project(x,row) {
      const y = top+row*gap;
      const u = left+width*x+(.5-y)*horizontal;
      return [u, y+(u-.5)*vertical];
    },
    read(u,v) {
      const y = v-(u-.5)*vertical;
      return [(u-(.5-y)*horizontal-left)/width, (y-top)/gap];
    }
  };
}

function chooseTool(name) {
  tool = name;
  if (tool !== 'select') $('#pinsOn').checked = true;
  renderWorkspace();
}
for (const button of document.querySelectorAll('#noteTools [data-tool]'))
  button.onclick = ()=>chooseTool(button.dataset.tool);
document.addEventListener('keydown', e=>{
  if (e.key==='Escape' && tool!=='select' && !document.querySelector('dialog[open]'))
    chooseTool('select');
});

function showTools(bar,key) {
  const box = $('#noteTools');
  const staff = source?.staves?.[key];
  const bounds = staff?.bars[bar.number];
  const frame = bounds && staffFrame(key);
  const canPlace = !!(workspace.fullPage && frame);
  placeBar.hidden = !canPlace;
  if (!canPlace && tool==='place') tool = 'select';
  placeBar.textContent = tool==='place' ? '지정 취소' : '마디 위치 지정';
  placeBar.setAttribute('aria-pressed',String(tool==='place'));
  box.hidden = !frame;
  if (!frame) { tool='select'; return; }
  const writing = tool==='note' || tool==='rest';
  $('#workspace').classList.toggle('writing',writing);
  $('#workspace').classList.toggle('deleting',tool==='delete');
  for (const b of box.querySelectorAll('[data-tool]'))
    b.setAttribute('aria-pressed',String(b.dataset.tool===tool));
  const delta = durationOf(bar.notes)-originalUnits(workspace.bar);
  if (delta) element($('#measureInfo'),'span',' · 원본보다 '+beatText(Math.abs(delta))+'박 '+
    (delta>0 ? '많음' : '부족')).id = 'barDelta';
  toolHint.textContent = tool==='select' ? '음표나 쉼표를 추가하려면 도구와 길이를 고르세요.' :
    tool==='delete' ? '삭제할 원이나 아래 음표·쉼표를 누르세요. 마지막 음은 같은 길이의 쉼표로 바뀝니다.' :
    '선택한 마디의 연두색 영역을 누르세요. '+(tool==='note' ? '높이에 따라 음이 정해져요.' : '가로 위치에 쉼표를 넣어요.')+
    ' 입력을 마치면 선택을 누르세요.';
  if (tool==='place') return placeMeasure(bar,key);
  if (!writing) return;
  const layer = $(workspace.fullPage ? '#pagePins' : '#stripPins');
  const area = element(layer,'div');
  area.className = 'writeArea';
  const [l,r] = bounds;
  const corners = [[l,-3],[r,-3],[r,7],[l,7]].map(([x,y])=>
    frame.project(x,y).map(v=>v*100+'%').join(' '));
  area.style.clipPath = 'polygon('+corners.join(',')+')';
  area.onclick = e=>{
    const rect = area.getBoundingClientRect();
    const [x,row] = frame.read((e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height);
    if (x>=l && x<=r && row>=-3 && row<=7) insertAt(bar,key,x*100,row);
  };
}

// Splice the music and coordinates together so undo restores both exactly.
function changeNotes(index,count,notes,points) {
  const ordinal = workspace.bar;
  const removed = events.splice(index,count,...notes);
  const oldPoints = source.points.splice(index,count,...points);
  historyStack.push({restore() {
    events.splice(index,notes.length,...removed);
    source.points.splice(index,notes.length,...oldPoints);
    workspace.bar = ordinal;
    tool = 'select';
  }});
  redraw();
}

function useEvent(index) {
  if (tool!=='delete') { editNote(index); return; }
  selectEventBar(index);
  const bar = scoreBars()[workspace.bar];
  const n = events[index];
  if (isMissing(n) || (bar.notes.length===1 && n.pitch===null)) {
    toolHint.textContent = '빈 마디는 남겨 둡니다. 음표 도구로 채울 수 있어요.';
    return;
  }
  tool = 'select';
  const missing = bar.notes.findIndex(isMissing);
  if (missing>=0) {
    const notes = bar.notes.slice();
    const coords = source.points.slice(bar.index,bar.index+notes.length);
    notes[missing] = {...notes[missing],ticks:notes[missing].ticks+n.ticks};
    notes.splice(index-bar.index,1);
    coords.splice(index-bar.index,1);
    changeNotes(bar.index,bar.notes.length,notes,coords);
  } else if (bar.notes.length>1) changeNotes(index,1,[],[]);
  else {
    const [key,x] = source.points[index];
    changeNotes(index,1,[{...n,pitch:null,lyric:'',ornament:'',review:'',checked:true}],
      [[key,x,null,null,null,true]]);
  }
}

function insertAt(bar,key,x,row) {
  const units = Number($('#writeLength').value);
  const staff = source.staves[key];
  const points = source.points.slice(bar.index,bar.index+bar.notes.length);
  const distance = j=>Math.abs(points[j][1]-x);
  const nearest = points.reduce((a,p,j)=>distance(j)<distance(a) ? j : a,0);
  const clefs = points.filter(p=>p[3]!=null);
  const bottom = clefs.reduce((best,p)=>!best || Math.abs(p[1]-x)<Math.abs(best[1]-x) ? p : best,null)?.[3]
    ?? source.points.find(p=>p[0]===key && p[3]!=null)?.[3] ?? staff.bottom ?? 2;
  const step = bottom+Math.round((4-row)*2);
  const pitch = tool==='note' ? staffPitch(step,staff.key) : null;
  if (pitch!==null && (pitch<0 || pitch>127)) return;
  const note = {measure:bar.number,pitch,ticks:units/6,checked:true,review:'',lyric:'',ornament:''};
  const point = [key,x,step,bottom,pitch===null ? 0 : pitch-staffPitch(step,0),true];
  const missing = bar.notes.findIndex(isMissing);
  const fill = missing>=0 ? missing : bar.notes[nearest].pitch===null &&
    (bar.notes.length===1 || distance(nearest)<.65) ? nearest : -1;
  if (fill>=0) {
    const old = bar.notes[fill];
    const left = Math.round(old.ticks*6)-units;
    if (left<0 || [1,2,5].includes(left)) {
      toolHint.textContent = '남은 '+beatText(Math.round(old.ticks*6))+'박에 맞게 길이를 줄여 주세요.';
      return;
    }
    const notes = [note], coords = [point];
    if (missing>=0) {
      // Entering a skipped note later must not change the printed order.
      const pairs = bar.notes.map((n,i)=>[n,points[i]]).filter(([n])=>!isMissing(n));
      if (pairs.some(([,p])=>Math.abs(p[1]-x)<.15)) {
        toolHint.textContent = '이미 입력한 위치예요. 다른 위치를 눌러 주세요.';
        return;
      }
      pairs.push([note,point]);
      pairs.sort((a,b)=>a[1][1]-b[1][1]);
      if (left) pairs.push([{...old,ticks:left/6},points[fill]]);
      changeNotes(bar.index,points.length,pairs.map(p=>p[0]),pairs.map(p=>p[1]));
    } else {
      if (left) {
        notes.push({...old,ticks:left/6});
        const end = points[fill+1]?.[1] ?? staff.bars[bar.number][1]*100;
        coords.push([key,(x+end)/2,null,null,null,true]);
      }
      changeNotes(bar.index+fill,1,notes,coords);
    }
  } else {
    if (distance(nearest)<.15) {
      toolHint.textContent = '같은 가로 위치에 음표가 있어요. 옆을 누르거나 선택 도구로 수정하세요.';
      return;
    }
    const next = points.findIndex(p=>p[1]>x);
    changeNotes(bar.index+(next<0 ? points.length : next),0,[note],[point]);
  }
  toolHint.textContent = (pitch===null ? '쉼표' : pitchName(pitch))+' '+beatText(units)+'박 입력 · 계속 입력하거나 선택을 누르세요.';
}

// Re-anchor one measure independently of the detected strip. The original
// notes and their order stay intact, even when the old strip began too late.
const placeBar = $('#placeBar');
placeBar.onclick = () => chooseTool(tool==='place' ? 'select' : 'place');

function placeMeasure(bar,key) {
  const image = $('#pageImage'), page = source.pages[workspace.page];
  const area = element($('#pagePins'),'div');
  area.className = 'writeArea placeArea';
  toolHint.textContent = bar.number+'마디의 맨 위 오선 왼쪽 끝을 누르세요. 음과 길이는 유지됩니다.';
  let start;
  area.onclick = e=>{
    const rect = area.getBoundingClientRect();
    const x = (e.clientX-rect.left)/rect.width, y = (e.clientY-rect.top)/rect.height;
    if (!image.complete || !image.naturalWidth) return;
    if (!start) {
      start = [x,y];
      const marker = element(area,'span');
      marker.style.left = x*100+'%';
      marker.style.top = y*100+'%';
      toolHint.textContent = '같은 마디의 맨 아래 오선 오른쪽 끝을 누르세요.';
      return;
    }
    const [left,top] = start, span = x-left, gap = (y-top)/4;
    const w = image.naturalWidth, h = image.naturalHeight;
    if (gap*h<2 || span*w<4*gap*h) {
      toolHint.textContent = '첫 지점보다 오른쪽 아래에 있는 오선의 다섯째 줄 끝을 누르세요.';
      return;
    }
    const canvas = document.createElement('canvas');
    const scale = Math.min(1,Math.sqrt(2000000/(span*w*gap*14*h)));
    canvas.width = Math.round(span*w*scale);
    canvas.height = Math.round(14*gap*h*scale);
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = 'white';
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(image,left*w,(top-5*gap)*h,span*w,14*gap*h,0,0,canvas.width,canvas.height);
    const ordinal = workspace.bar;
    const old = source.points.slice(bar.index,bar.index+bar.notes.length);
    const staff = source.staves[key], [l,r] = staff.bars[bar.number];
    const system = 'm'+(ordinal+1), id = (workspace.page+1)+'-'+system;
    const prev = [source.images[id],source.staves[id],page.anchors[system],source.repair?.[bar.number]];
    const geometry = {top:5/14,gap:1/14,key:staff.key??0,bottom:staff.bottom??old[0][3]??2};
    source.images[id] = canvas.toDataURL('image/png').split(',')[1];
    page.anchors[system] = [left,top+2*gap,span,gap,0,w/h];
    source.staves[id] = {...geometry,bars:{[bar.number]:[0,1]},relocated:true};
    if (prev[3]) source.repair[bar.number] = {...geometry,left:0,right:1};
    old.forEach((p,i)=>{
      const pos = (p[1]-l*100)/(r-l);
      source.points[bar.index+i] = [id,pos>0 && pos<100 ? pos : 100*(i+.5)/old.length,...p.slice(2)];
    });
    historyStack.push({restore(){
      source.points.splice(bar.index,old.length,...old);
      if (prev[1]) [source.images[id],source.staves[id],page.anchors[system]] = prev;
      else {
        delete source.images[id];
        delete source.staves[id];
        delete page.anchors[system];
      }
      if (prev[3]) source.repair[bar.number] = prev[3];
      workspace.bar = ordinal;
      tool = 'select';
    }});
    tool = 'note';
    $('#pinsOn').checked = true;
    redraw();
  };
}
