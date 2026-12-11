"""Full post details (like a complete job-news article) for every post.

For each post the full article is turned into clean, structured blocks:
  {"h": "Heading", "l": 2|3}       heading
  {"kv": [[label, value], ...]}    label : value facts (Post name, Age limit, Fee …)
  {"t": {"head": [...], "rows": [[cell, ...], ...]}}   a table (vacancy, dates, exam pattern …)
        a cell is "text" or ["text", "https://official.link"]
  {"p": "text"}                    a short paragraph
  {"ul": [...]} / {"ol": [...]}    a list / numbered steps

Rules (owner's instructions):
  * the name / links of any job-news website are NEVER shown – only official links survive;
  * WhatsApp / Telegram / app / e-book / "join us" / ads / FAQ / disclaimer parts are removed;
  * jobassam.in is the most trusted website: when it has the same recruitment, its article is used.
  * dates inside the article never contradict the checked last / start date of the post.

Files: rich_cache.json (saved articles, so pages are not downloaded again) and d/<post id>.json (what visitors load).
"""
import html
import json
import os
import re
import urllib.parse
import urllib.request
import net_guard  # noqa – hard time limit for downloads
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_NAME = "rich_cache.json"
OUT_DIR = "d"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
FORMAT = 3                    # change → every saved article is read again in the new layout
MAX_FETCH = 400               # new article pages downloaded per run (the rest come next run)
ARTICLE_HOSTS = ("freejobalert.com", "indgovtjobs.in", "dailyassamjob.in", "nenow.in", "gyaanjob.com", "jobassam.in")

try:
    from official_link import not_official
except Exception:                                    # pragma: no cover
    def not_official(u):
        return True

# any text that names a job-news website, social media or a promotion → the whole line goes
BRAND = re.compile(
    r"job\s*assam|freejob\s*alert|free\s*job\s*alert|\bFJA\b|daily\s*assam\s*job|ind\s*govt\s*jobs|indgovtjobs|\bne\s*now\b|nenow|"
    r"gyaan\s*job|sarkari\s*(result|exam|naukri|yojana|job)|rojgar\s*result|jobriya|govtjobsblog|assamjobalert|careerpower|adda\s*247|testbook|"
    r"whats\s*app|telegram|instagram|facebook|youtube|twitter|\bX\s*\(twitter\)|google\s*news|preferred\s*source|"
    r"(download|install|get)\s+(our|the|this|free)?\s*(mobile\s*)?app\b|mobile\s*app|play\s*store|android\s*app|"
    r"join\s+(our|us|now|the\s+(group|channel|community))|follow\s+(us|our)|subscribe|e-?book|discover\s+more|also\s+read|read\s+also|"
    r"related\s+(post|job|article)s?|you\s+may\s+(also\s+)?like|play\s+(fun\s+)?games|share\s+(this|on)|copy\s+link|"
    r"\bour\s+(website|site|portal|team|channel|group|page)\b|this\s+(website|site|portal|page)\b|bookmark|notification\s+bell|"
    r"comment\s+(below|box)|let\s+us\s+know|stay\s+tuned|keep\s+visiting|visit\s+us|disclaimer|updated\s+(on\s+)?\w+\s+\d{1,2},\s+\d{4}|"
    r"age\s+calculator|image\s+(compressor|resizer)|photo\s+(compressor|resizer)|pdf\s+(compressor|tools?)|\bour\s+(free\s+)?[\w-]+\s*(tool|compressor|resizer|calculator|maker|converter)s?\b|"
    r"documents?\s+here\s+if\s+needed|resize\s+your\s+(photo|documents?)[^.]*\bhere\b|"
    r"\b(we|our|us)\b|mock\s+(typing\s+)?tests?|\bbuy\b|\b(exam\s+)?notes\b|\bmcqs?\b|books?\b|online\s+course|coaching|"
    r"save\s+this\s+(job|post)|have\s+a\s+question|ask\s+(about|a\s+question)|reminder|alerts?\s+by\s+email|get\s+(free\s+)?(job\s+)?alerts|"
    r"written\s+by|\bauthor\b|advertisement\s*$|sponsored|\bad\b",
    re.I)
# sections that are never copied
BAD_HEAD = re.compile(r"faq|frequently\s+asked|question|about\s+(us|the\s+author)|conclusion|final\s+words|related|latest|similar|"
                      r"trending|more\s+(jobs|updates)|popular|recent|share|comment|disclaimer|join|follow|app\b|telegram|whatsapp|"
                      r"table\s+of\s+contents?|^contents$|quick\s+links|also\s+check|^tags?$", re.I)
ICONS = ((r"official\s+source", "📄"),
         (r"vacanc|post[- ]?wise|category[- ]?wise|seat|posts?\s+details|breakup", "👥"),
         (r"date|schedule|calendar|timeline", "📅"),
         (r"\bfees?\b|payment", "💰"),
         (r"\bage\b", "🎂"),
         (r"qualification|eligib|education|who\s+can\s+apply", "🎓"),
         (r"document|enclos|what\s+to\s+bring|attach", "📎"),
         (r"instruction|points?\s+to\s+note|key\s+points|important\s+notes?|terms", "📌"),
         (r"salary|pay\s*scale|pay\b|stipend|remuneration|emolument", "💵"),
         (r"selection|merit|interview|document\s+verification|cbat|skill\s+test|physical", "✅"),
         (r"pattern|syllabus|cbt|exam\s+(details|structure)|marks|paper", "📝"),
         (r"how\s+to|steps?|procedure|process\s+to|apply|download|check", "🪜"),
         (r"link", "🔗"),
         (r"summary|overview|glance|highlights|details|recruitment|notification|about", "📋"))
