"""
JobNews – SECOND OPINION for every last date (cross-check).

date_check.py reads the date from the page the post came from. This module checks that date again
against two independent places:

  1. the OFFICIAL notice itself (the official PDF / page linked in the post – PDFs are read too)
  2. other job-news websites that wrote about the SAME recruitment (searched by title)

Rules (safety first – a wrong date can cost someone a job):
  * official notice says the same date            → ✔ "matches the official notice"   (doff = 1)
  * other websites say the same date               → ✔ "same date on N other websites" (dm = N)
  * official notice / other websites say ANOTHER date and nothing supports our date
                                                   → ⚠️ NOT confirmed (dv = 0), both dates shown,
                                                     owner gets it in Dashboard → 📅 Dates and by Gmail
  * we had no date, but the official notice (or 2 other websites agreeing) has one → that date is used
  * 2+ other websites agree on a LATER date and say "extended" → the extended date is used
  * the START date gets the same treatment (apply_start): official notice / other websites agree → ✔,
    a different start date → ⚠️ "start date not confirmed" + owner alert; a missing start date is filled
    only from the official notice or from 2+ websites that agree

Results are kept in cross_cache.json so each post is searched at most once a day.
Public fields written into jobs.json: dm (number of other websites that agree), doff (1 = official notice agrees),
dxw (witness summary for the owner, removed again before the site shows it – see update_jobs.py).
"""
import io
import time
import json
import os
import re
import ssl
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, date

import date_check as D

CACHE_NAME = "cross_cache.json"
# OWNER'S COMMAND (29 Nov 2026): deep check EVERYTHING – go inside every post / notice and read it to the end.
# No fixed limit any more: posts are searched one batch after another until the time budget of this run is used;
# whatever is left is done first in the next run (never-checked → closing soon → not confirmed).
MAX_POSTS = int(os.environ.get("JN_CROSS_MAX") or 0)                # 0 = no limit (only the time budget)
BUDGET_S = int(os.environ.get("JN_CROSS_BUDGET") or 480)            # seconds of deep searching per run
DEEP_DAYS = 50                                                      # inside reading goes back this many days on every website
PDF_PAGES = 300                                                     # official PDFs are read to the end (safety stop at 300 pages)
RECHECK_H = 24              # open posts: search again after 24 hours (extensions!)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

