/* 로또 분석 & 추천 — 프론트엔드 (서버 없음, 모든 계산은 브라우저에서) */
'use strict';

const E = LottoEngine;

// ---------------------------------------------------------------- 유틸
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') node.className = v;
    else if (k === 'html') node.innerHTML = v;
    else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}

let toastTimer = null;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 2400);
}

function ball(n, { small = false, bonus = false } = {}) {
  const cls = ['ball', `s${E.sectionIndex(n) + 1}`];
  if (small) cls.push('sm');
  if (bonus) cls.push('bonus');
  return el('span', { class: cls.join(' ') }, n);
}

function ballRow(numbers, bonusNo = null, opts = {}) {
  const row = el('div', { class: 'balls' }, numbers.map((n) => ball(n, opts)));
  if (bonusNo !== null && bonusNo !== undefined) {
    row.append(el('span', { class: 'plus' }, '+'), ball(bonusNo, { ...opts, bonus: true }));
  }
  return row;
}

const pct = (part, whole) => (whole ? `${((100 * part) / whole).toFixed(1)}%` : '0.0%');

function barRow(label, value, max, valueText, { tone = '', ballLabel = null } = {}) {
  const fill = el('div', {
    class: `barfill ${tone}`,
    style: `width:${max > 0 ? Math.max(1.5, (100 * value) / max) : 0}%`,
  });
  return el('div', { class: `barrow${ballLabel !== null ? ' with-ball' : ''}` },
    ballLabel !== null ? ball(ballLabel, { small: true }) : el('div', { class: 'bl' }, label),
    el('div', { class: 'bartrack' }, fill),
    el('div', { class: 'bv' }, valueText));
}

const bars = (items) => el('div', { class: 'bars' }, items);

function tile(value, label) {
  return el('div', { class: 'tile' },
    el('div', { class: 'tv' }, value), el('div', { class: 'tl' }, label));
}

function busy(button, on, idleLabel) {
  button.disabled = on;
  if (on) {
    button.dataset.label = button.textContent;
    button.innerHTML = '<span class="spinner"></span>계산 중…';
  } else {
    button.textContent = idleLabel || button.dataset.label || button.textContent;
  }
}

function showError(container, err) {
  container.replaceChildren(el('div', { class: 'error' }, `⚠ ${err.message}`));
}

const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r()));

// ---------------------------------------------------------------- 상태
const state = {
  draws: [],
  meta: null,
  statsCache: new Map(),
  recPick: new Map(), // n -> 'inc' | 'exc'
  chkPick: new Set(),
  bandMode: 'decade',
  quota: [0, 0, 0, 0, 0],
};

const QUOTA_TOTAL = 6;

function statsFor(recentN) {
  const key = Number(recentN);
  if (!state.statsCache.has(key)) {
    state.statsCache.set(key, E.analyze(state.draws, key));
  }
  return state.statsCache.get(key);
}

function currentBands() {
  return E.bandsOf(state.bandMode);
}

// ---------------------------------------------------------------- 탭
$$('.tabbar .tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    $$('.tabbar .tab').forEach((t) => t.classList.toggle('active', t === tab));
    $$('.panel').forEach((p) => p.classList.toggle('active', p.id === `panel-${tab.dataset.tab}`));
    window.scrollTo({ top: 0, behavior: 'instant' });
  });
});

[
  ['#rec-count', '#rec-count-v'], ['#rec-recent', '#rec-recent-v'],
  ['#an-recent', '#an-recent-v'], ['#dr-limit', '#dr-limit-v'],
  ['#bt-draws', '#bt-draws-v'], ['#bt-tickets', '#bt-tickets-v'],
].forEach(([input, out]) => {
  const i = $(input);
  i.addEventListener('input', () => { $(out).textContent = i.value; });
});
$('#rec-intensity').addEventListener('input', (e) => {
  $('#rec-intensity-v').textContent = Number(e.target.value).toFixed(1);
});

