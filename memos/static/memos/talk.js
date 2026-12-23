/* 말로 이야기하기
   아이디어를 말할 때(idea)는 비서에게 묻거나 "정리해 줘"라고 할 때까지 기다리고,
   짧게 주고받을 때(reply)는 2초쯤 조용하면 답이 끝난 것으로 본다. */
const RATE = 16000;
const PAUSE = 800;         // 이만큼 조용하면 말 한 조각이 끝난 것 (ms)
const ANSWER_END = 1800;   // 답할 때, 이만큼 조용하면 보낸다
const ASKED = 1800;        // 비서에게 묻는 말로 들리면, 말을 잇는지 이만큼 더 보고 대답한다
const FORGOTTEN = 300000;  // 생각을 말할 때도, 5분 동안 조용하면 켜 둔 것을 잊은 것으로 본다
const NO_ANSWER = 12000;   // 답할 때, 이만큼 아무 말이 없으면 끝낸다
const patience = () => (memo?.move === '넓히기' ? 3 : 1);   // 같이 생각하는 중이면 세 배 기다린다. 뜸 들일 시간이 필요하다

let state = 'idle';        // idle | idea | paused | thinking | speaking | reply | done
let idea = store.get('talk', '');   // 지금까지 말한 생각. 조각이 올 때마다 이 기기에 적어 둔다
let asked = 0;             // 마지막 말이 비서에게 묻는 말이었으면, 그것을 안 때
let answer = '';
let memo = null;
let audio = null;          // AudioContext
let playing = null;

let typed = false;         // 글로 쓰는 중이면 비서도 소리 내지 않고 글로만 답한다
let note = '';             // 멈췄거나 끝났을 때 보여 줄 말

// ---------- 화면: 가운데는 마이크, 양옆은 그때 할 수 있는 일 ----------
function dock() {          // [왼쪽, 가운데, 오른쪽] = [아이콘, 이름, 할 일, 다음에 할 일이면 true]
  const unsent = answer.trim() || isWriting();      // 아직 보내지 않은 답이 있으면 확정 대신 보내기
  const confirm = memo && memo.status !== 'done' && (unsent ? ['send', '보내기', sendAnswer, true] : ['check', '확정', finish]);
  const fresh = ['plus', '새 생각', restart];
  const write = ['keyboard', '글로 쓰기', () => pause('', true)];
  return {
    idle: [idea ? ['trash', '지우기', discard] : write, ['mic', idea ? '이어 말하기' : '말하기', listen], idea && ['send', '보내기', organize, true]],
    idea: [write, ['mic', '멈추기', () => pause('멈췄어요. 글을 눌러 고칠 수 있어요')], (idea || isWriting()) && ['send', '보내기', organize, !isWriting()]],
    paused: memo
      ? [fresh, ['mic', '말하기', listen], confirm]
      : [idea.trim() && ['trash', '지우기', discard], ['mic', idea.trim() ? '이어 말하기' : '말하기', listen], idea.trim() && ['send', '보내기', organize, true]],
    thinking: [null, ['', '', () => {}], null],
    speaking: [null, ['', '끊고 말하기', () => { skip = true; playing?.stop(); }], null],
    reply: [write, ['mic', '멈추기', () => pause()], confirm],
    done: [memo?.status === 'done' && ['undo', '되돌리기', undo], ['mic', '새 생각', async () => { restart(); await listen(); }], ['list', '메모 보기', () => { location.href = $('header a').href; }]],
  }[state];
}
function drawDock() {
  const [left, main, right] = dock();
  for (const [node, item] of [[$('#left'), left], [$('#right'), right]]) {
    node.style.visibility = item ? 'visible' : 'hidden';
    node.classList.toggle('next', Boolean(item?.[3]));
    if (item) { node.replaceChildren(icon(item[0]), item[1]); node.onclick = () => { notify(); item[2](); }; }
  }
  $('#face').replaceChildren(...(main[0] ? [icon(main[0])] : []));
  $('#label').textContent = main[1];
  $('#main').ariaLabel = main[1] || '기다리는 중';
  $('#main').disabled = state === 'thinking';
  $('#main').dataset.look = { idea: 'listen', reply: 'listen', speaking: 'speak', thinking: 'think' }[state] ?? 'off';
  $('#main').onclick = () => { notify(); main[2](); };
}
function go(next, message = '') {
  state = next;
  work = note = message;
  since = listenFrom = performance.now();
  if (next !== 'reply' && answerBubble) {          // 다 받아 적은 말풍선에서 점을 뗀다
    answerBubble.classList.remove('writing');
    if (!answer) { answerBubble.remove(); answerBubble = null; }
  }
  thinkingBubble(next === 'thinking' && memo);
  drawEditor();
  drawDock();
}
function showIdea() {
  const writing = isWriting() && !memo;
  $('#idea').hidden = Boolean(memo) || state === 'paused';
  $('#idea').textContent = idea || (writing ? '' : '떠오른 생각을 말해 보세요. 뜸을 들여도 끊지 않아요. 막히면 “같이 생각해 줘”라고 해도 돼요.');
  $('#idea').className = `${idea || writing ? '' : 'empty'} ${writing ? 'writing' : ''}`;
}
function drawEditor() {    // 멈추면 받아 적은 글을 그 자리에서 고칠 수 있다
  const box = $('#edit');
  box.hidden = state !== 'paused';
  box.className = memo ? 'me' : '';
  box.placeholder = memo ? '글로 답하기' : '떠오른 생각을 적으세요';
  box.ariaLabel = box.placeholder;
  box.value = memo ? answer : idea;
  if (memo && !box.hidden) { answerBubble?.remove(); answerBubble = null; if ($('#talk').lastChild !== box) $('#talk').append(box); }
  fit(box);
  showIdea();
}
$('#edit').oninput = ({ target }) => {
  if (!(memo ? answer : idea).trim()) typed = true;   // 빈 칸에 쓰기 시작하면 글로 하는 대화. 받아 적은 말을 고치는 것은 아니다
  if (memo) answer = target.value; else { idea = target.value; store.set('talk', idea); }
  fit(target); drawDock();
};

