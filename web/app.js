/* 로또 분석 & 추천 — 프론트엔드 (의존성 없음) */
'use strict';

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

async function api(path, params = {}) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== '') qs.set(k, v);
  }
  const url = qs.toString() ? `${path}?${qs}` : path;
  const res = await fetch(url);
  const data = await res.json().catch(() => ({ error: '응답을 해석할 수 없습니다.' }));
  if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
  return data;
}

let toastTimer = null;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
}

function sectionOf(n) {
  if (n <= 10) return 1;
  if (n <= 20) return 2;
  if (n <= 30) return 3;
  if (n <= 40) return 4;
  return 5;
}

function ball(n, { small = false, dimmed = false, bonus = false } = {}) {
  const cls = ['ball', `s${sectionOf(n)}`];
  if (small) cls.push('sm');
  if (dimmed) cls.push('dimmed');
  if (bonus) cls.push('bonus');
  return el('span', { class: cls.join(' ') }, n);
}

function ballRow(numbers, bonusNo = null, opts = {}) {
  const row = el('div', { class: 'balls' }, numbers.map((n) => ball(n, opts)));
  if (bonusNo !== null) {
    row.append(el('span', { class: 'plus' }, '+'), ball(bonusNo, { ...opts, bonus: true }));
  }
  return row;
}

function pct(part, whole) {
  return whole ? `${((100 * part) / whole).toFixed(1)}%` : '0.0%';
}

/** 가로 막대 차트 한 줄 */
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

function bars(items) {
  return el('div', { class: 'bars' }, items);
}

function busy(button, on, labelWhenIdle) {
  button.disabled = on;
  if (on) {
    button.dataset.label = button.textContent;
    button.innerHTML = '<span class="spinner"></span>계산 중…';
  } else {
    button.textContent = labelWhenIdle || button.dataset.label || button.textContent;
  }
}

function showError(container, err) {
  container.replaceChildren(el('div', { class: 'error' }, `⚠ ${err.message}`));
}

// ---------------------------------------------------------------- 상태
const state = {
  meta: null,
  recPick: new Map(), // n -> 'inc' | 'exc'
  chkPick: new Set(),
  bandMode: 'decade',
  quota: [0, 0, 0, 0, 0],
};

const QUOTA_TOTAL = 6;

function currentBands() {
  const found = state.meta?.band_modes?.find((m) => m.id === state.bandMode);
  return found ? found.bands : [];
}

// ---------------------------------------------------------------- 탭
$$('.tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    $$('.tab').forEach((t) => t.classList.toggle('active', t === tab));
    $$('.panel').forEach((p) => p.classList.toggle('active', p.id === `panel-${tab.dataset.tab}`));
  });
});

// 슬라이더 값 실시간 표시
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
    const meta = await api('/api/meta');
    state.meta = meta;

    const sel = $('#rec-strategy');
    sel.replaceChildren(...meta.strategies.map((s) => el('option', { value: s.id }, s.label.split(' — ')[0])));
    const syncDesc = () => {
      const found = meta.strategies.find((s) => s.id === sel.value);
      $('#rec-strategy-desc').textContent = found ? found.label : '';
    };
    sel.addEventListener('change', syncDesc);
    syncDesc();

    renderLatest(meta);
    $('#rec-recent').max = Math.min(300, meta.total_draws);
    $('#an-recent').max = Math.min(300, meta.total_draws);
    $('#chk-draw').placeholder = `예: ${meta.last_draw.draw_no}`;

    const modeSel = $('#sec-mode');
    modeSel.replaceChildren(...meta.band_modes.map((m) => el('option', { value: m.id }, m.label)));
    modeSel.value = state.bandMode;
    modeSel.addEventListener('change', () => {
      state.bandMode = modeSel.value;
      state.quota = [0, 0, 0, 0, 0];
      buildSectionGrid();
    });
    buildSectionGrid();
  } catch (err) {
    $('#latest').replaceChildren(el('span', { class: 'error' }, err.message));
  }

  buildRecGrid();
  buildChkGrid();
  runRecommend();
}