// ---------------------------------------------------------------- 초기화
async function init() {
  try {
    const res = await fetch('./data/draws.json', { cache: 'no-cache' });
    if (!res.ok) throw new Error(`당첨번호 데이터를 불러오지 못했습니다 (${res.status})`);
    const payload = await res.json();
    state.meta = payload;
    state.draws = E.parseDraws(payload);
  } catch (err) {
    $('#latest').replaceChildren(el('span', { class: 'error' }, err.message));
    return;
  }

  const sel = $('#rec-strategy');
  sel.replaceChildren(...Object.entries(E.STRATEGIES).map(
    ([id, label]) => el('option', { value: id }, label.split(' — ')[0])));
  const syncDesc = () => { $('#rec-strategy-desc').textContent = E.STRATEGIES[sel.value] || ''; };
  sel.addEventListener('change', syncDesc);
  syncDesc();

  const modeSel = $('#sec-mode');
  modeSel.replaceChildren(...Object.keys(E.BAND_MODES).map(
    (id) => el('option', { value: id }, E.BAND_MODE_LABELS[id])));
  modeSel.value = state.bandMode;
  modeSel.addEventListener('change', () => {
    state.bandMode = modeSel.value;
    state.quota = [0, 0, 0, 0, 0];
    buildSectionGrid();
  });

  const cap = Math.min(300, state.draws.length);
  $('#rec-recent').max = cap;
  $('#an-recent').max = cap;

  const last = state.draws[state.draws.length - 1];
  $('#chk-draw').placeholder = `예: ${last.drawNo}`;
  $('#data-stamp').textContent =
    `데이터: ${state.meta.first_draw_no}~${state.meta.last_draw_no}회차 `
    + `(${state.draws.length}회) · ${state.meta.generated} 기준`;

  renderLatest();
  buildSectionGrid();
  buildRecGrid();
  buildChkGrid();
  runRecommend();
}

function renderLatest() {
  const d = state.draws[state.draws.length - 1];
  $('#latest').replaceChildren(
    el('span', { class: 'lno' }, `${d.drawNo}회`),
    ballRow(d.numbers, d.bonus, { small: true }));
}

// ---------------------------------------------------------------- 번호 그리드
function buildRecGrid() {
  $('#rec-grid').replaceChildren(...E.ALL_NUMBERS.map((n) => el('button', {
    type: 'button',
    onclick: () => {
      const cur = state.recPick.get(n);
      if (!cur) state.recPick.set(n, 'inc');
      else if (cur === 'inc') state.recPick.set(n, 'exc');
      else state.recPick.delete(n);
      syncRecGrid();
    },
  }, n)));
  syncRecGrid();
}

function syncRecGrid() {
  const inc = [], exc = [];
  $$('#rec-grid button').forEach((b, i) => {
    const mode = state.recPick.get(i + 1);
    b.classList.toggle('on-inc', mode === 'inc');
    b.classList.toggle('on-exc', mode === 'exc');
    if (mode === 'inc') inc.push(i + 1);
    if (mode === 'exc') exc.push(i + 1);
  });
  $('#rec-inc-list').textContent = inc.length ? inc.join(', ') : '없음';
  $('#rec-exc-list').textContent = exc.length ? exc.join(', ') : '없음';
}

function buildChkGrid() {
  $('#chk-grid').replaceChildren(...E.ALL_NUMBERS.map((n) => el('button', {
    type: 'button',
    onclick: () => {
      if (state.chkPick.has(n)) state.chkPick.delete(n);
      else if (state.chkPick.size >= 6) { toast('번호는 6개까지만 고를 수 있습니다.'); return; }
      else state.chkPick.add(n);
      syncChkGrid();
    },
  }, n)));
  syncChkGrid();
}

function syncChkGrid() {
  $$('#chk-grid button').forEach((b, i) => {
    b.classList.toggle('on-inc', state.chkPick.has(i + 1));
  });
  const list = [...state.chkPick].sort((a, b) => a - b);
  $('#chk-count').textContent = list.length;
  $('#chk-list').textContent = list.length ? `(${list.join(', ')})` : '';
}

