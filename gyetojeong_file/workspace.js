// Both views edit state.events. Keep only the view and bar ordinal in the
// workspace so inserts, undo and repeated measures never need a second score.
const workspace = state.workspace;
const workflow = $('#workflow');
const measureList = $('#measureList');
if (window.frameElement?.dataset.workflow === 'manual' ||
    (location.protocol === 'blob:' && location.hash === '#manual')) {
  workspace.mode = 'manual';
}

function selectEventBar(index) {
  const ordinal = scoreBars().findIndex(b => index >= b.index && index < b.index+b.notes.length);
  if (ordinal >= 0 && ordinal !== workspace.bar) {
    workspace.bar = ordinal;
    renderWorkspace();
  }
}

function setWorkflow(mode) {
  workspace.mode = mode;
  renderWorkspace();
  if (mode === 'manual') {
    window.scrollTo(0, 0);
    measureList.focus({preventScroll:true});
  }
}
workflow.onchange = () => setWorkflow(workflow.value);
$('#autoView').onclick = () => setWorkflow('auto');
measureList.onchange = () => {
  workspace.bar = measureList.selectedIndex;
  renderWorkspace();
};
$('#prevMeasure').onclick = () => { workspace.bar--; renderWorkspace(); };
$('#nextMeasure').onclick = () => { workspace.bar++; renderWorkspace(); };

function renderWorkspace() {
  workflow.value = workspace.mode;
  $('#workspace').hidden = workspace.mode !== 'manual';
  if (workspace.mode !== 'manual') { tool = 'select'; return; }

  const bars = scoreBars();
  const pending = new Set(questions);
  const targets = [];
  const options = bars.map((bar, ordinal) => {
    const missing = bar.notes.some(isMissing);
    const review = bar.notes.some((_, j) => pending.has(bar.index+j));
    if (review) targets.push(ordinal);
    const label = bar.number ? bar.number+'마디' : '선율';
    const status = missing ? ' · '+gapName : review ? ' · 확인 필요' : '';
    return new Option((ordinal+1)+' / '+bars.length+'　'+label+status, ordinal);
  });
  measureList.replaceChildren(...options);
  const ordinal = workspace.bar = Math.min(workspace.bar ?? targets[0] ?? 0, bars.length-1);
  measureList.selectedIndex = ordinal;
  $('#prevMeasure').disabled = ordinal === 0;
  $('#nextMeasure').disabled = ordinal === bars.length-1;
  const next = targets.find(i => i > ordinal) ?? targets[0];
  $('#pendingMeasure').disabled = next == null || next === ordinal;
  $('#pendingMeasure').onclick = () => { workspace.bar = next; renderWorkspace(); };

  const bar = bars[ordinal];
  const key = source?.points?.[bar.index]?.[0];
  pageViewer.sync(bars, ordinal, key);
  renderPins(bar, key);
  const strip = $('#staffStrip');
  $('#staffView').hidden = workspace.fullPage || !source?.images?.[key];
  if (source?.images?.[key]) {
    strip.src = 'data:image/png;base64,'+source.images[key];
    // Underline the recognized onsets, not guessed barline positions.
    const positions = source.points.slice(bar.index, bar.index+bar.notes.length)
      .filter(([staff]) => staff === key).map(([, x]) => x);
    const range = $('#noteRange');
    range.style.left = Math.max(0, Math.min(...positions)-1.5)+'%';
    range.style.right = Math.max(0, 100-Math.max(...positions)-1.5)+'%';
  }
  const info = [(source?.meters?.[bar.number] ?? state.meter)+'박자'];
  if (key) {
    const [page, system] = key.split('-');
    info.push(page+'쪽 '+(source.staves?.[key]?.relocated ? '직접 지정' : system+'단'));
  }
  info.push('합계 '+beatText(bar.notes.reduce((n, e) => n+Math.round(e.ticks*6), 0))+'박');
  info.push('확인할 마디 '+targets.length+'개');
  $('#measureInfo').textContent = info.join(' · ');

  showTools(bar, key);
  const list = $('#eventList');
  list.replaceChildren();
  bar.notes.forEach((event, j) => {
    const index = bar.index+j;
    const button = element(list, 'button');
    const midi = event.pitch === null ? null : event.pitch+shift;
    const name = midi === null ? '쉼표' : yul(event.pitch)+' '+pitchName(midi);
    const missing = isMissing(event);
    element(button, 'span', missing ? '? '+gapName : (continuesTie(index) ? '붙임 · ' : '')+name);
    element(button, 'small', beatText(Math.round(event.ticks*6))+'박');
    button.className = missing ? 'missing' : event.checked ? 'checked' :
                       pending.has(index) ? 'pending' : '';
    if (event.checked) element(button, 'small', '확인 완료');
    else if (!missing && pending.has(index)) element(button, 'small', '확인 필요');
    button.onclick = () => useEvent(index);
  });
}