WITNESSES = [
    {"name": "DailyAssamJob", "kind": "blogger", "url": "https://www.dailyassamjob.in/feeds/posts/default?alt=rss&max-results=10&q={q}"},
    {"name": "GyaanJob", "kind": "blogger", "url": "https://www.gyaanjob.com/feeds/posts/default?alt=rss&max-results=10&q={q}"},
    {"name": "IndGovtJobs", "kind": "blogger", "url": "https://www.indgovtjobs.in/feeds/posts/default?alt=rss&max-results=10&q={q}"},
    {"name": "SarkariNaukriBlog", "kind": "blogger", "url": "https://www.sarkarinaukriblog.com/feeds/posts/default?alt=rss&max-results=10&q={q}"},
    {"name": "RojgarResult", "kind": "wp", "url": "https://www.rojgarresult.com/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "SarkariExam", "kind": "wp", "url": "https://www.sarkariexam.com/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "Jobriya", "kind": "wp", "url": "https://jobriya.in/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "AssamJobZone", "kind": "wp", "url": "https://assamjobzone.com/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "NaukriPatra", "kind": "wp", "url": "https://naukripatra.in/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "QuickSarkari", "kind": "wp", "url": "https://quicksarkari.com/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "IndianGovtJobs", "kind": "wp", "url": "https://indiangovtjobs.co.in/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
    {"name": "AssamCareer", "kind": "wp", "url": "https://assamcareer.cc/wp-json/wp/v2/posts?per_page=10&_fields=title,link,date,content&search={q}"},
]
# the newest posts of every website – opened and read INSIDE (a job is often written inside another post / a list)
RECENT = {"DailyAssamJob": "https://www.dailyassamjob.in/feeds/posts/default?alt=rss&max-results=150&x={q}",
          "GyaanJob": "https://www.gyaanjob.com/feeds/posts/default?alt=rss&max-results=150&x={q}",
          "IndGovtJobs": "https://www.indgovtjobs.in/feeds/posts/default?alt=rss&max-results=150&x={q}",
          "SarkariNaukriBlog": "https://www.sarkarinaukriblog.com/feeds/posts/default?alt=rss&max-results=150&x={q}"}
for _w in WITNESSES:
    if _w["kind"] == "wp":
        RECENT[_w["name"]] = re.sub(r"per_page=\d+", "per_page=100", _w["url"].split("&search=")[0]) + "&x={q}"
# big tables of all current job notices (one row per job) – the row must name the job AND our last date
TABLES = {"FreeJobAlert": ["https://www.freejobalert.com/latest-notifications/", "https://www.freejobalert.com/assam-government-jobs/",
                           "https://www.freejobalert.com/state-government-jobs/", "https://www.freejobalert.com/government-jobs/"]}
RECENT["JobAssam"] = "https://jobassam.in/wp-json/wp/v2/posts?per_page=100&_fields=title,link,date,content&x={q}"
RECENT["GovtJobsBlog"] = "https://www.govtjobsblog.in/wp-json/wp/v2/posts?per_page=100&_fields=title,link,date,content&x={q}"
RECENT["AssamJobAlert"] = "https://www.assamjobalert.com/wp-json/wp/v2/posts?per_page=100&_fields=title,link,date,content&x={q}"

WV = ",".join(w["name"] for w in WITNESSES) + ",deep3"          # witness list changed → every open post is searched again


STOP = set("""recruitment notification notice apply online offline for post posts vacancy vacancies various more and the of in at to
on out walk walkin walk-in interview job jobs advertisement advt last date form application applications invited invites hiring
check details eligibility salary new latest released release official download pdf now open opens started starts begin begins
recruitments bharti bharati exam announced short through via under with from by an a is are total full apply""".split())
GENERIC_ORG = set("""institute institution indian india national technology medical sciences science university limited ltd corporation
board department dept commission government govt council centre center research all the and for of service services state public
office district bank authority company development society mission health hospital college school education ministry directorate
recruitment cell section division regional central union nagar new pvt private trust foundation academy agency federation
laboratory laboratories lab organisation organization project programme program welfare family affairs management studies
technical engineering cooperative co operative department’s""".split())
COUNT = re.compile(r"\b(?:for|of)\s+(\d{1,5})\s+[a-z]|\b(\d{1,5})\s+(?:posts?|vacanc)", re.I)
YEAR = re.compile(r"\b(20\d\d)\b")


# ----------------------------------------------------------------------------- matching the same recruitment
def _words(s):
    s = re.sub(r"\|.*$", " ", s or "")                                 # "… | Last Date 03-12-2026"
    s = re.sub(r"(?i)last\s*date.*$", " ", s)
    s = re.sub(r"\([^)]*\)", lambda m: " " + m.group(0)[1:-1] + " ", s)
    toks = re.findall(r"[a-z][a-z0-9&]*(?:\.[a-z0-9]+)*", s.lower())
    return [t.replace(".", "") for t in toks]


def core_words(title):
    out = []
    for t in _words(title):
        if t in STOP or len(t) < 2 or t in out:
            continue
        out.append(t)
    return out[:6]


def org_words(org):
    return {t for t in _words(org) if t not in GENERIC_ORG and t not in STOP and len(t) > 2}


# short names that many different offices share – they never prove it is the same office
AMBIG = set("""aiims nit iit iiit iim iiser nhm esic icar csir drdo isro kv kvs nvs jnv dc dm district zilla zp municipal
university college hospital court high army navy police railway rrc rrb bank ssb itbp crpf bsf cisf gmc dhs ucil ntpc
nhpc phc chc govt sbi ib cbi ed""".split())


def org_abbr(org):
    """Own short name(s) of the office: “Chennai Petroleum Corporation Limited (CPCL)” → {"cpcl"}."""
    out = set()
    for part in re.findall(r"\(([^)]+)\)", org or ""):
        out |= {t.lower() for t in re.findall(r"[A-Za-z][A-Za-z&]{1,9}", part)}
    out |= {t.lower() for t in re.findall(r"\b[A-Z][A-Z&]{1,9}\b", org or "")}
    return {t.replace("&", "") for t in out if 2 <= len(t) <= 10} - AMBIG - STOP


def _count(title):
    m = COUNT.search(title or "")
    return int(m.group(1) or m.group(2)) if m else None


def same_post(j, cand_title, cand_text, cand_day):
    """True when a witness article is about the SAME recruitment as job j."""
    core = core_words(j.get("title", ""))
    if len(core) < 2:
        return False
    ct = set(_words(cand_title))
    hit = sum(1 for w in core if w in ct)
    ow = org_words(j.get("org", "")) - set(core)
    strong = bool(org_abbr(j.get("org", "")) & ct)                     # their title names the office's own short name (CPCL, BPSC …)
    need = 0.6 if strong else (0.75 if (ow or len(core) >= 5) else 1.0)   # "AIIMS …" without a city → every word must match
    if len(core) < 3 and not ow and not strong:
        return False                                                   # too little to be sure ("NCAHP Consultant")
    if hit / len(core) < need or core[0] not in ct:
        return False
    must = (org_words(j.get("org", "")) | org_abbr(j.get("org", ""))) & set(core) - AMBIG
    if must - ct:
        return False                                                   # NIT Calicut ≠ NIT Silchar (city / own name must be there)
    if D.non_apply_kind(cand_title) and not D.non_apply_kind(j.get("title", "")):
        return False                                                   # their post is a result / admit card
    if ow and not strong and not (ow & ct) and not (ow & set(_words((cand_text or "")[:1500]))):
        return False                                                   # e.g. AIIMS Bhopal ≠ AIIMS Patna
    a, b = _count(j.get("title", "")), _count(cand_title)
    if a and b and a != b:
        return False                                                   # 5 posts ≠ 11 posts → another advertisement
    ys = [int(y) for y in YEAR.findall(cand_title)]
    py = int(str(j.get("posted") or "2000")[:4])
    if ys and max(ys) < py:
        return False                                                   # an older year's post
    if cand_day:
        try:
            if date.fromisoformat(cand_day[:10]) < date.fromisoformat(str(j.get("posted"))[:10]) - timedelta(days=90):
                return False
        except ValueError:
            pass
    return True


# ----------------------------------------------------------------------------- fetching
def _ctx(lenient=False):
    c = ssl.create_default_context()
    if lenient:                                                        # many govt sites have broken certificates
        c.check_hostname = False
        c.verify_mode = ssl.CERT_NONE
        try:
            c.set_ciphers("DEFAULT:@SECLEVEL=0")
        except ssl.SSLError:
            pass
        c.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    return c


def _get(url, timeout=15, lenient=False, limit=1_500_000):
    """normal read; Indian official site that blocks foreign computers → India proxy / India helper"""
    import india_route
    route, v = india_route.fetch(url, lambda: _get_direct(url, timeout, lenient, limit), timeout, max_age_h=72)
    return v if route == "direct" else (v[0][:limit], v[1])


def _get_direct(url, timeout=15, lenient=False, limit=1_500_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-IN,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx(lenient)) as r:
        return _read_capped(r, limit, timeout), (r.headers.get("Content-Type") or "").lower()


def _read_capped(r, limit, timeout):
    import net_guard
    return net_guard.read_capped(r, limit, timeout)   # hard time limit (a slow website made the 11 Dec 12:10 run hit 45 min)


def pdf_text(b):
    try:
        import logging
        import pypdf
        logging.getLogger("pypdf").setLevel(logging.ERROR)
    except ImportError:
        return ""
    try:
        rd = pypdf.PdfReader(io.BytesIO(b))
        return "\n".join((p.extract_text() or "") for p in rd.pages[:PDF_PAGES])      # every page, to the end
    except Exception:
        return ""


def _inner_pdfs(page_html, base, core, n=3):
    """notice PDFs linked INSIDE an official page (advertisement / notification) – best matches first"""
    out = []
    for m in re.finditer(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+?\.pdf(?:\?[^"\']*)?)["\'][^>]*>(.*?)</a>', page_html or "", re.S | re.I):
        u = urllib.parse.urljoin(base, m.group(1).strip())
        words = set(_words(re.sub(r"<[^>]+>", " ", m.group(2)) + " " + urllib.parse.unquote(u)))
        score = sum(1 for w in core if w in words) + (1 if words & {"advt", "advertisement", "notification", "recruitment", "vacancy", "notice"} else 0)
        if score and u not in [x for _, x in out]:
            out.append((score, u))
    out.sort(key=lambda x: -x[0])
    return [u for _, u in out[:n]]


def _full_text(link, text):
    """a search result that is only a short excerpt → open the post itself and read it to the end"""
    if len(text_of(text)) >= 1500 or not str(link).startswith("http"):
        return text
    try:
        b, _ = _get(link, timeout=20, limit=3_000_000)
        return b.decode("utf-8", "ignore") or text
    except Exception:
        return text


def search_witness(w, q):
    """[(title, link, day, html_text)] from one job website. A slow website gets a 2nd try with fewer, lighter results."""
    try:
        return _search_witness(w, q, w["url"], 20)
    except Exception:
        small = re.sub(r"per_page=\d+", "per_page=3", re.sub(r"max-results=(\d+)(?=&q=)", "max-results=5", w["url"]))
        if small == w["url"] or "&x={q}" in w["url"]:            # newest-posts lists (page after page) are not cut down
            raise
        return _search_witness(w, q, small, 35)


def _search_witness(w, q, url, timeout):
    b, _ = _get(url.format(q=urllib.parse.quote_plus(q)), timeout=timeout, limit=8_000_000)
    out = []
    if w["kind"] == "blogger":
        root = ET.fromstring(b)
        for it in root.iter("item"):
            day = ""
            try:
                from email.utils import parsedate_to_datetime
                day = parsedate_to_datetime(it.findtext("pubDate") or "").date().isoformat()
            except Exception:
                pass
            out.append((it.findtext("title") or "", it.findtext("link") or "", day, it.findtext("description") or ""))
    else:
        for x in json.loads(b.decode("utf-8", "ignore")) or []:
            out.append((re.sub(r"<[^>]+>", "", (x.get("title") or {}).get("rendered", "")), x.get("link") or "",
                        str(x.get("date") or "")[:10], (x.get("content") or {}).get("rendered", "")))
    return out


def _decide_plain(title, page, posted, cat):
    found = D.read_dates(page, title)
    start, last, dv, reason, ext, extra = D.decide({"title": title, "posted": posted, "category": cat}, found, posted)
    return {"last": last or "", "start": start or "", "ok": 1 if dv and last else 0, "ext": 1 if ext else 0,
            "why": reason or ""}


# ----------------------------------------------------------------------------- reading INSIDE other posts
_MON = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_LABEL = re.compile(r"(?i)(last|closing|end)\s*date|deadline|\b(?:till|until|upto|up\s+to|by|before|on)\b|walk.?in|interview")


def text_of(h):
    import html as _h
    h = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", h or "")
    h = re.sub(r"\s+", " ", h)                                          # line breaks inside the HTML mean nothing
    # one table row = one line (big job tables: office | posts | qualification | last date …)
    h = re.sub(r"(?is)<tr[^>]*>(.*?)</tr>", lambda m: "<p>" + re.sub(r"(?i)</t[dh]>", " | ",
               re.sub(r"(?i)<(?!/t[dh])[^>]+>", " ", m.group(1))) + "</p>", h)
    h = re.sub(r"(?i)</?(tr|li|p|h\d|div|br|table|ul|ol)[^>]*>", "\n", h)
    h = re.sub(r"(?i)</t[dh]>", " | ", h)
    h = re.sub(r"<[^>]+>", " ", h)
    return re.sub(r"[ \t\xa0]+", " ", _h.unescape(h))


def date_rx(iso):
    """every common way of writing one date: 15-12-2026, 15/12/26, 15th December 2026, Dec 15, 2026 …"""
    y, m, d = map(int, iso.split("-"))
    mn, dd, mm = _MON[m - 1], rf"0?{d}(?:st|nd|rd|th)?", rf"0?{m}"
    return re.compile("|".join([rf"\b{dd}\s*[-/.]\s*{mm}\s*[-/.]\s*(?:{y}|{y % 100})\b",
                                rf"\b{dd}\s*(?:{mn}|{mn[:3]})\.?,?\s*{y}\b",
                                rf"\b(?:{mn}|{mn[:3]})\.?\s*{dd},?\s*{y}\b", rf"\b{y}-0?{m}-0?{d}\b"]), re.I)


def _toks(s):
    """all words of a text (no title clean-up – table rows contain "|" and "last date")"""
    return {t.replace(".", "") for t in re.findall(r"[a-z][a-z0-9&]*(?:\.[a-z0-9]+)*", (s or "").lower())}


def prep(items):
    """[(title, link, day, html)] → ready for inside_match (text cut into rows once)"""
    out = []
    for t, l, d, h in items:
        txt = text_of(h)[:2500000]
        out.append((t, l, d, txt, set(_words(t)), [(x, _toks(x)) for x in txt.split("\n") if 20 <= len(x) <= 1500],
                    _toks(txt)))
    return out


def post_title_ok(j, t):
    """the other post's title is about this job: 3 of 4 title words incl. the first, and the post name itself is there"""
    core = core_words(j.get("title", ""))
    tw = set(_words(t))
    if len(core) < 2 or core[0] not in tw or sum(1 for w in core if w in tw) / len(core) < 0.75:
        return False
    org = org_words(j.get("org", "")) | org_abbr(j.get("org", ""))
    job = [w for w in core if w not in org and w not in AMBIG]
    return not job or any(w in tw for w in job)


def inside_match(j, P):
    """The other website's post P (prepared) has THIS job with OUR last date written inside:
       'post' = a post about this job (title matches) with our last date next to a last-date label,
       'row'  = one line / table row / list item inside any post names this job AND our last date."""
    last = j.get("lastDate")
    if last in (None, "", "—") or not re.match(r"\d{4}-\d\d-\d\d$", str(last)):
        return None
    core = core_words(j.get("title", ""))
    if len(core) < 2:
        return None
    t, l, d, txt, tw, segs, allw = P
    must = (org_words(j.get("org", "")) | org_abbr(j.get("org", ""))) & set(core) - AMBIG
    strong = org_abbr(j.get("org", "")) & set(core)
    if core[0] not in allw or ((must - allw) and not (strong & allw)):
        return None
    drx, cnt = date_rx(last), _count(j.get("title", ""))
    if post_title_ok(j, t) and not (must - tw) and not D.non_apply_kind(t):
        b = _count(t)
        if not (cnt and b and cnt != b):
            for m in _LABEL.finditer(txt):
                if drx.search(txt[m.start():m.start() + 160]):
                    return "post"
    for x, sw in segs:
        if core[0] not in sw or ((must - sw) and not (strong & sw)):
            continue                                                   # own short name (BBCI) is enough without the city
        if sum(1 for w in core if w in sw) / len(core) >= 0.75 and not D.non_apply_kind(x):
            b = _count(x)
            if cnt and b and cnt != b:
                continue
            if drx.search(x):
                return "row"
    return None


def recent_pool(log=print):
    """newest posts of every other job website (read inside). {site: [prepared posts]}"""
    cutoff = (datetime.now(D.IST).date() - timedelta(days=DEEP_DAYS)).isoformat()

    def page_url(url, kind, n):
        if n == 1:
            return url
        if kind == "blogger":
            size = int((re.search(r"max-results=(\d+)", url) or [0, 150])[1])
            return url.replace("&x={q}", f"&start-index={(n - 1) * size + 1}&x={{q}}")
        return url.replace("&x={q}", f"&page={n}&x={{q}}")

    def one(kv):
        """newest posts of one website – and page after page further back until DEEP_DAYS old (to the end of our window)"""
        name, url = kv
        kind = "blogger" if "/feeds/" in url else "wp"
        got = []
        for n in range(1, 11):                                 # at most 10 pages (≈1000 posts) per website
            try:
                if name == "JobAssam":                                 # it needs its own request style
                    import jobassam
                    items = [(re.sub(r"<[^>]+>", "", (x.get("title") or {}).get("rendered", "")), x.get("link") or "",
                              str(x.get("date") or "")[:10], (x.get("content") or {}).get("rendered", ""))
                             for x in jobassam._get(page_url(url, kind, n).replace("&x={q}", "")) or []]
                else:
                    items = search_witness({"kind": kind, "url": page_url(url, kind, n)}, "")
            except Exception:
                break                                                  # no more pages (or the site did not answer)
            if not items:
                break
            got += items
            days = [d for _, _, d, _ in items if d]
            if not days or min(days) < cutoff:
                break                                                  # reached posts older than our window
        return name, prep(got)
    def table(u):
        try:
            b, _ = _get(u, timeout=30, limit=6_000_000)
            return [("job table", u, "", b.decode("utf-8", "ignore"))]
        except Exception:
            return []
    with ThreadPoolExecutor(8) as ex:
        pool = dict(ex.map(one, RECENT.items()))
        for name, urls in TABLES.items():
            pool[name] = prep([x for r in ex.map(table, urls) for x in r])
    return {k: v for k, v in pool.items() if v}


def check_one(j, today, prev=None, only_off=False):
    """Search one post everywhere. Returns a cache entry.
    prev = the old cache entry; only_off = only the official notice is new → keep the old website results."""
    prev = prev or {}
    e = {"ts": datetime.now(D.IST).isoformat(timespec="seconds"), "w": [], "q": "", "wv": WV}
    if prev.get("pw"):
        e["pw"] = prev["pw"]
    if prev.get("g"):
        e["g"] = prev["g"]                                             # the Google final check result is kept
    # 1) the official notice
    off = str(j.get("off") or "")
    e["offUrl"] = off
    if off.startswith("http"):
        try:
            b, ct = _get(off, timeout=40, lenient=True, limit=25_000_000)
            if b[:5] == b"%PDF-" or "pdf" in ct:
                txt = pdf_text(b)
                kind = "pdf"
            else:
                txt = b.decode("utf-8", "ignore")
                kind = "page"
                if re.match(r"^https?://[^/]+/?$", off):
                    txt = ""                                           # a home page has no dates of this post
            core = core_words(j.get("title", ""))
            low = " ".join(_words(txt))
            if txt.strip() and core and sum(1 for w in core if w in low) / len(core) >= 0.4:
                r = _decide_plain("", txt, j.get("posted") or today, j.get("category"))
                if r["last"]:
                    r["kind"] = kind
                    e["off"] = r
                else:
                    e["off"] = {"none": 1, "kind": kind}
            elif kind == "pdf" and not txt.strip():
                e["off"] = {"none": 1, "kind": "scan"}                 # scanned picture – cannot be read
            if kind == "page" and txt and not (e.get("off") or {}).get("last"):
                # the official page itself has no date → open the notice PDFs linked inside it and read them to the end
                for u in _inner_pdfs(txt, off, core):
                    try:
                        b2, _ = _get(u, timeout=40, lenient=True, limit=25_000_000)
                    except Exception:
                        continue
                    t2 = pdf_text(b2) if b2[:5] == b"%PDF-" else ""
                    low2 = " ".join(_words(t2))
                    if t2.strip() and core and sum(1 for w in core if w in low2) / len(core) >= 0.4:
                        r = _decide_plain("", t2, j.get("posted") or today, j.get("category"))
                        if r["last"]:
                            r["kind"] = "pdf"
                            e["off"], e["offIn"] = r, u
                            break
        except Exception as ex:
            e["offErr"] = str(ex)[:60]
            if prev.get("off") and prev.get("offUrl", off) == off:
                e["off"] = prev["off"]                                 # site did not open this time – keep the earlier reading
    # 2) other job websites
    core = core_words(j.get("title", ""))
    if only_off:
        e["w"], e["q"] = prev.get("w") or [], prev.get("q") or ""
        e["wv"] = prev.get("wv", "")
        e["ts"] = prev.get("ts") or e["ts"]
    elif len(core) >= 2:
        q = " ".join(core[:4])
        e["q"] = q
        own = str(j.get("source") or "").lower().replace(" ", "")
        qs = [q] + ([" ".join(core[:2])] if len(core) > 2 else [])
        for w in WITNESSES:
            if w["name"].lower() in own:
                continue                                               # never ask the site the post came from
            for qq in qs:                                              # full title words, then only the first two (looks deeper)
                try:
                    items = search_witness(w, qq)
                except Exception:
                    break
                found = False
                for title, link, day, text in items:                   # EVERY matching article (not only the first)
                    if not same_post(j, title, text, day):
                        continue
                    text = _full_text(link, text)                      # short excerpt → open the post, read to the end
                    r = _decide_plain(title, text, day or j.get("posted") or today, j.get("category"))
                    if r["ok"]:
                        e["w"].append({"s": w["name"], "t": title[:120], "u": link, "last": r["last"], "start": r["start"], "ext": r["ext"]})
                        found = True
                        break
                if not found:                                          # open the posts and read INSIDE them
                    for P in prep(items):
                        how = inside_match(j, P)
                        if how:
                            e["w"].append({"s": w["name"], "t": P[0][:120], "u": P[1], "last": j["lastDate"], "start": "",
                                           "ext": 0, "in": how})
                            found = True
                            break
                if found:
                    break
    return e


# ----------------------------------------------------------------------------- decision
def old_witness(j, w):
    """a witness article about an OLDER recruitment of the same office: its last date was already over
    before this notice even appeared (a week of grace for late listings)"""
    wl, posted = w.get("last") or "", str(j.get("posted") or "")[:10]
    if not wl or not re.match(r"\d{4}-\d\d-\d\d$", posted) or w.get("ext"):
        return False
    try:
        return (date.fromisoformat(posted) - date.fromisoformat(wl)).days > 7
    except ValueError:
        return False


def _apply_core(j, e, today, ja=None):
    """Use the second opinions. Returns (changed_text or None). Sets dm / doff / dv / dalt / dchk on j.
    ja = the matching jobassam.in post (the most trusted website) or None."""
    for k in ("dm", "doff", "dxw"):
        j.pop(k, None)
    if not e and not ja:
        return None
    e = e or {}
    ours = j.get("lastDate") if j.get("lastDate") not in (None, "", "—") else None
    dv = j.get("dv") or 0
    wit = [w for w in (e.get("w") or []) if same_post(j, w.get("t", ""), w.get("t", ""), None)]   # rules may have become stricter
    wit = [w for w in wit if not old_witness(j, w)]
    off = e.get("off") if (e.get("off") or {}).get("last") else None
    jl = ja.get("last") if ja and ja.get("ok") else ""
    if jl:
        wit = [w for w in wit if w.get("s") != "JobAssam"] + [{"s": "JobAssam", "t": ja.get("t", ""), "last": jl,
                                                              "start": ja.get("start", ""), "ext": ja.get("ext", 0), "ja": 1}]
    note = []
    if off:
        note.append(f"official notice: {D._nice(off['last'])}" + ("" if off.get("ok") else " (unclear)"))
    note += [f"{w['s']}: {D._nice(w['last'])}" for w in wit]
    if note:
        j["dxw"] = " · ".join(note)[:300]

    def set_last(new, why, conf=1, ext=False):
        old = j.get("lastDate")
        j["lastDate"] = new
        j["dv"] = conf
        if conf:
            j.pop("dchk", None)
            j.pop("dalt", None)
        if ext:
            j["dext"] = 1
        d = j.setdefault("details", {})
        d["Last Date"] = D._nice(new) + (" (extended)" if ext else "")
        return f"last date {D._nice(old) if old not in (None, '', '—') else '(none)'} → {D._nice(new)} ({why})"

    def conflict(dates, why):
        alt = sorted(set(x for x in dates if x))
        j["dv"] = 0
        j["dalt"] = alt
        j["dchk"] = why
        if alt and j.get("lastDate") not in alt:
            j["lastDate"] = alt[0]
        return None

    agree = [w for w in wit if ours and w["last"] == ours]
    other = [w for w in wit if not ours or w["last"] != ours]
    if ours and dv and agree and not other:
        j["dm"] = len(agree)

    # ---- 0) jobassam.in – the most trusted job website: it must agree, unless the official notice decides
    if jl:
        if ours and jl != ours:
            if off and off["last"] == ours:
                j["doff"] = 1                                          # the official notice itself says our date
                j["dm"] = len(agree) or 0
                if not j["dm"]:
                    j.pop("dm")
                return None
            if off and off["last"] == jl and off.get("ok"):
                j["doff"] = 1
                j["dm"] = len([w for w in wit if w["last"] == jl])
                return set_last(jl, "official notice and the trusted Assam job website agree")
            if ours > jl and j.get("dext"):
                return None                                            # we know of an extension they have not added yet
            if jl > ours and ja.get("ext"):
                j["dm"] = len([w for w in wit if w["last"] == jl])
                return set_last(jl, "extended – the trusted Assam job website shows the new date", ext=True)
            if not dv and jl in (j.get("dalt") or []):
                j["dm"] = len([w for w in wit if w["last"] == jl])
                return set_last(jl, "the trusted Assam job website confirms this date")
            conflict([ours, jl] + ([off["last"]] if off else []),
                     f"the trusted Assam job website says {D._nice(jl)}, the post says {D._nice(ours)}")
            return None
        if not ours and not off:
            j["dm"] = len([w for w in wit if w["last"] == jl])
            return set_last(jl, "read from the trusted Assam job website")
        if ours and jl == ours and not off:
            j["dm"] = len(agree)
            if not dv:
                j.pop("dalt", None)
                j["dv"] = 1
                j.pop("dchk", None)
                return f"last date {D._nice(ours)} confirmed by the trusted Assam job website"
            if len(agree) >= len(other):
                return None                                            # jobassam.in + ours outweigh a single other site

    # ---- 1) official notice
    if off:
        if ours and off["last"] == ours:
            j["doff"] = 1
            if agree:
                j["dm"] = len(agree)
            if not dv and not j.get("dalt"):
                j["dv"] = 1
                j.pop("dchk", None)
                return f"last date {D._nice(ours)} confirmed by the official notice"
            if not dv and ours in (j.get("dalt") or []):
                j["dv"] = 1
                j.pop("dchk", None)
                j.pop("dalt", None)
                return f"last date {D._nice(ours)} confirmed by the official notice"
            return None
        if not ours:
            if off.get("ok"):
                j["doff"] = 1
                return set_last(off["last"], "read from the official notice")
            return None
        # official notice shows a DIFFERENT date
        if ours > off["last"] and (j.get("dext") or any(w["last"] == ours and w["ext"] for w in wit)):
            j["dm"] = len(agree) or None
            if not j["dm"]:
                j.pop("dm", None)
            return None                                                # notice = first date, the post has the extension
        if off.get("ok") and not agree and all(w["last"] == off["last"] for w in wit) and wit:
            j["doff"] = 1
            j["dm"] = len(wit)
            return set_last(off["last"], f"official notice and {len(wit)} other website(s) agree")
        old_note = " (the official notice may be an older one)" if off["last"] < str(j.get("posted") or "") else ""
        conflict([ours, off["last"]] + [w["last"] for w in wit],
                 f"official notice says {D._nice(off['last'])}, the post says {D._nice(ours)}{old_note}")
        return None

    # ---- 2) other job websites only
    if not wit:
        return None
    if not ours:
        dates = {w["last"] for w in wit}
        if len(wit) >= 2 and len(dates) == 1:
            j["dm"] = len(wit)
            return set_last(wit[0]["last"], f"same date on {len(wit)} other websites")
        return None
    if other:
        o_dates = {w["last"] for w in other}
        if not agree:
            d2 = next(iter(o_dates))
            if len(other) >= 2 and len(o_dates) == 1 and d2 > ours and any(w["ext"] for w in other):
                j["dm"] = len(other)
                return set_last(d2, f"extended – {len(other)} other websites show the new date", ext=True)
            if len(other) >= 2 and len(o_dates) == 1 and ours in (j.get("dalt") or []) and d2 in j.get("dalt", []):
                j["dm"] = len(other)
                return set_last(d2, f"{len(other)} other websites agree on this date")
            conflict([ours] + list(o_dates), f"other job websites say {' / '.join(D._nice(x) for x in sorted(o_dates))}, the post says {D._nice(ours)}")
            return None
        if len(agree) > len(other):
            j["dm"] = len(agree)
            if not dv and ours in (j.get("dalt") or [ours]) and len(agree) >= 2:
                j["dv"] = 1
                j.pop("dchk", None)
                j.pop("dalt", None)
                return f"last date {D._nice(ours)} confirmed by {len(agree)} other websites"
            return None
        conflict([ours] + list(o_dates), f"job websites do not agree: {' / '.join(D._nice(x) for x in sorted(o_dates | {ours}))}")
        return None
    # every witness agrees with us
    if not dv:
        if len(agree) >= 2 or (len(agree) >= 1 and not j.get("dalt")):
            j["dv"] = 1
            j.pop("dchk", None)
            j.pop("dalt", None)
            j["dm"] = len(agree)
            return f"last date {D._nice(ours)} confirmed by {len(agree)} other website(s)"
        if j.get("dalt") and ours in j["dalt"] and len(agree) >= 1:
            j["dm"] = len(agree)
    return None


def apply(j, e, today, ja=None):
    """_apply_core with the normal witnesses, then: posts read INSIDE other websites / the same post on another
    website we copy from (in = 1) that show OUR last date count as agreement – they never create a conflict."""
    e = dict(e or {})
    weak = [w for w in (e.get("w") or []) if w.get("in")]
    e["w"] = [w for w in (e.get("w") or []) if not w.get("in")]
    msg = _apply_core(j, e if (e.get("w") or e.get("off") or e.get("ts")) else None, today, ja)
    ours = j.get("lastDate")
    if weak and ours not in (None, "", "—") and j.get("dv") and not j.get("dalt") and not j.get("dchk"):
        agree = {w["s"] for w in weak if w.get("last") == ours and not old_witness(j, w)
                 and (w.get("in") != "post" or post_title_ok(j, w.get("t", "")))}
        if agree:
            j["dm"] = (j.get("dm") or 0) + len(agree)
            note = " · ".join(f"{w['s']} (inside): {D._nice(ours)}" for w in weak if w["s"] in agree)
            j["dxw"] = (j.get("dxw", "") + " · " + note).strip(" ·")[:300]
    return msg


def apply_start(j, e, ja=None):
    """Second opinion for the APPLICATION START date. Sets dsoff / dsm / dsalt / dschk. Returns changed_text or None."""
    for k in ("dsoff", "dsm", "dsalt", "dschk"):
        j.pop(k, None)
    if not e and not ja:
        return None
    e = e or {}
    ours = j.get("startDate") or None
    last = j.get("lastDate") if j.get("lastDate") not in (None, "", "—") else None
    off = e.get("off") or {}
    os_ = off.get("start") or None
    wit = [w for w in (e.get("w") or []) if w.get("start") and not old_witness(j, w) and same_post(j, w.get("t", ""), w.get("t", ""), None)
           and w.get("s") != "JobAssam"]
    ws = [w["start"] for w in wit]
    def set_start(new, why):
        if last and new > last:
            return None                                                # never show a start after the last date
        old = ours
        j["startDate"] = new
        j.setdefault("details", {})["Application Start"] = D._nice(new)
        return f"start date {D._nice(old) if old else '(none)'} → {D._nice(new)} ({why})"

    def conflict(dates, why):
        j["dsalt"] = sorted(set(x for x in dates if x))
        j["dschk"] = why
        return None


    js = ja.get("start") if ja and ja.get("start") and (not ja.get("last") or not last or ja.get("last") == last) else ""
    if js:
        # jobassam.in (trusted) has a start date for the same recruitment with the same last date
        if ours and js != ours:
            if os_ == ours:
                j["dsoff"] = 1
                return None
            if os_ == js:
                j["dsoff"] = 1
                j["dsm"] = 1 + len([x for x in ws if x == js])
                return set_start(js, "official notice and the trusted Assam job website agree")
            return conflict([ours, js] + ([os_] if os_ else []),
                            f"start date: the trusted Assam job website says {D._nice(js)}, the post says {D._nice(ours)}")
        if not ours:
            if os_ and os_ != js:
                return conflict([js, os_], f"start date: official notice says {D._nice(os_)}, the trusted Assam job website says {D._nice(js)}")
            msg = set_start(js, "read from the trusted Assam job website" + (" and the official notice" if os_ == js else ""))
            if msg:
                j["dsm"] = 1 + len([x for x in ws if x == js])
                if os_ == js:
                    j["dsoff"] = 1
            return msg
        ws = ws + [js]                                                 # same as ours → counts as agreement

    if ours:
        agree = [x for x in ws if x == ours]
        other = sorted({x for x in ws if x != ours})
        if os_ and os_ == ours:
            j["dsoff"] = 1
            if agree:
                j["dsm"] = len(agree)
            if other and not agree:
                return conflict([ours] + other, f"start date: official notice and the post say {D._nice(ours)}, another website says {' / '.join(D._nice(x) for x in other)}")
            return None
        if os_ and os_ != ours:
            if ws and not agree and set(ws) == {os_}:
                j["dsoff"] = 1
                j["dsm"] = len(ws)
                return set_start(os_, f"official notice and {len(ws)} other website(s) agree")
            return conflict([ours, os_] + other, f"start date: official notice says {D._nice(os_)}, the post says {D._nice(ours)}")
        if other and len(agree) <= len([x for x in ws if x != ours]):
            return conflict([ours] + other, f"start date: other job websites say {' / '.join(D._nice(x) for x in other)}, the post says {D._nice(ours)}")
        if agree:
            j["dsm"] = len(agree)
        return None
    # we had no start date
    if os_ and off.get("last") and (not last or off["last"] == last):
        msg = set_start(os_, "read from the official notice")
        if msg:
            j["dsoff"] = 1
        return msg
    one = [w for w in wit if last and w.get("last") == last and not w.get("ext")]
    if j.get("dv") and len(one) == 1 and len(set(ws)) == 1 and ws[0] == one[0]["start"]:
        msg = set_start(ws[0], "same last date and a start date on another job website")
        if msg:
            j["dsm"] = 1
        return msg
    if len(ws) >= 2 and len(set(ws)) == 1:
        msg = set_start(ws[0], f"same start date on {len(ws)} other websites")
        if msg:
            j["dsm"] = len(ws)
        return msg
    return None


def run(jobs, here, log=print):
    """jobs = auto posts that date_check already decided (in place). Returns report pieces."""
    now = datetime.now(D.IST)
    today = now.date().isoformat()
    path = os.path.join(here, CACHE_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    week = (now.date() + timedelta(days=7)).isoformat()

    def off_new(j):
        e = cache.get(str(j.get("id")))
        return bool(e and j.get("off") and e.get("offUrl", "") != j.get("off"))

    def due(j):
        e = cache.get(str(j.get("id")))
        if not e:
            return True
        if off_new(j):
            return True                                                # official notice link found since the last check
        ld0 = j.get("lastDate")
        if e.get("wv") != WV and not (ld0 not in (None, "", "—") and ld0 < today):
            return True                                                # new witness websites were added
        try:
            age_h = (now - datetime.fromisoformat(e["ts"])).total_seconds() / 3600
        except Exception:
            return True
        ld = j.get("lastDate")
        if ld not in (None, "", "—") and ld < today:
            return False                                               # closed – nothing more to check
        return age_h >= (RECHECK_H if e.get("w") else 6)              # not on any other website yet → look again sooner

    need = [j for j in jobs if due(j)]
    # never checked first, then closing within 7 days, then not-confirmed ones, newest first
    need.sort(key=lambda j: (str(j.get("id")) in cache,
                             not (j.get("lastDate") not in (None, "", "—") and today <= j["lastDate"] <= week),
                             bool(j.get("dv")), str(j.get("postedAt") or "")), reverse=False)
    if MAX_POSTS:
        need = need[:MAX_POSTS]
    due_total, t0, i = len(need), time.time(), 0
    if need:
        with ThreadPoolExecutor(8) as ex:
            while i < len(need) and time.time() - t0 < BUDGET_S:       # batch after batch until the time budget is used
                batch = need[i:i + 16]
                i += len(batch)
                for j, e in zip(batch, ex.map(lambda x: check_one(x, today, cache.get(str(x.get("id"))), off_new(x)), batch)):
                    cache[str(j.get("id"))] = e
    need = need[:i]

    # 🔎 FINAL CHECK – search every open post on Google like a person does, open the results and read them inside
    grep_ = {}
    try:
        import sys as _sys
        import google_check as GC
        grep_ = GC.run(_sys.modules[__name__], jobs, cache, now, log)
    except Exception as ex:
        GC = None
        log("  ! Google final check:", ex)

    ja_all = []
    try:
        import jobassam
        ja_all = [x for x in jobassam.entries(here) if x.get("t") and x.get("cat") in D.DATE_CATS]
    except Exception:
        pass
    n_ja = 0

    def ja_match(j):
        if not ja_all:
            return None
        if str(j.get("source")) == "JobAssam":                         # its own post: one other website cannot outvote it
            return next((x for x in ja_all if x.get("u") == j.get("applyLink")), None)
        m = [x for x in ja_all if same_post(j, x["t"], x["t"], x.get("day"))]
        return max(m, key=lambda x: x.get("mod", "")) if m else None

    # read INSIDE the newest posts of every other website + our own sources' copies of the same post
    pool = {}
    try:
        pool = recent_pool(log)
    except Exception as ex:
        log("  ! recent posts of other websites:", ex)
    try:
        with open(os.path.join(here, "source_seen.json"), encoding="utf-8") as f:
            seen = json.load(f)
    except Exception:
        seen = []
    n_in = 0
    for j in jobs:
        ld = j.get("lastDate")
        if ld in (None, "", "—") or ld < today:
            continue
        e = cache.setdefault(str(j.get("id")), {"ts": "", "w": [], "q": ""})
        own = str(j.get("source") or "").lower().replace(" ", "")
        got = []
        if pool:
            for site, posts in pool.items():
                if site.lower() in own:
                    continue
                for P in posts:
                    how = inside_match(j, P)
                    if how:
                        got.append({"s": site, "t": P[0][:120], "u": P[1], "last": ld, "start": "", "ext": 0, "in": how, "ts": today})
                        break
            # 18 Dec fix: a website that did not open this time (or whose newest-posts window has moved past this post)
            # must not take its earlier confirmation away – otherwise good jobs vanish and come back every run
            # (10 / 14 / 11 websites read in 3 runs → 150 / 286 / 161 confirmed). The old confirmation stays while it shows
            # the SAME last date as our post, for at most 30 days.
            now_s = {g["s"] for g in got}
            lim = (datetime.fromisoformat(today) - timedelta(days=30)).date().isoformat()
            for old in (e.get("pw") or []):
                if isinstance(old, dict) and old.get("s") not in now_s and old.get("last") == ld and str(old.get("ts") or today) >= lim:
                    got.append(dict(old, ts=old.get("ts") or today))
                    now_s.add(old.get("s"))
            e["pw"] = got                                              # kept – used again if a website does not open next time
        else:
            got = e.get("pw") or []
        for x in seen:
            if x.get("s") and x["s"].lower().replace(" ", "") != own and x.get("id") != j.get("id") and x.get("last") == ld \
                    and same_post(j, x.get("t", ""), x.get("t", ""), x.get("day")):
                got.append({"s": x["s"], "t": x["t"][:120], "u": "", "last": ld, "start": "", "ext": 0, "in": "copy"})
                break
        if got:
            n_in += 1
        j["_pw"] = got
    log(f"Inside reading: {sum(len(v) for v in pool.values())} newest posts of {len(pool)} other websites read · "
        f"{n_in} open posts found inside other websites")

    changed, n_off, n_match, n_conf = [], 0, 0, 0
    n_soff = n_sm = n_sbad = 0
    for j in jobs:
        before_dv = j.get("dv")
        ja = ja_match(j)
        n_ja += 1 if ja else 0
        e0 = dict(cache.get(str(j.get("id"))) or {})
        have = {w.get("s") for w in (e0.get("w") or [])}
        e0["w"] = list(e0.get("w") or []) + [w for w in j.pop("_pw", []) if w["s"] not in have]
        if GC:
            e0["w"] += GC.witnesses(cache.get(str(j.get("id"))), {w.get("s") for w in e0["w"]})
        msg = apply(j, e0 if (e0.get("w") or e0.get("off") or e0.get("ts")) else None, today, ja)
        if msg:
            changed.append({"id": j.get("id"), "title": j.get("title", "")[:120], "why": msg})
        msg = apply_start(j, cache.get(str(j.get("id"))), ja)
        if msg:
            changed.append({"id": j.get("id"), "title": j.get("title", "")[:120], "why": msg})
        n_soff += 1 if j.get("dsoff") else 0
        n_sm += 1 if j.get("dsm") else 0
        n_sbad += 1 if j.get("dschk") else 0
        n_off += 1 if j.get("doff") else 0
        n_match += 1 if j.get("dm") else 0
        n_conf += 1 if (before_dv and not j.get("dv")) else 0

    ids = {str(j.get("id")) for j in jobs}
    limit = (now - timedelta(days=20)).isoformat()
    cache = {k: v for k, v in cache.items() if k in ids or v.get("ts", "") > limit}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    except OSError:
        pass
    checked = sum(1 for j in jobs if str(j.get("id")) in cache)

    def _age_h(j):
        try:
            return (now - datetime.fromisoformat((cache.get(str(j.get("id"))) or {}).get("ts", ""))).total_seconds() / 3600
        except Exception:
            return 1e9
    open_jobs = [j for j in jobs if j.get("lastDate") not in (None, "", "—") and j["lastDate"] >= today]
    behind = [j for j in open_jobs if _age_h(j) > RECHECK_H + 12 or (cache.get(str(j.get("id"))) or {}).get("wv") != WV]
    log(f"Deep check: {len(need)} of {due_total} due posts searched deep now (inside every post, PDFs to the last page) · "
        f"{due_total - len(need)} left for the next run · {len(open_jobs) - len(behind)} of {len(open_jobs)} open posts deep-checked "
        f"in the last {RECHECK_H + 12} h")
    log(f"Cross check: {len(need)} posts searched now · {checked} checked so far · {n_off} match the official notice · "
        f"{n_match} match other websites · {n_conf} new conflicts · {len(changed)} corrected · "
        f"start dates: {n_soff} match the official notice, {n_sm} match other websites, {n_sbad} not confirmed · "
        f"{n_ja} posts compared with jobassam.in")
    return {"changed": changed, "deepDue": due_total, "deepDone": len(need), "deepBehind": len(behind), "deepOpen": len(open_jobs),
            "dateCross": checked, "dateOfficial": n_off, "dateMatched": n_match,
            "startOfficial": n_soff, "startMatched": n_sm, "startBad": n_sbad, "jaCompared": n_ja, **grep_}
