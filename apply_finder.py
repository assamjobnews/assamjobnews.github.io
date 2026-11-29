"""
Apply-link finder – the DIRECT "Apply Online" / "Registration" / "Login" / "Application Form" link of a post.

Owner (Nov 2026): "tumi jitu Apply Online ba Application Form link diya, xokolu khali office website-r
home page link; beleg website-bur direct login page-r link diye – job portal-r bhitorot thaka direct link
bur ani diya."

Why the old way was not enough
  • Only ONE job website post was read (the one the post came from), and only its links TABLE.
  • Many websites write the apply link in a list / paragraph ("WCL Samvardhan Path Apply Online Portal"),
    so it was never seen.
  • When that one website itself linked only the office home page, the home page was shown.

What this does (every run, cached)
  1. Opens the post the job came from AND every other job website post about the same job that
     cross_check found (cross_cache.json "w" / "pw"), and jobassam's post when it has one.
  2. Reads EVERY link inside each post (tables, lists, paragraphs, buttons) and its label / the text
     just before it ("Apply Online", "Registration", "Login", "Application Form", "Apply Link" …).
  3. Keeps only official / real form links: never a job-news website, social media, app or shortener.
  4. Scores them: a deep link (login / registration / apply page, an online form portal, a Google Form,
     a form PDF) beats a home page. A link named by two websites beats one named by one.
  5. The best DEEP link is used as the post's Apply button. A home page is used only when nothing
     better exists anywhere (then the button says the official website).
"""
import json
import os
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import rich_details as R
from official_link import not_official

CACHE_NAME = "apply_cache.json"
MAX_FETCH = 150                    # pages opened per run (the rest come from the cache)
TTL_H = 20                         # a page is read again after this many hours (open posts only)

APPLY_TXT = re.compile(r"(?i)\bapply\b|application|online\s*form|registration|register|\blog\s*-?\s*in\b|\blogin\b|"
                       r"form\s*fill|e-?form|sign\s*-?\s*up|\bportal\b|candidate\s*(login|corner)|\bform\b")
STRONG_TXT = re.compile(r"(?i)apply\s*(online|now|here|link)|online\s*(application|form|apply|registration)|"
                        r"registration|register|\blog\s*-?\s*in\b|\blogin\b|sign\s*-?\s*up|form\s*fill|candidate\s*login|"
                        r"application\s*(form|link|portal)")
BAD_TXT = re.compile(r"(?i)notification|advertisement|advt|notice|brochure|prospectus|bulletin|syllabus|admit|result|"
                     r"answer\s*key|fee\s*pay|payment|status|correction|edit|helpdesk|help\s*desk|grievance|contact|"
                     r"official\s*web\s*site|official\s*site|home\s*page|whatsapp|telegram|app\b|join|follow")
FORM_FILE = re.compile(r"(?i)\.(pdf|docx?)(\?|#|$)")
SHORT = re.compile(r"(?i)(^|\.)(bit\.ly|tinyurl\.com|t\.co|cutt\.ly|rb\.gy|shorturl\.at|is\.gd|goo\.gl|ow\.ly|t\.me|wa\.me|"
                   r"chat\.whatsapp\.com|play\.google\.com|apps\.apple\.com|youtube\.com|youtu\.be|facebook\.com|"
                   r"instagram\.com|twitter\.com|x\.com|linkedin\.com|telegram\.me|whatsapp\.com|amazon\.|flipkart\.)$")
DEEP_PATH = re.compile(r"(?i)login|log-in|signin|sign-in|regist|apply|applic|onlineform|online-form|recruit|candidate|"
                       r"career|vacanc|job|form|portal|eform|admission|cand")
# online-form portals that offices use (exam agencies, national portals) – fine even when the office's own address is different
FORM_PORTAL = re.compile(r"(?i)(^|\.)(ibps\.in|digialm\.com|cbexams\.com|onlineregistrationform\.org|registrationform\.in|"
                         r"nta\.ac\.in|nta\.nic\.in|ntaonline\.in|examinationservices\.nic\.in|nats\.education\.gov\.in|"
                         r"apprenticeshipindia\.gov\.in|scholarships\.gov\.in|samarth\.edu\.in|samarth\.ac\.in|ssc\.gov\.in|"
                         r"upsconline\.nic\.in|upsconline\.gov\.in|recruitment\.nic\.in|ncs\.gov\.in|mkcl\.org|cdac\.in|"
                         r"sebaonline\.org|freshersworld\.com)$")
