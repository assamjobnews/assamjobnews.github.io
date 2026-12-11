"""
JobNews – jobassam.in (a complete Assam job website that ranks well on Google).

Used in TWO ways:
  1. SOURCE  – its posts (Assam jobs, results, admit cards, admission, scholarship …) come to JobNews.
               Visitors never see jobassam.in: the post opens the OFFICIAL notice / website only
               (the official link is taken from its "Official Notification / Apply Online / Official Website" rows).
  2. CHECKER – the most trusted second opinion for START and LAST dates (cross_check.py + final_check.py).
               jobassam.in edits its posts when a date is extended, so the copy is refreshed every run.

jobassam.in has switched off its RSS feed, so the WordPress REST API is used (3 requests for all ~280 posts;
every 30 min only the 50 most recently EDITED posts are read again; a full refresh once a day).
The parsed result is kept in jobassam_cache.json (no page text is stored).
"""
import html
import json
import os
import re
import urllib.parse
import urllib.error
import urllib.request
import net_guard  # noqa – hard time limit for downloads
from datetime import datetime, timedelta

import date_check as D

SOURCE_NAME = "JobAssam"
BASE = "https://jobassam.in"
API = BASE + "/wp-json/wp/v2/posts?per_page={n}&page={p}&orderby=modified&order=desc&_fields=id,title,link,date,modified,categories,content,excerpt"
API_CATS = BASE + "/wp-json/wp/v2/categories?per_page=100&_fields=id,slug"
CACHE_NAME = "jobassam_cache.json"
FULL_H = 24                         # full refresh once a day
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

# jobassam.in category slug → JobNews section (first match in PRIO wins when a post has several)
SLUG = {"job": "govt", "private-job": "private", "results": "result", "admit-card": "admit", "admission": "admission",
        "entrance-exam": "entrance", "exam-date": "examdate", "scholarship": "scholarship", "scheme": "scheme",
        "syllabus": "syllabus", "question-paper": "qpaper", "competitive-exam": "competitive", "miscellaneous": "notify"}
PRIO = ["admit", "result", "examdate", "syllabus", "qpaper", "private", "govt", "scholarship", "entrance", "admission",
        "scheme", "competitive", "notify"]

L_NOTICE = re.compile(r"official\s*notification|notification|advertisement|advt|notice|corrigendum|addendum|extension|prospectus|information\s*bulletin", re.I)
L_APPLY = re.compile(r"apply|application\s*form|registration|register|login|online\s*form", re.I)
L_GET = re.compile(r"download|check\s*result|result|admit\s*card|merit\s*list|answer\s*key|routine|time\s*table|syllabus|list", re.I)
L_SITE = re.compile(r"official\s*website|website", re.I)
NOT_LINK = re.compile(r"jobassam\.in|whatsapp\.com|play\.google|t\.me/|telegram|youtube|facebook|instagram|twitter|x\.com/", re.I)


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(net_guard.read_capped(r, None, timeout).decode("utf-8", "ignore"))