function renderLatest(meta) {
  const d = meta.last_draw;
  $('#latest').replaceChildren(
    el('span', { class: 'muted' }, `${d.draw_no}회 · ${d.date}`),
    ballRow(d.numbers, d.bonus, { small: true }));
}

// ---------------------------------------------------------------- 번호 그리드
function buildRecGrid() {
  const grid = $('#rec-grid');
  grid.replaceChildren(...Array.from({ length: 45 }, (_, i) => {
    const n = i + 1;
    return el('button', {
      type: 'button',
      onclick: () => {
        const cur = state.recPick.get(n);
        if (!cur) state.recPick.set(n, 'inc');
        else if (cur === 'inc') state.recPick.set(n, 'exc');
        else state.recPick.delete(n);
        syncRecGrid();
      },
    }, n);
  }));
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

// ---------------------------------------------------------------- 구간별 개수
function buildSectionGrid() {
  const bands = currentBands();
  $('#sec-grid').replaceChildren(...bands.map((b, i) => {
    const minus = el('button', { type: 'button', onclick: () => bumpQuota(i, -1) }, '−');
    const plus = el('button', { type: 'button', onclick: () => bumpQuota(i, +1) }, '+');
    const val = el('span', { class: 'sval', 'data-i': i }, state.quota[i]);
    return el('div', { class: 'secrow' },
      el('div', {},
        el('div', { class: 'sname' }, b.label.replace('~', ' ~ ') + '번'),
        el('div', { class: 'srange' }, `${b.hi - b.lo + 1}개 번호`)),
      el('div', { class: 'stepper' }, minus, val, plus));
  }));
  syncSectionGrid();
}

function bumpQuota(i, delta) {
  const next = state.quota[i] + delta;
  const bands = currentBands();
  const cap = bands[i] ? bands[i].hi - bands[i].lo + 1 : 0;
  if (next < 0 || next > Math.min(QUOTA_TOTAL, cap)) return;
  state.quota[i] = next;
  syncSectionGrid();
}

function syncSectionGrid() {
  const bands = currentBands();
  const total = state.quota.reduce((a, b) => a + b, 0);
  $$('#sec-grid .sval').forEach((s, i) => { s.textContent = state.quota[i]; });
  $$('#sec-grid .secrow').forEach((row, i) => {
    const [minus, , plus] = row.querySelectorAll('.stepper button, .stepper .sval');
    const cap = bands[i] ? bands[i].hi - bands[i].lo + 1 : 0;
    minus.disabled = state.quota[i] <= 0;
    plus.disabled = state.quota[i] >= Math.min(cap, QUOTA_TOTAL) || total >= QUOTA_TOTAL;
  });

  const box = $('#sec-total');
  box.classList.toggle('ok', total === QUOTA_TOTAL);
  box.classList.toggle('bad', total > QUOTA_TOTAL);
  if (total === QUOTA_TOTAL) box.textContent = `합계 ${total}개 — 준비 완료`;
  else if (total < QUOTA_TOTAL) box.textContent = `합계 ${total}개 — ${QUOTA_TOTAL - total}개 더 배정하세요`;
  else box.textContent = `합계 ${total}개 — 6개를 넘었습니다`;
}

$('#sec-enable').addEventListener('change', (e) => {
  $('#sec-body').hidden = !e.target.checked;
});
$('#btn-sec-clear').addEventListener('click', () => {
  state.quota = [0, 0, 0, 0, 0];
  syncSectionGrid();
});
$('#btn-sec-preset').addEventListener('click', () => {
  state.quota = [0, 2, 3, 1, 0];
  syncSectionGrid();
});

function buildChkGrid() {
  const grid = $('#chk-grid');
  grid.replaceChildren(...Array.from({ length: 45 }, (_, i) => {
    const n = i + 1;
    return el('button', {
      type: 'button',
      onclick: () => {
        if (state.chkPick.has(n)) state.chkPick.delete(n);
        else if (state.chkPick.size >= 6) { toast('번호는 6개까지만 고를 수 있습니다.'); return; }
        else state.chkPick.add(n);
        syncChkGrid();
      },
    }, n);
  }));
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
  try {
    const data = await api('/api/recommend', {
      strategy: $('#rec-strategy').value,
      count: $('#rec-count').value,
      recent: $('#rec-recent').value,
      intensity: $('#rec-intensity').value,
      no_filter: $('#rec-filter').checked ? '' : '1',
      include: inc.join(','),
      exclude: exc.join(','),
      seed: $('#rec-seed').value,
      sections: useQuota ? state.quota.join(',') : '',
      band_mode: state.bandMode,
    });
    renderTickets(out, data);
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '번호 추천받기');
  }
}