AGENCY = re.compile(r"(?i)(^|\.)(ibps\.in|digialm\.com|cbexams\.com|onlineregistrationform\.org|registrationform\.in)$")
SUB_DEEP = re.compile(r"(?i)^(recruit|recruitment|careers?|jobs?|apply|applyonline|online|reg|registration|erecruit|eform|"
                      r"admission|portal|ora|candidate|exam)\w*\.")


def _host(u):
    return (urllib.parse.urlsplit(u or "").hostname or "").lower()


def _clean(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"&nbsp;|&#160;", " ", s)
    s = re.sub(r"&amp;", "&", s)
    s = re.sub(r"&#8211;|&#8212;", "-", s)
    s = re.sub(r"&#\d+;|&\w+;", " ", s)
    return " ".join(s.split())


def is_home(u):
    p = urllib.parse.urlsplit(u or "")
    path = re.sub(r"(?i)/(index|default|home)\.(html?|php|aspx?|jsp)$", "/", p.path or "/")
    return path.strip("/") in ("", "en", "hi", "home", "eng", "english") and not p.query


def site_key(h):
    """own address of an office: 'nhmssd.assam.gov.in' stays whole (every Assam office ends in assam.gov.in)"""
    h = (h or "").lower().removeprefix("www.")
    p = h.split(".")
    if len(p) >= 4 and p[-2] in ("gov", "nic") and p[-1] == "in":
        return ".".join(p[-4:])
    return R._base(h)


def is_direct(u):
    """a page where the form is filled: not an office home page (a recruitment portal's own address counts)"""
    h = _host(u).removeprefix("www.")
    return bool(u) and (not is_home(u) or bool(SUB_DEEP.search(h)) or bool(AGENCY.search(h)) or bool(R.GFORM.search(u))
                        or bool(FORM_PORTAL.search(h)) or bool(re.search(r"(?i)apply|recruit|career", h))
                        or bool(re.search(r"(?i)^[\w-]+\.(samarth\.edu\.in|samarth\.ac\.in|registrationform\.in)$", h)))


def link_ok(u, job_hosts, names=()):
    """the office's OWN address, its online-form agency, or a national form portal – never another office,
    a job-news website, social media, an app, a shop or a shortener (side bars of job websites are full of those)"""
    if not re.match(r"(?i)^https?://", u or "") or "utm_" in u:
        return False
    h = _host(u)
    if not h or SHORT.search(h) or R.NEWS_HOST.search(h) or R.BRAND.search(h) or R.BRAND.search(u.split("?")[0]):
        return False
    if R.GFORM.search(u):
        return True
    if not_official(u):
        return False
    if site_key(h) in job_hosts or R._base(h.removeprefix("www.")) in {x for x in job_hosts if not x.endswith(("gov.in", "nic.in"))}:
        return True
    if FORM_PORTAL.search(h):
        return True
    labels = re.split(r"[.-]", h)
    return any(n in labels or (len(n) >= 4 and any(l.startswith(n) for l in labels)) for n in names)


def links_in(html, page_url=""):
    """every link inside a post with its label: (url, anchor text, text just before it, row text)"""
    out = []
    own = _host(page_url).removeprefix("www.")
    for m in re.finditer(r"(?is)<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", html or ""):
        u = m.group(1).strip().replace("&amp;", "&")
        if own and _host(u).removeprefix("www.") == own:
            continue
        txt = _clean(m.group(2))[:120]
        before = _clean(html[max(0, m.start() - 400):m.start()])[-90:]
        # the table row / list item that holds the link
        rs = max(html.rfind("<tr", 0, m.start()), html.rfind("<li", 0, m.start()), html.rfind("<p", 0, m.start()))
        re_ = min([x for x in (html.find("</tr>", m.end()), html.find("</li>", m.end()), html.find("</p>", m.end())) if x > 0] or [m.end()])
        row = _clean(html[rs:re_])[:200] if rs >= 0 and m.start() - rs < 1500 else ""
        out.append((u, txt, before, row))
    return out