def _text(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()


def official_links(content):
    """→ (notice_link, apply_link, get_link, website_link) from the link rows of a post."""
    found = {"notice": "", "apply": "", "get": "", "site": ""}
    try:
        from official_link import not_official
    except Exception:                                           # pragma: no cover
        not_official = lambda u: False
    for row in re.findall(r"(?is)<tr\b.*?</tr>", content or ""):
        cells = re.findall(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>", row)
        if len(cells) < 2:
            continue
        label = _text(cells[0])
        hrefs = [html.unescape(h) for h in re.findall(r'href="([^"]+)"', " ".join(cells[1:]))]
        hrefs = [h for h in hrefs if h.startswith("http") and not NOT_LINK.search(h) and not not_official(h)]
        if not hrefs or len(label) > 80:
            continue
        for key, rx in (("notice", L_NOTICE), ("site", L_SITE), ("apply", L_APPLY), ("get", L_GET)):
            if rx.search(label) and not found[key]:
                found[key] = hrefs[0]
                break
    return found["notice"], found["apply"], found["get"], found["site"]


def parse_post(p, cats):
    title = _text((p.get("title") or {}).get("rendered"))
    content = (p.get("content") or {}).get("rendered") or ""
    day = str(p.get("date") or "")[:10]
    sl = [cats.get(str(c)) or cats.get(c) for c in p.get("categories") or []]
    ours = [SLUG[s] for s in sl if s in SLUG]
    cat = next((c for c in PRIO if c in ours), "notify")
    found = D.read_dates(content, title)
    start, last, dv, reason, ext, extra = D.decide({"title": title, "posted": day, "category": cat}, found, day)
    notice, apply, get, site = official_links(content)
    first_p = ""
    for para in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", content):
        t = _text(para)
        if len(t) > 80:
            first_p = t[:400]
            break
    try:
        import rich_details
        rich = rich_details.blocks_from(content, title)
        ex = rich_details._scrub(_text((p.get("excerpt") or {}).get("rendered")))
        ex = re.sub(r"\s*(\[…\]|\[\.\.\.\]|…|Read\s+more.*)$", "", ex or "").strip()
        if ex and len(ex) > 40 and rich_details._ok_text(ex):
            rich.insert(0, {"p": ex[:600], "ex": 1})
    except Exception:
        rich = []
    return {"rich": rich, "rv": 3, "t": title, "u": p.get("link") or "", "day": day, "mod": str(p.get("modified") or "")[:19], "cat": cat,
            "last": last or "", "start": start or "", "ok": 1 if dv and last else 0, "ext": 1 if ext else 0,
            "notice": notice, "apply": apply, "get": get, "site": site, "sum": first_p}


def refresh(here, log=print):
    """Bring jobassam_cache.json up to date. Returns the cache dict {"posts": {id: entry}, "full": iso, "cats": {}}."""
    path = os.path.join(here, CACHE_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    cache.setdefault("posts", {})
    now = datetime.now(D.IST)
    try:
        full = not cache.get("full") or (now - datetime.fromisoformat(cache["full"])).total_seconds() > FULL_H * 3600
    except Exception:
        full = True
    try:
        if full or not cache.get("cats"):
            cache["cats"] = {str(c["id"]): c["slug"] for c in _get(API_CATS)}
        got = []
        if full:
            for page in range(1, 6):
                try:
                    batch = _get(API.format(n=100, p=page))
                except urllib.error.HTTPError as e:
                    if e.code == 400:
                        break                                   # no more pages
                    raise
                got += batch
                if len(batch) < 100:
                    break
        else:
            got = _get(API.format(n=50, p=1))
        seen = set()
        for p in got:
            pid = str(p.get("id"))
            seen.add(pid)
            old = cache["posts"].get(pid)
            if old and old.get("mod") == str(p.get("modified") or "")[:19] and "rich" in old and old.get("rv") == 3:
                continue                                        # unchanged
            cache["posts"][pid] = parse_post(p, cache["cats"])
        if full:
            cache["posts"] = {k: v for k, v in cache["posts"].items() if k in seen}   # deleted posts go away
            cache["full"] = now.isoformat(timespec="seconds")
        cache["at"] = now.isoformat(timespec="seconds")
        cache.pop("err", None)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        cache["err"] = str(e)[:80]
        log("  ! jobassam.in could not be read:", e)
    return cache


def entries(here):
    """Saved posts (no network) – for the date checkers."""
    try:
        with open(os.path.join(here, CACHE_NAME), encoding="utf-8") as f:
            return list((json.load(f).get("posts") or {}).values())
    except Exception:
        return []


def source_items(cache, make_id, find_org, find_posts, find_location, max_age_days=60):
    """jobassam.in posts as JobNews posts (same shape as update_jobs.parse_feed)."""
    out = []
    cut = (datetime.now(D.IST) - timedelta(days=max_age_days)).date().isoformat()
    for e in (cache.get("posts") or {}).values():
        if not e.get("t") or not e.get("u") or (e.get("mod") or e.get("day") or "")[:10] < cut:
            continue
        off = e.get("notice") or e.get("get") or e.get("apply") or e.get("site") or ""
        if e["cat"] in ("result", "admit", "examdate", "syllabus", "qpaper"):
            off = e.get("get") or e.get("notice") or e.get("site") or e.get("apply") or ""
        apply_type = e["cat"] in D.DATE_CATS
        last = (e.get("last") or "—") if apply_type else "—"     # a result / admit card has no application last date
        if apply_type and e.get("ok") and last != "—" and last < (datetime.now(D.IST).date() - timedelta(days=3)).isoformat():
            continue                                            # applications closed long ago
        text = e.get("sum") or ""
        org = find_org(e["t"], text)
        posts = find_posts(e["t"], text)
        try:
            posted_at = datetime.fromisoformat(e["day"] + "T00:00:00").replace(tzinfo=D.IST).isoformat()
        except Exception:
            posted_at = datetime.now(D.IST).isoformat()
        details = {"Organization": org, "Total Posts": posts,
                   "Apply Mode": "Online" if (e.get("apply") or re.search(r"(?i)apply\s*online|online\s*form", e["t"])) else "—"}
        site = e.get("site") or off
        if site:
            details["Official Website"] = urllib.parse.urlsplit(site).hostname or ""
        if text:
            details["Summary"] = text
        details["Source"] = SOURCE_NAME
        out.append({
            "id": make_id(e["u"]), "title": e["t"], "org": org, "location": find_location(e["t"], text),
            "posts": posts, "lastDate": last, "category": e["cat"], "posted": e["day"],
            "postedAt": posted_at, "applyLink": e["u"], "source": SOURCE_NAME, "auto": True, "details": details,
            "offPre": off, **({"off": off} if off else {}),
        })
    return out