// ---------------------------------------------------------------- 구간별 개수
function buildSectionGrid() {
  const bands = currentBands();
  $('#sec-grid').replaceChildren(...bands.map((b, i) => el('div', { class: 'secrow' },
    el('div', {},
      el('div', { class: 'sname' }, `${b[1]} ~ ${b[2]}번`),
      el('div', { class: 'srange' }, `${b[2] - b[1] + 1}개 번호`)),
    el('div', { class: 'stepper' },
      el('button', { type: 'button', onclick: () => bumpQuota(i, -1) }, '−'),
      el('span', { class: 'sval' }, state.quota[i]),
      el('button', { type: 'button', onclick: () => bumpQuota(i, +1) }, '+')))));
  syncSectionGrid();
}

function bumpQuota(i, delta) {
  const bands = currentBands();
  const cap = bands[i] ? bands[i][2] - bands[i][1] + 1 : 0;
  const next = state.quota[i] + delta;
  if (next < 0 || next > Math.min(QUOTA_TOTAL, cap)) return;
  state.quota[i] = next;
  syncSectionGrid();
}

function syncSectionGrid() {
  const bands = currentBands();
  const total = state.quota.reduce((a, b) => a + b, 0);
  $$('#sec-grid .sval').forEach((s, i) => { s.textContent = state.quota[i]; });
  $$('#sec-grid .secrow').forEach((row, i) => {
    const btns = row.querySelectorAll('.stepper button');
    const cap = bands[i] ? bands[i][2] - bands[i][1] + 1 : 0;
    btns[0].disabled = state.quota[i] <= 0;
    btns[1].disabled = state.quota[i] >= Math.min(cap, QUOTA_TOTAL) || total >= QUOTA_TOTAL;
  });

  const box = $('#sec-total');
  box.classList.toggle('ok', total === QUOTA_TOTAL);
  box.classList.toggle('bad', total > QUOTA_TOTAL);
  if (total === QUOTA_TOTAL) box.textContent = `합계 ${total}개 — 준비 완료`;
  else if (total < QUOTA_TOTAL) box.textContent = `합계 ${total}개 — ${QUOTA_TOTAL - total}개 더 배정하세요`;
  else box.textContent = `합계 ${total}개 — 6개를 넘었습니다`;
}

$('#sec-enable').addEventListener('change', (e) => { $('#sec-body').hidden = !e.target.checked; });
$('#btn-sec-clear').addEventListener('click', () => { state.quota = [0, 0, 0, 0, 0]; syncSectionGrid(); });
$('#btn-sec-preset').addEventListener('click', () => { state.quota = [0, 2, 3, 1, 0]; syncSectionGrid(); });

// ---------------------------------------------------------------- 추천
async function runRecommend() {
  const btn = $('#btn-recommend');
  const out = $('#rec-result');
  const inc = [...state.recPick].filter(([, m]) => m === 'inc').map(([n]) => n);
  const exc = [...state.recPick].filter(([, m]) => m === 'exc').map(([n]) => n);
  const useQuota = $('#sec-enable').checked;

  if (useQuota) {
    const total = state.quota.reduce((a, b) => a + b, 0);
    if (total !== QUOTA_TOTAL) {
      showError(out, new Error(`구간별 개수의 합이 ${QUOTA_TOTAL}이어야 합니다. (현재 ${total}개)`));
      return;
    }
  }

  busy(btn, true);
  await nextFrame();
  try {
    const recentN = Number($('#rec-recent').value);
    const st = statsFor(recentN);
    const applyFilters = $('#rec-filter').checked;
    const seedRaw = $('#rec-seed').value.trim();
    const rec = new E.Recommender(state.draws, st, {
      filters: applyFilters ? E.filtersFromStats(st) : E.openFilters(),
      seed: seedRaw === '' ? null : Number(seedRaw),
    });
    const tickets = rec.generate(Number($('#rec-count').value), $('#rec-strategy').value, {
      intensity: Number($('#rec-intensity').value),
      applyFilters,
      include: inc,
      exclude: exc,
      sectionQuota: useQuota ? state.quota : null,
      bandMode: state.bandMode,
    });
    renderTickets(out, tickets, rec, st, useQuota);
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '번호 추천받기');
  }
}