const toBottom = () => scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
function bubble(who, words) {
  const p = el('p', { className: who, textContent: words });
  $('#talk').append(p);
  toBottom();
  return p;
}
function thinkingBubble(show) {      // 비서가 답할 자리에 점을 보여 준다
  $('#dots')?.remove();
  if (show) bubble('ai writing', '').id = 'dots';
}

// ---------- 지금 하는 일: 한마디와 물결 ----------
let wasWriting = false;
let work = '', since = 0, loudness = 0, meter = null;   // meter: 비서 목소리의 크기를 잰다
const bars = Array.from({ length: 9 }, () => $('#wave').appendChild(document.createElement('b')));
const levels = bars.map(() => 0);
bars.forEach((bar, i) => { bar.style.animationDelay = `${i * 110 - 1500}ms`; });   // 생각할 때는 왼쪽에서 오른쪽으로 흐른다
const isTalking = () => Boolean(piece && voiced > 9);
const isWriting = () => isTalking() || hearing || queue.length > 0;   // 곧 글자가 나타날 말이 있음

function doing() {
  if (state === 'idea' && asked > listenFrom && !isWriting()) return '곧 대답할게요. 더 말해도 돼요';
  if (state === 'idea') return idea || isWriting() ? '듣고 있어요. 다 말했으면 물어보거나 보내기' : '말씀하세요';
  if (state === 'reply') return answer && !isTalking() ? '곧 보낼게요' : isWriting() ? '듣고 있어요' : patience() > 1 ? '천천히 생각해도 돼요. 없으면 “됐어”' : '대답을 듣고 있어요. 없으면 “됐어”';
  if (state === 'speaking') return '비서가 말하고 있어요';
  if (state === 'idle') return note || (idea ? '하던 말이 남아 있어요' : '');
  return note;
}
setInterval(() => {
  const now = performance.now();
  const words = doing();
  if ($('#doing').textContent !== words) $('#doing').textContent = words;
  const seconds = Math.floor((now - since) / 1000);
  $('#seconds').textContent = state === 'thinking' && seconds >= 3 ? ` ${seconds}초` : '';

  if (wasWriting !== isWriting()) { wasWriting = isWriting(); drawDock(); }

  // 말한 것이 글자로 바뀌는 동안, 글자가 나타날 자리에 점을 보여 준다
  if (state === 'reply') {
    if (isWriting() && !answerBubble) answerBubble = bubble('me', '');
    if (!isWriting() && answerBubble && !answer) { answerBubble.remove(); answerBubble = null; }
    answerBubble?.classList.toggle('writing', isWriting());
  } else if (!memo && $('#idea').classList.contains('writing') !== isWriting()) showIdea();

  const left = state === 'reply' && lastWords > listenFrom && !isTalking() ? (now - lastWords) / ANSWER_END : 0;   // 다 차면 보낸다
  $('#sending').style.transform = `scaleX(${Math.min(left, 1)})`;
  if (!['idea', 'reply', 'speaking'].includes(state)) return;
  if (state === 'speaking' && meter) {
    const sample = new Float32Array(512);
    meter.getFloatTimeDomainData?.(sample);
    loudness = Math.sqrt(sample.reduce((sum, x) => sum + x * x, 0) / 512);
  }
  levels.push(loudness); levels.shift();
  loudness *= 0.6;
  bars.forEach((bar, i) => { bar.style.transform = `scaleY(${Math.max(0.12, Math.min(1, Math.sqrt(levels[i]) * 2.2))})`; });
}, 60);

