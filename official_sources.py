"""
Jobs straight from OFFICIAL websites (no RSS needed).

Every run, each official page below is opened and its notice links are read.
A link becomes a job post when its text looks like a recruitment / result / admit card
notice. Links seen once are remembered in official_seen.json, so a notice is posted only once.

Add more sites to OFFICIAL_SITES (name, page with the notice list, organisation, location).
Sites that block foreign servers simply fail quietly and are tried again next time.
Only standard-library Python is used.
"""
import html
import json
import os
import re
import ssl
import urllib.request
import net_guard  # noqa – hard time limit for downloads
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

SOURCE_NAME = "Official websites"
IST = timezone(timedelta(hours=5, minutes=30))

# name, pages (newest notices first), organisation, location, short name shown on cards
OFFICIAL_SITES = [
    # ---- Assam ----
    {"name": "SLPRB Assam", "pages": ["https://slprbassam.in/"], "org": "State Level Police Recruitment Board (SLPRB), Assam", "loc": "Assam"},
    {"name": "SEBA / SLRC", "pages": ["https://site.sebaonline.org/"], "org": "Board of Secondary Education, Assam (SEBA)", "loc": "Assam"},
    {"name": "APSC", "pages": ["https://apsc.nic.in/"], "org": "Assam Public Service Commission (APSC)", "loc": "Assam"},
    # APSC's online application portal is NOT blocked abroad: its "What's New" list = advertisements open for applying
    {"name": "APSC online portal", "pages": ["https://apscrecruitment.in/server/api/Advertisement/WhatsNew"],
     "org": "Assam Public Service Commission (APSC)", "loc": "Assam"},
    {"name": "Gauhati High Court", "pages": ["https://ghconline.gov.in/index.php/recruitment/"], "org": "Gauhati High Court", "loc": "Assam"},
    {"name": "DHS Assam", "pages": ["https://dhs.assam.gov.in/"], "org": "Directorate of Health Services, Assam", "loc": "Assam"},
    {"name": "NHM Assam", "pages": ["https://nhm.assam.gov.in/"], "org": "National Health Mission (NHM), Assam", "loc": "Assam"},
    {"name": "DME Assam", "pages": ["https://dme.assam.gov.in/"], "org": "Directorate of Medical Education, Assam", "loc": "Assam"},
    {"name": "DEE Assam", "pages": ["https://dee.assam.gov.in/"], "org": "Directorate of Elementary Education, Assam", "loc": "Assam"},
    {"name": "Gauhati University", "pages": ["https://gauhati.ac.in/wp-json/wp/v2/gu_notice?per_page=40&_fields=date,title,link", "https://gauhati.ac.in/recruitment"], "org": "Gauhati University", "loc": "Assam"},
    {"name": "Dibrugarh University", "pages": ["https://www.dibru.ac.in/categories/recruitment-notices"], "org": "Dibrugarh University", "loc": "Assam"},
    {"name": "Tezpur University", "pages": ["https://www.tezu.ernet.in/other/jobs.htm", "https://www.tezu.ernet.in/ProjectWalkin/project_jobs.htm"], "org": "Tezpur University", "loc": "Assam"},
    {"name": "Cotton University", "pages": ["https://cottonuniversity.ac.in/index_news_category?c=elN5S25McE1zYTRuQm1WcStNYmZmQT09"], "org": "Cotton University", "loc": "Assam"},
    {"name": "IIT Guwahati", "pages": ["https://iitg.ac.in/iitg_reqr?ct=YjY3OFRpbEJoZmZtYjdiaW5Hdjd4dz09", "https://iitg.ac.in/iitg_reqr?ct=RzNJNURKa005enFYa3RJWWtvM2cvQT09", "https://iitg.ac.in/iitg_reqr?ct=ZHBsTmd0Y0VWdkJTRzU0ZU92bHAwdz09"], "org": "IIT Guwahati", "loc": "Assam"},
    {"name": "NIT Silchar", "pages": ["https://www.nits.ac.in/recruitment-view-all"], "org": "NIT Silchar", "loc": "Assam"},
    {"name": "Assam Agricultural University", "pages": ["https://aau.ac.in/recruitments"], "org": "Assam Agricultural University (AAU)", "loc": "Assam"},
    {"name": "AEGCL", "pages": ["https://www.aegcl.co.in/career-recruitment/", "https://www.aegcl.co.in/career-notices/"], "org": "Assam Electricity Grid Corporation Ltd (AEGCL)", "loc": "Assam"},
    {"name": "Oil India", "pages": ["https://www.oil-india.com/advertisement-list", "https://www.oil-india.com/careeroil"], "org": "Oil India Limited", "loc": "Assam"},
    {"name": "Assam Rifles", "pages": ["https://assamrifles.gov.in/"], "org": "Assam Rifles", "loc": "All India"},
    {"name": "AIIMS Guwahati", "pages": ["https://aiimsguwahati.ac.in/"], "org": "AIIMS Guwahati", "loc": "Assam"},
    # ---- North East ----
    # (MPSC Manipur removed 29 Nov 2026 – owner: Assam + Central Government jobs only, no other states)
    {"name": "NEIGRIHMS", "pages": ["https://neigrihms.gov.in/adsnotification.html", "https://neigrihms.gov.in/adsresults.html"], "org": "NEIGRIHMS, Shillong", "loc": "Meghalaya"},
    # ---- All India ----
    {"name": "ISRO", "pages": ["https://www.isro.gov.in/Careers.html"], "org": "Indian Space Research Organisation (ISRO)", "loc": "All India"},
]

