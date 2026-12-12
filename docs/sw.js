/* 서비스 워커 — 오프라인에서도 앱이 뜨도록 쉘을 캐시한다.
 *
 * html/css/js: 네트워크 우선. 온라인이면 항상 최신 코드를 받고, 오프라인일 때만
 *   캐시를 쓴다. 캐시 우선으로 두면 앱을 고쳐 배포해도 사용자 기기에 예전 화면이
 *   계속 남는다 (특히 카카오톡 같은 인앱 브라우저의 WebView 캐시가 끈질기다).
 * 아이콘·manifest: 캐시 우선. 바뀔 일이 거의 없고 용량이 크다.
 * 당첨번호 데이터: 네트워크 우선. 온라인이면 최신 회차, 오프라인이면 받아 둔 것.
 */
'use strict';

const VERSION = 'v6';
const SHELL_CACHE = `lotto-shell-${VERSION}`;
const DATA_CACHE = `lotto-data-${VERSION}`;

const SHELL_ASSETS = [
  './',
  './index.html',
  './style.css',
  './engine.js',
  './app.js',
  './manifest.webmanifest',
  './icon-192.png',
  './icon-512.png',
];

/** HTTP 캐시를 건너뛰고 받아서 캐시에 넣는다. 안 그러면 설치 때 예전 파일이 다시 박힌다. */
async function precache() {
  const cache = await caches.open(SHELL_CACHE);
  await Promise.all(SHELL_ASSETS.map(async (path) => {
    const res = await fetch(new Request(path, { cache: 'reload' }));
    if (res.ok) await cache.put(path, res);
  }));
}

self.addEventListener('install', (event) => {
  event.waitUntil(precache().then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys
          .filter((k) => k !== SHELL_CACHE && k !== DATA_CACHE)
          .map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

/** 네트워크를 먼저 쓰고, 받아온 건 캐시에 갱신해 둔다. 실패하면 캐시로 떨어진다. */
function networkFirst(req, cacheName, fallbackKey) {
  return fetch(req)
    .then((res) => {
      if (res.ok) {
        const copy = res.clone();
        caches.open(cacheName).then((c) => c.put(fallbackKey || req, copy));
      }
      return res;
    })
    .catch(() => caches.match(fallbackKey || req)
      .then((hit) => hit || Promise.reject(new Error('offline'))));
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // 당첨번호 데이터
  if (url.pathname.endsWith('/data/draws.json')) {
    event.respondWith(networkFirst(req, DATA_CACHE));
    return;
  }

  // 페이지 이동 — ?v=2 같은 쿼리가 붙어도 index.html 캐시를 쓰도록 키를 고정한다
  if (req.mode === 'navigate') {
    event.respondWith(networkFirst(req, SHELL_CACHE, './index.html'));
    return;
  }

  // 아이콘·manifest 는 캐시 우선
  if (/\.(png|webmanifest)$/.test(url.pathname)) {
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(SHELL_CACHE).then((c) => c.put(req, copy));
        }
        return res;
      }))
    );
    return;
  }

  // 나머지 코드(css/js)는 네트워크 우선
  event.respondWith(networkFirst(req, SHELL_CACHE));
});
