'use strict';
/* PWA offline shell: the interface only. The film (HLS), the API and the
   WebSocket always go to the network; nothing of the room is cached.
   The cache name carries the app version, so an upgrade drops the old shell. */
const VERSION = new URL(self.location.href).searchParams.get('v') || 'dev';
const CACHE = `cowatch-shell-${VERSION}`;
const SHELL = [
  '/',
  `/static/style.css?v=${VERSION}`,
  `/static/app.js?v=${VERSION}`,
  `/static/i18n.js?v=${VERSION}`,
  `/static/favicon.svg?v=${VERSION}`,
  '/manifest.webmanifest',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/hls/') ||
      url.pathname.startsWith('/fonts/') || url.pathname === '/ws') return;
  if (event.request.mode === 'navigate') {
    // Network first: the room page carries the gate state; the cached shell
    // only stands in while offline.
    event.respondWith(fetch(event.request).catch(() => caches.match('/')));
    return;
  }
  if (url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    event.respondWith(
      caches.match(event.request).then((hit) => hit || fetch(event.request).then((res) => {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(event.request, copy));
        return res;
      })));
  }
});