MAX_NEW_PER_SITE = 10     # never post more than this from one site in one run
FIRST_RUN_TAKE = 5        # first time a site works: post only its newest few notices

JOB_WORDS = re.compile(
    r"recruit|advertisement|advt\.?\b|vacanc|walk[\s-]*in|interview|engagement of|appointment|"
    r"\bposts?\s+of\b|\bpositions?\b|result|admit card|e-?admit|call letter|selection list|select list|merit list|"
    r"shortlist|short-list|written (test|exam)|skill test|physical (standard|efficiency)|\bPST\b|\bPET\b|answer key|"
    r"junior research fellow|\bJRF\b|\bSRF\b|project (assistant|associate|fellow|staff|scientist)|faculty|"
    r"constable|sub[- ]inspector|grade[- ]?(iii|iv|3|4)\b|exam(ination)?\s+(date|schedule|programme|routine)|"
    r"hslc|apply online|application form", re.I)
NOT_JOB = re.compile(
    r"tender|quotation|\bbids?\b|e-?auction|admission|ph\.?\s?d|b\.?\s?tech|m\.?\s?tech|\bmba\b|semester|convocation|"
    r"holiday|scholarship|election|seminar|workshop|webinar|conference|hostel|recruitment rules|cadre\s+(rules|review|allocation|management)|promotion|"
    r"retire|pension|reimbursement|transfer|award|\brti\b|annual report|minutes|purchase|supply|internship|course|training programme|"
    r"anti-?ragging|grievance|circular to|newsletter|gallery|photo|press release|login\b|portal$|guidelines?\b|"
    r"utili[sz]ation certificate|portal for|m\.?b\.?b\.?s|b\.?sc|m\.?sc|\bitep\b|syllabus|explore current|message from|has been launched|परीक्षा", re.I)
SKIP_URL = re.compile(r"annexure|application[-_ %20]*form|terms[-_ %20]*of[-_ %20]*reference|proforma|format|admission|samarth|"
                      r"youtube\.|facebook\.|twitter\.|x\.com/|instagram\.|whatsapp\.|play\.google|examsresults", re.I)

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "official_seen.json")

# many official sites use expired / broken certificates – we only READ public notices from them
_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE


def _get(url, timeout=10):
    """normal read; when the site blocks computers outside India → India proxy / India helper (india_route.py)"""
    import india_route
    route, v = india_route.fetch(url, lambda: _get_direct(url, timeout), timeout, max_age_h=12, why="official")
    if route == "direct":
        return v
    b, ct, final = v
    return b.decode("utf-8", "replace"), final


def _get_direct(url, timeout=10):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; JobNews notice reader)",
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        raw = net_guard.read_capped(r, 3_000_000, timeout)
        cs = r.headers.get_content_charset() or "utf-8"
        return raw.decode(cs, "replace"), r.geturl()


