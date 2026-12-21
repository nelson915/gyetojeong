// Compare original, untransposed pitches and integer 1/24-beat lengths.
// A bar's ordinal stays stable even when a missing bar becomes many notes.
const fixDialog = $('#fixes');
const memoryKey = source && window.frameElement?.dataset.correctionKey;
const pair = n => [n.pitch, Math.round(n.ticks*6)];
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
function scoreBars() {
  const bars = [];
  events.forEach((n,i) => {
    if (!bars.length || bars.at(-1).number !== n.measure)
      bars.push({number:n.measure, index:i, notes:[]});
    bars.at(-1).notes.push(n);
  });
  return bars;
}
if (source && !state.recognized)
  state.recognized = scoreBars().map(b => b.notes.map(pair));
let remembered = [], edits = [], proposals = [], cursor = 0;
function readMemory() {
  try {
    const rows = JSON.parse(localStorage.getItem(memoryKey) || '[]');
    if (Array.isArray(rows)) return rows.filter(row =>
      Number.isInteger(row?.id) && row.id>=0 && row.id<state.recognized.length &&
      same(row.before,state.recognized[row.id]) && Array.isArray(row.after) &&
      row.after.length && row.after.length<=1024 && row.after.every(n =>
        Array.isArray(n) && n.length===2 && (n[0]===null || (Number.isInteger(n[0]) && n[0]>=0 && n[0]<=127)) &&
        Number.isInteger(n[1]) && n[1]>=3 && n[1]<=3072 && (!(n[1]%3) || !(n[1]%4))));
  } catch { /* Storage may be blocked. In-score matching still works. */ }
  return [];
}
if (memoryKey) remembered = readMemory();