DATE_RX = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[\s./-]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[\s,./-]*(\d{4})|"
                     r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", re.I)
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
LAST_LABEL = re.compile(r"^(online\s+)?(application\s+)?(last|closing|end)\s+date(\s+date)?(\s+(to|for|of)\s+(apply|online\s+application|application|registration|submission|online\s+registration|receipt)[\w\s]*)?$|"
                        r"^(apply|application|registration)\s+(end|close|last)\s*(date|s)?$|^last\s+date$", re.I)
START_LABEL = re.compile(r"^(online\s+)?(application|registration|apply)\s+(start|begin|open)s?(\s+date)?(\s+from)?$|^start\s+date(\s+(to|for|of)\s+(apply|online\s+application|application|registration))?$|"
                         r"^(starting|opening)\s+date(\s+(to|for|of)\s+(apply|online\s+application|application|registration))?$", re.I)


def _text(h):
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip(" :|\u00a0")
    return re.sub(r"^[–-]+\s*", "", t)


AUTHOR = re.compile(r"^(by|posted\s+by)\s+[A-Z][a-z]+(\s+[A-Z][a-z]+)?$")


def _scrub(t):
    """drop only the sentences that name a website / promotion; keep the useful rest"""
    if not t or not BRAND.search(t):
        return t
    keep = [x for x in re.split(r"(?<=[.!?])\s+", t) if x and not BRAND.search(x)]
    return " ".join(keep).strip()


def _ok_text(t):
    return bool(t) and not BRAND.search(t) and not AUTHOR.match(t)


def _links(h):
    """official links inside a piece of html → [(text, url)]"""
    out = []
    for href, inner in re.findall(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h or ""):
        u = html.unescape(href).strip()
        if u.startswith("http") and ((not not_official(u) and not BRAND.search(u)) or GFORM.search(u)):
            out.append((_text(inner) or "Open", u))
    return out


# the office's own Google Form (many small offices take applications this way)
GFORM = re.compile(r"(?i)^https://(docs\.google\.com/forms/|forms\.gle/)")
# rows of the Important Links table that are about applying / the form / the notice
APPLY_LAB = re.compile(r"(?i)apply|application|online\s*form|registration|register|log\s*in|login|form\s*fill|e-?form|\bform\b")
NOTICE_LAB = re.compile(r"(?i)notification|advertisement|advt|notice|brochure|prospectus|bulletin")


def _had_link(h):
    return bool(re.search(r'(?i)<a\b[^>]*href="https?:', h or ""))


def article_body(page):
    """The article part of a whole web page (entry-content / post-body), without menus, sidebars and comments."""
    m = re.search(r"""(?is)<(div|section|article)\b[^>]*class=["'][^"']*\b(entry-content|post-body|post-content|article-content|single-content)\b[^"']*["'][^>]*>""", page or "")
    if not m:
        return ""
    tag, pos, depth = m.group(1).lower(), m.end(), 1
    for t in re.finditer(r"(?is)<(/?)(%s)\b[^>]*>" % tag, page[pos:]):
        depth += -1 if t.group(1) else 1
        if depth == 0:
            return page[pos:pos + t.start()]
    return page[pos:pos + 200000]


def _cf_dec(hx):
    """Cloudflare e-mail protection ('data-cfemail' / '/cdn-cgi/l/email-protection#…') → the real e-mail address"""
    try:
        k = int(hx[:2], 16)
        e = "".join(chr(int(hx[i:i + 2], 16) ^ k) for i in range(2, len(hx), 2))
        return e if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", e) else ""
    except Exception:
        return ""


NO_MAIL = "the e-mail given in the official notice"


def cf_emails(h):
    """'[email protected]' never reaches the website: decode it, or say where the e-mail is"""
    if not h or "protected" not in h and "cfemail" not in h:
        return h
    h = re.sub(r'(?is)<a\b[^>]*href="[^"]*/cdn-cgi/l/email-protection#([0-9a-f]{4,})"[^>]*>.*?</a>', lambda m: _cf_dec(m.group(1)) or NO_MAIL, h)
    h = re.sub(r'(?is)<(span|a)\b[^>]*data-cfemail="([0-9a-f]{4,})"[^>]*>.*?</\1>', lambda m: _cf_dec(m.group(2)) or NO_MAIL, h)
    return re.sub(r"(?i)\[\s*email(?:&#160;|&nbsp;|\u00a0|\s)+protected\s*\]", NO_MAIL, h)


