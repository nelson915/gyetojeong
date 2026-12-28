// One unit is 1/24 of a jeonggan, including compound meters.
const tempo = $('#tempo'), firstBar = $('#fromBar'), lastBar = $('#toBar');
const play = $('#play'), position = $('#position');
const barUnits = (state.meter.endsWith("/8") ? parseInt(state.meter)/3 : parseInt(state.meter)) * 24;
let starts = state.source?.starts;
const pickupUnits = Math.round(state.pickup * 24);
let scoreLength, gridOffset, cells;
let session = null, paused = 0, currentCell;

function setScoreLength(length, offset) {
  scoreLength = length;
  gridOffset = offset;
  cells = main.querySelectorAll('.beat');
  const min = pickupUnits ? 0 : 1;
  const max = starts ? min + starts.length - 2 : Math.max(min, Math.ceil((length - pickupUnits) / barUnits));
  const full = !lastBar.value || !lastBar.max || lastBar.value === lastBar.max;
  for (const field of [firstBar, lastBar]) {
    field.min = min;
    field.max = max;
    field.value = field.value === '' ? min : Math.min(max, field.valueAsNumber);
  }
  if (full) lastBar.value = max;
}

function continuesTie(index) {
  const event = events[index], prev = events[index-1];
  return !!event.tie && event.tie === prev?.tie && event.pitch !== null && event.pitch === prev.pitch;
}

function selection() {
  for (const field of [tempo, firstBar, lastBar]) {
    if (!field.reportValidity()) return;
  }
  if (+firstBar.value > +lastBar.value) {
    position.textContent = '마디 순서를 확인하세요';
    return;
  }
  const start = starts ? starts[+firstBar.value - +firstBar.min] :
    Math.max(0, pickupUnits + (+firstBar.value - 1) * barUnits);
  const end = starts ? starts[+lastBar.value - +lastBar.min + 1] :
    Math.min(scoreLength, pickupUnits + +lastBar.value * barUnits);
  const notes = [];
  let tick = 0;
  for (const [index,event] of events.entries()) {
    const next = tick + Math.round(event.ticks * 6);
    if (event.pitch !== null && next > start && tick < end) {
      const key = event.pitch + shift;
      if (key < 0 || key > 127) {
        position.textContent = 'MIDI 음역 초과 · 이조를 확인하세요';
        return;
      }
      // Starting a range inside a tie still needs its own note-on.
      const stop = Math.min(next,end)-start;
      if (tick > start && continuesTie(index)) notes.at(-1).end = stop;
      else notes.push({key, at:Math.max(0, tick-start), end:stop});
    }
    tick = next;
    if (tick >= end) break;
  }
  if (end > start) return {start, length:end-start, notes, seconds:60 / +tempo.value / 24};
}

const port = $('#port');
let access;
port.onchange = () => stopPractice();
$('#connectMidi').onclick = async () => {
  stopPractice();
  if (!navigator.requestMIDIAccess) {
    position.textContent = 'MIDI 연결 미지원 · 파일로 저장하세요';
    return;
  }
  $('#connectMidi').disabled = true;
  try {
    access ??= await navigator.requestMIDIAccess();
    access.onstatechange = () => {
      if (session?.output?.state === 'disconnected') {
        stopPractice();
        port.value = '';
        position.textContent = 'MIDI 연결 끊김';
      }
    };
    const outputs = [...access.outputs.values()].filter(o => o.state === 'connected');
    port.replaceChildren(new Option('기본 소리',''), ...outputs.map(o => new Option(o.name,o.id)));
    port.hidden = !outputs.length;
    position.textContent = outputs.length ? '출력을 선택하세요' : 'MIDI 출력 없음';
  } catch {
    position.textContent = 'MIDI 권한을 확인하세요';
  } finally {
    $('#connectMidi').disabled = false;
  }
};

function stopPractice(keep = false) {
  if (session) {
    clearInterval(session.timer);
    for (const tone of session.tones) tone.stop();
    if (session.output?.state === 'connected') {
      session.output.clear();
      for (const key of session.keys) session.output.send([128,key,0]);
    }
    session = null;
  }
  play.textContent = keep ? '이어 재생' : '재생';
  if (!keep) {
    paused = 0;
    currentCell?.classList.remove('current');
    currentCell = null;
    position.textContent = (pickupUnits ? '0–' : '1–')+lastBar.max+'마디';
  }
}
$('#stop').onclick = () => stopPractice();
for (const field of [firstBar,lastBar,tempo]) field.oninput = () => stopPractice();
window.addEventListener('pagehide', () => stopPractice());

function highlight(unit) {
  const cell = cells[Math.floor((gridOffset + unit) / 24)];
  if (!cell || cell === currentCell) return;
  currentCell?.classList.remove('current');
  currentCell = cell;
  cell.classList.add('current');
  const index = starts ? starts.findIndex(t => t > unit)-1 : 0;
  const bar = starts ? index + +firstBar.min : Math.floor((unit - pickupUnits) / barUnits) + 1;
  const beat = Math.floor((starts ? unit-starts[index] : (gridOffset + unit) % barUnits) / 24) + 1;
  position.textContent = bar+'마디 '+beat+'박';
  const box = cell.getBoundingClientRect();
  if (box.top < $('nav').offsetHeight || box.bottom > innerHeight ||
      box.left < 0 || box.right > innerWidth) cell.scrollIntoView({block:'center',inline:'center'});
}

