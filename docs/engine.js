/* 로또 6/45 분석·추천 엔진 (브라우저용)
 *
 * lotto_picker/analysis.py + recommend.py 를 그대로 옮긴 것이다.
 * GitHub Pages 는 정적 파일만 서비스하므로 모든 계산을 브라우저에서 한다.
 *
 * 파이썬판과 통계 수치는 완전히 동일하다. 다만 난수 발생기가 달라서
 * 같은 시드를 넣어도 파이썬판과 같은 조합이 나오지는 않는다
 * (웹앱 안에서는 같은 시드 → 같은 결과가 보장된다).
 */
'use strict';

const LottoEngine = (() => {

  const MIN_NUM = 1;
  const MAX_NUM = 45;
  const ALL_NUMBERS = Array.from({ length: MAX_NUM }, (_, i) => i + 1);

  const SECTIONS = [
    ['1~10', 1, 10], ['11~20', 11, 20], ['21~30', 21, 30],
    ['31~40', 31, 40], ['41~45', 41, 45],
  ];
  const DECADE_SECTIONS = [
    ['1~9', 1, 9], ['10~19', 10, 19], ['20~29', 20, 29],
    ['30~39', 30, 39], ['40~45', 40, 45],
  ];
  const BAND_MODES = { color: SECTIONS, decade: DECADE_SECTIONS };
  const BAND_MODE_LABELS = {
    color: '색상 구간 (1~10 / 11~20 / 21~30 / 31~40 / 41~45)',
    decade: '십의 자리 (1~9 / 10~19 / 20~29 / 30~39 / 40~45)',
  };

  const STRATEGIES = {
    balanced: '균형형 — 최근 빈도·전체 빈도·미출현 기간을 함께 반영 (기본)',
    hot: '핫넘버형 — 최근 n회차에 자주 나온 번호에 가중',
    cold: '콜드넘버형 — 오래 안 나온 번호에 가중',
    pair: '궁합수형 — 최근 구간에서 동반 출현이 잦은 번호끼리 묶음',
    random: '완전무작위 — 통계 필터만 적용 (대조군)',
  };

  const RANDOM_EXPECTED_MATCHES = 36 / 45;
  const RANK_LABEL = { 1: '1등', 2: '2등', 3: '3등', 4: '4등', 5: '5등', 0: '미당첨' };

  // ---------------------------------------------------------------- 구간
  function bandsOf(mode) {
    const b = BAND_MODES[mode];
    if (!b) {
      throw new Error(`알 수 없는 구간 방식 '${mode}'. 사용 가능: ${Object.keys(BAND_MODES).join(', ')}`);
    }
    return b;
  }

  function bandIndex(n, bands) {
    for (let i = 0; i < bands.length; i++) {
      if (n >= bands[i][1] && n <= bands[i][2]) return i;
    }
    throw new Error(`범위를 벗어난 번호: ${n}`);
  }

  const sectionIndex = (n) => bandIndex(n, SECTIONS);

  // ---------------------------------------------------- 조합 단위 지표
  function oddCount(nums) {
    let c = 0;
    for (const n of nums) if (n % 2 === 1) c++;
    return c;
  }

  function consecutivePairs(nums) {
    const s = [...nums].sort((a, b) => a - b);
    let c = 0;
    for (let i = 1; i < s.length; i++) if (s[i] - s[i - 1] === 1) c++;
    return c;
  }

  function sectionSpread(nums) {
    const seen = new Set();
    for (const n of nums) seen.add(sectionIndex(n));
    return seen.size;
  }

  /** AC값: 모든 두 번호 차이의 서로 다른 값 개수 − 5 (0~10) */
  function acValue(nums) {
    const s = [...nums].sort((a, b) => a - b);
    const diffs = new Set();
    for (let i = 0; i < s.length; i++) {
      for (let j = i + 1; j < s.length; j++) diffs.add(s[j] - s[i]);
    }
    return diffs.size - (s.length - 1);
  }

  const sum = (nums) => nums.reduce((a, b) => a + b, 0);

  // ---------------------------------------------------------------- 통계
  function fmean(xs) {
    return xs.reduce((a, b) => a + b, 0) / xs.length;
  }

  /** 모집단 표준편차 (파이썬 statistics.pstdev 와 동일) */
  function pstdev(xs) {
    const m = fmean(xs);
    return Math.sqrt(xs.reduce((a, x) => a + (x - m) ** 2, 0) / xs.length);
  }

  /**
   * 전체 이력 + 최근 recentN 회차 기준 통계.
   * draws: [{drawNo, date, numbers:[6], bonus}] (회차 오름차순)
   */
  function analyze(draws, recentN = 50) {
    if (!draws || draws.length === 0) throw new Error('분석할 데이터가 없습니다.');

    const n = draws.length;
    recentN = Math.max(1, Math.min(recentN, n));
    const recent = draws.slice(n - recentN);

    const zeros = () => { const o = {}; for (const k of ALL_NUMBERS) o[k] = 0; return o; };
    const st = {
      totalDraws: n,
      firstDrawNo: draws[0].drawNo,
      lastDrawNo: draws[n - 1].drawNo,
      recentN,
      freqAll: zeros(),
      freqRecent: zeros(),
      gaps: {},
      bonusFreq: {},
      oddDist: {},
      sectionDist: {},
      spreadDist: {},
      consecutiveDist: {},
      carryoverDist: {},
      acDist: {},
      lastDigitDist: {},
      sums: [],
      pairCounts: new Map(),   // "a,b" -> count
    };

    const bump = (obj, key) => { obj[key] = (obj[key] || 0) + 1; };
    const lastSeen = {};
    let prev = null;

    for (let idx = 0; idx < n; idx++) {
      const nums = draws[idx].numbers;
      for (const v of nums) st.freqAll[v]++;
      bump(st.bonusFreq, draws[idx].bonus);
      st.sums.push(sum(nums));
      bump(st.oddDist, oddCount(nums));
      bump(st.spreadDist, sectionSpread(nums));
      bump(st.consecutiveDist, consecutivePairs(nums));
      bump(st.acDist, acValue(nums));
      for (const v of nums) {
        bump(st.sectionDist, sectionIndex(v));
        bump(st.lastDigitDist, v % 10);
        lastSeen[v] = idx;
      }
      if (prev !== null) {
        let overlap = 0;
        for (const v of nums) if (prev.has(v)) overlap++;
        bump(st.carryoverDist, overlap);
      }
      prev = new Set(nums);
    }

    for (const d of recent) {
      const nums = d.numbers;
      for (const v of nums) st.freqRecent[v]++;
      for (let i = 0; i < nums.length; i++) {
        for (let j = i + 1; j < nums.length; j++) {
          const key = `${nums[i]},${nums[j]}`;
          st.pairCounts.set(key, (st.pairCounts.get(key) || 0) + 1);
        }
      }
    }

    const lastIdx = n - 1;
    for (const v of ALL_NUMBERS) {
      st.gaps[v] = (v in lastSeen) ? lastIdx - lastSeen[v] : n;
    }

    // --- 파생 지표 -------------------------------------------------
    st.sumMean = fmean(st.sums);
    st.sumStdev = pstdev(st.sums);
    st.sumRange = (coverage = 0.80) => {
      const s = [...st.sums].sort((a, b) => a - b);
      const tail = (1.0 - coverage) / 2.0;
      const lo = s[Math.floor(s.length * tail)];
      const hi = s[Math.min(s.length - 1, Math.floor(s.length * (1.0 - tail)))];
      return [lo, hi];
    };
    st.hot = (k = 10) => ALL_NUMBERS
      .map((v) => [v, st.freqRecent[v]])
      .sort((a, b) => (b[1] - a[1]) || (a[0] - b[0]))
      .slice(0, k);
    st.cold = (k = 10) => ALL_NUMBERS
      .map((v) => [v, st.freqRecent[v]])
      .sort((a, b) => (a[1] - b[1]) || (a[0] - b[0]))
      .slice(0, k);
    st.longestAbsent = (k = 10) => ALL_NUMBERS
      .map((v) => [v, st.gaps[v]])
      .sort((a, b) => (b[1] - a[1]) || (a[0] - b[0]))
      .slice(0, k);
    st.topPairs = (k = 10) => [...st.pairCounts.entries()]
      .map(([key, c]) => { const [a, b] = key.split(',').map(Number); return [a, b, c]; })
      .sort((x, y) => (y[2] - x[2]) || (x[0] - y[0]) || (x[1] - y[1]))
      .slice(0, k);
    return st;
  }

  /** 번호 -> 함께 나온 번호별 횟수 */
  function partnerMap(draws) {
    const m = new Map();
    for (const v of ALL_NUMBERS) m.set(v, new Map());
    for (const d of draws) {
      for (const a of d.numbers) {
        const row = m.get(a);
        for (const b of d.numbers) {
          if (a !== b) row.set(b, (row.get(b) || 0) + 1);
        }
      }
    }
    return m;
  }

  function rankOf(picked, draw) {
    const set = new Set(picked);
    const winning = new Set(draw.numbers);
    let matched = 0;
    for (const v of set) if (winning.has(v)) matched++;
    const hasBonus = set.has(draw.bonus);
    if (matched === 6) return 1;
    if (matched === 5 && hasBonus) return 2;
    if (matched === 5) return 3;
    if (matched === 4) return 4;
    if (matched === 3) return 5;
    return 0;
  }

  // ---------------------------------------------------------------- 난수
  /** 문자열 시드 -> 32bit 해시 4개 (cyrb128) */
  function cyrb128(str) {
    let h1 = 1779033703, h2 = 3144134277, h3 = 1013904242, h4 = 2773480762;
    for (let i = 0; i < str.length; i++) {
      const k = str.charCodeAt(i);
      h1 = h2 ^ Math.imul(h1 ^ k, 597399067);
      h2 = h3 ^ Math.imul(h2 ^ k, 2869860233);
      h3 = h4 ^ Math.imul(h3 ^ k, 951274213);
      h4 = h1 ^ Math.imul(h4 ^ k, 2716044179);
    }
    h1 = Math.imul(h3 ^ (h1 >>> 18), 597399067);
    h2 = Math.imul(h4 ^ (h2 >>> 22), 2869860233);
    h3 = Math.imul(h1 ^ (h3 >>> 17), 951274213);
    h4 = Math.imul(h2 ^ (h4 >>> 19), 2716044179);
    return [(h1 ^ h2 ^ h3 ^ h4) >>> 0, (h2 ^ h1) >>> 0, (h3 ^ h1) >>> 0, (h4 ^ h1) >>> 0];
  }

  /** sfc32 PRNG — 시드가 같으면 항상 같은 수열 */
  function makeRng(seed) {
    if (seed === null || seed === undefined || seed === '') {
      return Math.random;
    }
    let [a, b, c, d] = cyrb128(String(seed));
    return function () {
      a >>>= 0; b >>>= 0; c >>>= 0; d >>>= 0;
      let t = (a + b) | 0;
      a = b ^ (b >>> 9);
      b = (c + (c << 3)) | 0;
      c = (c << 21) | (c >>> 11);
      d = (d + 1) | 0;
      t = (t + d) | 0;
      c = (c + t) | 0;
      return (t >>> 0) / 4294967296;
    };
  }

  // ------------------------------------------------------------ 가중치
  function normalize(values) {
    let lo = Infinity, hi = -Infinity;
    for (const v of Object.values(values)) { if (v < lo) lo = v; if (v > hi) hi = v; }
    const out = {};
    if (hi - lo < 1e-12) {
      for (const k of Object.keys(values)) out[k] = 0.5;
      return out;
    }
    for (const [k, v] of Object.entries(values)) out[k] = (v - lo) / (hi - lo);
    return out;
  }

  function buildWeights(st, strategy, intensity = 1.0) {
    const pick = (src) => { const o = {}; for (const n of ALL_NUMBERS) o[n] = src[n]; return o; };
    const recent = normalize(pick(st.freqRecent));
    const overall = normalize(pick(st.freqAll));
    const gap = normalize(pick(st.gaps));

    const score = {};
    for (const n of ALL_NUMBERS) {
      if (strategy === 'hot') score[n] = 0.75 * recent[n] + 0.25 * overall[n];
      else if (strategy === 'cold') score[n] = 0.60 * gap[n] + 0.40 * (1.0 - recent[n]);
      else if (strategy === 'balanced') score[n] = 0.45 * recent[n] + 0.25 * overall[n] + 0.30 * gap[n];
      else if (strategy === 'pair' || strategy === 'random') score[n] = 0.5;
      else throw new Error(`알 수 없는 전략: ${strategy}`);
    }
    const w = {};
    for (const n of ALL_NUMBERS) {
      w[n] = Math.max(0.05, 1.0 + intensity * (score[n] - 0.5) * 2.0);
    }
    return w;
  }

  /** 비복원 가중 추출 (Efraimidis–Spirakis): key = u^(1/w) 상위 k개 */
  function weightedSample(weights, k, rng) {
    const keys = [];
    for (const [nStr, w] of Object.entries(weights)) {
      const u = rng() || 1e-12;
      keys.push([Math.pow(u, 1.0 / w), Number(nStr)]);
    }
    keys.sort((a, b) => b[0] - a[0]);
    return keys.slice(0, k).map((x) => x[1]).sort((a, b) => a - b);
  }

  // -------------------------------------------------------------- 필터
  function filtersFromStats(st, coverage = 0.80) {
    const [lo, hi] = st.sumRange(coverage);
    return {
      sumMin: lo, sumMax: hi,
      oddMin: 2, oddMax: 4,
      maxConsecutivePairs: 1,
      minSectionSpread: 3,
      minAc: 7,
      maxOverlapLast: 3,
      excludePastWinners: true,
    };
  }

  function openFilters() {
    return {
      sumMin: 21, sumMax: 255,
      oddMin: 0, oddMax: 6,
      maxConsecutivePairs: 5,
      minSectionSpread: 1,
      minAc: 0,
      maxOverlapLast: 6,
      excludePastWinners: false,
    };
  }

  function accepts(f, nums, lastDraw, pastCombos) {
    const total = sum(nums);
    if (total < f.sumMin || total > f.sumMax) return false;
    const odds = oddCount(nums);
    if (odds < f.oddMin || odds > f.oddMax) return false;
    if (consecutivePairs(nums) > f.maxConsecutivePairs) return false;
    if (sectionSpread(nums) < f.minSectionSpread) return false;
    if (acValue(nums) < f.minAc) return false;
    if (lastDraw) {
      let overlap = 0;
      for (const v of nums) if (lastDraw.has(v)) overlap++;
      if (overlap > f.maxOverlapLast) return false;
    }
    if (f.excludePastWinners && pastCombos && pastCombos.has(nums.join(','))) return false;
    return true;
  }

  // --------------------------------------------------------- 추천기
  class Recommender {
    constructor(draws, st, { filters = null, seed = null } = {}) {
      this.draws = draws;
      this.st = st;
      this.filters = filters || filtersFromStats(st);
      this.seed = seed;
      this.rng = makeRng(seed);
      this.lastDraw = new Set(draws[draws.length - 1].numbers);
      this.pastCombos = new Set(draws.map((d) => [...d.numbers].sort((a, b) => a - b).join(',')));
      this.partners = partnerMap(draws.slice(Math.max(0, draws.length - st.recentN)));
      this.include = new Set();
      this.exclude = new Set();
      this.bandPool = [];
      this.quotaNeed = [];
      this.effectiveFilters = this.filters;
      this.relaxedCount = 0;
    }

    pool(strategy, intensity) {
      const weights = buildWeights(this.st, strategy, intensity);
      const out = {};
      for (const n of ALL_NUMBERS) {
        if (!this.exclude.has(n) && !this.include.has(n)) out[n] = weights[n];
      }
      return out;
    }

    roulette(weights) {
      let total = 0;
      for (const w of Object.values(weights)) total += w;
      const r = this.rng() * total;
      let acc = 0;
      const entries = Object.entries(weights);
      for (const [n, w] of entries) {
        acc += w;
        if (acc >= r) return Number(n);
      }
      return Number(entries[entries.length - 1][0]);
    }

    drawCandidate(strategy, intensity) {
      if (this.quotaNeed.length) return this.drawQuotaCandidate(strategy, intensity);
      if (strategy === 'pair') return this.drawPairCandidate(intensity);
      const need = 6 - this.include.size;
      const picked = weightedSample(this.pool(strategy, intensity), need, this.rng);
      return [...new Set([...picked, ...this.include])].sort((a, b) => a - b);
    }

    drawPairCandidate(intensity) {
      const picked = new Set(this.include);
      if (picked.size < 2) {
        for (const v of weightedSample(this.pool('balanced', intensity), 2 - picked.size, this.rng)) {
          picked.add(v);
        }
      }
      while (picked.size < 6) {
        const cand = {};
        for (const n of ALL_NUMBERS) {
          if (picked.has(n) || this.exclude.has(n)) continue;
          let affinity = 0;
          for (const s of picked) affinity += this.partners.get(s).get(n) || 0;
          cand[n] = 1.0 + intensity * affinity;
        }
        picked.add(this.roulette(cand));
      }
      return [...picked].sort((a, b) => a - b);
    }

    drawQuotaCandidate(strategy, intensity) {
      if (strategy === 'pair') return this.drawQuotaPairCandidate(intensity);
      const weights = buildWeights(this.st, strategy, intensity);
      const picked = new Set(this.include);
      for (let i = 0; i < this.quotaNeed.length; i++) {
        const need = this.quotaNeed[i];
        if (need <= 0) continue;
        const sub = {};
        for (const n of this.bandPool[i]) sub[n] = weights[n];
        for (const v of weightedSample(sub, need, this.rng)) picked.add(v);
      }
      return [...picked].sort((a, b) => a - b);
    }

    drawQuotaPairCandidate(intensity) {
      const picked = new Set(this.include);
      const slots = [];
      for (let i = 0; i < this.quotaNeed.length; i++) {
        for (let k = 0; k < this.quotaNeed[i]; k++) slots.push(i);
      }
      // Fisher-Yates
      for (let i = slots.length - 1; i > 0; i--) {
        const j = Math.floor(this.rng() * (i + 1));
        [slots[i], slots[j]] = [slots[j], slots[i]];
      }
      for (const i of slots) {
        const cand = {};
        for (const n of this.bandPool[i]) {
          if (picked.has(n)) continue;
          let affinity = 0;
          for (const s of picked) affinity += this.partners.get(s).get(n) || 0;
          cand[n] = 1.0 + intensity * affinity;
        }
        picked.add(this.roulette(cand));
      }
      return [...picked].sort((a, b) => a - b);
    }

    setupQuota(sectionQuota, bandMode) {
      const bands = bandsOf(bandMode);
      const quota = sectionQuota.map((x) => Number(x));
      if (quota.length !== bands.length) {
        throw new Error(`구간 개수는 ${bands.length}개를 지정해야 합니다.`);
      }
      if (quota.some((q) => !Number.isInteger(q) || q < 0)) {
        throw new Error('구간별 개수는 0 이상의 정수여야 합니다.');
      }
      const total = quota.reduce((a, b) => a + b, 0);
      if (total !== 6) {
        throw new Error(`구간별 개수의 합이 6이어야 합니다 (현재 ${total}개).`);
      }

      this.bandPool = [];
      this.quotaNeed = [];
      for (let i = 0; i < bands.length; i++) {
        const [label, lo, hi] = bands[i];
        let incHere = 0;
        for (const n of this.include) if (n >= lo && n <= hi) incHere++;
        if (incHere > quota[i]) {
          throw new Error(`${label} 구간의 고정수가 ${incHere}개인데 지정한 개수는 ${quota[i]}개입니다.`);
        }
        const p = [];
        for (let n = lo; n <= hi; n++) {
          if (!this.exclude.has(n) && !this.include.has(n)) p.push(n);
        }
        const need = quota[i] - incHere;
        if (p.length < need) {
          throw new Error(
            `${label} 구간에서 ${quota[i]}개를 뽑을 수 없습니다. `
            + `제외하고 남은 번호가 ${p.length + incHere}개뿐입니다.`);
        }
        this.bandPool.push(p);
        this.quotaNeed.push(need);
      }
    }

    generate(count = 5, strategy = 'balanced', {
      intensity = 1.0,
      applyFilters = true,
      maxAttemptsPerTicket = 3000,
      avoidDuplicates = true,
      include = null,
      exclude = null,
      sectionQuota = null,
      bandMode = 'decade',
    } = {}) {
      if (!(strategy in STRATEGIES)) {
        throw new Error(`알 수 없는 전략 '${strategy}'. 사용 가능: ${Object.keys(STRATEGIES).join(', ')}`);
      }
      this.include = new Set(include || []);
      this.exclude = new Set([...(exclude || [])].filter((n) => !this.include.has(n)));
      if (this.include.size > 6) throw new Error('고정 번호는 최대 6개까지 지정할 수 있습니다.');
      if (MAX_NUM - this.exclude.size < 6) throw new Error('제외 번호가 너무 많아 6개를 뽑을 수 없습니다.');

      if (sectionQuota === null) {
        this.bandPool = [];
        this.quotaNeed = [];
        this.effectiveFilters = this.filters;
      } else {
        this.setupQuota(sectionQuota, bandMode);
        // 구간 배분을 직접 지정했으므로 구간 분산 필터는 의미가 없다.
        this.effectiveFilters = { ...this.filters, minSectionSpread: 1 };
      }

      if (this.seed !== null && this.seed !== undefined && this.seed !== '') {
        // 같은 시드라도 전략이 다르면 다른 난수열을 쓴다.
        this.rng = makeRng(`${this.seed}:${strategy}`);
      }

      const tickets = [];
      const seen = new Set();
      this.relaxedCount = 0;

      for (let t = 0; t < count; t++) {
        let chosen = null;
        for (let attempt = 0; attempt < maxAttemptsPerTicket; attempt++) {
          const cand = this.drawCandidate(strategy, intensity);
          const key = cand.join(',');
          if (avoidDuplicates && seen.has(key)) continue;
          if (applyFilters && !accepts(this.effectiveFilters, cand, this.lastDraw, this.pastCombos)) continue;
          chosen = cand;
          break;
        }
        if (chosen === null) {
          chosen = this.drawCandidate(strategy, intensity);
          this.relaxedCount++;
        }
        seen.add(chosen.join(','));
        tickets.push(describeTicket(chosen, strategy));
      }
      return tickets;
    }
  }

  function describeTicket(numbers, strategy) {
    const odds = oddCount(numbers);
    return {
      numbers,
      strategy,
      sum: sum(numbers),
      odds,
      evens: 6 - odds,
      spread: sectionSpread(numbers),
      runs: consecutivePairs(numbers),
      ac: acValue(numbers),
    };
  }

  // ------------------------------------------------------------ 백테스트
  /**
   * 각 과거 회차 시점에서 '그 회차 직전까지의 데이터만' 써서 번호를 만들고
   * 실제 당첨번호와 비교한다. onProgress 로 진행률을 돌려준다.
   */
  function backtest(draws, strategy, {
    testDraws = 30,
    ticketsPerDraw = 10,
    recentN = 50,
    intensity = 1.0,
    applyFilters = true,
    seed = 42,
    minHistory = 100,
  } = {}) {
    if (draws.length < minHistory + 1) {
      throw new Error(`백테스트에는 최소 ${minHistory + 1}회차 데이터가 필요합니다.`);
    }
    const n = Math.min(testDraws, draws.length - minHistory);
    const matches = [];
    const ranks = {};
    const start = draws.length - n;

    for (let i = start; i < draws.length; i++) {
      const history = draws.slice(0, i);
      const target = draws[i];
      const st = analyze(history, recentN);
      const rec = new Recommender(history, st, {
        filters: applyFilters ? filtersFromStats(st) : openFilters(),
        seed: seed === null ? null : seed + i,
      });
      const tickets = rec.generate(ticketsPerDraw, strategy, {
        intensity, applyFilters, avoidDuplicates: false,
      });
      const winning = new Set(target.numbers);
      for (const t of tickets) {
        let m = 0;
        for (const v of t.numbers) if (winning.has(v)) m++;
        matches.push(m);
        const r = rankOf(t.numbers, target);
        ranks[r] = (ranks[r] || 0) + 1;
      }
    }

    const mean = fmean(matches);
    const sd = matches.length > 1 ? pstdev(matches) : 0;
    const se = sd / Math.sqrt(matches.length);
    const dist = {};
    for (const m of matches) dist[m] = (dist[m] || 0) + 1;
    let wins = 0;
    for (const [r, c] of Object.entries(ranks)) if (Number(r) > 0) wins += c;

    return {
      strategy,
      label: STRATEGIES[strategy],
      drawsTested: n,
      ticketsPerDraw,
      totalTickets: matches.length,
      meanMatches: mean,
      delta: mean - RANDOM_EXPECTED_MATCHES,
      z: se > 0 ? (mean - RANDOM_EXPECTED_MATCHES) / se : 0,
      m3: Object.entries(dist).filter(([k]) => +k >= 3).reduce((a, [, c]) => a + c, 0),
      m4: Object.entries(dist).filter(([k]) => +k >= 4).reduce((a, [, c]) => a + c, 0),
      m5: Object.entries(dist).filter(([k]) => +k >= 5).reduce((a, [, c]) => a + c, 0),
      winRate: matches.length ? (wins / matches.length) * 100 : 0,
    };
  }

  // ------------------------------------------------------------ 데이터 적재
  /** draws.json 의 배열 형식을 객체로 변환 */
  function parseDraws(payload) {
    const draws = payload.draws.map((row) => ({
      drawNo: row[0],
      date: row[1],
      numbers: row.slice(2, 8),
      bonus: row[8],
    }));
    draws.sort((a, b) => a.drawNo - b.drawNo);
    return draws;
  }

  function sumHistogram(sums, bucket = 10) {
    const lo = Math.floor(Math.min(...sums) / bucket) * bucket;
    const hi = Math.floor(Math.max(...sums) / bucket) * bucket + bucket;
    const buckets = new Map();
    for (let b = lo; b < hi; b += bucket) buckets.set(b, 0);
    for (const s of sums) {
      const b = Math.floor(s / bucket) * bucket;
      buckets.set(b, buckets.get(b) + 1);
    }
    return [...buckets.entries()].map(([b, c]) => ({ key: `${b}~${b + bucket - 1}`, count: c }));
  }

  return {
    MIN_NUM, MAX_NUM, ALL_NUMBERS,
    SECTIONS, DECADE_SECTIONS, BAND_MODES, BAND_MODE_LABELS,
    STRATEGIES, RANDOM_EXPECTED_MATCHES, RANK_LABEL,
    bandsOf, bandIndex, sectionIndex,
    oddCount, consecutivePairs, sectionSpread, acValue, sum,
    fmean, pstdev, analyze, partnerMap, rankOf,
    makeRng, buildWeights, weightedSample,
    filtersFromStats, openFilters, accepts,
    Recommender, describeTicket, backtest,
    parseDraws, sumHistogram,
  };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = LottoEngine;
