// Service worker: aplikace funguje i bez připojení u not, které už byly otevřené / uložené offline.
const SHELL = 'notovnik-shell-v11';
const FILES = 'notovnik-files-v1';  // stejné názvy používá app.js (offline skladby)
const API = 'notovnik-api-v1';
const SHELL_URLS = ['/', '/static/i18n.js', '/static/app.js', '/static/style.css', '/manifest.webmanifest',
  '/static/icon-180.png', '/static/icon-192.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(SHELL_URLS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(k => ![SHELL, FILES, API].includes(k)).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(req);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req);
    if (hit) return hit;
    throw err;
  }
}
async function cacheFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) cache.put(req, res.clone());
  return res;
}

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/files/') && url.pathname.endsWith('.jpg')) {
    e.respondWith(cacheFirst(e.request, FILES));
  } else if (url.pathname.startsWith('/api/') && !url.pathname.startsWith('/api/export') && url.pathname !== '/api/backup.zip') {
    e.respondWith(networkFirst(e.request, API));
  } else if (url.pathname === '/' || url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    e.respondWith(networkFirst(e.request, SHELL));
  }
});