function renderTickets(out, data) {
  const f = data.filters;
  const card = el('div', { class: 'card' },
    el('h2', {}, `추천 번호 ${data.tickets.length}조합`),
    el('p', { class: 'hint' },
      `${data.strategy_label} · ${data.last_draw_no}회차까지의 데이터 / 최근 ${data.recent_n}회차 가중`),
    data.sections && el('p', { class: 'hint' },
      '구간 배분 — '
      + data.sections.filter((s) => s.count > 0).map((s) => `${s.label}번 ${s.count}개`).join(' · ')
      + `  [${data.band_mode_label}]`),
    data.relaxed_count > 0 && el('div', { class: 'error' },
      `조건이 너무 좁아 ${data.relaxed_count}개 조합은 통계 필터를 적용하지 못했습니다. `
      + '구간 배분이나 고정/제외수를 조금 완화해 보세요.'),
    data.tickets.map((t, i) => el('div', { class: 'ticket' },
      el('div', { class: 'ticket-no' }, String.fromCharCode(65 + (i % 26))),
      ballRow(t.numbers),
      el('div', { class: 'ticket-meta' },
        el('span', {}, `합계 ${t.sum}`),
        el('span', {}, `홀${t.odds}:짝${t.evens}`),
        el('span', {}, `${t.spread}구간`),
        el('span', {}, `연속 ${t.runs}쌍`),
        el('span', {}, `AC ${t.ac}`)))),
    el('div', { class: 'copybar' },
      el('button', { class: 'btn ghost sm', onclick: () => copyTickets(data.tickets) }, '번호 복사'),
      el('button', { class: 'btn ghost sm', onclick: runRecommend }, '다시 뽑기')),
    el('div', { class: 'notice' }, data.filters_applied
      ? `적용 필터 — 합계 ${f.sum_min}~${f.sum_max} · 홀수 ${f.odd_min}~${f.odd_max}개 · `
        + `연속 ${f.max_consecutive_pairs}쌍 이하 · ${f.min_section_spread}개 구간 이상 · `
        + `AC ${f.min_ac} 이상 · 직전 회차와 ${f.max_overlap_last}개 초과 중복 제외 · `
        + '역대 1등 조합과 동일한 번호 제외'
      : '통계 필터를 적용하지 않았습니다.'));
  out.replaceChildren(card);
}

async function copyTickets(tickets) {
  const text = tickets.map((t) => t.numbers.join(', ')).join('\n');
  try {
    await navigator.clipboard.writeText(text);
    toast('번호를 클립보드에 복사했습니다.');
  } catch {
    toast('복사에 실패했습니다. 직접 선택해 주세요.');
  }
}

$('#btn-recommend').addEventListener('click', runRecommend);
$('#btn-rec-reset').addEventListener('click', () => { state.recPick.clear(); syncRecGrid(); });

// ---------------------------------------------------------------- 분석
async function runAnalyze() {
  const btn = $('#btn-analyze');
  const out = $('#an-result');
  busy(btn, true);
  try {
    const d = await api('/api/analyze', { recent: $('#an-recent').value, top: 12 });
    renderAnalysis(out, d);
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '분석 실행');
  }
}