def candidates(html, page_url, job_hosts, names=(), main_hosts=()):
    """→ [(url, score, kind, label)] apply links found inside one post"""
    got = {}
    for u, txt, before, row in links_in(html, page_url):
        if not link_ok(u, job_hosts, names):
            continue
        label = txt if APPLY_TXT.search(txt) and not re.fullmatch(r"(?i)click\s*here|here|link|open|visit", txt) else ""
        if not label:
            tail = re.split(r"(?i)click\s*here|\|", before)
            ctx = (row.replace(txt, " ") if row else "") or (tail[-1] if tail else "")
            ctx = ctx[-80:]
            if APPLY_TXT.search(ctx):
                label = ctx
        if not label:
            continue
        lab_bad = BAD_TXT.search(label) and not STRONG_TXT.search(label)
        if lab_bad:
            continue
        if re.search(r"(?i)fee|payment|status|admit|result|answer|syllabus|correction|edit\b", label) and not re.search(r"(?i)apply|regist|login|log in", label):
            continue
        kind = "form" if FORM_FILE.search(u) else "online"
        if kind == "form" and not re.search(r"(?i)form|application|format|proforma|pro-forma", label + " " + u):
            continue                                       # a PDF that is the notice, not the form
        s = 0
        h = _host(u)
        path = urllib.parse.urlsplit(u).path + "?" + urllib.parse.urlsplit(u).query
        deep = kind == "form" or bool(R.GFORM.search(u)) or (not is_home(u) and (DEEP_PATH.search(path) or AGENCY.search(h))) \
            or bool(SUB_DEEP.search(h.removeprefix("www."))) or bool(AGENCY.search(h)) \
            or bool(re.search(r"(?i)^[\w-]+\.(samarth\.edu\.in|samarth\.ac\.in|registrationform\.in)$", h)) \
            or bool(re.search(r"(?i)apply|recruit|career", h)) or bool(FORM_PORTAL.search(h))
        hh = h.removeprefix("www.")
        if not deep and STRONG_TXT.search(label) and hh.count(".") >= 2 and hh not in main_hosts \
                and not re.match(r"(?i)^(docs|cdn|static|files|img|images|media|upload|uploads)\.", hh) \
                and site_key(hh) != hh and len(hh.split(".")) > len(site_key(hh).split(".")):
            deep = True                                    # the office's own apply portal (samvardhanpath.westerncoal.in …)
        if not deep:
            continue                                       # a home page or some other page (notice board …) – not a direct apply link
        if STRONG_TXT.search(label):
            s += 3
        elif APPLY_TXT.search(label):
            s += 1
        if R.GFORM.search(u) or AGENCY.search(h):
            s += 4                                         # the online form itself
        if kind == "form":
            s += 2
        if re.search(r"(?i)login|signin|regist|apply|applic|eform|onlineform", path):
            s += 3
        elif not is_home(u):
            s += 2
        old = got.get(u)
        if not old or old[1] < s:
            got[u] = (u, s, kind, label[:80])
    return list(got.values())


def _job_hosts(j):
    hs = set()
    for u in (j.get("off"), j.get("offPre"), j.get("ap"), (j.get("details") or {}).get("Official Website")):
        u = str(u or "")
        if u and "://" not in u and " " not in u:
            u = "https://" + u
        h = _host(u).removeprefix("www.")
        if h:
            hs.add(site_key(h))
    hs.discard("")
    return hs


def _main_hosts(j):
    """the office's main website address(es) – its home page is never a direct apply link"""
    out = set()
    for u in (j.get("off"), (j.get("details") or {}).get("Official Website")):
        u = str(u or "")
        if u and "://" not in u and " " not in u:
            u = "https://" + u
        h = _host(u).removeprefix("www.")
        if h:
            out.add(h)
    return out


def _names(j):
    """the office's own short names (CPCL, NHPC, RITES …) – a link address that carries one belongs to the office"""
    out = set()
    try:
        import cross_check
        out = {n for n in cross_check.org_abbr(j.get("org") or "") if len(n) >= 3}
    except Exception:
        pass
    for w in re.findall(r"\b[A-Z][A-Z&]{2,7}\b", (j.get("org") or "") + " " + (j.get("title") or "")):
        w = w.replace("&", "").lower()
        if len(w) >= 3 and w not in ("out", "for", "and", "the", "new", "pdf", "apply", "post", "posts", "exam", "govt",
                                     "deo", "iti", "mts", "ldc", "udc", "asi", "phd", "jrf", "srf", "faq", "nhm", "all"):
            out.add(w)
    return out


