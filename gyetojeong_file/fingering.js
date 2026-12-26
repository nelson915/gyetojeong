// 전폐음부터 반음 단위, 제1공부터 제6공 순서.
// primary: 제공된 「2. 대금 안공표(按孔表)」 黃=E♭. patterns: 국립남도국악원 『대금』 14쪽.
// 1 막기, 0 열기, h 반공. 공백으로 대체 운지를 구분한다.
const charts = {
  정악: {
    primary: [
      // 저취 㑣~㽔
      '111111','11111h','111110','111101','111100','111000',
      '11h000','110001','101001','100001','011001','000000',
      // 평취 林~㶋
      '011111','11111h','111110','111101','111100','111000',
      '11h000','110000','101000','100001','000001','011000',
      // 역취 淋~㶂
      '011101','111001','110001','100001','100111','000111'
    ],
    patterns: {
      0:'111111', 2:'111110', 3:'111100', 5:'111000',
      7:'110000 110001', 8:'101001 101000', 9:'100001 100000', 10:'011001 000000',
      12:'011111 111111', 14:'111110', 15:'111100', 17:'111000',
      19:'110000', 20:'101000', 21:'100000', 22:'000001 000000',
      24:'011101 111000 111001 011100', 26:'110001 1h0001',
      27:'100011 100001 100000', 29:'000111 000000'
    },
    // 김정승 『창작을 위한 국악기 이해와 활용』 144, 146쪽 악보 1·2.
    top:35, missing:[], half:[1,6,13,30], widen:[4,11,33,35], narrow:[],
    difficult:[34,35], extended:[30,31,32,33,34,35]
  },
  산조: {
    patterns: {
      0:'111111', 2:'111110', 3:'111101', 4:'111100', 5:'111000',
      7:'110000', 9:'100000', 10:'011001',
      12:'011111', 14:'111110', 15:'111101', 16:'111100', 17:'111000',
      19:'110000', 21:'100000', 22:'000001',
      24:'011111', 26:'110001', 27:'1h0000', 28:'100000', 29:'000111'
    },
    top:31, missing:[1,13], half:[3,15,26,27], widen:[], narrow:[2,10,14,22],
    difficult:[], extended:[]
  }
};

function fingering(actual) {
  const chart = charts[flute.value];
  const n = actual - state.lowest[flute.value];
  const primary = chart.primary?.[n];
  const textbook = chart.patterns[n]?.split(' ') || [];
  const patterns = primary ? [primary, ...textbook.filter(p => p !== primary)] : textbook;
  const reasons = [];
  const outside = n < 0 || n > chart.top;
  const unknown = !outside && !patterns.length;
  // Keep the range guide's cautions for extended notes and both instruments.
  const half = chart.half.includes(n) || !!patterns[0]?.includes('h');
  const adjust = chart.widen.includes(n) || chart.narrow.includes(n);
  const difficult = chart.difficult.includes(n);
  const extended = chart.extended.includes(n);
  if (outside) reasons.push('교재 음역 밖');
  if (chart.missing.includes(n)) reasons.push('음역표 미수록');
  if (half) reasons.push('반공 확인');
  if (adjust) reasons.push(chart.widen.includes(n) ? '취구 넓힘' : '취구 좁힘');
  if (difficult) reasons.push('매우 어려움');
  if (extended) reasons.push('확장 음역');
  if (unknown) reasons.push('운지 미확인');
  const cross = /0.*1/.test(patterns[0] || '');
  if (cross) reasons.push('교차운지');
  const register = outside ? '' : ['저취','평취','역취'][Math.floor(n/12)];
  const cost = 8*difficult + 4*half + 3*adjust + 2*unknown + extended + Number(cross);
  return {outside, half, adjust, unknown, register, patterns, reasons, cost};
}

function holes(pattern) {
  return pattern.replace(/[01h]/g, c => ({'1':'●','0':'○',h:'◐'})[c]);
}

function describe(actual) {
  const {register, patterns, reasons} = fingering(actual);
  const [main, ...others] = patterns.map(holes);
  return [register, main && '기본 '+main, others.length && '대체 '+others.join(' / '),
          ...reasons].filter(Boolean).join(' · ');
}

function showFingering() {
  const panel = $('#fingers');
  panel.replaceChildren();
  if (pitch.value === '') { panel.textContent = '쉼표'; return; }
  const {register, patterns, reasons} = fingering(Number(pitch.value)+shift);
  element(panel,'strong',[register,...reasons].filter(Boolean).join(' · '));
  if (!patterns.length) return;
  patterns.forEach((pattern,i) => {
    const row = element(panel,'span',i ? '대체 ' : '기본 ');
    row.className = 'fingeringRow';
    element(row,'b',holes(pattern));
    if (pattern.includes('h')) element(row,'small','제'+(pattern.indexOf('h')+1)+'공 반공');
  });
  element(panel,'small','1→6공　● 막기　○ 열기　◐ 반공');
}