function scheduleTone(run, key, start, end) {
  if (run.output) {
    const base = run.midiEpoch;
    run.keys.add(key);
    run.output.send([144,key,88],base + start*1000);
    run.output.send([128,key,0],base + end*1000);
    return;
  }
  const tone = audio.createOscillator(), volume = audio.createGain();
  tone.frequency.value = 440 * 2**((key-69)/12);
  const edge = Math.min(.025, (end-start)/3);
  volume.gain.setValueAtTime(0,start);
  volume.gain.linearRampToValueAtTime(.14,start+edge);
  volume.gain.setValueAtTime(.14,end-edge);
  volume.gain.linearRampToValueAtTime(0,end);
  tone.connect(volume).connect(audio.destination);
  run.tones.add(tone);
  tone.onended = () => run.tones.delete(tone);
  tone.start(start);
  tone.stop(end);
}

// Schedule ahead on the audio clock so UI updates do not determine note timing.
function advance(run) {
  const now = audio.currentTime;
  const duration = run.seconds * run.length;
  while (now >= run.origin + duration) {
    if (!$('#loop').checked) return stopPractice();
    run.origin += duration;
    run.index = run.ahead;
    run.ahead = 0;
  }
  highlight(run.start + Math.max(0,(now-run.origin)/run.seconds));
  while (run.index < run.notes.length) {
    const note = run.notes[run.index];
    const start = run.origin + note.at * run.seconds;
    if (start > now + .12) break;
    const end = run.origin + note.end * run.seconds;
    if (end > now) scheduleTone(run, note.key, Math.max(start,now,run.resumeAt), end);
    run.index++;
  }
  // Queue the next downbeat before the timer crosses the loop boundary.
  if ($('#loop').checked && now + .12 >= run.origin + duration) {
    while (run.ahead < run.notes.length) {
      const note = run.notes[run.ahead];
      const start = run.origin + duration + note.at * run.seconds;
      if (start > now + .12) break;
      scheduleTone(run,note.key,start,run.origin + duration + note.end * run.seconds);
      run.ahead++;
    }
  }
}

play.onclick = async () => {
  if (session) {
    paused = Math.max(0,(audio.currentTime-session.origin)/session.seconds) % session.length;
    return stopPractice(true);
  }
  const run = selection();
  if (!run) return;
  play.disabled = true;
  try {
    audio ??= new AudioContext();
    run.tones = new Set();
    run.keys = new Set();
    run.ahead = 0;
    if (port.value) {
      run.output = access.outputs.get(port.value);
      if (run.output?.state !== 'connected') {
        position.textContent = 'MIDI를 다시 연결하세요';
        return;
      }
    }
    session = run;
    run.origin = audio.currentTime - paused * run.seconds;
    await audio.resume();
    if (run.output) await run.output.open();
    if (session !== run) return;
    run.midiEpoch = performance.now() - audio.currentTime * 1000;
    run.resumeAt = audio.currentTime + .03;
    run.origin = run.resumeAt - paused * run.seconds;
    run.index = run.notes.findIndex(n => n.end > paused);
    if (run.index < 0) run.index = run.notes.length;
    play.textContent = '일시정지';
    run.timer = setInterval(() => {
      try { advance(run); }
      catch {
        stopPractice();
        position.textContent = '재생 출력 확인 필요';
      }
    }, 25);
    advance(run);
  } catch {
    stopPractice();
    position.textContent = '오디오 설정을 확인하세요';
  } finally {
    play.disabled = false;
  }
};

function midiFile(run) {
  // SMF format 0, 480 ticks per quarter. No program change: use the loaded instrument.
  const [num,den] = state.meter.split('/').map(Number);
  const scale = den === 8 ? 30 : 20;
  const micros = Math.round(run.seconds * 480000000 / scale);
  const track = [0,255,81,3,micros>>16,micros>>8,micros,
                 0,255,88,4,num,Math.log2(den),den===8 ? 36 : 24,8];
  let previous = 0;
  function delta(unit) {
    let value = (unit-previous)*scale;
    const bytes = [value & 127];
    while (value >= 128) {
      value = Math.floor(value/128);
      bytes.unshift(128 | (value & 127));
    }
    track.push(...bytes);
    previous = unit;
  }
  for (const note of run.notes) {
    delta(note.at);
    track.push(144,note.key,88);
    delta(note.end);
    track.push(128,note.key,0);
  }
  delta(run.length);
  track.push(255,47,0);
  const size = track.length;
  return new Uint8Array([77,84,104,100,0,0,0,6,0,0,0,1,1,224,
    77,84,114,107,size>>>24,size>>>16,size>>>8,size,...track]);
}

$('#midi').onclick = () => {
  const run = selection();
  if (!run) return;
  const link = document.createElement('a');
  link.download = $('h1').textContent+'_'+flute.value+'대금.mid';
  link.href = URL.createObjectURL(new Blob([midiFile(run)], {type:'audio/midi'}));
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
};