function renderTickets(out, tickets, rec, st, useQuota) {
  const f = rec.effectiveFilters;
  const bands = currentBands();
  const strategy = $('#rec-strategy').value;

  out.replaceChildren(el('div', { class: 'card' },
    el('h2', {}, `추천 번호 ${tickets.length}조합`),
    el('p', { class: 'hint' },
      `${E.STRATEGIES[strategy]} · ${st.lastDrawNo}회차까지의 데이터 / 최근 ${st.recentN}회차 가중`),
    useQuota && el('p', { class: 'hint' },
      '구간 배분 — '
      + state.quota.map((q, i) => (q > 0 ? `${bands[i][1]}~${bands[i][2]}번 ${q}개` : null))
        .filter(Boolean).join(' · ')
      + `  [${E.BAND_MODE_LABELS[state.bandMode]}]`),
    rec.relaxedCount > 0 && el('div', { class: 'error' },
      `조건이 너무 좁아 ${rec.relaxedCount}개 조합은 통계 필터를 적용하지 못했습니다. `
      + '구간 배분이나 고정/제외수를 조금 완화해 보세요.'),
    tickets.map((t, i) => el('div', { class: 'ticket' },
      el('div', { class: 'ticket-head' },
        el('div', { class: 'ticket-no' }, String.fromCharCode(65 + (i % 26))),
        ballRow(t.numbers)),
      el('div', { class: 'ticket-meta' },
        el('span', {}, `합계 ${t.sum}`),
        el('span', {}, `홀${t.odds}:짝${t.evens}`),
        el('span', {}, `${t.spread}구간`),
        el('span', {}, `연속 ${t.runs}쌍`),
        el('span', {}, `AC ${t.ac}`)))),
    el('div', { class: 'copybar' },
      el('button', { class: 'btn ghost sm', onclick: () => copyTickets(tickets) }, '번호 복사'),
      el('button', { class: 'btn ghost sm', onclick: runRecommend }, '다시 뽑기')),
    el('div', { class: 'notice' }, $('#rec-filter').checked
      ? `적용 필터 — 합계 ${f.sumMin}~${f.sumMax} · 홀수 ${f.oddMin}~${f.oddMax}개 · `
        + `연속 ${f.maxConsecutivePairs}쌍 이하 · ${f.minSectionSpread}개 구간 이상 · `
        + `AC ${f.minAc} 이상 · 직전 회차와 ${f.maxOverlapLast}개 초과 중복 제외 · `
        + '역대 1등 조합과 동일한 번호 제외'
      : '통계 필터를 적용하지 않았습니다.')));
}

async function copyTickets(tickets) {
  const text = tickets.map((t) => t.numbers.join(', ')).join('\n');
  try {
    await navigator.clipboard.writeText(text);
    toast('번호를 클립보드에 복사했습니다.');
  } catch {
    toast('복사에 실패했습니다. 길게 눌러 직접 선택해 주세요.');
  }
}

$('#btn-recommend').addEventListener('click', runRecommend);
$('#btn-rec-reset').addEventListener('click', () => { state.recPick.clear(); syncRecGrid(); });

// ---------------------------------------------------------------- 분석
async function runAnalyze() {
  const btn = $('#btn-analyze');
  const out = $('#an-result');
  busy(btn, true);
  await nextFrame();
  try {
    renderAnalysis(out, statsFor(Number($('#an-recent').value)));
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '분석 실행');
  }
}

