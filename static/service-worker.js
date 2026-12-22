const CACHE_NAME = 'karate-club-shell-v16';
const APP_SHELL = [
  '/student/login',
  '/student/register',
  '/instructor/login',
  '/instructor/register',
  '/static/styles.css',
  '/static/auth.js',
  '/static/phone-countries.json',
  '/static/icon.svg',
  '/static/manifest.webmanifest',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(
      keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)),
    )),
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const requestUrl = new URL(event.request.url);
  if (event.request.method !== 'GET' || requestUrl.origin !== self.location.origin) return;
  if (requestUrl.pathname.startsWith('/api/')) return;

  if (requestUrl.pathname.startsWith('/static/')) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response.ok) {
            event.waitUntil(
              caches.open(CACHE_NAME)
                .then((cache) => cache.put(event.request, response.clone()))
                .catch((error) => console.error('Could not update cached asset.', error)),
            );
          }
          return response;
        })
        .catch(async (error) => {
          const cached = await caches.match(event.request);
          if (cached) return cached;
          throw error;
        }),
    );
    return;
  }

  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request)
        .catch(async () => (await caches.match(event.request)) || caches.match('/student/login')),
    );
  }
});