function renderAnalysis(out, d) {
  const total = d.total_draws;
  const totalNums = total * 6;
  const maxAll = Math.max(...d.numbers.map((x) => x.all));

  // 1) 요약 타일
  const summary = el('div', { class: 'card' },
    el('h2', {}, '데이터 개요'),
    el('div', { class: 'tiles' },
      tile(`${d.first_draw_no}~${d.last_draw_no}`, '분석 회차'),
      tile(total, '총 회차 수'),
      tile(d.recent_n, '최근 구간(회차)'),
      tile(d.sum.mean, '평균 합계'),
      tile(`${d.sum.p80[0]}~${d.sum.p80[1]}`, '합계 중앙 80%')));

  // 2) 번호별 히트맵
  const heat = el('div', { class: 'card' },
    el('h2', {}, '번호별 출현 횟수 (전체 회차)'),
    el('p', { class: 'hint' },
      `기대 출현 횟수 ${d.expected_freq}회 대비 차이를 함께 표시합니다. 색은 구간 색입니다.`),
    el('div', { class: 'heat' }, d.numbers.map((x) => el('div', { class: 'heatcell' },
      ball(x.n, { small: true }),
      el('div', { class: 'hv' }, `${x.all}회`),
      el('div', { class: `hd ${x.diff >= 0 ? 'up' : 'down'}` },
        `${x.diff >= 0 ? '+' : ''}${x.diff}`)))));

  // 3) 핫/콜드/미출현
  const maxHot = Math.max(...d.hot.map((x) => x.count), 1);
  const maxGap = Math.max(...d.absent.map((x) => x.gap), 1);
  const hotCold = el('div', { class: 'grid-3' },
    el('div', { class: 'card' },
      el('h2', {}, `핫넘버 (최근 ${d.recent_n}회)`),
      bars(d.hot.map((x) => barRow('', x.count, maxHot, `${x.count}회`, { tone: 'warm', ballLabel: x.n })))),
    el('div', { class: 'card' },
      el('h2', {}, `콜드넘버 (최근 ${d.recent_n}회)`),
      bars(d.cold.map((x) => barRow('', x.count, maxHot, `${x.count}회`, { tone: 'cool', ballLabel: x.n })))),
    el('div', { class: 'card' },
      el('h2', {}, '장기 미출현'),
      bars(d.absent.map((x) => barRow('', x.gap, maxGap,
        x.gap === 0 ? '직전 당첨' : `${x.gap}회차`, { ballLabel: x.n })))));

  // 4) 홀짝 / 구간
  const maxOdd = Math.max(...d.odd_dist.map((x) => x.count));
  const maxSec = Math.max(...d.section_dist.map((x) => x.count));
  const maxSpread = Math.max(...d.spread_dist.map((x) => x.count));
  const distA = el('div', { class: 'grid-2' },
    el('div', { class: 'card' },
      el('h2', {}, '홀짝 구성'),
      bars(d.odd_dist.map((x) => barRow(`홀${x.key} : 짝${6 - x.key}`, x.count, maxOdd,
        `${x.count}회 ${pct(x.count, total)}`)))),
    el('div', { class: 'card' },
      el('h2', {}, '번호 구간 분포'),
      bars(d.section_dist.map((x) => barRow(`${x.key} (${x.size}개)`, x.count, maxSec,
        `${x.count}개 ${pct(x.count, totalNums)}`))),
      el('h3', {}, '한 조합이 걸친 구간 수'),
      bars(d.spread_dist.map((x) => barRow(`${x.key}개 구간`, x.count, maxSpread,
        `${x.count}회 ${pct(x.count, total)}`)))));

  // 5) 합계 분포
  const maxSum = Math.max(...d.sum.histogram.map((x) => x.count));
  const sumCard = el('div', { class: 'card' },
    el('h2', {}, '당첨번호 합계 분포'),
    el('div', { class: 'tiles' },
      tile(d.sum.mean, '평균'), tile(d.sum.stdev, '표준편차'),
      tile(d.sum.min, '최소'), tile(d.sum.max, '최대'),
      tile(`${d.sum.p50[0]}~${d.sum.p50[1]}`, '중앙 50%'),
      tile(`${d.sum.p80[0]}~${d.sum.p80[1]}`, '중앙 80% (필터 기본)')),
    el('h3', {}, '구간별 도수'),
    bars(d.sum.histogram.map((x) => barRow(x.key, x.count, maxSum,
      `${x.count}회 ${pct(x.count, total)}`))));

  // 6) 연속/이월/AC
  const maxCons = Math.max(...d.consecutive_dist.map((x) => x.count));
  const carryTotal = d.carryover_dist.reduce((s, x) => s + x.count, 0);
  const maxCarry = Math.max(...d.carryover_dist.map((x) => x.count));
  const maxAc = Math.max(...d.ac_dist.map((x) => x.count));
  const distB = el('div', { class: 'grid-3' },
    el('div', { class: 'card' },
      el('h2', {}, '연속번호 쌍'),
      bars(d.consecutive_dist.map((x) => barRow(`${x.key}쌍`, x.count, maxCons,
        `${x.count}회 ${pct(x.count, total)}`)))),
    el('div', { class: 'card' },
      el('h2', {}, '이월수 (직전 회차와 중복)'),
      bars(d.carryover_dist.map((x) => barRow(`${x.key}개`, x.count, maxCarry,
        `${x.count}회 ${pct(x.count, carryTotal)}`)))),
    el('div', { class: 'card' },
      el('h2', {}, 'AC값 (번호 흩어짐)'),
      bars(d.ac_dist.map((x) => barRow(`AC ${x.key}`, x.count, maxAc,
        `${x.count}회 ${pct(x.count, total)}`)))));

  // 7) 궁합수
  const pairs = el('div', { class: 'card' },
    el('h2', {}, `궁합수 — 최근 ${d.recent_n}회차 동반 출현 상위`),
    el('div', { class: 'pairlist' }, d.top_pairs.map((p) => el('div', { class: 'pairitem' },
      ball(p.a, { small: true }), ball(p.b, { small: true }), `${p.count}회`))));

  out.replaceChildren(summary, heat, hotCold, distA, sumCard, distB, pairs);
  void maxAll;
}

