// 두 화면이 함께 쓰는 것
const $ = (selector) => document.querySelector(selector);
const store = {
  get: (key, fallback) => JSON.parse(localStorage.getItem(key)) ?? fallback,
  set: (key, value) => localStorage.setItem(key, JSON.stringify(value)),
};

// ---------- 서버와 주고받기 ----------
async function request(url, options) {
  try { return await fetch(url, options); }
  catch { throw new Error('인터넷 연결을 확인해 주세요'); }
}
async function api(method, url, body) {
  const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
  const response = await request(url, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
    body: body && JSON.stringify(body),
  });
  if (response.status === 401) location.href = '/login/';
  const data = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data?.error ?? `서버 오류 (${response.status})`);
  return data;
}

// randomUUID는 https나 localhost에서만 된다
function newId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const hex = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('');
  return hex.replace(/(.{8})(.{4})(.{4})(.{4})(.{12})/, '$1-$2-$3-$4-$5');
}

function notify(message = '', action = null) {      // action = [이름, 할 일]: 되돌리기처럼 바로 할 수 있는 일
  $('#notice').replaceChildren(message, ...(action ? [el('button', { type: 'button', textContent: action[0], onclick: action[1] })] : []));
  $('#notice').classList.toggle('info', Boolean(action));
  clearTimeout(notify.timer);
  if (action) notify.timer = setTimeout(notify, 8000);
  $('#notice').hidden = !message;
}

// ---------- 화면 조각 ----------
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
}
const linkBox = (l) => el('div', { className: `link ${l.relation}` },
  el('div', { className: 'sub', textContent: `지난 생각과 ${l.relation} · ${l.title}` }), el('q', { textContent: l.quote }));

// 충돌하는 기록을 먼저, 하나만 보여 주고 나머지는 접어 둔다
const linksOf = (memo) => [...memo.links].sort((a, b) => (b.relation === '충돌') - (a.relation === '충돌'));
function more(memo, links, label, withTalk = true) {
  return el('details', {}, el('summary', { textContent: label }), ...links.map(linkBox),
    el('p', { className: 'sub', textContent: '말한 그대로' }), el('p', { textContent: memo.raw }),
    ...(withTalk ? memo.talk.map((t) => el('p', { className: t.who === '나' ? 'me' : 'ai', textContent: t.text })) : []));
}

// 입력 칸을 글 길이에 맞춘다 (테두리 2px 포함)
function fit(box) { box.style.height = 'auto'; box.style.height = `${box.scrollHeight + 2}px`; }

// 휴대폰 자판이 올라오면 아래 칸도 그 위로 올린다. 가려지면 보내기 버튼을 누를 수 없다
function stayAboveKeyboard(bar) {
  const view = window.visualViewport;
  if (!view) return;
  const move = () => {
    const covered = view.scale > 1.05 ? 0 : Math.max(0, innerHeight - view.height - view.offsetTop);
    bar.style.bottom = `${covered}px`;
    document.body.classList.toggle('typing', covered > 120);
  };
  view.addEventListener('resize', move);
  view.addEventListener('scroll', move);
}
