/* engine.js(브라우저용) 와 파이썬 엔진의 통계 수치가 같은지 대조한다.
 *
 *   python tools/parity_dump.py > <임시파일>
 *   node tools/parity_check.js <임시파일>
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const E = require(path.join(ROOT, 'docs', 'engine.js'));

const expectedPath = process.argv[2];
if (!expectedPath) {
  console.error('사용법: node tools/parity_check.js <parity_dump.py 출력 파일>');
  process.exit(2);
}

const expected = JSON.parse(fs.readFileSync(expectedPath, 'utf8'));
const payload = JSON.parse(
  fs.readFileSync(path.join(ROOT, 'docs', 'data', 'draws.json'), 'utf8'));
const draws = E.parseDraws(payload);

let failures = 0;
let checks = 0;

function eq(label, got, want) {
  checks++;
  const a = JSON.stringify(got);
  const b = JSON.stringify(want);
  if (a !== b) {
    failures++;
    const trim = (s) => (s.length > 220 ? s.slice(0, 220) + '…' : s);
    console.log(`  [불일치] ${label}\n      JS : ${trim(a)}\n      PY : ${trim(b)}`);
  }
}

function objFromNumKeys(src, keys) {
  const o = {};
  for (const k of keys) o[String(k)] = src[k] || 0;
  return o;
}

/** 파이썬 Counter 는 0인 키를 담지 않으므로 JS 쪽도 같은 키 집합으로 맞춘다 */
function alignToExpected(jsObj, wantObj) {
  const o = {};
  for (const k of Object.keys(wantObj)) o[k] = jsObj[k] || 0;
  return o;
}

for (const recentN of [20, 50, 150]) {
  const want = expected[`recent_${recentN}`];
  const st = E.analyze(draws, recentN);
  const tag = `recent=${recentN}`;

  eq(`${tag} total_draws`, st.totalDraws, want.total_draws);
  eq(`${tag} first_draw_no`, st.firstDrawNo, want.first_draw_no);
  eq(`${tag} last_draw_no`, st.lastDrawNo, want.last_draw_no);
  eq(`${tag} recent_n`, st.recentN, want.recent_n);

  eq(`${tag} freq_all`, objFromNumKeys(st.freqAll, E.ALL_NUMBERS), want.freq_all);
  eq(`${tag} freq_recent`, objFromNumKeys(st.freqRecent, E.ALL_NUMBERS), want.freq_recent);
  eq(`${tag} gaps`, objFromNumKeys(st.gaps, E.ALL_NUMBERS), want.gaps);

  eq(`${tag} odd_dist`, alignToExpected(st.oddDist, want.odd_dist), want.odd_dist);
  eq(`${tag} section_dist`, alignToExpected(st.sectionDist, want.section_dist), want.section_dist);
  eq(`${tag} spread_dist`, alignToExpected(st.spreadDist, want.spread_dist), want.spread_dist);
  eq(`${tag} consecutive_dist`, alignToExpected(st.consecutiveDist, want.consecutive_dist), want.consecutive_dist);
  eq(`${tag} carryover_dist`, alignToExpected(st.carryoverDist, want.carryover_dist), want.carryover_dist);
  eq(`${tag} ac_dist`, alignToExpected(st.acDist, want.ac_dist), want.ac_dist);
  eq(`${tag} last_digit_dist`, alignToExpected(st.lastDigitDist, want.last_digit_dist), want.last_digit_dist);

  eq(`${tag} sum_mean`, Number(st.sumMean.toFixed(9)), want.sum_mean);
  eq(`${tag} sum_stdev`, Number(st.sumStdev.toFixed(9)), want.sum_stdev);
  eq(`${tag} sum_p50`, st.sumRange(0.50), want.sum_p50);
  eq(`${tag} sum_p80`, st.sumRange(0.80), want.sum_p80);

  eq(`${tag} hot`, st.hot(12), want.hot);
  eq(`${tag} cold`, st.cold(12), want.cold);
  eq(`${tag} absent`, st.longestAbsent(12), want.absent);
  eq(`${tag} top_pairs`, st.topPairs(12), want.top_pairs);
}

for (const m of expected.metrics) {
  const tag = `metrics ${m.nums.join(',')}`;
  eq(`${tag} odd`, E.oddCount(m.nums), m.odd);
  eq(`${tag} runs`, E.consecutivePairs(m.nums), m.runs);
  eq(`${tag} spread`, E.sectionSpread(m.nums), m.spread);
  eq(`${tag} ac`, E.acValue(m.nums), m.ac);
  eq(`${tag} sum`, E.sum(m.nums), m.sum);
}

// ---- 필터가 파이썬과 같은 값으로 유도되는지 -------------------------
const st50 = E.analyze(draws, 50);
const f = E.filtersFromStats(st50);
eq('filters sum range', [f.sumMin, f.sumMax], expected.recent_50.sum_p80);

// ---- 추천기 동작 불변식 (난수라 값 비교 대신 성질 검사) --------------
function invariants() {
  const st = E.analyze(draws, 50);
  for (const strategy of Object.keys(E.STRATEGIES)) {
    const rec = new E.Recommender(draws, st, { seed: 'parity' });
    const tickets = rec.generate(12, strategy);
    checks++;
    for (const t of tickets) {
      const ok = t.numbers.length === 6
        && new Set(t.numbers).size === 6
        && t.numbers.every((n) => n >= 1 && n <= 45)
        && t.numbers.every((n, i, a) => i === 0 || a[i - 1] < n)
        && E.accepts(rec.effectiveFilters, t.numbers, rec.lastDraw, rec.pastCombos);
      if (!ok) {
        failures++;
        console.log(`  [불일치] ${strategy} 조합이 조건을 위반: ${t.numbers}`);
        break;
      }
    }
  }

  // 구간 배분
  const bands = E.bandsOf('decade');
  const quota = [0, 2, 3, 1, 0];
  const rec = new E.Recommender(draws, st, { seed: 'quota' });
  for (const strategy of Object.keys(E.STRATEGIES)) {
    const tickets = rec.generate(8, strategy, { sectionQuota: quota, bandMode: 'decade' });
    checks++;
    for (const t of tickets) {
      const counts = [0, 0, 0, 0, 0];
      for (const n of t.numbers) counts[E.bandIndex(n, bands)]++;
      if (JSON.stringify(counts) !== JSON.stringify(quota)) {
        failures++;
        console.log(`  [불일치] ${strategy} 구간 배분 위반: ${t.numbers} -> ${counts}`);
        break;
      }
    }
  }

  // 시드 재현성
  const a = new E.Recommender(draws, st, { seed: 777 }).generate(5, 'balanced');
  const b = new E.Recommender(draws, st, { seed: 777 }).generate(5, 'balanced');
  eq('seed reproducible', a.map((t) => t.numbers), b.map((t) => t.numbers));

  // 고정/제외수
  const rec2 = new E.Recommender(draws, st, { seed: 5 });
  const t2 = rec2.generate(6, 'balanced', { include: [7, 13], exclude: [1, 2, 3] });
  checks++;
  if (!t2.every((t) => t.numbers.includes(7) && t.numbers.includes(13)
      && ![1, 2, 3].some((n) => t.numbers.includes(n)))) {
    failures++;
    console.log('  [불일치] 고정수/제외수가 지켜지지 않음');
  }
}

invariants();

console.log(`\n검사 ${checks}건 중 불일치 ${failures}건`);
if (failures === 0) console.log('파이썬 엔진과 통계 수치가 완전히 일치합니다.');
process.exit(failures === 0 ? 0 : 1);