function shiftName(value) {
  return value ? (value > 0 ? '+' : '') + value+' 반음' : '원키';
}

function compareNotes(panel, counts, candidate) {
  const details = element(panel,'details');
  element(details,'summary',shiftName(candidate)+' 적용 전후 비교');
  const changes = [];
  function burden(info) {
    return info.outside ? Infinity : info.cost;
  }
  for (const [midi, item] of counts) {
    const before = fingering(midi+shift);
    const after = fingering(midi+candidate);
    const from = before.reasons.join(', ') || '기본 운지';
    const to = after.reasons.join(', ') || '기본 운지';
    if (from === to) continue;
    const name = tables[flute.value][midi+candidate+24];
    const trend = burden(before) > burden(after) ? '부담 감소' :
      burden(before) < burden(after) ? '부담 증가' : '변화';
    changes.push({count:item.count, text:trend+' · '+yul(midi)+' ('+from+') → '+
      name+' ('+to+') · '+item.count+'회'});
  }
  changes.sort((a,b) => b.count-a.count);
  for (const change of changes) element(details,'div',change.text);
  if (!changes.length) element(details,'div','확인할 항목이 같습니다.');
}

function compareKeys() {
  const panel = $('#recommendations');
  const summary = $('#analysis summary');
  panel.replaceChildren();
  const notes = events.filter(e => e.pitch !== null);
  if (!notes.length) {
    summary.textContent = '키 추천 · 음표가 없습니다';
    return;
  }
  // Group repeated pitches before testing the 49 transpositions.
  const counts = new Map();
  for (const event of notes) {
    const item = counts.get(event.pitch) || {count:0, short:0};
    item.count++;
    if (event.ticks <= 2) item.short++;
    counts.set(event.pitch,item);
  }
  function evaluate(key) {
    const row = {key, outside:0, unknown:0, half:0, adjust:0, cost:0};
    for (const [midi, item] of counts) {
      const info = fingering(midi + key);
      for (const field of ['outside','unknown','half','adjust']) {
        if (info[field]) row[field] += item.count;
      }
      row.cost += info.cost*item.count + (info.half || info.adjust ? 2*item.short : 0);
    }
    return row;
  }
  const ranking = Array.from({length:49}, (_,i) => evaluate(i-24));
  const current = ranking[shift+24];
  ranking.sort((a,b) => a.outside-b.outside || a.cost-b.cost ||
    Math.abs(a.key)-Math.abs(b.key) || a.key-b.key);
  const best = ranking[0];
  summary.textContent = '6공 운지 · 추천 '+shiftName(best.key)+'　|　현재 음역 밖 '+
    current.outside+'회 · 반공 확인 '+current.half+'회 · 취구 조절 '+current.adjust+'회';
  const table = element(panel,'table');
  const header = element(table,'tr');
  for (const name of ['이조','음역 밖','운지 미확인','반공 확인','취구 조절','선택']) {
    element(header,'th',name);
  }
  const choices = ranking.filter(row => row !== current).slice(0,3);
  for (const row of [current,...choices]) {
    const tr = element(table,'tr');
    element(tr,'td',shiftName(row.key)+(row === best ? ' ★' : ''));
    for (const value of [row.outside,row.unknown,row.half,row.adjust]) element(tr,'td',value+'회');
    const cell = element(tr,'td');
    if (row === current) cell.textContent = '현재';
    else {
      const button = element(cell,'button','적용');
      button.dataset.shift = row.key;
      button.setAttribute('aria-label',shiftName(row.key)+' 적용');
      button.onclick = () => update(row.key);
    }
  }
  element(panel,'p','★ 추정 추천 · 음역 밖 음을 먼저 줄이고 반공, 취구 조절, 교차운지, 미확인 운지와 확장 고음에 부담을 더합니다. 반 박 이하의 반공·취구 조절은 더 어렵게 봅니다. 항목별 횟수는 겹칠 수 있습니다.');
  for (const choice of choices) compareNotes(panel, counts, choice.key);
  const issues = element(panel,'div');
  issues.className = 'issues';
  for (const [midi, item] of counts) {
    const info = fingering(midi+shift);
    if (!info.reasons.length) continue;
    if (!issues.childElementCount) element(issues,'p','현재 키에서 확인할 음 · 누르면 첫 위치의 운지를 볼 수 있습니다.');
    const button = element(issues,'button',yul(midi)+' '+item.count+'회 · '+info.reasons.join(', '));
    button.onclick = () => editNote(events.findIndex(e => e.pitch === midi));
  }
}