def _clean(t):
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\b0\d{3}[\s-]?\d{6,7}\b|-->|<--|\|", " ", t)          # phone numbers / arrows
    t = re.sub(r"\b(latest update|new!?|click here|read more)\b", " ", t, flags=re.I)
    t = re.sub(r"^\s*\d{1,3}\s*[.)]\s+", "", t)                         # "19. ADVERTISEMENT…"
    t = re.sub(r"\s+", " ", t).strip(" -–|:•»›>")
    t = re.sub(r"\b(new|NEW|New)\s*$", "", t).strip(" -–|:")
    return t


def _too_old(text, url, now):
    """True when every year written in the notice / link is older than this year (Jan–Feb: last year is fine)."""
    blob = text + " " + url
    years = [int(y) for y in re.findall(r"(?<!\d)(20[0-3]\d)(?!\d)", blob)]
    years += [2000 + int(b) for a, b in re.findall(r"(?<!\d)(20[0-3]\d)\s*[-–/]\s*(\d\d)(?!\d)", blob)]
    if not years:
        return False
    limit = now.year - 1 if now.month <= 2 else now.year
    return max(years) < limit


_ROW_PREF = re.compile(r"advertisement|notification|notice|details|detailed", re.I)


ROW_LAST = {}          # notice title -> last date read from the same table row (official website table)


def _row_date(txt):
    m = re.search(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)(?!\d)", txt or "")
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def _rows_to_links(page_html):
    """<tr><td>1</td><td>Long title</td><td>-</td><td>14/12/2026</td><td><a>Document</a>...</td></tr>
    -> one <li><a href=best>Long title</a></li> per row, so table notices are not missed.
    When the table has a "Last Date" column, that date is remembered in ROW_LAST."""
    extra = []
    for table in re.findall(r"(?is)<table\b.*?</table>", page_html):
        heads = [_clean(h).lower() for h in re.findall(r"(?is)<th\b[^>]*>(.*?)</th>", table)]
        last_col = next((i for i, h in enumerate(heads) if re.search(r"last date|closing date|end date|due date", h)), None)
        for row in re.findall(r"(?is)<tr\b.*?</tr>", table):
            links = re.findall(r'(?is)<a\b[^>]*?href\s*=\s*["\']([^"\'#][^"\']*)["\'][^>]*>(.*?)</a>', row)
            if not links or max(len(_clean(t)) for _, t in links) >= 25:
                continue                                      # no link, or the link already has its own title
            raw = re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", row)
            cells = [_clean(c) for c in raw if "<a" not in c.lower()]
            title = max(cells, key=len) if cells else ""
            if len(title) < 25:
                continue
            href = next((h for h, t in links if _ROW_PREF.search(_clean(t))), links[0][0])
            extra.append('<li><a href="%s">%s</a></li>' % (href, html.escape(title)))
            if last_col is not None and last_col < len(raw):
                d = _row_date(_clean(raw[last_col]))
                if d:
                    ROW_LAST[title[:220]] = d
    return "\n".join(extra)


def _json_to_links(body):
    """WordPress REST list ([{title:{rendered}, link}]) -> plain links."""
    try:
        items = json.loads(body)
    except Exception:
        return ""
    if isinstance(items, dict) and isinstance(items.get("result"), list):
        return _portal_to_links(items["result"])          # {"result": [...]} – APSC online portal "What's New"
    if not isinstance(items, list):
        return ""
    out = []
    for it in items:
        if isinstance(it, dict) and it.get("link"):
            t = it.get("title")
            t = t.get("rendered", "") if isinstance(t, dict) else (t or "")
            out.append('<li><a href="%s">%s</a></li>' % (it["link"], t))
    return "\n".join(out)


def _portal_to_links(rows):
    """APSC online portal: [{AdvertisementTitle…, AdvertisementPdf…}] → links (field names are read flexibly)"""
    out = []
    for it in rows:
        if not isinstance(it, dict):
            continue
        vals = [(k, v) for k, v in it.items() if isinstance(v, str) and v.strip()]
        title = next((v for k, v in vals if re.search(r"(?i)title|name|subject|desc|post", k) and len(v.split()) >= 2), "")
        title = title or max((v for k, v in vals if not re.search(r"^(https?:|/)", v)), key=len, default="")
        link = next((v for k, v in vals if re.search(r"(?i)\.pdf($|\?)", v)), "") or \
               next((v for k, v in vals if v.startswith("http")), "")
        if link and not link.startswith("http"):
            link = "https://apscrecruitment.in/" + link.lstrip("/")
        if not link:
            aid = next((str(v) for k, v in it.items() if re.search(r"(?i)^(advertisement)?id$", k)), "")
            link = "https://apscrecruitment.in/server/api/Advertisement/GetAdvertisementDetails/" + (aid or re.sub(r"\W+", "-", title)[:60])
        if title:
            out.append('<li><a href="%s">APSC Advertisement: %s – apply online</a></li>' % (html.escape(link, quote=True), html.escape(title)))
    return "\n".join(out)


