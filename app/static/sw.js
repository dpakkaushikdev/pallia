// The service worker that makes the site installable as an app (served at /sw.js, see app/main.py).
// It keeps nothing but the offline page: no data, no scripts, so every push still reaches everyone at
// once. When a page is opened with no network, it shows /static/offline.html instead of Chrome's error.
const OFFLINE_CACHE = "pallia-offline-v1";
const OFFLINE_PAGE = "/static/offline.html";

self.addEventListener("install", event => {
  event.waitUntil(caches.open(OFFLINE_CACHE).then(cache => cache.add(OFFLINE_PAGE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== OFFLINE_CACHE && key !== "eee-thumbs-v1").map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", event => {
  if (event.request.mode !== "navigate") return;   // data, scripts and pictures go straight to the network
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE_PAGE)));
});