function renderAnalysis(out, st) {
  const total = st.totalDraws;
  const totalNums = total * 6;
  const expected = (total * 6) / 45;
  const K = 12;

  const numbers = E.ALL_NUMBERS.map((n) => ({
    n, all: st.freqAll[n], diff: Number((st.freqAll[n] - expected).toFixed(1)),
  }));

  const [p50lo, p50hi] = st.sumRange(0.50);
  const [p80lo, p80hi] = st.sumRange(0.80);

  const summary = el('div', { class: 'card' },
    el('h2', {}, '데이터 개요'),
    el('div', { class: 'tiles' },
      tile(`${st.firstDrawNo}~${st.lastDrawNo}`, '분석 회차'),
      tile(total, '총 회차 수'),
      tile(st.recentN, '최근 구간'),
      tile(st.sumMean.toFixed(1), '평균 합계'),
      tile(`${p80lo}~${p80hi}`, '합계 중앙 80%')));

  const heat = el('div', { class: 'card' },
    el('h2', {}, '번호별 출현 횟수 (전체 회차)'),
    el('p', { class: 'hint' }, `기대 출현 횟수 ${expected.toFixed(1)}회 대비 차이를 함께 표시합니다.`),
    el('div', { class: 'heat' }, numbers.map((x) => el('div', { class: 'heatcell' },
      ball(x.n, { small: true }),
      el('div', { class: 'hv' }, `${x.all}회`),
      el('div', { class: `hd ${x.diff >= 0 ? 'up' : 'down'}` }, `${x.diff >= 0 ? '+' : ''}${x.diff}`)))));

  const hot = st.hot(K), cold = st.cold(K), absent = st.longestAbsent(K);
  const maxHot = Math.max(...hot.map((x) => x[1]), 1);
  const maxGap = Math.max(...absent.map((x) => x[1]), 1);

  const hotCold = el('div', { class: 'grid-2' },
    el('div', { class: 'card' },
      el('h2', {}, `핫넘버 (최근 ${st.recentN}회)`),
      bars(hot.map(([n, c]) => barRow('', c, maxHot, `${c}회`, { tone: 'warm', ballLabel: n })))),
    el('div', { class: 'card' },
      el('h2', {}, `콜드넘버 (최근 ${st.recentN}회)`),
      bars(cold.map(([n, c]) => barRow('', c, maxHot, `${c}회`, { tone: 'cool', ballLabel: n })))),
    el('div', { class: 'card' },
      el('h2', {}, '장기 미출현'),
      bars(absent.map(([n, g]) => barRow('', g, maxGap,
        g === 0 ? '직전 당첨' : `${g}회차`, { ballLabel: n })))));

  const oddRows = [0, 1, 2, 3, 4, 5, 6].map((k) => [k, st.oddDist[k] || 0]);
  const maxOdd = Math.max(...oddRows.map((x) => x[1]));
  const secRows = E.SECTIONS.map((s, i) => [s, st.sectionDist[i] || 0]);
  const maxSec = Math.max(...secRows.map((x) => x[1]));
  const spreadRows = [1, 2, 3, 4, 5].map((k) => [k, st.spreadDist[k] || 0]);
  const maxSpread = Math.max(...spreadRows.map((x) => x[1]));

  const distA = el('div', { class: 'grid-2' },
    el('div', { class: 'card' },
      el('h2', {}, '홀짝 구성'),
      bars(oddRows.map(([k, v]) => barRow(`홀${k} : 짝${6 - k}`, v, maxOdd, `${v}회 ${pct(v, total)}`)))),
    el('div', { class: 'card' },
      el('h2', {}, '번호 구간 분포'),
      bars(secRows.map(([s, v]) => barRow(`${s[0]} (${s[2] - s[1] + 1}개)`, v, maxSec,
        `${v}개 ${pct(v, totalNums)}`))),
      el('h3', {}, '한 조합이 걸친 구간 수'),
      bars(spreadRows.map(([k, v]) => barRow(`${k}개 구간`, v, maxSpread, `${v}회 ${pct(v, total)}`)))));

  const hist = E.sumHistogram(st.sums);
  const maxSum = Math.max(...hist.map((x) => x.count));
  const sumCard = el('div', { class: 'card' },
    el('h2', {}, '당첨번호 합계 분포'),
    el('div', { class: 'tiles' },
      tile(st.sumMean.toFixed(1), '평균'), tile(st.sumStdev.toFixed(1), '표준편차'),
      tile(Math.min(...st.sums), '최소'), tile(Math.max(...st.sums), '최대'),
      tile(`${p50lo}~${p50hi}`, '중앙 50%'), tile(`${p80lo}~${p80hi}`, '중앙 80%')),
    el('h3', {}, '구간별 도수'),
    bars(hist.map((x) => barRow(x.key, x.count, maxSum, `${x.count}회 ${pct(x.count, total)}`))));

  const consKeys = Object.keys(st.consecutiveDist).map(Number).sort((a, b) => a - b);
  const maxCons = Math.max(...consKeys.map((k) => st.consecutiveDist[k]));
  const carryKeys = Object.keys(st.carryoverDist).map(Number).sort((a, b) => a - b);
  const carryTotal = carryKeys.reduce((a, k) => a + st.carryoverDist[k], 0);
  const maxCarry = Math.max(...carryKeys.map((k) => st.carryoverDist[k]));
  const acRows = Array.from({ length: 11 }, (_, k) => [k, st.acDist[k] || 0]);
  const maxAc = Math.max(...acRows.map((x) => x[1]));

  const distB = el('div', { class: 'grid-2' },
    el('div', { class: 'card' },
      el('h2', {}, '연속번호 쌍'),
      bars(consKeys.map((k) => barRow(`${k}쌍`, st.consecutiveDist[k], maxCons,
        `${st.consecutiveDist[k]}회 ${pct(st.consecutiveDist[k], total)}`)))),
    el('div', { class: 'card' },
      el('h2', {}, '이월수 (직전 회차와 중복)'),
      bars(carryKeys.map((k) => barRow(`${k}개`, st.carryoverDist[k], maxCarry,
        `${st.carryoverDist[k]}회 ${pct(st.carryoverDist[k], carryTotal)}`)))),
    el('div', { class: 'card' },
      el('h2', {}, 'AC값 (번호 흩어짐)'),
      bars(acRows.map(([k, v]) => barRow(`AC ${k}`, v, maxAc, `${v}회 ${pct(v, total)}`)))));

  const pairs = el('div', { class: 'card' },
    el('h2', {}, `궁합수 — 최근 ${st.recentN}회차 동반 출현 상위`),
    el('div', { class: 'pairlist' }, st.topPairs(K).map(([a, b, c]) => el('div', { class: 'pairitem' },
      ball(a, { small: true }), ball(b, { small: true }), `${c}회`))));

  out.replaceChildren(summary, heat, hotCold, distA, sumCard, distB, pairs);
}

