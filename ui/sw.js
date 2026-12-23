/* تكنو تك ستوديو — service worker: offline shell + cache للأصول */
const VERSION = 'tt-v3';
const SHELL = [
  '/', '/index.html', '/offline.html', '/manifest.webmanifest',
  '/icons/icon-192.png', '/icons/icon-512.png', '/icons/apple-touch-icon.png',
  '/assets/fonts/Cairo-var.ttf', '/assets/fonts/Tajawal-Regular.ttf'
];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION)
    .then(c => Promise.allSettled(SHELL.map(u => c.add(u))))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== location.origin) return;

  // التنقل بين الصفحات: نت الأول، ولو النت قطع نرجّع الشل أو صفحة أوفلاين
  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).then(r => {
      const copy = r.clone();
      caches.open(VERSION).then(c => c.put('/index.html', copy)).catch(() => {});
      return r;
    }).catch(() => caches.match('/index.html').then(r => r || caches.match('/offline.html'))));
    return;
  }

  // الـAPI: نت دايمًا، ولو فشل نرجّع رسالة واضحة
  if (url.pathname.startsWith('/api/')) {
    e.respondWith(fetch(req).catch(() => new Response(
      JSON.stringify({ error: 'مفيش اتصال بالسيرفر', offline: true }),
      { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } })));
    return;
  }

  // الفيديوهات: نت مباشر (مش بنخزنها)
  if (url.pathname.startsWith('/files/')) return;

  // الأصول الثابتة: كاش أولًا مع تحديث في الخلفية
  e.respondWith(caches.match(req).then(hit => {
    const net = fetch(req).then(r => {
      if (r.ok) caches.open(VERSION).then(c => c.put(req, r.clone())).catch(() => {});
      return r;
    }).catch(() => hit);
    return hit || net;
  }));
});

self.addEventListener('message', e => {
  if (e.data === 'skipWaiting') self.skipWaiting();
});