// A point describes the printed note. Edits only change the shared event.
$('#pinsOn').onchange = renderWorkspace;
function renderPins(bar, staffKey) {
  const full = workspace.fullPage;
  const layer = $(full ? '#pagePins' : '#stripPins');
  $('#pagePins').replaceChildren();
  $('#stripPins').replaceChildren();
  const help = $('#pinHelp');
  help.hidden = true;
  if (!source?.staves) return;
  const page = source.pages?.[workspace.page];
  const seen = new Set();
  function add(i, active) {
    const [key, x, printed, bottom, alter] = source.points[i];
    const event = events[i], staff = source.staves[key];
    const rest = event.pitch == null;
    if (!staff || (rest ? isMissing(event) || (!source.points[i][5] && tool !== 'delete') : printed == null)) return;
    const [number, system] = key.split('-');
    if (full ? Number(number) !== workspace.page+1 : key !== staffKey) return;
    const anchor = page?.anchors[system];
    if (full && !anchor?.[3]) return;
    const id = key+':'+x;
    if (seen.has(id)) return;
    seen.add(id); // Prefer the selected occurrence of a repeated passage.
    help.hidden = false;
    if (!$('#pinsOn').checked) return;
    const midiAt = step => staffPitch(step, staff.key, step === printed ? alter : undefined);
    let step = rest ? 0 : printed;
    if (!rest && midiAt(step) !== event.pitch) {
      // A pitch set in the dialog may have no spelling in this key.
      const estimate = printed + Math.round((event.pitch-midiAt(printed))*7/12);
      step = [estimate,estimate-1,estimate+1].find(s=>midiAt(s)===event.pitch) ?? estimate;
    }
    const {gap, project} = staffFrame(key);
    function position(s) {
      const [left, top] = project(x/100, rest ? 2 : 4-(s-bottom)/2);
      pin.style.left = left*100+'%';
      pin.style.top = top*100+'%';
    }
    const pin = element(layer, 'button');
    pin.className = 'notePin'+(active ? ' active' : '');
    if (source.points[i][5]) pin.classList.add('added');
    if (rest) { pin.classList.add('restPin'); pin.textContent = '△'; }
    pin.dataset.event = i;
    position(step);
    pin.style.setProperty('--size', full ? 'clamp(9px,1.55cqw,34px)' : 'clamp(10px,1.8cqw,28px)');
    const label = pitch => pitchName(pitch)+(shift ? ' → '+pitchName(pitch+shift) : '');
    pin.title = (event.measure ?? '')+'마디 · '+(rest ? '쉼표' : label(event.pitch));
    pin.setAttribute('aria-label', pin.title+' 편집');
    // After a touch drag, a synthetic click can land on a newly rendered pin.
    // Only accept taps that began here, or keyboard / accessibility activation.
    let drag, moved = false, pressed = false;
    pin.onclick = e => {
      if ((pressed && !moved) || !e.detail) useEvent(i);
      pressed = false;
    };
    pin.onpointerdown = e => {
      if (!e.isPrimary || e.button !== 0) return;
      stopPractice();
      pressed = true;
      moved = false;
      if (rest || tool !== 'select') return;
      pin.setPointerCapture(e.pointerId);
      const pixels = layer.parentElement.getBoundingClientRect().height*gap/2;
      drag = {start:e.clientY, pixels:Math.max(5,pixels), pitch:event.pitch};
    };
    pin.onpointermove = e => {
      if (!drag || !pin.hasPointerCapture(e.pointerId)) return;
      const dy = drag.start-e.clientY;
      if (!moved && Math.abs(dy)<4) return;
      moved = true;
      const dest = step+Math.round(dy/drag.pixels);
      const pitch = dest===step ? event.pitch : midiAt(dest);
      if (pitch<0 || pitch>127) return;
      drag.pitch = pitch;
      position(dest);
      pin.dataset.name = label(pitch);
      pin.classList.add('moving');
    };
    pin.onlostpointercapture = () => {
      drag = null;
      position(step);
      pin.classList.remove('moving');
    };
    pin.onpointerup = e => {
      if (!drag || !pin.hasPointerCapture(e.pointerId)) return;
      const pitch = drag.pitch;
      drag = null;
      if (!moved || pitch === event.pitch) return;
      historyStack.push([i,event,0,source.points[i]]);
      events[i] = {...event, pitch, checked:true};
      selectEventBar(i);
      redraw();
    };
  }
  bar.notes.forEach((_,j)=>add(bar.index+j,true));
  events.forEach((_,i)=>add(i,false));
}