$('#btn-analyze').addEventListener('click', runAnalyze);

// ---------------------------------------------------------------- 채점
function runCheck() {
  const out = $('#chk-result');
  if (state.chkPick.size !== 6) {
    showError(out, new Error(`번호 6개를 골라 주세요. (현재 ${state.chkPick.size}개)`));
    return;
  }
  const picked = [...state.chkPick].sort((a, b) => a - b);
  const raw = $('#chk-draw').value.trim();
  let target;
  if (raw === '') {
    target = state.draws[state.draws.length - 1];
  } else {
    target = state.draws.find((d) => d.drawNo === Number(raw));
    if (!target) {
      showError(out, new Error(`${raw}회차 데이터가 없습니다. (보유: ${state.meta.first_draw_no}~${state.meta.last_draw_no})`));
      return;
    }
  }

  const winning = new Set(target.numbers);
  const matched = picked.filter((n) => winning.has(n));
  const rank = E.rankOf(picked, target);

  out.replaceChildren(
    el('p', { class: 'hint' }, `${target.drawNo}회차 (${target.date})`),
    el('h3', {}, '당첨번호'),
    ballRow(target.numbers, target.bonus),
    el('h3', {}, '내 번호'),
    ballRow(picked),
    el('div', { class: `result-rank ${rank ? 'win' : 'lose'}` }, E.RANK_LABEL[rank]),
    el('p', { class: 'muted' },
      `${matched.length}개 일치${picked.includes(target.bonus) ? ' · 보너스 번호 적중' : ''}`),
    matched.length > 0 && el('div', { class: 'balls' }, matched.map((n) => ball(n))));
}