def blocks_from(content, title=""):
    """article html → list of clean blocks (see module doc)."""
    content = cf_emails(content)
    c = re.sub(r"(?is)<(script|style|noscript|iframe|form|button|svg|select|ins|aside|nav|footer)\b.*?</\1>", " ", content or "")
    c = re.sub(r"(?is)<!--.*?-->", " ", c)
    c = re.sub(r"(?is)<div\b[^>]*class=[\"'][^\"']*(share|social|related|adsbygoogle|ads-|ad-slot|toc|whatsapp|telegram|author|comment|breadcrumb)[^\"']*[\"'][^>]*>", "<div>", c)
    out, kv, skip_level = [], [], 0
    n_text = 0

    def flush():
        nonlocal kv
        if kv:
            out.append({"kv": kv})
            kv = []

    for m in re.finditer(r"(?is)<(h[1-4]|table|p|ul|ol)\b[^>]*>(.*?)</\1>", c):
        tag, inner = m.group(1).lower(), m.group(2)
        if tag[0] == "h":
            lvl = max(2, int(tag[1]))
            t = re.sub(r"^[^\w(₹]+", "", _text(inner))
            if skip_level and lvl > skip_level:
                continue
            skip_level = 0
            if not t or len(t) > 140:
                continue
            if BAD_HEAD.search(t) or BRAND.search(t):
                skip_level = lvl
                continue
            flush()
            if out and "h" in out[-1]:
                out.pop()                                   # a heading with nothing under it
            out.append({"h": t, "l": 2 if lvl <= 2 else 3})
            continue
        if skip_level:
            continue
        if tag == "table":
            rows = []
            head = []
            bold = []
            for r in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", inner):
                cells_h = re.findall(r"(?is)<t([dh])\b[^>]*>(.*?)</t[dh]>", r)
                if not cells_h:
                    continue
                cells, bad = [], False
                for kind, ch in cells_h:
                    t = _text(ch)
                    t = _scrub(t) if len(t) > 80 else t
                    if BRAND.search(t):
                        bad = True
                        break
                    lk = _links(ch)
                    if _had_link(ch) and not lk and not re.sub(r"(?i)click\s*here|open|link|download|apply\s*online|check\s*here|here", "", t).strip():
                        lab = cells[0] if len(cells) == 1 and isinstance(cells[0], str) else ""
                        if lab and len(lab) < 60 and (APPLY_LAB.search(lab) or NOTICE_LAB.search(lab)):
                            cells.append(["Click Here", "jn:form" if APPLY_LAB.search(lab) and not NOTICE_LAB.search(lab) else "jn:notice"])
                            continue                                   # the website kept its own copy → the official one is put here later
                        bad = True                                     # only a link to some other website
                        break
                    cells.append([t if t and not re.fullmatch(r"(?i)click\s*here|here|link|open", t) else lk[0][0], lk[0][1]] if lk else t[:400])
                if bad or not any(x if isinstance(x, str) else x[0] for x in cells):
                    continue
                if not rows and not head and all(k == "h" for k, _ in cells_h) and len(cells) > 1:
                    head = [x if isinstance(x, str) else x[0] for x in cells]
                    continue
                full_bold = [c for _, c in cells_h if _text(c)]
                if (full_bold and all(re.fullmatch(r"(?is)\s*<(strong|b)\b[^>]*>.*</\1>\s*", c) for c in full_bold)) or re.match(r"(?i)total\b", _text(cells_h[0][1])):
                    bold.append(len(rows))
                rows.append(cells)
            if not rows:
                continue
            width = max(len(r) for r in rows)
            if width == 1:
                flush()
                out.append({"t": {"head": head[:1], "rows": [r[:1] for r in rows[:40]]}})
                continue
            if width == 2 and not (head and not re.fullmatch(r"(?i)(particulars?|details?|item|event|name|description|post|category)?", head[0] or "")):
                flush()
                pairs = [[r[0] if isinstance(r[0], str) else r[0][0], r[1] if len(r) > 1 else ""] for r in rows]
                pairs = [x for x in pairs if not (isinstance(x[1], str) and re.fullmatch(r"(?i)(click\s*here|here|link|open|download)[.!]?", x[1].strip()))]
                if not pairs:
                    continue
                out.append({"kv": pairs[:60], "tb": 1})
            else:
                flush()
                t = {"head": head[:12], "rows": [r[:12] for r in rows[:80]]}
                if bold and len(bold) < len(rows):
                    t["b"] = [i for i in bold if i < 80]
                out.append({"t": t})
            continue
        if tag in ("ul", "ol"):
            items = []
            for li in re.findall(r"(?is)<li\b[^>]*>(.*?)</li>", inner):
                t = _scrub(_text(li))
                if _ok_text(t) and len(t) > 2 and not (_had_link(li) and not _links(li) and len(t) < 60):
                    lk = _links(li)
                    items.append([t[:200], lk[0][1]] if lk and len(t) < 120 else t[:500])
            other_posts = sum(1 for x in items if isinstance(x, str) and re.search(r"(?i)(recruitment|admit\s*card|result|notification|answer\s*key)\s+20\d\d", x))
            if other_posts >= 2 and other_posts >= len(items) / 2:
                continue                                        # "related posts" list of other jobs
            if items:
                flush()
                out.append({tag: items[:30]})
            continue
        # paragraph
        t = _scrub(_text(inner))
        if not _ok_text(t) or len(t) < 3:
            continue
        mk = re.match(r"(?is)\s*<(strong|b)\b[^>]*>(.*?)</\1>\s*:?\s*(.*)$", inner)
        if mk and not (_text(mk.group(2)).endswith(":") or re.match(r"\s*(:|：)", inner[mk.end(2):].split(">", 1)[-1])):
            mk = None                                           # bold words at the start of a normal sentence
        pk = None if mk else re.match(r"^([A-Za-z][\w .()/&'’-]{1,40}?)\s*[:：]\s*(\S.*)$", t)
        if (mk and len(_text(mk.group(2))) <= 60 and _text(mk.group(3))) or pk:
            k, v = (_text(mk.group(2)).rstrip(":"), _scrub(_text(mk.group(3)))) if mk else (pk.group(1).strip(), _scrub(pk.group(2).strip()))
            lk = _links(inner)
            if lk and len(v) < 80:
                kv.append([k, [v if not re.fullmatch(r"(?i)click\s*here|here|link|open|download", v) else lk[0][0], lk[0][1]]])
            elif _had_link(inner) and re.fullmatch(r"(?i)(click\s*here|here|link|open|download|apply\s*online)[.!]?", v):
                pass                                            # link to some other website
            elif _ok_text(v) and not re.fullmatch(r"(?i)(click\s*here|here|link|open|download|coming\s*soon|available\s*soon|activate\s*soon)[.!]?", v):
                kv.append([k, v[:900]])
            continue
        if _had_link(inner) and not _links(inner) and len(t) < 90:
            continue                                            # "Click here to …" pointing to some other website
        flush()
        if title and t.lower() == title.lower():
            continue
        out.append({"p": t[:900]})
        n_text += len(t)
        if len(out) > 90 or n_text > 14000:
            break
    flush()
    while out and "h" in out[-1]:
        out.pop()
    # headings: own style (icon) + no empty sections
    clean = []
    for i, b in enumerate(out):
        if "h" in b:
            if i + 1 < len(out) and "h" in out[i + 1] and out[i + 1]["l"] <= b["l"]:
                continue
        clean.append(b)
    return clean


