/* 서비스 워커 — 오프라인에서도 앱이 뜨도록 쉘을 캐시한다.
 *
 * 앱 쉘(html/css/js/아이콘): 캐시 우선 — 설치 후에는 네트워크 없이 바로 뜬다.
 * 당첨번호 데이터: 네트워크 우선 — 온라인이면 항상 최신 회차를 받고,
 *                  오프라인이면 마지막으로 받아 둔 데이터를 쓴다.
 */
'use strict';

const VERSION = 'v5';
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

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting())
  );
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

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // 당첨번호 데이터는 네트워크 우선
  if (url.pathname.endsWith('/data/draws.json')) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(DATA_CACHE).then((c) => c.put(req, copy));
          return res;
        })
        .catch(() => caches.match(req).then((hit) => hit || Promise.reject(new Error('offline'))))
    );
    return;
  }

  // 나머지(앱 쉘)는 캐시 우선
  event.respondWith(
    caches.match(req).then((hit) => {
      if (hit) return hit;
      return fetch(req).then((res) => {
        if (res.ok && res.type === 'basic') {
          const copy = res.clone();
          caches.open(SHELL_CACHE).then((c) => c.put(req, copy));
        }
        return res;
      });
    }).catch(() => caches.match('./index.html'))
  );
});