$('#btn-check').addEventListener('click', runCheck);
$('#btn-chk-reset').addEventListener('click', () => { state.chkPick.clear(); syncChkGrid(); });

// ---------------------------------------------------------------- 회차 조회
function runDraws() {
  const out = $('#dr-result');
  const limit = Number($('#dr-limit').value);
  const list = state.draws.slice(-limit).reverse();
  out.replaceChildren(el('div', { class: 'card' },
    el('h2', {}, `최근 ${list.length}회차 당첨번호`),
    list.map((x) => el('div', { class: 'drawrow' },
      el('div', { class: 'drawrow-head' },
        el('span', { class: 'dno' }, `${x.drawNo}회`),
        el('span', { class: 'ddate' }, x.date),
        el('span', { class: 'dsum' }, `합계 ${E.sum(x.numbers)}`)),
      ballRow(x.numbers, x.bonus, { small: true })))));
}

$('#btn-draws').addEventListener('click', runDraws);

// ---------------------------------------------------------------- 백테스트
async function runBacktest() {
  const btn = $('#btn-backtest');
  const out = $('#bt-result');
  const bar = $('#bt-progress');
  const fill = $('#bt-progress-fill');

  busy(btn, true);
  bar.hidden = false;
  fill.style.width = '0%';
  $('#bt-note').textContent = '전략 5개를 순서대로 검증합니다…';

  const names = Object.keys(E.STRATEGIES);
  const opts = {
    testDraws: Number($('#bt-draws').value),
    ticketsPerDraw: Number($('#bt-tickets').value),
    recentN: Number($('#rec-recent').value),
    seed: 42,
  };

  try {
    const rows = [];
    for (let i = 0; i < names.length; i++) {
      $('#bt-note').textContent = `${names[i]} 검증 중… (${i + 1}/${names.length})`;
      fill.style.width = `${(i / names.length) * 100}%`;
      await nextFrame();
      rows.push(E.backtest(state.draws, names[i], opts));
    }
    fill.style.width = '100%';

    out.replaceChildren(el('div', { class: 'card' },
      el('h2', {}, '검증 결과'),
      el('p', { class: 'hint' },
        `최근 ${opts.testDraws}회차 × 전략당 ${opts.ticketsPerDraw}장 · `
        + `무작위 기대 적중 ${E.RANDOM_EXPECTED_MATCHES.toFixed(3)}개/장`),
      el('div', { class: 'table-wrap' }, el('table', {},
        el('thead', {}, el('tr', {},
          el('th', {}, '전략'), el('th', {}, '평균 적중'), el('th', {}, '무작위 대비'),
          el('th', {}, 'z'), el('th', {}, '3개+'), el('th', {}, '4개+'), el('th', {}, '5개+'))),
        el('tbody', {}, rows.map((r) => el('tr', {},
          el('td', {}, r.strategy),
          el('td', {}, r.meanMatches.toFixed(3)),
          el('td', { class: r.delta >= 0 ? 'up' : 'down' },
            `${r.delta >= 0 ? '+' : ''}${r.delta.toFixed(3)}`),
          el('td', {}, r.z.toFixed(2)),
          el('td', {}, r.m3), el('td', {}, r.m4), el('td', {}, r.m5)))))),
      el('div', { class: 'notice' },
        'z 절대값이 2 미만이면 무작위와 통계적으로 구분되지 않는다는 뜻입니다. '
        + '검증 회차와 장수를 늘려 보면 모든 전략이 0.8 근처로 수렴합니다 — 이게 정상입니다.')));
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '검증 실행');
    $('#bt-note').textContent = '';
    setTimeout(() => { bar.hidden = true; }, 400);
  }
}

$('#btn-backtest').addEventListener('click', runBacktest);

// ---------------------------------------------------------------- 서비스 워커
if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('./sw.js').catch(() => { /* 오프라인 캐시는 선택 기능 */ });
  });
}

init();
