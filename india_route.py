"""
India route – reading official websites that block computers outside India.

Many Assam / Indian government websites (APSC, Gauhati High Court, DHS, NHM, DME, DEE, Assam Rifles, AIIMS
Guwahati, many colleges …) do not answer computers outside India. GitHub's robot runs in the USA, so it cannot
open them, even though every visitor in India can.

Every read of an official website goes through fetch() here:
  1. direct – the normal way.
  2. INDIA_PROXY  (optional GitHub secret)  – any proxy with an Indian address, e.g. http://user:pass@1.2.3.4:8080
  3. PROXY_API_URL (optional GitHub secret) – a "scraper API" link with {url} in it and an Indian country set,
                                               e.g. https://api.scraperapi.com/?api_key=KEY&country_code=in&url={url}
  4. India helper – india_helper.py runs on ANY computer / phone / free cloud computer in India. It reads the
     list india_urls.json (written here: every official page the robot could not open), opens those pages from
     India and uploads them to the repository folder india_cache/. The robot then reads them from there.
If all of them fail, the old behaviour stays: the job comes from the job websites (they are read every 30 min).
"""
import hashlib
import json
import os
import re
import threading
import urllib.parse
import urllib.request
import ssl
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
HERE = os.path.dirname(os.path.abspath(__file__))
WANT_FILE = os.path.join(HERE, "india_urls.json")
CACHE_DIR = os.path.join(HERE, "india_cache")
MAX_WANT = 150                    # pages the helper is asked to open (newest first)
WANT_DAYS = 3                     # a page nobody needed for 3 days is dropped from the list
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE
_lock = threading.Lock()
_wants = {}                       # url -> why (this run)
_stats = {"direct": 0, "proxy": 0, "helper": 0, "failed": 0}
_index = None

# Indian official-looking hosts only (job websites that fail are a different problem – they are not sent to India)
INDIAN = re.compile(r"\.(gov\.in|nic\.in|ac\.in|edu\.in|res\.in|org\.in|ernet\.in|co\.in|in)$|(^|\.)(assam|apsc|aiims|nhm)\.", re.I)


def key(url):
    return hashlib.sha1(url.encode("utf-8", "ignore")).hexdigest()[:20]


def _indian(url):
    h = (urllib.parse.urlsplit(url).hostname or "").lower()
    if not h or not INDIAN.search(h):
        return False
    try:
        import official_link                     # job websites / news sites are never sent to the India helper
        return not official_link.not_official(url)
    except Exception:
        return True


def want(url, why=""):
    if url.startswith(("http://", "https://")) and _indian(url):
        with _lock:
            _wants[url] = why or _wants.get(url) or "page"


def _load_index():
    global _index
    if _index is None:
        try:
            with open(os.path.join(CACHE_DIR, "_index.json"), encoding="utf-8") as f:
                _index = json.load(f)
        except Exception:
            _index = {}
    return _index


def from_helper(url, max_age_h=12):
    """(text, kind, fetched_at) uploaded by the India helper, or None"""
    it = (_load_index().get("items") or {}).get(url)
    if not it or it.get("err"):
        return None
    try:
        t = datetime.fromisoformat(it.get("t", ""))
        if datetime.now(IST) - t > timedelta(hours=max_age_h):
            return None
        with open(os.path.join(CACHE_DIR, it["f"]), encoding="utf-8") as f:
            return f.read(), it.get("kind", "html"), it.get("t")
    except Exception:
        return None


def _via_proxy(url, timeout):
    """(bytes, content_type, final_url) through INDIA_PROXY / PROXY_API_URL, or None"""
    px = os.environ.get("INDIA_PROXY", "").strip()
    api = os.environ.get("PROXY_API_URL", "").strip()
    hdr = {"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9", "Accept": "*/*"}
    if px:
        try:
            op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px}),
                                             urllib.request.HTTPSHandler(context=_CTX))
            with op.open(urllib.request.Request(url, headers=hdr), timeout=max(timeout, 25)) as r:
                return r.read(3_000_000), (r.headers.get("Content-Type") or "").lower(), r.geturl()
        except Exception:
            pass
    if api and "{url}" in api:
        try:
            u = api.replace("{url}", urllib.parse.quote(url, safe=""))
            with urllib.request.urlopen(urllib.request.Request(u, headers=hdr), timeout=max(timeout, 60), context=_CTX) as r:
                return r.read(3_000_000), (r.headers.get("Content-Type") or "").lower(), url
        except Exception:
            pass
    return None


def fetch(url, direct, timeout=15, max_age_h=12, why="page"):
    """direct() is the caller's normal read. Returns ("direct", value) or (route, (bytes, content_type, final_url)).
    Raises the direct error when no route works."""
    try:
        v = direct()
        with _lock:
            _stats["direct"] += 1
        return "direct", v
    except Exception as e:
        err = e
    if not _indian(url):
        raise err
    want(url, why)
    r = _via_proxy(url, timeout)
    if r:
        with _lock:
            _stats["proxy"] += 1
        return "proxy", r
    c = from_helper(url, max_age_h)
    if c:
        text, kind, _ = c
        with _lock:
            _stats["helper"] += 1
        return "helper", (text.encode("utf-8"), "text/plain; x-india-helper=1" if kind == "text" else "text/html", url)
    with _lock:
        _stats["failed"] += 1
    raise err


def save(log=print):
    """Writes india_urls.json (the helper's to-do list) and logs what came from India."""
    now = datetime.now(IST)
    try:
        with open(WANT_FILE, encoding="utf-8") as f:
            old = json.load(f)
    except Exception:
        old = {}
    before = json.dumps(old.get("urls") or {}, sort_keys=True)
    urls = {u: dict(e) for u, e in (old.get("urls") or {}).items()
            if isinstance(e, dict) and _indian(u)}          # copy (never change the old list in place) + drop job websites
    with _lock:
        for u, why in _wants.items():
            e = urls.get(u) or {"since": now.isoformat(timespec="seconds")}
            e["last"] = now.isoformat(timespec="seconds")
            e["why"] = why
            urls[u] = e
    cut = (now - timedelta(days=WANT_DAYS)).isoformat()
    urls = {u: e for u, e in urls.items() if e.get("last", "") >= cut}
    keep = sorted(urls.items(), key=lambda kv: kv[1].get("last", ""), reverse=True)
    keep = sorted(keep, key=lambda kv: 0 if kv[1].get("why") == "official" else 1)[:MAX_WANT]
    data = {"note": "Pages the robot could not open from outside India – india_helper.py opens them from India.",
            "updatedAt": now.isoformat(timespec="seconds"), "urls": dict(keep)}
    if json.dumps(data["urls"], sort_keys=True) != before:
        try:
            with open(WANT_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=0)
        except OSError:
            pass
    idx = _load_index()
    up = idx.get("updatedAt", "")
    try:
        age = (now - datetime.fromisoformat(up)).total_seconds() / 3600 if up else None
    except ValueError:
        age = None
    helper = ("India helper: last upload " + (f"{age:.1f} h ago" if age is not None else "never") +
              f" ({len(idx.get('items') or {})} pages)")
    px = "India proxy: ON" if (os.environ.get("INDIA_PROXY") or os.environ.get("PROXY_API_URL")) else "India proxy: off"
    log(f"India route: {_stats['direct']} opened directly · {_stats['proxy']} via India proxy · {_stats['helper']} from the "
        f"India helper · {_stats['failed']} blocked · {len(data['urls'])} pages on the helper's list · {helper} · {px}")
    return {"helperAge": age, "helperPages": len(idx.get("items") or {}), "want": len(data["urls"]), **_stats}