def notices_from_page(page_html, base, now):
    out, seen = [], set()
    if page_html.lstrip().startswith("{") and '"result"' in page_html[:400]:
        page_html = _json_to_links(page_html)
    elif page_html.lstrip().startswith("["):
        page_html = _json_to_links(page_html)
    else:
        page_html = _rows_to_links(page_html) + "\n" + page_html   # row titles first, so they win the de-dup
    # anchor text, or the text of the row/list item around a short "Click here / Download" link
    for m in re.finditer(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#][^"\']*)["\'][^>]*>(.*?)</a>', page_html, re.S | re.I):
        href, txt = m.group(1).strip(), _clean(m.group(2))
        if href.lower().startswith(("javascript:", "mailto:", "tel:")):
            continue
        if len(txt) < 25 or re.fullmatch(r"(click here|download|view|read more|details|link|pdf|here|apply)( here)?", txt, re.I):
            start = max(page_html.rfind("<td", 0, m.start()), page_html.rfind("<li", 0, m.start()), page_html.rfind("<p", 0, m.start()))
            if start != -1 and m.start() - start < 600:
                txt = _clean(page_html[start:m.start()]) + " " + txt
        txt = txt[:220]
        if len(txt) < 25 or len(txt.split()) < 4:
            continue
        if not JOB_WORDS.search(txt) or NOT_JOB.search(txt) or is_junk(txt):
            continue
        url = urljoin(base, href).replace(" ", "%20")
        if not url.startswith(("http://", "https://")) or SKIP_URL.search(url) or _too_old(txt, url, now):
            continue
        path = urlparse(url).path
        if path in ("", "/") and (urlparse(url).hostname == urlparse(base).hostname
                                  or not re.search(r"result|admit|advertisement|notice|list", txt, re.I)):
            continue                                          # the site's own home page is never one notice (an admit/result portal is fine)
        q = urlparse(url).query
        keep_q = q and not re.search(r"\.(pdf|docx?|jpe?g|png)$", path, re.I)
        key = (url.split("#")[0] if keep_q else url.split("?")[0]).rstrip("/").lower()   # ?detail=ID pages are different notices
        tkey = re.sub(r"[^a-z0-9]", "", txt.lower())[:80]
        if key in seen or tkey in seen:
            continue                                          # same notice: keep the first link only
        seen.update((key, tkey))
        out.append((txt, url))
    return out


def _category(t):
    c = _category_base(t)
    low = t.lower()
    if c == "notify":
        if re.search(r"answer key|question paper", low):
            return "qpaper"
        if re.search(r"syllabus|exam pattern", low):
            return "syllabus"
        if re.search(r"schedule|programme|routine|exam(ination)? date|time ?table|postpone|reschedul", low):
            return "examdate"
    return c


def _category_base(t):
    t = t.lower()
    if re.search(r"admit card|e-?admit|call letter|hall ticket", t):
        return "admit"
    if re.search(r"result|selection list|select list|merit list|final list|selected candidates|provisionally selected|marks obtained", t):
        return "result"
    if re.search(r"shortlist|short-list|lists? of eligible|eligible\s*(&|and)\s*non|answer key|corrigendum|addendum|extension of|rescheduling|postpone|"
                 r"schedule of interview|interview (date|notice|schedule)|list of candidates|"
                 r"cancel|appointment letters?|ceremonial|joining report|document verification|verification of documents", t):
        return "notify"
    if re.search(r"schedule|programme|routine|venue|exam(ination)? date|hslc", t) and not re.search(r"advertisement|recruitment of|vacanc|applications are invited|walk[\s-]*in", t):
        return "notify"
    return "govt"


JUNK_LIST = re.compile(r"(?:^|\s)1\s*[.)]\s*\w[^0-9]{2,40}?\s2\s*[.)]\s*\w[^0-9]{2,40}?\s3\s*[.)]", re.I)   # "1.Advertisement 2.Terms Of Reference 3.Application Form"


def is_junk(txt):
    return bool(JUNK_LIST.search(txt or ""))


def tidy_title(t, url=""):
    """Small clean-ups for titles copied from official notice boards."""
    # "ADVERTISEMENT NO. 14/2026 Tezpur University is looking for …" → "Tezpur University is looking for …"
    # (numbers that name the unit, like "Advt No. URSC:04:2026", are kept – they help the reader)
    t2 = re.sub(r"^\s*(?:advertisement|advt\.?)\s*no\.?\s*\d{1,4}\s*/\s*\d{2,4}\s+(?:dated\s*[\d./-]+\s*)?[:\-\u2013]*\s*", "", t or "", flags=re.I)
    if len(t2) >= 25:
        t = t2[0].upper() + t2[1:]
    return t


def _interview(t, url):
    return bool(url and re.search(r"interview", url, re.I) and not re.search(r"interview", t, re.I))


def retitle(job):
    """Tidy the title of a notice saved by an older version (keeps the site name in front)."""
    site = next((s for s in OFFICIAL_SITES if s["name"] == job.get("official")), None)
    if not site:
        return tidy_title(job.get("title", ""), job.get("applyLink", ""))
    t = job.get("title", "")
    if t.startswith(site["name"] + ": "):
        t = t[len(site["name"]) + 2:]
    u = job.get("applyLink", "")
    head = job.get("title", "").lower()[:45]
    no_name = site["name"].lower().split(" /")[0] not in head and site["org"].split(" (")[0].lower() not in head
    return _title(t.rstrip("…"), site, u) if (tidy_title(t, u) != t or _interview(t, u) or no_name) else job.get("title", "")


def _title(txt, site, url=""):
    txt = tidy_title(txt, url)
    t = re.sub(r"\s*\(?\s*(\d+(\.\d+)?\s*(kb|mb))\s*\)?", "", txt, flags=re.I)
    t = re.sub(r"\s*(click here|download|view details?|read more)\s*$", "", t, flags=re.I).strip(" -–|:")
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:     # SHOUTING → Title Case
        t = re.sub(r"[A-Za-z][A-Za-z']*", lambda w: w.group(0) if len(w.group(0)) <= 4 and w.group(0).isupper() and w.group(0) in ("AB", "UB", "CN", "SI", "JRF", "SRF", "AIIB", "NHM", "APSC", "SLPRB", "AEGCL", "ISRO", "PST", "PET", "CDO", "HSLC", "ITI") else w.group(0).capitalize(), t)
    t = t[0].upper() + t[1:] if t else t
    short = site["name"]
    iv = _interview(t, url)
    head = t.lower()[:45]                     # the office name must be visible at the start of the title
    if short.lower().split(" /")[0] not in head and site["org"].split(" (")[0].lower() not in head:
        t = f"{short} Interview Notice: {t}" if iv else f"{short}: {t}"
    elif iv:
        t = f"Interview Notice: {t}"
    return t[:160].rstrip(" ,;-–") + ("…" if len(t) > 160 else "")


def _scan(site, now):
    found, last_err = [], None
    for page in site["pages"]:
        try:
            body, final = _get(page)
            found += notices_from_page(body, final, now)
        except Exception as e:
            last_err = e
    if not found and last_err is not None:
        raise last_err
    return found


def sites_with_overrides():
    """OFFICIAL_SITES, with the new page addresses that auto_doctor.py found after a website redesign."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "official_overrides.json"), encoding="utf-8") as f:
            over = json.load(f)
    except Exception:
        over = {}
    out = []
    for s in OFFICIAL_SITES:
        o = over.get(s["name"]) if isinstance(over, dict) else None
        if isinstance(o, dict) and isinstance(o.get("pages"), list) and o["pages"]:
            s = dict(s, pages=[p for p in o["pages"] if isinstance(p, str) and p.startswith("http")] + [p for p in s["pages"] if p not in o["pages"]])
        out.append(s)
    return out


def fetch_official(make_id, find_posts, log=print, sites=None):
    """Returns (new_jobs, ok_names). New jobs are only notices never seen before."""
    sites = sites or sites_with_overrides()
    now = datetime.now(IST)
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}
    state.setdefault("seen", {})          # url -> first seen date
    state.setdefault("sites", {})         # site name -> {"ok": date, "count": n}
    seen = state["seen"]

    # speed: a site that failed 3 times in a row is tried again only every 6 hours
    def due(s):
        info = state["sites"].get(s["name"], {})
        if info.get("fail", 0) < 3:
            return True
        try:
            import india_route
            if any(india_route.from_helper(p) for p in s["pages"]):
                return True                  # blocked abroad, but the India helper has a fresh copy
        except Exception:
            pass
        try:
            return (now - datetime.fromisoformat(info.get("lastTry", ""))).total_seconds() > 6 * 3600
        except Exception:
            return True
    todo = [s for s in sites if due(s)]
    try:
        import india_route                   # blocked sites that are resting: still on the India helper's list
        for s in sites:
            if s not in todo:
                for p in s["pages"]:
                    india_route.want(p, "official")
    except Exception:
        pass
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(lambda s: (s, _safe(_scan, s, now)), todo))

    new_jobs, ok = [], []
    for site, (items, err) in results:
        info = state["sites"].setdefault(site["name"], {})
        info["lastTry"] = now.isoformat(timespec="seconds")
        if err is not None:
            info["fail"] = info.get("fail", 0) + 1
            log(f"  · official site not reachable: {site['name']} ({str(err)[:60]})")
            continue
        info["fail"] = 0
        first_time = not info.get("ok")
        info["ok"] = now.date().isoformat()
        info["count"] = len(items)
        ok.append(f"{site['name']} ({len(items)})")
        fresh = [(t, u) for t, u in items if u not in seen]
        # a sudden flood (site redesign / better reader) = old notices seen for the first time:
        # treat it like a first visit so old notices do not show up as "new today"
        flood = len(fresh) > 3 * MAX_NEW_PER_SITE
        if flood and not first_time:
            log(f"  · {site['name']}: {len(fresh)} unseen links at once – taking only the newest {FIRST_RUN_TAKE}")
        take = fresh[:FIRST_RUN_TAKE] if (first_time or flood) else fresh[:MAX_NEW_PER_SITE]
        for t, u in fresh:
            seen[u] = now.date().isoformat()
        dom = urlparse(site["pages"][0]).hostname or ""
        dom = dom[4:] if dom.startswith("www.") else dom
        for i, (t, u) in enumerate(take):
            title = _title(t, site, u)
            posted_dt = now - timedelta(seconds=i)          # keep the page order
            new_jobs.append({
                "id": make_id(u),
                "title": title,
                "org": site["org"],
                "location": site["loc"],
                "posts": find_posts(title, "") if find_posts else "—",
                "lastDate": ROW_LAST.get(t, "—"),                  # date from the official table (date_check verifies it)
                **({"tableLast": ROW_LAST[t]} if t in ROW_LAST else {}),
                "category": _category(t),
                "posted": posted_dt.date().isoformat(),
                "postedAt": posted_dt.isoformat(),
                "firstSeen": posted_dt.isoformat(),
                "applyLink": u,
                "source": SOURCE_NAME,
                "official": site["name"],
                "auto": True,
                "details": {
                    "Organization": site["org"],
                    "Published on": f"Official website of {site['org']}",
                    "Official Website": dom,
                    "Notice": "Official notice / PDF – open “Read & Apply”",
                    "Source": f"{site['name']} (official website)",
                },
            })
    # keep the memory small: newest 4000 links
    if len(seen) > 4000:
        for u, _ in sorted(seen.items(), key=lambda kv: kv[1])[: len(seen) - 4000]:
            seen.pop(u, None)
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        log("  ! could not save official_seen.json:", e)
    return new_jobs, ok


def _safe(fn, *a):
    try:
        return fn(*a), None
    except Exception as e:
        return [], e


if __name__ == "__main__":      # quick manual test: python3 official_sources.py
    nw = datetime.now(IST)
    for s in OFFICIAL_SITES:
        items, err = _safe(_scan, s, nw)
        print(f"== {s['name']}: {'ERROR ' + str(err)[:60] if err else len(items)}")
        for t, u in items[:6]:
            print(f"   [{_category(t)}] {_title(t, s)[:110]}\n        {u[:110]}")