def best(found):
    """found = [(url, score, kind, label, site)] from all posts → (url, kind, label) or None"""
    if not found:
        return None
    agg = {}
    for u, s, kind, label, site in found:
        k = u.rstrip("/").lower()
        a = agg.setdefault(k, {"u": u, "s": s, "kind": kind, "label": label, "sites": set()})
        a["sites"].add(site)
        if s > a["s"]:
            a.update(u=u, s=s, kind=kind, label=label)
    for a in agg.values():
        a["s"] += 2 * (len(a["sites"]) - 1)                # named by more websites → more sure
    top = max(agg.values(), key=lambda a: (a["s"], len(a["sites"])))
    return top["u"], top["kind"], top["label"], len(top["sites"])


def _links_only(html):
    """keep only the links and a little text around them (small cache)"""
    out = []
    for m in re.finditer(r"(?is)<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", html or ""):
        rs = max(html.rfind("<tr", 0, m.start()), html.rfind("<li", 0, m.start()), html.rfind("<p", 0, m.start()), m.start() - 400)
        out.append("<p>" + _clean(html[rs:m.start()])[-120:] + f' <a href="{m.group(1)}">' + _clean(m.group(2))[:100] + "</a></p>")
    return "".join(out)[:60000]


APPLY_ROW = re.compile(r"(?i)apply\s*online|online\s*appl|apply\s*(link|now|here)|registration|register|log\s*-?\s*in|login|application\s*(form|link)|online\s*form")