function chime() {         // 화면을 보지 않아도 "이제 말해도 된다"를 알 수 있게 짧게 울린다
  const tone = audio.createOscillator(), gain = audio.createGain(), t = audio.currentTime;
  tone.frequency.setValueAtTime(660, t); tone.frequency.setValueAtTime(880, t + 0.08);
  gain.gain.setValueAtTime(0.06, t); gain.gain.exponentialRampToValueAtTime(0.001, t + 0.2);
  tone.connect(gain).connect(audio.destination);
  tone.start(t); tone.stop(t + 0.2);
}
const join = (a, b) => [a, b].filter(Boolean).join(' ');

// ---------- 마이크: 목소리가 난 부분만 조각으로 잘라 낸다 ----------
let listenFrom = 0, lastVoice = 0, lastWords = 0, floor = 0.003;   // lastWords: 잡음 말고 진짜 말이 끝난 때
let before = [], piece = null, voiced = 0, streak = 0;

async function wakeMic() {     // 멈췄다가 보낼 때, 비서가 말한 뒤 이어서 말할 수 있게 다시 켠다
  if (!typed && !openMic.stream?.active) await openMic().catch(() => { typed = true; });
}
async function openMic() {
  audio ??= new (window.AudioContext ?? window.webkitAudioContext)();
  audio.resume();          // 버튼을 누른 순간에 켜야 나중에 소리를 낼 수 있다
  if (openMic.stream?.active) return;
  openMic.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  await Promise.race([audio.resume(), new Promise((r) => setTimeout(r, 1000))]);
  if (audio.state !== 'running') { closeMic(); throw Object.assign(new Error(), { name: 'NeedTap' }); }   // 화면을 누르기 전에는 소리를 못 켜는 브라우저
  if (!openMic.ready) { await audio.audioWorklet.addModule(document.body.dataset.mic); openMic.ready = true; }
  const node = new AudioWorkletNode(audio, 'mic', { numberOfOutputs: 0 });
  const source = audio.createMediaStreamSource(openMic.stream);
  source.connect(node);
  node.port.onmessage = ({ data }) => onSound(data);
  // 끌 때 연결까지 끊는다. 남겨 두면 다시 켰을 때 예전 마이크의 빈 소리가 섞여 말을 알아듣지 못한다
  openMic.cut = () => { node.port.onmessage = null; node.port.postMessage('stop'); source.disconnect(); };
  navigator.wakeLock?.request('screen').then((lock) => { openMic.lock = lock; }, () => {});   // 생각하는 동안 화면이 꺼지지 않게
}
function closeMic() {
  openMic.stream?.getTracks().forEach((t) => t.stop());
  openMic.stream = null;
  openMic.cut?.(); openMic.cut = null;
  openMic.lock?.release();
  resetPiece();
  levels.fill(0); loudness = 0;
}
const settled = async () => { while (hearing || queue.length) await new Promise((r) => setTimeout(r, 50)); };
function resetPiece() { before = []; piece = null; voiced = streak = 0; }

