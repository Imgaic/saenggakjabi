const text = $('#text');
let memos = [];
let editing = null;     // 고치는 중인 메모의 id
const opened = new Set();   // 펼쳐 둔 메모
const busy = new Set(); // 서버의 답을 기다리는 메모

function put(memo) {
  const at = memos.findIndex((m) => m.id === memo.id);
  if (at < 0) memos.unshift(memo); else memos[at] = memo;
}

// 메모 하나에 대한 요청을 보내고 결과로 화면을 바꾼다
async function run(id, work) {
  busy.add(id); notify(); render();
  try { await work(); }
  catch (e) { notify(e.message); }
  finally { busy.delete(id); render(); }
}
const organize = (id) => run(id, async () => put(await api('POST', `/api/memos/${id}/organize/`)));
const reopen = (id) => run(id, async () => put(await api('PATCH', `/api/memos/${id}/`, { status: 'ready' })));
const settle = (id) => run(id, async () => {
  put(await api('PATCH', `/api/memos/${id}/`, { status: 'done' }));
  opened.delete(id);
  notify('확정했어요.', ['되돌리기', () => reopen(id)]);
});
const talk = (query) => { location.href = `${$('#save').dataset.talk}?${query}`; };   // go=1: 가자마자 듣기 시작

// ---------- 잡기: 보내기 전에 브라우저에 먼저 적어 둔다 ----------
async function capture(raw) {
  store.set('outbox', [...store.get('outbox', []), { client_id: newId(), raw }]);
  await flush();
}

let flushing = false;
async function flush() {
  if (flushing) return;
  flushing = true;
  try {
    for (let item; (item = store.get('outbox', [])[0]);) {
      const memo = await api('POST', '/api/memos/', item);
      store.set('outbox', store.get('outbox', []).filter((o) => o.client_id !== item.client_id));
      put(memo); render();
      if (memo.status === 'captured') organize(memo.id);
    }
  } catch (e) {
    notify(`아직 서버에 보내지 못했어요. 이 기기에 적어 두었고, 연결되면 다시 보내요. (${e.message})`);
  } finally { flushing = false; render(); }
}

// ---------- 입력 칸: 비어 있으면 마이크, 글이 있으면 보내기 ----------
function onType() {
  store.set('draft', text.value);
  const typed = Boolean(text.value.trim());
  $('#save').replaceChildren(icon(typed ? 'send' : 'mic'));
  $('#save').ariaLabel = typed ? '보내기' : '말하기';
  fit(text);
}
async function submit() {
  const value = text.value.trim();
  if (!value) { talk('go=1'); return; }
  text.value = '';
  onType();
  await capture(value);
}

// ---------- 화면 그리기 ----------
const button = (label, name, onclick, className = '') => el('button', { type: 'button', onclick, className }, icon(name), label);
const iconButton = (label, name, onclick) => el('button', { type: 'button', onclick, className: 'only', ariaLabel: label, title: label }, icon(name));
function when(memo) {
  const at = new Date(memo.created_at), day = (d) => new Date(d).setHours(0, 0, 0, 0);
  const ago = Math.round((day(Date.now()) - day(at)) / 864e5);
  const date = ['오늘', '어제'][ago] ?? at.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' });
  return `${date} ${at.toLocaleTimeString('ko-KR', { hour: 'numeric', minute: '2-digit' })}`;
}

function card(memo) {
  const waiting = busy.has(memo.id) || memo.status === 'organizing';
  if (waiting) return el('article', {}, el('p', { className: 'meta working', textContent: memo.title ? '저장하는 중' : '정리하고 지난 기록을 찾는 중' }), el('p', { textContent: memo.title || memo.raw }));
  if (editing === memo.id) return el('article', {}, editor(memo));
  if (!memo.title) {
    return el('article', {}, el('p', { className: 'meta', textContent: `${when(memo)} · 말한 그대로만 저장됨` }), el('p', { textContent: memo.raw }),
      el('div', { className: 'actions' }, button('정리하기', 'list', () => organize(memo.id), 'primary'), el('span', { className: 'gap' }), remove(memo)));
  }
  return memo.status === 'done' ? doneCard(memo) : openCard(memo);
}

// 접으면 제목만, 누르면 펼친다. 아직 답을 기다리는 생각은 접혀 있어도 물은 말을 보여 준다
function row(memo, preview, ...inside) {
  const node = el('details', { className: 'row', open: opened.has(memo.id) },
    el('summary', {}, el('span', { textContent: memo.title }), el('small', { textContent: when(memo) }),
      preview && el('p', { className: memo.status === 'asking' ? 'preview asked' : 'preview', textContent: preview })), ...inside);
  node.ontoggle = () => (node.open ? opened.add(memo.id) : opened.delete(memo.id));
  return node;
}