def fix_links_table(here, j, ap, kind):
    """the post's Important Links table (d/<id>.json): the Apply Online row gets the DIRECT link too"""
    fn = os.path.join(here, R.OUT_DIR, re.sub(r"[^0-9A-Za-z_-]", "", str(j.get("id"))) + ".json")
    try:
        with open(fn, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return
    changed, has, first = False, False, None
    for b in d.get("b") or []:
        rows = b.get("kv")
        if not isinstance(rows, list):
            continue
        for r in rows:
            if isinstance(r, list) and len(r) > 1 and isinstance(r[1], list) and str(r[1][1]).startswith("http"):
                if first is None:
                    first = rows
                if APPLY_ROW.search(str(r[0])) and not re.search(r"(?i)fee|status|admit|result|correction", str(r[0])):
                    has = True
                    if is_home(r[1][1]) and r[1][1] != ap:
                        r[1] = [r[1][0], ap]
                        changed = True
    if not has and first is not None:
        first.insert(0, ["Application Form" if kind == "form" else "Apply Online", ["Click Here", ap]])
        changed = True
    if changed:
        with open(fn, "w", encoding="utf-8") as f:
            f.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")))


URL_IN_TEXT = re.compile(r"(?i)\b((?:https?://|www\.)[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s<>\"')\]]*)?)")


def notice_candidates(text, job_hosts, names):
    """apply links written inside the official notice itself ("apply online at https://…/register")"""
    t = re.sub(r"(?<=[/.])\s*\n\s*(?=[\w/])", "", text or "")       # a web address broken over two lines
    got = {}
    for m in URL_IN_TEXT.finditer(t):
        u = m.group(1).rstrip(".,;:")
        if u.lower().startswith("www."):
            u = "https://" + u
        ctx = " ".join(t[max(0, m.start() - 160):m.start()].split())[-110:]
        if not APPLY_TXT.search(ctx) or not link_ok(u, job_hosts, names):
            continue
        if re.search(r"(?i)(fee|payment|admit|result|answer\s*key|syllabus|grievance|helpdesk)\W*$", ctx[-40:]):
            continue
        h = _host(u)
        path = urllib.parse.urlsplit(u).path
        kind = "form" if FORM_FILE.search(u) else "online"
        deep = kind == "form" or bool(R.GFORM.search(u)) or (not is_home(u) and DEEP_PATH.search(path)) \
            or bool(SUB_DEEP.search(h.removeprefix("www."))) or bool(AGENCY.search(h))
        if not deep:
            continue
        s = (3 if STRONG_TXT.search(ctx) else 1) + (4 if R.GFORM.search(u) or AGENCY.search(h) else 0) \
            + (3 if re.search(r"(?i)login|signin|regist|apply|applic|eform|onlineform", path) else 2)
        if not got.get(u) or got[u][1] < s:
            got[u] = (u, s, kind, ctx[-80:])
    return list(got.values())


def _notice_text(u):
    import cross_check
    b, ct = cross_check._get(u, timeout=40, lenient=True, limit=25_000_000)
    if b[:5] == b"%PDF-" or "pdf" in ct:
        return cross_check.pdf_text(b)
    return _clean(b.decode("utf-8", "ignore"))[:200000]


def _fetch(u):
    page = R._fetch(u)
    try:
        return R.article_body(page) or page
    except Exception:
        return page


def run(jobs, here, log=print):
    """sets j['ap'] / j['apk'] to the best DIRECT apply link found inside the job websites' posts"""
    now = datetime.now()
    path = os.path.join(here, CACHE_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    try:
        with open(os.path.join(here, "cross_cache.json"), encoding="utf-8") as f:
            cross = json.load(f)
    except Exception:
        cross = {}
    try:
        with open(os.path.join(here, "link_cache.json"), encoding="utf-8") as f:
            link_cache = json.load(f)
    except Exception:
        link_cache = {}
    ja_by_id = {}
    try:
        import jobassam
        import cross_check
        ja_all = [x for x in jobassam.entries(here) if x.get("t") and x.get("u")]
    except Exception:
        ja_all, cross_check = [], None
    today = now.date().isoformat()

    todo = []
    for j in jobs:
        if not j.get("auto") or j.get("news") or j.get("category") not in ("govt", "private", "admission", "scholarship", "entrance"):
            continue
        ld = j.get("lastDate")
        if ld not in (None, "", "—") and ld < today:
            continue                                       # closed – keep what it has
        urls = []
        a = str(j.get("applyLink") or "")
        if a.startswith("http") and (R.NEWS_HOST.search(_host(a)) or R.BRAND.search(_host(a)) or "/20" in a or "/articles/" in a):
            urls.append(a)
        e = cross.get(str(j.get("id"))) or {}
        for w in list(e.get("w") or []) + list(e.get("pw") or []):
            u = str(w.get("u") or "")
            if u.startswith("http") and u not in urls and not u.rstrip("/").endswith((".com", ".in")):
                urls.append(u)
        if ja_all and cross_check:
            m = [x for x in ja_all if cross_check.same_post(j, x["t"], x["t"], x.get("day"))]
            for x in m[:1]:
                if x["u"] not in urls:
                    urls.append(x["u"])
        if urls:
            todo.append((j, urls[:6]))

    need = []
    todo.sort(key=lambda x: is_direct(x[0].get("ap") or ""))      # posts with no direct link yet are read first
    for j, urls in todo:
        for u in urls:
            c = cache.get(u)
            fresh = c and c.get("ts", "") >= (now - timedelta(hours=2 if c.get("err") else TTL_H)).isoformat()
            if not fresh and u not in need:
                need.append(u)
    need = need[:MAX_FETCH]
    by = {}
    for u in need:
        by.setdefault(_host(u), []).append(u)
    need = [x for grp in __import__("itertools").zip_longest(*by.values()) for x in grp if x]

    def get(u):
        try:
            return u, _fetch(u), ""
        except Exception as ex:
            return u, None, str(ex)[:60]

    pages = {}
    if need:
        with ThreadPoolExecutor(6) as ex:
            for u, html, err in ex.map(get, need):
                pages[u] = html
                if html is None:
                    c = cache.get(u) or {}
                    c.update(ts=now.isoformat(timespec="seconds"), err=err)          # the earlier page (if any) is still used
                    cache[u] = c

    n_set = n_deep = n_home = 0
    for j, urls in todo:
        hosts, names, mains = _job_hosts(j), _names(j), _main_hosts(j)
        found = []
        for u in urls:
            html = pages.get(u)
            if html is not None:
                cands = candidates(html, u, hosts, names, mains)
                cache[u] = {"ts": now.isoformat(timespec="seconds"), "h": _links_only(html)}
            else:
                c = cache.get(u) or {}
                if c.get("h") is not None:
                    cands = candidates(c["h"], u, hosts, names, mains)
                else:
                    cands = []
            site = _host(u).removeprefix("www.")
            for x in cands:
                if (link_cache.get(x[0]) or {}).get("fails", 0) >= 2:
                    continue                               # dead on two checks in a row
                found.append((x[0], x[1], x[2], x[3], site))
        b = best(found)
        old = j.get("ap") or ""
        if old and is_direct(old) and (link_cache.get(old) or {}).get("fails", 0) < 2 \
                and not (is_home(old) and b and not is_home(b[0]) and site_key(_host(b[0])) == site_key(_host(old))):
            n_deep += 1
            continue                                       # the post already has a direct link – it stays
                                                           # (a portal's front page gives way to its own login / registration page)
        if b:
            u, kind, label, nsites = b
            j["ap"], j["apk"] = u, kind                    # a DIRECT apply / login / form page from inside a job website post
            n_set += 1
            n_deep += 1
            fix_links_table(here, j, u, kind)
        else:
            n_home += 1

    # still no direct link → read the OFFICIAL NOTICE itself: it usually says "apply online at https://…"
    left = [j for j, _ in todo if not is_direct(j.get("ap") or "")]
    left += [j for j in jobs if j.get("auto") and not j.get("news") and j.get("category") in ("govt", "private", "admission", "scholarship", "entrance")
             and j not in left and not is_direct(j.get("ap") or "") and not (j.get("lastDate") not in (None, "", "—") and j["lastDate"] < today)
             and j.get("id") not in {x.get("id") for x, _ in todo}]
    ncache = cache.setdefault("_notice", {})
    nneed = []
    for j in left:
        off = str(j.get("off") or "")
        if off.startswith("http") and not is_home(off):
            c = ncache.get(off)
            if not c or c.get("ts", "") < (now - timedelta(days=3 if c.get("err") else 30)).isoformat():
                nneed.append(off)
    nneed = list(dict.fromkeys(nneed))[:25]

    def nget(u):
        try:
            return u, _notice_text(u), ""
        except Exception as ex:
            return u, None, str(ex)[:60]
    if nneed:
        with ThreadPoolExecutor(6) as ex:
            for u, txt, err in ex.map(nget, nneed):
                if txt is None:
                    ncache[u] = {"ts": now.isoformat(timespec="seconds"), "err": err}
                else:
                    urls = [m.group(0) for m in URL_IN_TEXT.finditer(txt)]
                    # keep just the web addresses with the words before them
                    keep_txt = " ".join(" ".join(txt[max(0, m.start() - 160):m.end()].split()) + " \n" for m in URL_IN_TEXT.finditer(txt))
                    ncache[u] = {"ts": now.isoformat(timespec="seconds"), "t": keep_txt[:30000], "n": len(urls)}
    n_off = 0
    for j in left:
        off = str(j.get("off") or "")
        t = (ncache.get(off) or {}).get("t")
        if not t:
            continue
        found = [(x[0], x[1], x[2], x[3], "notice") for x in notice_candidates(t, _job_hosts(j), _names(j))
                 if (link_cache.get(x[0]) or {}).get("fails", 0) < 2]
        b = best(found)
        if b:
            j["ap"], j["apk"] = b[0], b[1]
            fix_links_table(here, j, b[0], b[1])
            n_off += 1
            n_deep += 1
    ncache_keep = {u for u in (str(j.get("off") or "") for j in jobs) if u}
    cache["_notice"] = {u: c for u, c in ncache.items() if u in ncache_keep}

    for j in jobs:                                         # flag for the website: 1 = a DIRECT apply / login / form page
        if j.get("ap") and is_direct(j["ap"]):
            j["apd"] = 1
        else:
            j.pop("apd", None)

    keep = {u for _, urls in todo for u in urls} | {"_notice"}
    cache = {u: c for u, c in cache.items() if u in keep or str(c.get("ts", "")) >= (now - timedelta(days=20)).isoformat()}
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(path + ".tmp", path)
    except OSError:
        pass
    log(f"  🔗 Apply links: {len(todo)} open posts checked in {sum(len(u) for _, u in todo)} job-website posts "
        f"({len(need)} opened now) + {len(nneed)} official notices read → {n_deep} direct apply/login links "
        f"({n_off} from the notice itself)")
    return {"checked": len(todo), "deep": n_deep, "home": n_home}