function refreshFixes() {
  if (!source) return;
  const bars = scoreBars();
  const missing = b => source.missing?.includes(String(b.number));
  const byPattern = new Map();
  edits = [];
  proposals = [];
  bars.forEach((b,id) => {
    const before = state.recognized[id];
    const after = b.notes.map(pair);
    if (b.notes.some(isMissing) || (!missing(b) && same(before,after))) return;
    edits.push({id, before, after, number:b.number});
    if (missing(b) || before.length!==after.length) return;
    const key = JSON.stringify(before);
    if (!byPattern.has(key)) byPattern.set(key, []);
    byPattern.get(key).push(edits.at(-1));
  });
  const stored = new Map(remembered.map(r => [r.id,r]));
  bars.forEach((bar,id) => {
    if (bar.notes.some(n => n.checked)) return;
    const before = state.recognized[id];
    if (!same(before,bar.notes.map(pair))) return;
    let match = stored.get(id);
    if (match && String(match.number)!==String(bar.number)) match = null;
    if (!match && !missing(bar)) {
      const candidates = byPattern.get(JSON.stringify(before));
      if (!candidates) return;
      // Short patterns need the very same printed position (repeat sign).
      const [staff,x] = source.points[bar.index];
      const repeats = candidates.filter(c => {
        const [key,u] = source.points[bars[c.id].index];
        return c.number===bar.number && key===staff && x===u;
      });
      const pool = repeats.length ? repeats : candidates;
      if (!repeats.length && before.filter(n=>n[0]!==null).length<3) return;
      if (!pool.every(c => same(c.after,pool[0].after))) return;
      match = pool[0];
    }
    if (!match || (!missing(bar) && same(before,match.after))) return;
    const after = match.after;
    const sum = seq => seq.reduce((total,n)=>total+n[1],0);
    if (sum(before)!==sum(after) && match.id!==id) return;
    if (missing(bar) ? sum(before)!==sum(after) : before.length!==after.length) return;
    if (bar.notes.some((n,i)=>after[i]?.[0]===null && (n.lyric || n.ornament))) return;
    proposals.push({bar, before, after, from:match.number, saved:match.id===id});
  });
  $('#suggestions').hidden = !proposals.length && !(memoryKey && (edits.length || remembered.length));
  $('#suggestions').textContent = proposals.length ? '수정 제안 '+proposals.length+'개' : '수정 기억';
}
function drawSequence(node, notes, other) {
  node.replaceChildren();
  notes.forEach(([midi,units],i) => {
    const name = midi===null ? '△' : yul(midi);
    element(node, same(notes[i],other[i]) ? 'span' : 'mark', name+' '+beatText(units)+'박');
    node.append('  ');
  });
}
function displayFix(message='') {
  const count = proposals.length;
  cursor = count ? (cursor+count)%count : 0;
  $('#fixStatus').textContent = message || (count ? '원본과 비교한 뒤 한 마디씩 적용하세요.' :
    '지금 적용할 제안이 없어요. 같은 음과 길이가 반복되는 마디를 찾으면 여기에 표시해요.');
  $('#fixCard').hidden = !count;
  $('#fixMemory').hidden = !memoryKey;
  $('#rememberFix').disabled = !edits.length;
  $('#forgetFix').disabled = !remembered.length;
  if (!count) return;
  const {bar,before,after,from,saved} = proposals[cursor];
  const [key,pos] = source.points[bar.index];
  const [page,line] = key.split('-');
  $('#fixTitle').textContent = (cursor+1)+' / '+count+'  ·  '+page+'쪽 '+line+'단 '+bar.number+'마디';
  $('#fixWhy').textContent = saved ? '이 브라우저에서 기억한 수정이에요.' :
    from+'마디와 처음 읽은 음높이와 길이가 같아요. 가사와 시김새는 유지해요.';
  $('#fixStaff img').src = 'data:image/png;base64,'+source.images[key];
  const bounds = source.repair?.[bar.number];
  const start = bounds ? bounds.left*100 : Math.max(0,pos-1);
  const end = bounds ? bounds.right*100 : source.points[bar.index+bar.notes.length-1][1]+1;
  // Retain a little context on either side and cap the magnification.
  const width = Math.min(100, Math.max(32, end-start+14));
  const left = Math.max(0, Math.min(100-width, (start+end-width)/2));
  $('#fixStaff img').style.width = 10000/width+'%';
  $('#fixStaff img').style.marginLeft = -100*left/width+'%';
  $('#fixStaff div').style.left = (start-left)*100/width+'%';
  $('#fixStaff div').style.width = Math.max(1,end-start)*100/width+'%';
  drawSequence($('#fixBefore'),before,after);
  if (isMissing(bar.notes[0])) $('#fixBefore').textContent = '? · 미인식 마디';
  drawSequence($('#fixAfter'),after,before);
  $('#prevFix').disabled = $('#nextFix').disabled = count<2;
}
$('#suggestions').onclick = () => {
  stopPractice();
  cursor = 0;
  displayFix();
  fixDialog.showModal();
};
$('#closeFix').onclick = () => fixDialog.close();
$('#nextFix').onclick = () => { cursor++; displayFix(); };
$('#prevFix').onclick = () => { cursor--; displayFix(); };
$('#useFix').onclick = () => {
  const {bar,before,after} = proposals[cursor];
  const start = bar.index;
  const updated = after.map(([pitch,units],i) => ({
    ...(bar.notes[i] || bar.notes[0]), pitch, ticks:units/6,
    checked:isMissing(bar.notes[0]) || !same(before[i],after[i])
  }));
  const points = source.points.slice(start,start+bar.notes.length);
  events.splice(start,bar.notes.length,...updated);
  source.points.splice(start,points.length,...updated.map((_,i)=>points[i] || points[0]));
  historyStack.push({restore() {
    events.splice(start,updated.length,...bar.notes);
    source.points.splice(start,updated.length,...points);
  }});
  redraw();
  displayFix(bar.number+'마디에 적용했어요. 닫은 뒤 되돌릴 수 있어요.');
};
$('#rememberFix').onclick = () => {
  try {
    const rows = new Map(remembered.map(r=>[r.id,r]));
    for (const edit of edits) rows.set(edit.id,edit);
    localStorage.setItem(memoryKey,JSON.stringify([...rows.values()]));
    remembered = readMemory();
    refreshFixes();
    displayFix(remembered.length+'개 마디의 수정을 이 브라우저에 기억했어요.');
  } catch { displayFix('저장 공간과 브라우저의 사이트 데이터 설정을 확인하세요.'); }
};
$('#forgetFix').onclick = () => {
  try {
    localStorage.removeItem(memoryKey);
    remembered = [];
    refreshFixes();
    displayFix('이 파일의 기억을 삭제했어요. 현재 편집 내용은 유지돼요.');
  } catch { displayFix('브라우저에서 저장 공간에 접근할 수 없어요.'); }
};