function openCard(memo) {
  const [first, ...others] = linksOf(memo), asked = memo.status === 'asking' && memo.question;
  return row(memo, asked || memo.gist,
    el('p', { textContent: memo.gist }),
    first && linkBox(first),
    asked && el('p', { className: 'question', textContent: asked }),
    more(memo, others, others.length ? `지난 기록 ${others.length}개와 주고받은 말` : '주고받은 말과 원문'),
    el('div', { className: 'actions' },
      button('이야기하기', 'mic', () => talk(`memo=${memo.id}&go=1`), 'primary'),
      button('확정', 'check', () => settle(memo.id)),
      el('span', { className: 'gap' }), edit(memo), remove(memo)));
}

const doneCard = (memo) => row(memo, '',
  el('p', { textContent: memo.gist }),
  memo.reason && el('p', { className: 'sub', textContent: `이유: ${memo.reason}` }),
  ...linksOf(memo).map(linkBox),
  more(memo, [], '주고받은 말과 원문'),
  el('div', { className: 'actions' }, button('확정 취소', 'undo', () => reopen(memo.id)), el('span', { className: 'gap' }), edit(memo), remove(memo)));

const edit = (memo) => iconButton('고치기', 'edit', () => { editing = memo.id; render(); });
const remove = (memo) => iconButton('지우기', 'trash', () => {
  if (!confirm('말한 그대로의 원문까지 지워요. 되돌릴 수 없어요.')) return;
  run(memo.id, async () => {
    await api('DELETE', `/api/memos/${memo.id}/`);
    memos = memos.filter((m) => m.id !== memo.id);
  });
});

function editor(memo) {
  const title = el('input', { value: memo.title, maxLength: 100 });
  const gist = el('textarea', { value: memo.gist, rows: 4 });
  const reason = el('textarea', { value: memo.reason, rows: 2 });
  return el('div', {}, el('label', {}, '제목', title), el('label', {}, '핵심', gist), el('label', {}, '이유', reason),
    el('div', { className: 'actions' },
      button('저장', 'check', () => run(memo.id, async () => {
        put(await api('PATCH', `/api/memos/${memo.id}/`, { title: title.value, gist: gist.value, reason: reason.value }));
        editing = null;
      }), 'primary'),
      el('button', { type: 'button', textContent: '취소', onclick: () => { editing = null; render(); } })));
}

function draftCard() {     // 말하다 만 생각은 이 기기에만 있어서, 여기 보여 주지 않으면 잊는다
  const draft = store.get('talk', '').trim();
  return draft && el('article', {}, el('p', { className: 'meta', textContent: '말하다 만 생각 · 이 기기에만 있음' }), el('p', { textContent: draft }),
    el('div', { className: 'actions' }, button('이어 말하기', 'mic', () => talk('go=1'), 'primary'), el('span', { className: 'gap' }),
      iconButton('지우기', 'trash', () => { if (confirm('말하다 만 생각을 지울까요? 되돌릴 수 없어요.')) { store.set('talk', ''); render(); } })));
}

function section(name, nodes) {
  return nodes.length ? [el('h3', { textContent: `${name} ${nodes.length}` }), ...nodes] : [];
}
function render() {
  const unsent = store.get('outbox', []).map((o) => el('article', {},
    el('p', { className: 'meta working', textContent: '이 기기에만 있음 · 보내는 중' }), el('p', { textContent: o.raw }))).reverse();
  const cards = [
    ...section('이어서 볼 생각', [draftCard(), ...unsent, ...memos.filter((m) => m.status !== 'done').map(card)].filter(Boolean)),
    ...section('확정한 생각', memos.filter((m) => m.status === 'done').map(card))];
  $('#memos').replaceChildren(...(cards.length ? cards : [el('p', { className: 'empty', textContent: '아래 마이크를 누르고 떠오른 생각을 말해 보세요.' })]));
}

// ---------- 시작 ----------
$('#save').onclick = submit;
text.oninput = onType;
text.value = store.get('draft', '');
onType();
stayAboveKeyboard($('#composer'));
window.addEventListener('pageshow', (e) => { if (e.persisted) location.reload(); });   // 뒤로 가기로 돌아와도 새 내용으로
window.addEventListener('online', flush);
api('GET', '/api/memos/').then((data) => { memos = data.memos; }).catch((e) => notify(e.message)).finally(() => { render(); flush(); });
