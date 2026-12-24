// Forward Fitness Team app service worker.
// The app itself opens from the copy on the phone, at once, and is refreshed in the background.
// rota.json is never kept here: the page fetches it and keeps its own locked copy for when there is no signal.
// Change the number in CACHE whenever index.html changes, so phones pick the new version up straight away.
const CACHE = 'ff-team-v8';
const CORE = ['./', 'index.html', 'manifest.webmanifest', 'fonts/cormorant.woff2', 'fonts/jost.woff2',
  'icons/ff-logo-192.png', 'icons/ff-logo-180.png', 'icons/ff-wordmark.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE.map(u => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

const keep = (key, res) => {
  if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(key, copy)); }
  return res;
};

self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin || url.pathname.endsWith('/rota.json')) return;

  if (req.mode === 'navigate') {
    const latest = fetch(url.origin + url.pathname, { cache: 'no-cache' }).then(res => keep('index.html', res));
    e.waitUntil(latest.catch(() => {}));
    e.respondWith(caches.match('index.html').then(hit => hit || latest));
    return;
  }
  e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => keep(req, res))));
});