function tile(value, label) {
  return el('div', { class: 'tile' },
    el('div', { class: 'tv' }, value),
    el('div', { class: 'tl' }, label));
}

$('#btn-analyze').addEventListener('click', runAnalyze);

// ---------------------------------------------------------------- 채점
async function runCheck() {
  const out = $('#chk-result');
  if (state.chkPick.size !== 6) {
    showError(out, new Error(`번호 6개를 골라 주세요. (현재 ${state.chkPick.size}개)`));
    return;
  }
  const btn = $('#btn-check');
  busy(btn, true);
  try {
    const d = await api('/api/check', {
      numbers: [...state.chkPick].sort((a, b) => a - b).join(','),
      draw: $('#chk-draw').value,
    });
    const hit = new Set(d.matched);
    out.replaceChildren(
      el('p', { class: 'hint' }, `${d.draw.draw_no}회차 (${d.draw.date})`),
      el('h3', {}, '당첨번호'),
      ballRow(d.draw.numbers, d.draw.bonus),
      el('h3', {}, '내 번호'),
      ballRow(d.picked, null),
      el('div', { class: `result-rank ${d.rank ? 'win' : 'lose'}` }, d.rank_label),
      el('p', { class: 'muted' },
        `${d.matched_count}개 일치${d.bonus_hit ? ' · 보너스 번호 적중' : ''}`),
      d.matched_count > 0 && el('div', { class: 'balls' }, d.matched.map((n) => ball(n))),
      el('div', { class: 'notice' },
        `내 번호 중 맞은 번호: ${d.matched_count ? d.matched.join(', ') : '없음'}`));
    void hit;
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '채점하기');
  }
}