function onSound(block) {
  const listening = state === 'idea' || state === 'reply';
  if (!listening) { if (piece) resetPiece(); return; }
  const now = performance.now();
  if (now - listenFrom < 250) return;       // 방금 낸 소리의 울림은 듣지 않는다
  const loud = Math.sqrt(block.reduce((sum, x) => sum + x * x, 0) / block.length);
  floor = Math.min(0.02, loud < floor ? floor * 0.9 + loud * 0.1 : floor * 1.003);
  const isVoice = loud > (piece ? Math.max(0.006, floor * 2.2) : Math.max(0.009, floor * 3.5));
  loudness = Math.max(loudness, loud);

  if (isVoice) lastVoice = now;
  if (!piece) {
    before.push(block); if (before.length > 18) before.shift();   // 첫소리가 잘리지 않게 0.4초 앞부터
    streak = isVoice ? streak + 1 : 0;
    if (streak >= 4) { piece = before; before = []; voiced = streak; }
    return;
  }
  piece.push(block);
  if (isVoice) voiced++;
  const length = piece.length * block.length / audio.sampleRate * 1000;
  const quiet = now - lastVoice;
  if (quiet > (length > 15000 ? 300 : PAUSE) || length > 28000) {
    const sound = piece; const enough = voiced > 9;
    resetPiece();
    if (enough) { lastWords = now - quiet; send(sound); }
  }
}

function toPcm(blocks) {
  const ratio = audio.sampleRate / RATE;
  const all = new Float32Array(blocks.length * 1024);
  blocks.forEach((b, i) => all.set(b, i * 1024));
  const pcm = new Int16Array(Math.floor(all.length / ratio));
  for (let i = 0; i < pcm.length; i++) {
    const from = Math.floor(i * ratio), to = Math.max(from + 1, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = from; j < to; j++) sum += all[j];
    pcm[i] = Math.max(-1, Math.min(1, sum / (to - from))) * 32767;
  }
  return pcm;
}

