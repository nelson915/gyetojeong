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
  if (workspace.mode !== 'manual') return;

  const bars = scoreBars();
  const pending = new Set(questions);
  const targets = [];
  const options = bars.map((bar, ordinal) => {
    const missing = bar.notes.some(isMissing);
    const review = bar.notes.some((_, j) => pending.has(bar.index+j));
    if (review) targets.push(ordinal);
    const label = bar.number ? bar.number+'마디' : '선율';
    const status = missing ? ' · 미인식' : review ? ' · 확인 필요' : '';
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
  const info = [state.meter+'박자'];
  if (key) {
    const [page, system] = key.split('-');
    info.push(page+'쪽 '+system+'단');
  }
  info.push('합계 '+beatText(bar.notes.reduce((n, e) => n+Math.round(e.ticks*6), 0))+'박');
  info.push('확인할 마디 '+targets.length+'개');
  $('#measureInfo').textContent = info.join(' · ');

  const list = $('#eventList');
  list.replaceChildren();
  bar.notes.forEach((event, j) => {
    const index = bar.index+j;
    const button = element(list, 'button');
    const midi = event.pitch === null ? null : event.pitch+shift;
    const name = midi === null ? '쉼표' : yul(event.pitch)+' '+pitchName(midi);
    const missing = isMissing(event);
    element(button, 'span', missing ? '? 미인식' : name);
    element(button, 'small', beatText(Math.round(event.ticks*6))+'박');
    button.className = missing ? 'missing' : event.checked ? 'checked' :
                       pending.has(index) ? 'pending' : '';
    if (event.checked) element(button, 'small', '확인 완료');
    else if (!missing && pending.has(index)) element(button, 'small', '확인 필요');
    button.onclick = () => editNote(index);
  });
}
