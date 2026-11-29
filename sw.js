/* JobNews speed helper (service worker)
   - pages, scripts and logos open instantly from the phone's memory on the next visit,
     and are refreshed quietly in the background (stale-while-revalidate)
   - job list (jobs.json / schemes.json) and web pages: always try the internet first (fresh, corrected news),
     falls back to the saved copy when the network is slow (4 s) or offline
   - never touches: admin.html, the owner's health checks, the 13 MB AI model, other websites */
const VERSION = "jn-v22";
const MAX_ITEMS = 250;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== VERSION) await caches.delete(k);
  await self.clients.claim();
})()));

function skip(req, url) {
  if (req.method !== "GET" || url.origin !== location.origin) return true;
  if (req.cache === "no-store" || req.headers.has("authorization")) return true;
  if (/admin\.html$|\/sw\.js$|\/models\//.test(url.pathname)) return true;
  if (/[?&](hc|admin|fk|qa|nocache)=/.test(url.search)) return true;          // owner checks must see the live site
  if (req.referrer && /admin\.html/.test(req.referrer)) return true;
  return false;
}

async function trim(cache) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - MAX_ITEMS; i++) await cache.delete(keys[i]);
}

async function freshFirst(req, url) {
  const cache = await caches.open(VERSION);
  const key = url.origin + url.pathname;                  // ignore ?v=… so only one copy is kept
  const net = fetch(req).then(res => {
    if (res.ok) cache.put(key, res.clone());
    return res;
  });
  const timeout = new Promise(r => setTimeout(r, 4000));
  try {
    const first = await Promise.race([net, timeout]);
    if (first) return first;
    const saved = await cache.match(key);
    return saved || await net;
  } catch (e) {
    const saved = await cache.match(key);
    if (saved) return saved;
    throw e;
  }
}

async function savedFirst(event, req, url) {
  const cache = await caches.open(VERSION);
  const key = url.origin + url.pathname + (url.pathname.endsWith("/") ? "" : url.search.replace(/[?&]v=\d+/, ""));
  const saved = await cache.match(key);
  const net = fetch(req).then(async res => {
    if (res.ok && res.type === "basic") { await cache.put(key, res.clone()); trim(cache); }
    return res;
  }).catch(() => null);
  if (saved) { event.waitUntil(net); return saved; }
  const res = await net;
  return res || new Response("You are offline. Please check your internet and try again.", { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } });
}

self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (skip(req, url)) return;
  // job list and web pages: newest copy first (so a corrected detail is never hidden behind an old saved page)
  if (/\.json$/.test(url.pathname) || req.mode === "navigate" || /\.html$|\/$|config\.js$/.test(url.pathname)) e.respondWith(freshFirst(req, url));
  else e.respondWith(savedFirst(e, req, url));
});
