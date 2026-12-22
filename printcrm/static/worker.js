// The server supplies a release-specific cache name and exact static asset list.
self.addEventListener('install', (event) =>
  event.waitUntil(
    caches
      .open(cacheName)
      .then((cache) => cache.addAll(shell))
      .then(() => self.skipWaiting()),
  ),
)
self.addEventListener('activate', (event) =>
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (key.startsWith('printcrm-shell-') && key !== cacheName) await caches.delete(key)
      await self.clients.claim()
    })(),
  ),
)
self.addEventListener('fetch', (event) => {
  const req = event.request,
    u = new URL(req.url)
  if (
    req.method !== 'GET' ||
    u.origin !== location.origin ||
    !shell.includes(u.pathname) ||
    (u.search &&
      !(/^\?v=\d+$/.test(u.search) && ['/icon/192.png', '/icon/512.png', '/logo.png'].includes(u.pathname)))
  )
    return
  event.respondWith(fetch(req).catch(async () => (await caches.open(cacheName)).match(u.pathname)))
})