// ---------- 받아쓰기: 말한 순서대로 하나씩 ----------
const queue = [];
let hearing = false;
async function post(url, body, type) {
  const response = await request(url, { method: 'POST', body, headers: { 'Content-Type': type, 'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value } });
  if (response.status === 401) location.href = '/login/';
  if (!response.ok) throw Object.assign(new Error((await response.json().catch(() => ({}))).error ?? `서버 오류 (${response.status})`), { status: response.status });
  return response;
}
async function send(blocks) {
  queue.push(toPcm(blocks));
  if (hearing) return;
  hearing = true;
  while (queue.length) {
    try {
      const heard = await (await post('/api/speech/hear/', queue[0], 'application/octet-stream')).json();
      queue.shift(); notify();
      take(heard);
    } catch (e) {
      if (e.status === 400) { queue.shift(); continue; }
      notify(`받아 적지 못해 다시 보내고 있어요. (${e.message})`);
      await new Promise((r) => setTimeout(r, 2000));
    }
  }
  hearing = false;
}
function take({ text, rest, command }) {
  if (memo) {
    if (command === 'stop' && !answer && !rest && state === 'reply') { finish(); return; }
    answer = join(answer, text);
    if (state === 'paused') drawEditor(); else showAnswer();
    return;
  }
  idea = join(idea, command === 'finish' ? rest : text);
  if (text) asked = 0;
  store.set('talk', idea);
  if (state === 'paused') drawEditor(); else { showIdea(); toBottom(); }   // 길게 말해도 방금 한 말이 보이게. 멈춘 뒤 도착한 글도 바로 고치는 칸에 넣는다
  drawDock();
  if (state !== 'idea') return;
  if (command === 'finish') organize(); else if (text) judge();
}
async function judge() {           // 뜸 들이는 것인지 비서에게 물은 것인지는 말뜻을 봐야 안다
  const upto = idea;
  try {
    const { yours } = await api('POST', '/api/speech/turn/', { text: upto });
    if (yours && state === 'idea' && idea === upto) asked = performance.now();
  } catch { /* 가리지 못하면 하던 대로 "정리해 줘"를 기다린다 */ }
}
let answerBubble = null;
function showAnswer() {
  if (!answer || state === 'paused') return;
  answerBubble ??= bubble('me', '');
  answerBubble.textContent = answer;
  toBottom();
  drawDock();
}

setInterval(() => {      // 답할 때만: 조용해지면 보내고, 아무 말이 없으면 끝낸다
  if (state === 'idea' && !isWriting() && performance.now() - Math.max(listenFrom, lastWords) > FORGOTTEN) pause('5분 동안 조용해서 마이크를 껐어요. 여기까지 적어 뒀어요');
  if (state === 'idea' && asked > listenFrom && !isWriting() && performance.now() - asked > ASKED) { organize(); return; }
  if (state !== 'reply' || hearing || (piece && voiced > 9)) return;   // 짧은 잡음 때문에 기다리지 않는다
  const now = performance.now();
  if (answer && lastWords > listenFrom && now - lastWords > ANSWER_END * (patience() > 1 ? 1.7 : 1)) sendAnswer();
  else if (now - Math.max(listenFrom, lastWords) > NO_ANSWER * patience()) pause('대답이 없어 마이크를 껐어요. 저장돼 있어요');
}, 100);

// ---------- 정리하고 이야기하기 ----------
async function organize() {
  asked = 0;
  if (isTalking()) send(piece);             // 버튼을 눌렀을 때 하던 말까지 챙긴다
  resetPiece();
  go('thinking', '마지막 말을 받아 적는 중');
  await wakeMic();
  await settled();
  if (memo) return;
  if (!idea.trim()) { pause('아직 받아 적은 말이 없어요'); return; }
  go('thinking', '정리하고 지난 기록을 찾는 중'); notify();
  const item = { client_id: newId(), raw: idea };
  store.set('outbox', [...store.get('outbox', []), item]);   // 보내지 못해도 메모 화면이 다시 보낸다
  store.set('talk', '');
  try {
    memo = await api('POST', '/api/memos/', item);
    store.set('outbox', store.get('outbox', []).filter((o) => o.client_id !== item.client_id));
    memo = await api('POST', `/api/memos/${memo.id}/organize/`);
  } catch (e) {
    const saved = memo ? '말한 그대로 저장했어요. 정리는 메모 보기에서 다시 할 수 있어요' : '이 기기에 적어 뒀어요. 연결되면 메모 보기에서 다시 보내요';
    memo = null;
    end(saved);
    notify(e.message);
    return;
  }
  showMemo();
  await say(memo.say);
}

function showMemo() {
  const [first, ...others] = linksOf(memo);
  const card = el('article', { id: 'memo' }, memo.status === 'done' && el('p', { className: 'stamp' }, icon('check'), '확정한 생각'), el('h2', { textContent: memo.title }), el('p', { textContent: memo.gist }),
    memo.reason && el('p', { className: 'sub', textContent: `이유: ${memo.reason}` }), first && linkBox(first),
    more(memo, others, others.length ? `지난 기록 ${others.length}개 더 보기` : '말한 그대로', false));
  const old = $('#memo');
  if (old) old.replaceWith(card); else $('#talk').append(card);
}

let skip = false;
async function voice(sentence) {
  const response = await post('/api/speech/say/', JSON.stringify({ text: sentence }), 'application/json');
  return audio.decodeAudioData(await response.arrayBuffer());
}
async function say(words) {
  thinkingBubble(false);
  bubble('ai', words);
  answer = ''; answerBubble = null;
  if (typed) { if (memo.status === 'done') finished(); else pause(); return; }
  // 첫 문장부터 바로 들려주고, 뒤 문장은 그동안 만든다
  go('thinking', '목소리를 만드는 중'); thinkingBubble(false);
  const parts = words.match(/[^.!?]+[.!?]*/g).map((x) => x.trim()).filter(Boolean).map(voice);
  parts.forEach((x) => x.catch(() => {}));
  try {
    skip = false;
    for (const part of parts) {
      const buffer = await part;
      if (skip) break;
      if (state !== 'speaking') { await audio.resume(); go('speaking'); }
      playing = Object.assign(audio.createBufferSource(), { buffer });
      meter ??= audio.createAnalyser();
      playing.connect(meter).connect(audio.destination);
      await new Promise((resolve) => { playing.onended = resolve; playing.start(); });
      if (skip) break;
    }
  } catch (e) { notify(`소리로 읽지 못했어요. 글로 봐 주세요. (${e.message})`); }
  playing = null;
  if (memo.status === 'done') { finished(); return; }     // 비서가 끝내 달라는 말로 알아들었다
  if (!openMic.stream?.active) { pause('마이크가 꺼졌어요. 여기까지는 저장돼 있어요'); return; }
  chime();
  go('reply');
}

async function sendAnswer() {
  const wasPaused = state === 'paused';
  if (isTalking()) send(piece);             // 하던 말과 아직 받아 적지 못한 말까지 챙긴다
  resetPiece();
  go('thinking', '마지막 말을 받아 적는 중');   // 먼저 상태를 바꿔 두 번 보내지 않게 한다
  if (wasPaused) await wakeMic();
  await settled();
  const text = answer.trim();
  if (!text) { pause('들린 말이 없어요. 다시 말하거나 글로 적어 주세요'); return; }
  showAnswer();
  go('thinking', '고쳐 적는 중');
  try {
    memo = await api('POST', `/api/memos/${memo.id}/reply/`, { text });
    showMemo();
    await say(memo.say);
  } catch (e) {
    pause('답을 보내지 못했어요. 다시 보낼 수 있어요');   // 답은 입력 칸에 남는다
    notify(e.message);
  }
}

async function finish() {          // "됐어": 이대로 확정한다
  go('thinking', '확정하는 중');
  try { memo = await api('PATCH', `/api/memos/${memo.id}/`, { status: 'done' }); finished(); tell('네, 확정했어요.'); }
  catch (e) { pause('메모는 저장돼 있어요'); notify(e.message); }
}
function end(message) { closeMic(); go('done', message); }

// 확정한 뒤: 대화는 접고, 남는 것(정리본)만 보여 준다
function finished() {
  answer = ''; answerBubble = null;
  end('확정했어요. ‘메모 보기’에 남아 있어요');
  showMemo();
  document.querySelectorAll('#talk > .ai, #talk > .me:not(#edit)').forEach((p) => p.remove());
  if (memo.talk.some((t) => t.who === '나')) {
    $('#talk').append(el('details', { id: 'said' }, el('summary', { textContent: `주고받은 말 ${memo.talk.length}개` }),
      ...memo.talk.map((t) => el('p', { className: t.who === '나' ? 'me' : 'ai', textContent: t.text }))));
  }
  scrollTo({ top: 0 });
}
function showTalk() {
  $('#said')?.remove();
  document.querySelectorAll('#talk > .ai, #talk > .me:not(#edit)').forEach((p) => p.remove());
  for (const t of memo.talk) bubble(t.who === '나' ? 'me' : 'ai', t.text);
}
async function tell(words) {       // 화면을 보지 않아도 끝난 것을 알 수 있게 소리로도 말한다
  if (typed || !audio) return;
  try {
    const buffer = await voice(words);
    if (state !== 'done') return;
    playing = Object.assign(audio.createBufferSource(), { buffer });
    playing.connect(audio.destination);
    playing.start();
  } catch { /* 글로 보여 주었으니 괜찮다 */ }
}

// ---------- 말하기, 멈추기, 새로 시작하기 ----------
async function listen() {
  typed = false;
  playing?.stop(); playing = null;
  try { await openMic(); }
  catch (e) {
    if (e.name === 'NeedTap') { go(memo ? 'paused' : 'idle', '마이크를 누르면 바로 들어요'); return; }
    pause('글로 적을 수 있어요', true);
    notify(e.name === 'NotAllowedError' ? '마이크가 막혀 있어요. 브라우저 설정에서 허용해 주세요.' : `마이크를 켜지 못했어요. (${e.message})`);
    return;
  }
  if (memo) bringBack();
  chime();
  go(memo ? 'reply' : 'idea');
}
function bringBack() { if (answer) { answerBubble = bubble('me', answer); } }   // 쓰다 만 답은 말풍선으로 되돌린다
async function pause(message = '', focus = false) {
  if (isTalking()) send(piece);        // 하던 말까지 받아 적는다
  closeMic();
  typed ||= focus;
  go('paused', message);
  if (focus) $('#edit').focus();
  await settled();
  if (state === 'paused') drawEditor();
}
function restart() {
  memo = null; idea = answer = ''; answerBubble = null; typed = false;
  store.set('talk', '');
  history.replaceState(null, '', location.pathname);
  $('#talk').replaceChildren($('#idea'), $('#edit'));
  go('idle');
}
function discard() { if (confirm('지금까지 말한 것을 지울까요? 되돌릴 수 없어요.')) { closeMic(); restart(); } }
async function undo() {            // "됐어"를 잘못 알아들었을 때도 되돌릴 수 있게
  try { memo = await api('PATCH', `/api/memos/${memo.id}/`, { status: 'ready' }); playing?.stop(); playing = null; showMemo(); showTalk(); go('paused', '확정을 되돌렸어요. 이어서 이야기할 수 있어요'); toBottom(); }
  catch (e) { notify(e.message); }
}
let leaving = false;
$('header a').onclick = async (e) => {      // 말하다가 메모 보기를 눌러도 하던 말을 챙긴 뒤에 간다
  const unsent = memo && memo.status !== 'done' && answer.trim() && state !== 'thinking';
  if (leaving || !(isWriting() || unsent)) return;
  e.preventDefault();
  leaving = true;                           // 한 번 더 누르면 기다리지 않고 간다
  if (isTalking()) send(piece);
  go('thinking', '하던 말을 저장하는 중');
  closeMic();
  await settled();
  try { if (memo && answer.trim()) await api('POST', `/api/memos/${memo.id}/reply/`, { text: answer.trim() }); location.href = $('header a').href; }
  catch (error) { leaving = false; pause('답을 보내지 못했어요. 다시 보낼 수 있어요'); notify(error.message); }
};
document.addEventListener('visibilitychange', () => {
  if (state === 'reply' && answer) { sendAnswer(); return; }   // 다른 앱으로 넘어가도 하던 답은 보낸다
  if (!document.hidden && ['idea', 'reply'].includes(state) && !openMic.stream?.active) pause('마이크가 꺼졌어요. 여기까지 적어 뒀어요');
});

// ---------- 시작: 메모 화면에서 "이야기하기"로 왔으면 그 메모부터 이어 간다 ----------
stayAboveKeyboard($('#panel'));
const query = new URLSearchParams(location.search), from = query.get('memo');
history.replaceState(null, '', from ? `?memo=${from}` : location.pathname);   // 새로고침했을 때 마이크가 저절로 켜지지 않게
(async () => {
  if (from) {
    try { memo = await api('GET', `/api/memos/${from}/`); } catch (e) { go('idle'); notify(e.message); return; }
    if (memo.status === 'done') { finished(); return; }
    showMemo();
    showTalk();
    go('paused', '이어서 이야기할 수 있어요');
    toBottom();
  } else go('idle');
  if (query.has('go')) await listen();      // 메모 화면에서 이미 마이크를 눌렀으니 바로 듣는다
})();