def _iso(v):
    m = DATE_RX.search(v or "")
    if not m:
        return None
    try:
        if m.group(1):
            d, mo, y = int(m.group(1)), MON[m.group(2)[:3].lower()], int(m.group(3))
        else:
            d, mo, y = int(m.group(4)), int(m.group(5)), int(m.group(6))
        return datetime(y, mo, d).date().isoformat()
    except Exception:
        return None


def _nice(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%-d %B %Y")
    except Exception:
        return iso


OFFICIAL_TLD = re.compile(r"(\.(gov|nic|ac|edu|res|ernet|mil|org|co|net)\.in|\.in|\.gov|\.edu|\.org|\.int)$")


NEWS_HOST = re.compile(r"studynotice|careerindia|jagranjosh|indiatoday|ndtv|hindustantimes|timesofindia|news18|thehindu|indianexpress|"
                       r"examnotice|resultbharat|govtjob|jobalert|naukri|careers360|testbook|adda247|prepnol|assamtest|booksghar|jobsdhaba|"
                       r"recruitmentresult|freshersnow|fresherslive|sarkari|rojgar|vacancy|bharti", re.I)


def _host(u):
    return (urllib.parse.urlsplit(u or "").hostname or "").lower().removeprefix("www.")


def _base(h):
    p = h.split(".")
    return ".".join(p[-3:]) if len(p) >= 3 and len(p[-2]) <= 3 else ".".join(p[-2:])


def official_pair(job):
    """→ (official notification link, official website) of a post – both official, or ''"""
    u = job.get("off") or ""
    if not u.startswith("http") or not_official(u):
        return "", ""
    pr = urllib.parse.urlsplit(u)
    root = f"{pr.scheme}://{pr.netloc}/"
    w = str((job.get("details") or {}).get("Official Website") or "")
    if w and "://" not in w and " " not in w:
        w = "https://" + w
    site = w if w.startswith("http") and not not_official(w) else root
    return ("" if u.rstrip("/") == root.rstrip("/") else u), site


APPLY_BEST = re.compile(r"(?i)apply\s*online|online\s*application|online\s*form|registration|register|log\s*in|login|apply\s*(link|now|here)|form\s*fill")


def apply_link(blocks, link_cache=None):
    """the real "Apply Online" / "Application Form" link of a post (from its Important Links rows) → (url, kind) or ('', '')"""
    best = []
    for b in blocks:
        for r in b.get("kv") or []:
            if not isinstance(r[1], list) or not str(r[1][1]).startswith("http"):
                continue
            lab, u = str(r[0]), r[1][1]
            if r[1][0] in ("In the Official Notification", "On the Official Website"):
                continue                                         # only a pointer to the notice / website, not the form itself
            if not APPLY_LAB.search(lab) or NOTICE_LAB.search(lab) and not APPLY_BEST.search(lab):
                continue
            if re.search(r"(?i)fee|payment|status|result|admit|answer|syllabus|correction|edit", lab):
                continue
            if (link_cache or {}).get(u, {}).get("fails", 0) >= 2:
                continue                                         # dead on two checks in a row
            kind = "form" if re.search(r"(?i)\.(pdf|docx?)(\?|$)", u) else "online"     # a form to download, or an online form
            best.append((0 if APPLY_BEST.search(lab) and kind == "online" else 1 if kind == "online" else 2, u, kind))
    if not best:
        return "", ""
    best.sort(key=lambda x: x[0])
    return best[0][1], best[0][2]


def clean_links(blocks, job):
    """Only official links: government / institute addresses, or the post's own official website."""
    own = {_base(_host(u)) for u in (job.get("off"), job.get("offPre"), (job.get("details") or {}).get("Official Website")) if u}
    own |= {_base(_host("https://" + str(u))) for u in [(job.get("details") or {}).get("Official Website")] if u and "://" not in str(u)}
    own.discard("")

    def good(u):
        h = _host(u)
        return bool(h) and not not_official(u) and not NEWS_HOST.search(h) and (OFFICIAL_TLD.search(h) or _base(h) in own)

    def good_apply(u):
        """the online form / registration portal of the post: offices often use exam-agency portals (.com) or a Google Form"""
        h = _host(u)
        return bool(h) and (GFORM.search(u) or (not not_official(u) and not NEWS_HOST.search(h) and not BRAND.search(u)))

    off, site = official_pair(job)

    def fix(r):
        """→ the row with a working official link, or None (row is dropped)"""
        if not isinstance(r[1], list):
            return r
        u = r[1][1]
        if u == "jn:form":
            if off:
                return [r[0], ["In the Official Notification", off]]
            return [r[0], ["On the Official Website", site]] if site else None
        if u == "jn:notice":
            if off:
                return [r[0], [r[1][0], off]]
            return [r[0], ["On the Official Website", site]] if site else None
        if good(u) or (APPLY_LAB.search(str(r[0])) and good_apply(u)):
            return r
        return None

    out = []
    for b in blocks:
        if "kv" in b:
            kv = [x for x in (fix(r) for r in b["kv"]) if x]
            if kv:
                out.append(dict(b, kv=kv))
        elif "t" in b:
            keep = [i for i, r in enumerate(b["t"]["rows"]) if all(good(c[1]) for c in r if isinstance(c, list))]
            if keep:
                t = {"head": b["t"]["head"], "rows": [b["t"]["rows"][i] for i in keep]}
                if b["t"].get("b"):
                    t["b"] = [n for n, i in enumerate(keep) if i in b["t"]["b"]]
                out.append({"t": t})
        elif "ul" in b or "ol" in b:
            k = "ul" if "ul" in b else "ol"
            items = [x for x in b[k] if not isinstance(x, list) or good(x[1]) or (APPLY_LAB.search(str(x[0])) and good_apply(x[1]))]
            if items:
                out.append({k: items})
        else:
            out.append(b)
    while out and "h" in out[-1]:
        out.pop()
    return [b for i, b in enumerate(out) if not ("h" in b and i + 1 < len(out) and "h" in out[i + 1] and out[i + 1]["l"] <= b["l"])]


def _mark_unsure(blocks, ours):
    """our last date is not confirmed yet: a different date in the article gets a warning instead of being trusted"""
    def mark(k, v):
        lab = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", k if isinstance(k, str) else k[0])).strip()
        if isinstance(v, str) and LAST_LABEL.search(lab) and not re.search(r"(?i)fee|correction|edit|payment|admit|exam|hard\s*copy", lab):
            d = _iso(v)
            if d and d != ours and "check the official notice" not in v:
                return v + " (⚠️ dates differ – check the official notice)"
        return v
    out = []
    for b in blocks:
        if "kv" in b:
            b = dict(b, kv=[[k, mark(k, v)] for k, v in b["kv"]])
        elif "t" in b and b["t"]["rows"] and all(len(r) >= 2 for r in b["t"]["rows"]):
            b = {"t": dict(b["t"], rows=[[r[0], mark(r[0], r[1])] + r[2:] for r in b["t"]["rows"]])}
        out.append(b)
    return out


def fit_dates(blocks, job):
    """Never show a last / start date that differs from the post's checked date."""
    unsure = job.get("auto") and not (job.get("dv") or 0) and job.get("category") in ("govt", "private", "admission", "scholarship", "entrance")
    if unsure and re.match(r"\d{4}-\d\d-\d\d$", str(job.get("lastDate") or "")):
        blocks = _mark_unsure(blocks, job["lastDate"])
    last = job.get("lastDate") if (job.get("dv") or 0) >= 1 or not job.get("auto") else None
    start = job.get("startDate") if not job.get("dschk") else None
    if not (last and re.match(r"\d{4}-\d\d-\d\d$", str(last))) and not start:
        return blocks

    def fix(label, val):
        lab = re.sub(r"[^\w\s]", " ", label or "").strip()
        lab = re.sub(r"\s+", " ", lab)
        want = last if (last and LAST_LABEL.search(lab) and not re.search(r"(?i)fee|correction|edit|payment|admit|exam|hard\s*copy", lab)) else \
            (start if start and START_LABEL.search(lab) else None)
        if not want or not isinstance(val, str):
            return val
        got = _iso(val)
        if got and got != want:
            return _nice(want) + (" (extended)" if job.get("dext") and want == last else "")
        return val

    out = []
    for b in blocks:
        if "kv" in b:
            b = dict(b, kv=[[k, fix(k, v)] for k, v in b["kv"]])
        elif "t" in b and b["t"]["rows"] and all(len(r) >= 2 for r in b["t"]["rows"]):
            rows = []
            for r in b["t"]["rows"]:
                k = r[0] if isinstance(r[0], str) else r[0][0]
                rows.append([r[0], fix(k, r[1])] + r[2:])
            b = {"t": dict(b["t"], rows=rows)}
        out.append(b)
    return out


START_WORD = re.compile(r"(?i)\b(start|starting|starts|commence\w*|opening|opens?|begin\w*|from)\b")
APPLY_WORD = re.compile(r"(?i)\b(apply|application|applications|registration|register|online|submission|form)\b")
NOT_START = re.compile(r"(?i)\b(last|end|ending|clos\w*|exam\w*|admit|result|interview|correction|edit|walk|hard\s*copy|notification|advert\w*|cbt|test|dv|verification|merit|answer)\b")
SPAN_RX = re.compile(r"(?i)\bfrom\s+(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*(\d{4})?(?:\s*\(?[\d:.]+\s*[ap]\.?m\.?\)?)?\s+(?:to|till|until|and|–|-)\s+"
                     r"(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*(\d{4})")
SENT_RX = re.compile(r"(?i)(?:application|applications|registration|apply|online\s+form|form)s?[\w\s,()-]{0,40}?\b(?:will\s+)?(?:start|starts|started|begin|begins|began|open|opens|opened|commence|commences|commenced)\w*\s+(?:on|from)?\s*"
                     r"(\d{1,2}(?:st|nd|rd|th)?[\s./-]*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[\s,./-]*\d{4}|\d{1,2}[./-]\d{1,2}[./-]\d{4})")


def start_from_blocks(blocks, job):
    """the APPLICATION START date written in the article we read (Important Dates table / "apply from X to Y").
    Used only when the article's last date is the same as ours (same recruitment)."""
    last = job.get("lastDate") if re.match(r"\d{4}-\d\d-\d\d$", str(job.get("lastDate") or "")) else None
    rows, texts = [], []
    for b in blocks or []:
        if "kv" in b:
            rows += [(k, v if isinstance(v, str) else v[0]) for k, v in b["kv"]]
        elif "t" in b:
            for r in b["t"]["rows"]:
                if len(r) >= 2:
                    rows.append((r[0] if isinstance(r[0], str) else r[0][0], r[1] if isinstance(r[1], str) else r[1][0]))
                texts += [c if isinstance(c, str) else c[0] for c in r]
        elif "p" in b:
            texts.append(b["p"])
        elif "ul" in b or "ol" in b:
            texts += [x if isinstance(x, str) else x[0] for x in (b.get("ul") or b.get("ol"))]
    art_last, found = None, []
    for k, v in rows:
        lab = re.sub(r"\s+", " ", re.sub(r"[^\w\s&]", " ", k or "")).strip()
        if LAST_LABEL.search(lab) and not re.search(r"(?i)fee|correction|edit|payment|admit|exam|hard\s*copy", lab):
            art_last = art_last or _iso(v)
            continue
        is_start = START_LABEL.search(lab) or (START_WORD.search(lab) and (APPLY_WORD.search(lab) or re.fullmatch(r"(?i)(start|starting|opening)\s+date", lab)))
        if is_start and not NOT_START.search(lab):
            d = _iso(v)
            if d:
                found.append(d)
    for t in texts:
        for m in SPAN_RX.finditer(t or ""):
            try:
                y2 = int(m.group(7)); mo1 = MON[m.group(2)[:3].lower()]; mo2 = MON[m.group(6)[:3].lower()]
                y1 = int(m.group(3)) if m.group(3) else (y2 if mo1 <= mo2 else y2 - 1)
                d1 = datetime(y1, mo1, int(m.group(1))).date().isoformat()
                d2 = datetime(y2, mo2, int(m.group(5))).date().isoformat()
            except Exception:
                continue
            if last and d2 == last:
                found.append(d1)
        for m in SENT_RX.finditer(t or ""):
            d = _iso(m.group(1))
            if d:
                found.append(d)
    if last and art_last and art_last != last:
        return None                                       # the article speaks about another edition / other dates
    good = []
    for d in found:
        if last:
            try:
                gap = (datetime.fromisoformat(last) - datetime.fromisoformat(d)).days
            except Exception:
                continue
            if gap < 0 or gap > 150:
                continue
        good.append(d)
    if not good or len(set(good)) > 1:
        return None                                       # nothing, or the article itself gives two different start dates
    return good[0]


NOTICE_LABEL = re.compile(r"(?i)^(date\s+of\s+(the\s+)?(notice|notification|advertisement|advt|publication)|(notice|notification|advertisement|advt|press\s+release)\s+(date|dated))\b")
WALKIN_LABEL = re.compile(r"(?i)\b(walk\s*-?\s*in|interview)\b.*\bdate\b|\bdate\b.*\b(walk\s*-?\s*in|interview)\b")


def notice_info(blocks, job):
    """(notice date, walk-in?) from the article – used when the notice itself has no separate start date"""
    last = job.get("lastDate") if re.match(r"\d{4}-\d\d-\d\d$", str(job.get("lastDate") or "")) else None
    note, walk = None, bool(re.search(r"(?i)walk\s*-?\s*in", job.get("title") or ""))
    for b in blocks or []:
        rows = [(k, v) for k, v in b.get("kv", [])] + [(r[0], r[1]) for r in (b.get("t") or {}).get("rows", []) if len(r) >= 2]
        for k, v in rows:
            k = k if isinstance(k, str) else k[0]
            v = v if isinstance(v, str) else v[0]
            lab = re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", k or "")).strip()
            if WALKIN_LABEL.search(lab):
                walk = True
            elif not note and NOTICE_LABEL.search(lab):
                d = _iso(v)
                if d and (not last or 0 <= (datetime.fromisoformat(last) - datetime.fromisoformat(d)).days <= 150):
                    note = d
    return note, walk


def _fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-IN,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return net_guard.read_capped(r, 1_500_000, timeout).decode("utf-8", "ignore")


def _article_host(u):
    h = (urllib.parse.urlsplit(u or "").hostname or "").lower()
    return next((a for a in ARTICLE_HOSTS if h == a or h.endswith("." + a)), "")


def size_ok(blocks):
    n_facts = sum(len(b.get("kv", [])) + len(b.get("t", {}).get("rows", [])) + len(b.get("ul", [])) + len(b.get("ol", [])) for b in blocks)
    return n_facts >= 4 or sum(1 for b in blocks if "p" in b) >= 3




def _full_org(j, blocks):
    """card shows only "MHRB" while the article names "Medical and Health Recruitment Board (MHRB), Assam" → use the full name"""
    org = str(j.get("org") or "").strip()
    if not org or " " in org or len(org) > 10:
        return
    for b in blocks:
        for row in (b.get("kv") or []):
            if len(row) == 2 and isinstance(row[1], str) and re.match(r"(?i)(organi[sz]ation|department|board|recruiting body)(\s+name)?$", str(row[0]).strip()):
                v = re.sub(r"\s+", " ", row[1]).strip()
                if 8 < len(v) <= 90 and org.lower() in v.lower() and not re.search(r"https?://", v):
                    j["org"] = v
                return

def links_list_to_table(blocks):
    """an "Important Links" heading followed by a plain list of links → the usual 2-column links table
    (so the page shows ONE links table, with WhatsApp / Install Mobile App rows, like the other posts)"""
    out = []
    for k, b in enumerate(blocks):
        prev = out[-1] if out else {}
        items = b.get("ul") or b.get("ol")
        if items and re.search(r"(?i)important\s+links|useful\s+links", str(prev.get("h", ""))) and \
                all(isinstance(x, list) and len(x) == 2 and str(x[1]).startswith("http") for x in items):
            out.append({"kv": [[str(t), ["Click Here", u]] for t, u in items]})
            continue
        out.append(b)
    return out

def update(jobs, here, log=print, extra=()):
    """Give every post its full details (d/<id>.json) and mark it with j['rx'] = number of blocks."""
    path = os.path.join(here, CACHE_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    now = datetime.now(IST)
    today = now.date()

    # jobassam.in articles (already downloaded by jobassam.py, the most trusted website)
    ja_by_url, ja_list = {}, []
    try:
        import jobassam
        for e in jobassam.entries(here):
            if e.get("rich") and size_ok(e["rich"]):
                ja_by_url[e.get("u")] = e
                ja_list.append(e)
    except Exception as e:
        log("  ! full details: jobassam cache:", e)
    try:
        from cross_check import same_post
    except Exception:
        same_post = None

    def ja_for(j):
        if j.get("applyLink") in ja_by_url:
            return ja_by_url[j["applyLink"]]
        if not same_post or j.get("news"):
            return None
        groups = ({"govt", "private"}, {"admit", "examdate"}, {"result", "qpaper"}, {"admission", "entrance"})
        m = [x for x in ja_list if (x.get("cat") == j.get("category") or any({x.get("cat"), j.get("category")} <= g for g in groups))
             and same_post(j, x["t"], x["t"], x.get("day"))]
        return max(m, key=lambda x: x.get("mod", "")) if m else None

    try:
        with open(os.path.join(here, "rich_details_pre.json"), encoding="utf-8") as f:
            pre = json.load(f)
    except Exception:
        pre = {}
    need = []
    plan = {}
    for j in jobs:
        jid = str(j.get("id"))
        if not j.get("auto") or j.get("news") or not j.get("off"):
            continue
        ja = ja_for(j)
        if ja:
            plan[jid] = ja["rich"]
            continue
        if j.get("category") == "scheme":
            continue                                   # schemes: only the trusted website's article is used
        u = j.get("applyLink") or ""
        p0 = pre.get(jid)
        if p0 and p0.get("u") == u and p0.get("b"):
            plan[jid] = p0["b"]                        # job website post found for an office notice (office_match.py)
            continue
        if not _article_host(u):
            continue
        old = cache.get(jid)
        fresh_post = (j.get("posted") or "") >= (today - timedelta(days=10)).isoformat()
        if old and "protected]" in json.dumps(old.get("b") or [], ensure_ascii=False):
            old = None                                                    # read once more: the e-mail address can now be decoded
        if old and old.get("u") == u and old.get("v") == FORMAT and (old.get("ts", "") >= (now - timedelta(days=2)).isoformat() or not fresh_post) and not (old.get("err") and old.get("ts", "") < (now - timedelta(hours=12)).isoformat()):
            if old.get("b"):
                plan[jid] = old["b"]
            continue
        need.append(j)
    extra = [j for j in (extra or []) if isinstance(j, dict) and j.get("id") and not j.get("news")]
    for j in extra:                                    # owner's own posts: the trusted website's article only (nothing downloaded)
        ja = ja_for(j)
        if ja:
            plan[str(j.get("id"))] = ja["rich"]
    need.sort(key=lambda x: x.get("posted") or "", reverse=True)          # newest first
    need.sort(key=lambda x: str(x.get("id")) in cache)                     # never-read posts before re-reads
    need = need[:MAX_FETCH]

    def get(j):
        try:
            page = _fetch(j["applyLink"])
            return blocks_from(article_body(page), j.get("title", "")), ""
        except Exception as e:
            return None, str(e)[:60]

    n_new = n_err = 0
    if need:
        with ThreadPoolExecutor(8) as ex:
            for j, (b, err) in zip(need, ex.map(get, need)):
                jid = str(j.get("id"))
                if b is not None and size_ok(b):
                    cache[jid] = {"u": j["applyLink"], "ts": now.isoformat(timespec="seconds"), "b": b, "v": FORMAT}
                    plan[jid] = b
                    n_new += 1
                else:
                    keep = (cache.get(jid) or {}).get("b")
                    cache[jid] = {"u": j["applyLink"], "ts": now.isoformat(timespec="seconds"), "b": keep or [], "err": err or "too short", "v": FORMAT}
                    if keep:
                        plan[jid] = keep
                    n_err += 1

    ids = {str(j.get("id")) for j in list(jobs) + extra}
    cache = {k: v for k, v in cache.items() if k in ids}
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(path + ".tmp", path)
    except OSError:
        pass

    out_dir = os.path.join(here, OUT_DIR)
    os.makedirs(out_dir, exist_ok=True)
    try:
        with open(os.path.join(here, "link_cache.json"), encoding="utf-8") as f:
            link_cache = json.load(f)
    except Exception:
        link_cache = {}
    wrote = set()
    own_ids = {id(j) for j in extra}
    for j in list(jobs) + extra:
        jid = str(j.get("id"))
        b = plan.get(jid)
        if not b:
            j.pop("rx", None)
            j.pop("ap", None)
            j.pop("apk", None)
            continue
        if id(j) not in own_ids:                       # owner's post: its dates are never changed, only the article is added
            if j.get("dsa") and not j.get("dschk"):
                j.pop("startDate", None)                                  # re-read every run (the article may change)
                j.pop("dsa", None)
            if not j.get("startDate") and j.get("category") in ("govt", "private", "admission", "scholarship", "entrance"):
                sd = start_from_blocks(b, j)
                if sd:
                    j["startDate"] = sd
                    j["dsa"] = 1                                          # start date read from the full notice article
                    j.setdefault("details", {})["Application Start"] = _nice(sd)
            j.pop("dnote", None)
            j.pop("wk", None)
            if not j.get("startDate") and j.get("category") in ("govt", "private", "admission", "scholarship", "entrance"):
                nd, wk = notice_info(b, j)
                if wk:
                    j["wk"] = 1                                           # walk-in interview: no form to send, just go on the date
                elif nd:
                    j["dnote"] = nd                                       # no separate start date: apply from the notice date
        b = fit_dates(clean_links(b, j), j)
        b = links_list_to_table(b)
        ap, kind = apply_link(b, link_cache)
        if ap:
            j["ap"], j["apk"] = ap, kind                    # the real "Apply Online" / "Application Form" link (button on the site)
        else:
            j.pop("ap", None)
            j.pop("apk", None)
        _full_org(j, b)
        if not size_ok(b):
            j.pop("rx", None)
            continue
        body = json.dumps({"b": b}, ensure_ascii=False, separators=(",", ":"))
        if "protected" in body:
            body = cf_emails(body)
            b = json.loads(body)["b"]
        if BRAND.search(re.sub(r'"(https?://[^"]+)"', '""', body)) and _scrub_needed(b):
            b = [x for x in b if not BRAND.search(json.dumps(x, ensure_ascii=False))]
            body = json.dumps({"b": b}, ensure_ascii=False, separators=(",", ":"))
        fn = os.path.join(out_dir, re.sub(r"[^0-9A-Za-z_-]", "", jid) + ".json")
        try:
            with open(fn, encoding="utf-8") as f:
                same = f.read() == body
        except OSError:
            same = False
        if not same:
            with open(fn, "w", encoding="utf-8") as f:
                f.write(body)
        wrote.add(os.path.basename(fn))
        j["rx"] = len(b)
    for f in os.listdir(out_dir):
        if f.endswith(".json") and f not in wrote:
            try:
                os.remove(os.path.join(out_dir, f))
            except OSError:
                pass
    log(f"Full details: {len(wrote)} posts have full details · {n_new} new articles read · {n_err} could not be read")
    return len(wrote)


def _scrub_needed(blocks):
    for x in blocks:
        s = json.dumps(x, ensure_ascii=False)
        if BRAND.search(re.sub(r'"https?://[^"]+"', '""', s)):
            return True
    return False


def load(here, jid):
    try:
        with open(os.path.join(here, OUT_DIR, re.sub(r"[^0-9A-Za-z_-]", "", str(jid)) + ".json"), encoding="utf-8") as f:
            return json.load(f).get("b") or []
    except Exception:
        return []