$('#btn-check').addEventListener('click', runCheck);
$('#btn-chk-reset').addEventListener('click', () => { state.chkPick.clear(); syncChkGrid(); });

// ---------------------------------------------------------------- 회차 조회
async function runDraws() {
  const btn = $('#btn-draws');
  const out = $('#dr-result');
  busy(btn, true);
  try {
    const d = await api('/api/draws', { limit: $('#dr-limit').value });
    out.replaceChildren(el('div', { class: 'card' },
      el('h2', {}, `최근 ${d.draws.length}회차 당첨번호`),
      d.draws.map((x) => el('div', { class: 'drawrow' },
        el('div', { class: 'dno' }, `${x.draw_no}회`),
        el('div', { class: 'ddate' }, x.date),
        ballRow(x.numbers, x.bonus, { small: true }),
        el('div', { class: 'ticket-meta' }, el('span', {},
          `합계 ${x.numbers.reduce((a, b) => a + b, 0)}`))))));
  } catch (err) {
    showError(out, err);
  } finally {
    busy(btn, false, '불러오기');
  }
}

$('#btn-draws').addEventListener('click', runDraws);

// ---------------------------------------------------------------- 백테스트
async function runBacktest() {
  const btn = $('#btn-backtest');
  const out = $('#bt-result');
  busy(btn, true);
  $('#bt-note').textContent = '전략 5개를 모두 돌립니다. 설정에 따라 수 초 걸릴 수 있습니다.';
  try {
    const d = await api('/api/backtest', {
      strategy: 'all',
      test_draws: $('#bt-draws').value,
      tickets: $('#bt-tickets').value,
      recent: $('#rec-recent').value,
    });
    const table = el('table', {},
      el('thead', {}, el('tr', {},
        el('th', {}, '전략'), el('th', {}, '평균 적중'), el('th', {}, '무작위 대비'),
        el('th', {}, 'z'), el('th', {}, '3개+'), el('th', {}, '4개+'), el('th', {}, '5개+'),
        el('th', {}, '5등 이상'))),
      el('tbody', {}, d.rows.map((r) => el('tr', {},
        el('td', {}, r.strategy),
        el('td', {}, r.mean_matches.toFixed(3)),
        el('td', { class: r.delta >= 0 ? 'up' : 'down' },
          `${r.delta >= 0 ? '+' : ''}${r.delta.toFixed(3)}`),
        el('td', {}, r.z.toFixed(2)),
        el('td', {}, r.m3), el('td', {}, r.m4), el('td', {}, r.m5),
        el('td', {}, `${r.win_rate}%`)))));

    out.replaceChildren(el('div', { class: 'card' },
      el('h2', {}, '검증 결과'),
      el('p', { class: 'hint' },
        `최근 ${d.test_draws}회차 × 전략당 ${d.tickets_per_draw}장 · `
        + `무작위 기대 적중 ${d.baseline}개/장`),
      el('div', { class: 'table-wrap' }, table),
      el('div', { class: 'notice' },
        'z 절대값이 2 미만이면 무작위와 통계적으로 구분되지 않는다는 뜻입니다. '
        + '검증 회차와 장수를 늘려 보면 모든 전략이 0.8 근처로 수렴합니다 — 이게 정상입니다.')));
    $('#bt-note').textContent = '';
  } catch (err) {
    showError(out, err);
    $('#bt-note').textContent = '';
  } finally {
    busy(btn, false, '검증 실행');
  }
}

$('#btn-backtest').addEventListener('click', runBacktest);

// ---------------------------------------------------------------- 데이터 갱신
$('#btn-update').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  btn.textContent = '갱신 중…';
  try {
    const d = await api('/api/update');
    state.meta.last_draw = d.last_draw;
    state.meta.total_draws = d.total_draws;
    renderLatest(state.meta);
    toast(d.added > 0 ? `${d.added}개 회차를 추가했습니다.` : '이미 최신 상태입니다.');
  } catch (err) {
    toast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '갱신';
  }
});

init();
