#!/usr/bin/env python3
"""
JobNews auto-updater
--------------------
Fetches the latest job posts from public RSS feeds, extracts useful details
(organization, last date, posts, mode, official site, state) and writes
`jobs.json`, which the website loads automatically.

Run once:      python3 update_jobs.py
Run by server: server.py calls update() every N minutes.
Only uses the Python standard library (no pip install needed).
"""
import net_guard  # noqa: F401  – blocks links to internal addresses (SSRF)
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

import accuracy_check
import official_link
import date_check
import jobassam
import office_match
import cross_check
import fake_check
import official_sources
import seo_pages
import auto_doctor

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_FILE = os.path.join(HERE, "jobs.json")
MANUAL_FILE = os.path.join(HERE, "manual_jobs.json")
FLAGGED_FILE = os.path.join(HERE, "flagged.json")       # jobs removed / to check by the fake checker (owner only)
TRUST_CACHE_FILE = os.path.join(HERE, "trust_cache.json")  # website-age look-ups (RDAP) cache
SETTINGS_FILE = os.path.join(HERE, "settings.json")   # ON/OFF switches – edited from admin.html → "Auto-update"

# ---- Sources: add / remove RSS feeds here --------------------------------
SOURCES = [
    {"name": "FreeJobAlert", "url": "https://www.freejobalert.com/feed/"},
    {"name": "GovtJobsBlog", "url": "https://www.govtjobsblog.in/feed"},
    {"name": "AssamJobAlert", "url": "https://www.assamjobalert.com/feed"},
    {"name": "IndGovtJobs", "url": "https://www.indgovtjobs.in/feeds/posts/default?alt=rss&max-results=150"},
    # Assam / North-East focused feeds
    {"name": "NENow Assam Career", "url": "https://nenow.in/assam-career/feed"},
    {"name": "DailyAssamJob", "url": "https://www.dailyassamjob.in/feeds/posts/default?alt=rss&max-results=100"},
    {"name": "GyaanJob", "url": "https://www.gyaanjob.com/feeds/posts/default?alt=rss&max-results=50"},
    # ---- for the extra sections: Entrance Exam, Admission, Scholarship, Exam Date, Syllabus, Question Paper, GK
    # education news (admission / entrance / counselling / scholarship) for Assam & North East – only clear
    # education headlines are kept, general news is dropped (see EDU_KEEP / EDU_DROP below)
    {"name": "Education News", "kind": "news",
     "maxAge": 30,
     "url": "https://news.google.com/rss/search?q=(Assam+OR+Guwahati+OR+%22North+East%22+OR+Manipur)+(admission+OR+%22entrance+exam%22+OR+counselling+OR+scholarship+OR+syllabus+OR+%22exam+date%22+OR+%22answer+key%22+OR+%22question+paper%22+OR+CEE+OR+PAT+OR+%22B.Ed+CET%22+OR+NEET+OR+CUET+OR+TET)+when:21d&hl=en-IN&gl=IN&ceid=IN:en"},
    {"name": "Education News India", "kind": "news", "maxAge": 14, "max": 30,
     "url": "https://news.google.com/rss/search?q=%28NEET+OR+JEE+OR+CUET+OR+CLAT+OR+GATE+OR+%22entrance+exam%22+OR+admission+OR+scholarship+OR+counselling+OR+syllabus+OR+%22answer+key%22+OR+%22question+paper%22+OR+%22exam+date%22%29+%28site%3Acareers360.com+OR+site%3Ashiksha.com+OR+site%3Ajagranjosh.com+OR+site%3Aindiatoday.in+OR+site%3Andtv.com+OR+site%3Atimesofindia.indiatimes.com%29+when%3A7d&hl=en-IN&gl=IN&ceid=IN:en"},
    {"name": "Scholarship News", "kind": "news", "cat": "scholarship", "maxAge": 30, "max": 20,
     "url": "https://news.google.com/rss/search?q=%28scholarship+OR+NSP+OR+%22post+matric%22+OR+%22pre+matric%22+OR+%22merit+scholarship%22%29+%28apply+OR+%22last+date%22+OR+registration+OR+%22application+form%22+OR+portal+OR+result+OR+%22list+out%22%29+when%3A14d&hl=en-IN&gl=IN&ceid=IN:en"},
    {"name": "GK & Exam Preparation", "cat": "competitive", "maxAge": 400,
     "url": "https://www.gyaanjob.com/feeds/posts/default/-/General%20Knowledge?alt=rss&max-results=25"},
    {"name": "Exam Preparation", "cat": "competitive", "maxAge": 400, "group": "GK & Exam Preparation",
     "url": "https://www.gyaanjob.com/feeds/posts/default/-/Exam%20Preparation?alt=rss&max-results=25"},
]
# categories that stay useful for a long time (GK notes, syllabus, old question papers)
LONG_LIFE = {"competitive": 400, "syllabus": 200, "qpaper": 200}
EDU_KEEP = re.compile(r"admission|entrance|counsell?ing|registration|application form|apply online|exam date|exam city|admit card|hall ticket|"
                      r"result|syllabus|answer key|question paper|scholarship|seat allotment|choice filling|merit list|prospectus|cut ?off|\b(cee|pat|neet|cuet|jee|tet|cet)\b", re.I)
# "Latest Govt Jobs 2026 (8312+ Vacancies Open Now)" – list pages of other sites, not a real job notice
ROUNDUP = re.compile(r"employment news (?:pdf|paper|e-?paper)|rozgar samachar|\bweek(?:ly)? job notifications\b|\(\s*\d[\d,]*\+?\s*(?:all india\s+)?(?:[a-z,&]+\s+){0,6}vacanc|\bjobs on \d{1,2} [a-z]+ \d{4}|\d[\d,]*\+\s*(?:all india\s+)?vacancies|"
                     r"^\d+th[\s\-]+(?:\d+th\s+)?pass govt jobs \d{4}\b", re.I)
EDU_DROP = re.compile(r"\blive\b(?!-?lihood)|live updates?|live blog|scam|fake|arrest|probe|cid\b|police|cabinet|crore|protest|murder|death|dies|killed|court order|controversy|"
                      r"minister says|cm says|opposition|election|flood|accident|\bdirects\b|explained|"
                      r"abroad|without (neet|jee|cuet|clat|cat)|top \d*\s*(colleges|institutes|universities)|best (colleges|courses|books)|"
                      r"career scope|fees, eligibility|colleges accepting|difference between|online courses|how to become|"
                      r"admission (20\d\d )?open;? apply now|courses after|scope and salary|salary|placements?\b", re.I)
# ---- Assam Government schemes (আঁচনি) – written to schemes.json -----------
SCHEMES_FILE = os.path.join(HERE, "schemes.json")
SCHEME_SOURCES = [
    # every item of this feed is an Assam scheme
    {"name": "SarkariYojana Assam", "url": "https://sarkariyojana.com/assam/feed/", "filter": False},
    # news feeds – only items that are about an Assam scheme are kept
    {"name": "Google News", "filter": True,
     "url": "https://news.google.com/rss/search?q=Assam+(scheme+OR+yojana+OR+Orunodoi+OR+%22Nijut+Moina%22+OR+%22Jibon+Prerana%22+OR+CMAAA+OR+%22Ayushman+Asom%22+OR+MMUA+OR+aasoni)+when:14d&hl=en-IN&gl=IN&ceid=IN:en"},
    {"name": "NENow Assam", "url": "https://nenow.in/north-east-news/assam/feed", "filter": True},
]
MAX_SCHEMES = 80
SCHEME_MAX_AGE_DAYS = 200
SCHEME_WORDS = re.compile(r"scheme|yojana|aasoni|achoni|asoni|abhiyan|abhijan|orunodoi|nijut|jibon prerana|prerona|atmanirbhar|cmaaa|ayushman|mmua|lakhpati|baideo|"
                          r"pragyan bharati|scooty|scooter|apun ghar|apun bahan|pension|scholarship|stipend|subsidy|dbt|instal+ment|beneficiar|financial (aid|assistance|support)|welfare", re.I)
ASSAM_WORDS = re.compile(r"assam|asom|himanta|guwahati|dispur|orunodoi|nijut|jibon prerana|cmaaa|ayushman asom|mmua|baideo|apun ghar|apun bahan", re.I)
SCHEME_SKIP = re.compile(r"\bopinion\b|editorial|arrested|killed|murder|accident|seized|smuggl|elephant|rhino|voter list|electoral roll|struggle|renovat|completes \d+ days|highlights \d+ days|\d+ days of|must be (?:fully )?functional|prince william|\blive\b:?\s*updates?", re.I)
SCHEME_SKIP_SOURCES = {"YouTube", "Facebook", "Instagram", "X"}
SCHEME_TAGS = [
    ("women", r"women|woman|mahila|baideo|lakhpati|orunodoi|girl|moina|widow|mother|shg|self.help"),
    ("students", r"student|scholar|nijut|moina|babu|prerona|pragyan|scooty|scooter|merit|hslc|class 1\d|college|universit|education|school|laptop|admission"),
    ("youth", r"youth|unemploy|graduate|jibon prerana|atmanirbhar|cmaaa|entrepreneur|self.employ|start.?up|skill|job card"),
    ("health", r"health|ayushman|hospital|medical|arogya|treatment|insurance"),
    ("pension", r"pension|old.age|briddha|elderly|senior citizen|widow"),
    ("employees", r"employee|apun ghar|apun bahan|staff|da hike|salary|teacher"),
    ("farmers", r"farmer|krishi|kisan|agricultur|paddy|crop|fisher|tea garden|tea worker"),
    ("housing", r"awas|housing|\bhouses?\b|pmay|\bghar\b"),
]



def _walk_iso(x):
    """'11 Dec 2026' → '2026-12-11' (walk-in dates in the details table)"""
    try:
        return datetime.strptime(str(x).strip(), "%d %b %Y").strftime("%Y-%m-%d")
    except Exception:
        return None

def scheme_tags(text):
    return [t for t, rx in SCHEME_TAGS if re.search(rx, text, re.I)] or ["general"]


def parse_scheme_feed(xml_bytes, src):
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not title or not link.startswith("http"):
            continue
        publisher = clean(it.findtext("source")) if it.find("source") is not None else ""
        if publisher and title.endswith(" - " + publisher):
            title = title[: -len(publisher) - 3].strip()
        desc = "" if src["name"] == "Google News" else clean(it.findtext("description"))
        desc = re.sub(r"\s*The post .*? appeared first on .*$", "", desc)
        text = title + " " + desc[:300]
        if src.get("filter") and not (SCHEME_WORDS.search(title) and ASSAM_WORDS.search(text)):
            continue
        if SCHEME_SKIP.search(title) or publisher in SCHEME_SKIP_SOURCES:
            continue
        try:
            dt = parsedate_to_datetime(it.findtext("pubDate")).astimezone(IST)
        except Exception:
            dt = datetime.now(IST)
        out.append({
            "id": make_id(link),
            "title": title,
            "link": link,
            "source": publisher or src["name"],
            "date": dt.isoformat(timespec="minutes"),
            "summary": desc[:260] + ("…" if len(desc) > 260 else ""),
            "tags": scheme_tags(text),
        })
    return out


def update_schemes(ST=None):
    """Fetch Assam government scheme news, merge with schemes.json. Returns number of new items."""
    old = load_json(SCHEMES_FILE, {"items": []})
    if ST is not None and not ST["schemeNews"]:
        if not old.get("disabled"):
            with open(SCHEMES_FILE, "w", encoding="utf-8") as f:
                json.dump({"updatedAt": datetime.now(IST).isoformat(timespec="seconds"), "disabled": True,
                           "sources": [], "count": 0, "items": []}, f, ensure_ascii=False)
            log("Schemes: news turned OFF by owner")
        return 0
    if old.get("disabled"):
        old = {"items": []}
    by_id = {x["id"]: x for x in old.get("items", []) if isinstance(x, dict) and "id" in x}
    before = set(by_id)
    ok = []
    for src in SCHEME_SOURCES:
        try:
            items = parse_scheme_feed(fetch(src["url"]), src)
            for x in items:
                by_id[x["id"]] = x
            ok.append(f'{src["name"]} ({len(items)})')
        except Exception as e:
            log("  ! scheme source failed:", src["name"], "-", e)
    seen, merged = set(), []
    cutoff = (datetime.now(IST) - timedelta(days=SCHEME_MAX_AGE_DAYS)).isoformat()
    for x in sorted(by_id.values(), key=lambda x: x.get("date", ""), reverse=True):
        key = re.sub(r"[^a-z0-9]", "", x["title"].lower())[:60]
        if key in seen or x.get("date", "") < cutoff or SCHEME_SKIP.search(x.get("title", "")):
            continue
        seen.add(key)
        merged.append(x)
    # the same news story from 2–3 newspapers (or two near-identical articles) → only the newest one
    def _sw(t):
        return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in
                ("assam", "scheme", "yojana", "the", "and", "for", "with", "2026", "2027", "under", "from", "list", "check",
                 "name", "online", "download", "pdf", "apply", "application", "form", "status", "eligibility", "benefits",
                 "how", "district", "wise", "beneficiary", "launches", "new", "out", "released", "steps")}
    kept = []
    for x in merged:
        w = _sw(x["title"])
        if any(len(w & k[1]) >= 3 and len(w & k[1]) / max(1, len(w | k[1])) >= 0.3 and
               abs((datetime.fromisoformat(k[0]) - datetime.fromisoformat(x["date"])).days) <= 4 for k in kept if x.get("date") and k[0]):
            continue
        kept.append((x.get("date") or "", w))
        x["_k"] = 1
    merged = [x for x in merged if x.pop("_k", None)]
    merged = merged[:MAX_SCHEMES]
    try:
        merged = official_link.schemes(merged, HERE, log)     # official website of each news item (only these are shown)
    except Exception as e:
        log("  ! official links (schemes) failed:", e)
    if merged == old.get("items"):
        log(f"Schemes: no changes ({len(merged)}) · " + ", ".join(ok))
        return 0
    if not merged and old.get("items"):
        return 0          # all sources failed – keep the old file
    data = {"updatedAt": datetime.now(IST).isoformat(timespec="seconds"), "sources": ok,
            "count": len(merged), "items": merged}
    tmp = SCHEMES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, SCHEMES_FILE)
    new = len(set(x["id"] for x in merged) - before)
    log(f"Updated schemes.json: {len(merged)} items, {new} new · " + ", ".join(ok))
    return new


MAX_JOBS = 300          # keep at most this many jobs in jobs.json
MAX_AGE_DAYS = 60       # drop posts older than this
IST = timezone(timedelta(hours=5, minutes=30))

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
DATE_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]+(" + MONTHS + r")[a-z]*[\s,\-/.]+(\d{4})\b", re.I)

STATES = [
    "Assam", "Manipur", "Meghalaya", "Nagaland", "Mizoram", "Tripura", "Arunachal Pradesh", "Sikkim",
    "Andhra Pradesh", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
    "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Odisha", "Punjab",
    "Rajasthan", "Tamil Nadu", "Telangana", "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Delhi", "Jammu", "Kashmir", "Ladakh", "Puducherry", "Chandigarh",
]
# common organisations / cities -> state
STATE_HINTS = {
    "SLPRB AP": "Andhra Pradesh", "AP SLPRB": "Andhra Pradesh", "APSLPRB": "Andhra Pradesh", "AP Police": "Andhra Pradesh",
    "TSLPRB": "Telangana", "TGLPRB": "Telangana", "TS Police": "Telangana",
    "APSC": "Assam", "SEBA": "Assam", "AHSEC": "Assam", "SLPRB": "Assam", "Guwahati": "Assam", "Dibrugarh": "Assam",
    "Silchar": "Assam", "Jorhat": "Assam", "Tezpur": "Assam", "Numaligarh": "Assam", "NRL": "Assam", "Gauhati": "Assam",
    "SLRC": "Assam", "ADRE": "Assam", "ASSEB": "Assam", "SSUHS": "Assam", "APDCL": "Assam", "AEGCL": "Assam", "APGCL": "Assam", "KKHSOU": "Assam", "ASTU": "Assam", "NLUJAA": "Assam", "Bodoland": "Assam", "BTC": "Assam", "BTR": "Assam", "Kokrajhar": "Assam", "Dima Hasao": "Assam", "Haflong": "Assam", "Karbi": "Assam", "Diphu": "Assam", "Nagaon": "Assam", "Tinsukia": "Assam", "Sivasagar": "Assam", "Golaghat": "Assam", "Barpeta": "Assam", "Nalbari": "Assam", "Bongaigaon": "Assam", "Dhubri": "Assam", "Goalpara": "Assam", "Karimganj": "Assam", "Sribhumi": "Assam", "Hailakandi": "Assam", "Cachar": "Assam", "North Lakhimpur": "Assam", "Dhemaji": "Assam", "Majuli": "Assam", "Morigaon": "Assam", "Hojai": "Assam", "Kamrup": "Assam", "Darrang": "Assam", "Udalguri": "Assam", "Baksa": "Assam", "Chirang": "Assam", "Biswanath": "Assam", "Sonitpur": "Assam", "Charaideo": "Assam", "Digboi": "Assam", "Duliajan": "Assam", "Dhakuakhana": "Assam", "Purabi": "Assam", "Dispur": "Assam", "GHC": "Assam", "Mangaldoi": "Assam", "Dergaon": "Assam", "Sonari": "Assam", "Bokakhat": "Assam", "Gohpur": "Assam", "Margherita": "Assam",
    "Imphal": "Manipur", "BSEM": "Manipur", "Shillong": "Meghalaya", "Kohima": "Nagaland", "Aizawl": "Mizoram",
    "Agartala": "Tripura", "Itanagar": "Arunachal Pradesh", "Gangtok": "Sikkim",
    "Bengaluru": "Karnataka", "Bangalore": "Karnataka", "Dharwad": "Karnataka", "Kolkata": "West Bengal",
    "Kharagpur": "West Bengal", "Chennai": "Tamil Nadu", "Mumbai": "Maharashtra", "Pune": "Maharashtra",
    "Hyderabad": "Telangana", "Ahmedabad": "Gujarat", "Gandhinagar": "Gujarat", "Lucknow": "Uttar Pradesh",
    "Kanpur": "Uttar Pradesh", "Patna": "Bihar", "Supaul": "Bihar", "Bhopal": "Madhya Pradesh", "Indore": "Madhya Pradesh",
    "Jaipur": "Rajasthan", "Kurnool": "Andhra Pradesh", "Visakhapatnam": "Andhra Pradesh", "Bhubaneswar": "Odisha",
    "Ranchi": "Jharkhand", "Dehradun": "Uttarakhand", "Roorkee": "Uttarakhand", "Thiruvananthapuram": "Kerala",
    "Kochi": "Kerala", "TTD": "Andhra Pradesh", "ESIS UP": "Uttar Pradesh", "UPSSSC": "Uttar Pradesh",
    "BPSC": "Bihar", "MPSC": "Maharashtra", "TNPSC": "Tamil Nadu", "KPSC": "Karnataka", "WBPSC": "West Bengal",
}
ALL_INDIA_HINTS = ["SSC", "UPSC", "IBPS", "RRB", "Railway", "SBI", "Indian Army", "Indian Navy", "Air Force",
                   "Agniveer", "CRPF", "BSF", "CISF", "ITBP", "NTA", "AIIMS", "ISRO", "DRDO", "LIC", "NABARD",
                   "RBI", "SEBI", "Bank of Baroda", "Punjab National", "Ministry", "DPIIT", "Central",
                   "NHPC", "BHEL", "NTPC", "ONGC", "GAIL", "IOCL", "Coal India", "ICAR", "ASRB", "Coast Guard",
                   "Supreme Court", "Indian Bank", "Canara Bank", "Union Bank", "UCO Bank", "Bank of India",
                   "Indian Overseas", "Central Bank"]
NE_STATES = {"Assam", "Manipur", "Meghalaya", "Nagaland", "Mizoram", "Tripura", "Arunachal Pradesh", "Sikkim"}


def log(*a):
    print(datetime.now(IST).strftime("[%Y-%m-%d %H:%M:%S]"), *a, flush=True)


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (JobNews auto-updater; +https://example.com)",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return net_guard.read_capped(r, None, timeout)


CSS_RULE = re.compile(r'(?:@media[^{]*\{(?:[^{}]*\{[^{}]*:[^{}]*\})*[^{}]*\}|(?:[.#][\w-]|(?:body|html|table|thead|tbody|td|th|tr|p|div|span|h[1-6]|ul|ol|li|a|img)\b)[\w\s.#,:>+~\-\[\]="*()]{0,120}\{[^{}]*:[^{}]*\})\s*')


def clean(text):
    text = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", text or "")   # drop embedded CSS / JS
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    # some feeds put raw CSS at the start of the description – strip those rules
    while True:
        m = CSS_RULE.match(text)
        if not m:
            break
        text = text[m.end():]
    return text.strip()


def parse_date(s):
    m = DATE_RE.search(s or "")
    if not m:
        return None
    d, mon, y = m.groups()
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(f"{int(d)} {mon[:3] if fmt == '%d %b %Y' else mon} {y}", fmt).date()
        except ValueError:
            continue
    return None


def find_last_date(desc, posted):
    # prefer dates that appear after words like "last date", "till", "before", "by"
    # every occurrence is tried (not only the first) and a "last date" before the post date is skipped,
    # e.g. "Notification Date 25 Nov … Last Date to Apply 10 Dec" must give 10 Dec
    early = None
    for kw in (r"last date (?:to|for) (?:apply|submi|online|registration)", r"last date", r"closing date", r"till", r"until",
               r"on or before", r"before", r"closing", r"walk-?in", r"\bby\b", r"\bon\b"):
        for m in re.finditer(kw + r"[^.]{0,80}", desc, re.I):
            d = parse_date(m.group(0))
            if not d:
                continue
            if d >= posted - timedelta(days=2):
                return d
            early = early or d
    dates = [parse_date(x.group(0)) for x in DATE_RE.finditer(desc)]
    dates = [d for d in dates if d and d >= posted]
    return max(dates) if dates else early


def find_posts(title, desc):
    for pat, src in ((r"for\s+([\d,]+)\s+[^–\-|]*?posts?", title), (r"([\d,]+)\s+(?:vacanc|posts?)", desc),
                     (r"([\d,]+)\s+posts?", title)):
        m = re.search(pat, src, re.I)
        if m:
            n = m.group(1).replace(",", "")
            if n.isdigit() and 0 < int(n) < 500000:
                return f"{int(n):,}"
    return "—"


def find_org(title, desc):
    m = re.match(r"(.{3,160}?)\s+(?:has|have)\s+(?:released|published|announced|invited|issued|notified|started|opened|declared|uploaded|activated)", desc)
    if m:
        org = m.group(1).strip(" ,")
        org = re.sub(r"^(The\s+)?(Office of the\s+)?", "", org, flags=re.I)
        return org[:120]
    t = re.split(r"\s+(?:Recruitment|Jobs?|Notification|Result|Admit Card|Answer Key|Exam)\b", title, maxsplit=1)[0]
    return t.strip()[:120] or "—"


def find_mode(title):
    t = title.lower()
    if "walkin" in t or "walk-in" in t or "walk in" in t:
        return "Walk-in Interview"
    if "offline" in t:
        return "Offline"
    if "online" in t:
        return "Online"
    return "See notification"


def find_site(desc):
    m = re.search(r"available (?:at|on)\s+([a-z0-9.\-]+\.[a-z]{2,}(?:/[^\s]*)?)", desc, re.I)
    if m:
        return m.group(1).rstrip(".")
    for m in re.finditer(r"\b((?:[a-z0-9\-]+\.)+(?:gov\.in|nic\.in|ac\.in|edu\.in|res\.in|org\.in|co\.in|bank\.in|gov|aero|org|in|com))\b", desc, re.I):
        host = m.group(1).lower()
        if len(host.split(".")) == 2 and len(host.split(".")[0]) <= 2:
            continue  # "B.Com", "M.Sc" are degrees, not websites
        if fake_check.registrable(fake_check.host_of(host)) not in fake_check.AGGREGATORS:
            return m.group(1)
    return ""


BENCH = {"Kohima": "Nagaland", "Aizawl": "Mizoram", "Itanagar": "Arunachal Pradesh", "Naharlagun": "Arunachal Pradesh"}


def _location_in(text):
    # "Gauhati High Court Kohima Bench" is in Nagaland, not Assam
    m = re.search(r"\b(" + "|".join(BENCH) + r")\s+Bench\b", text, re.I)
    if m:
        return BENCH[m.group(1).capitalize()]
    for st in STATES:
        if re.search(r"\b" + re.escape(st) + r"\b", text, re.I):
            return "Jammu & Kashmir" if st in ("Jammu", "Kashmir") else st
    for k, st in STATE_HINTS.items():
        if re.search(r"\b" + re.escape(k) + r"\b", text):
            return st
    if re.search(r"\ball india\b", text, re.I):
        return "All India"
    for k in ALL_INDIA_HINTS:
        if re.search(r"\b" + re.escape(k) + r"\b", text):
            return "All India"
    return None


def find_location(title, desc):
    # the title is more reliable than the long description, so check it first
    loc = _location_in(title)
    if loc:
        return loc
    # a description that names many states is usually an all-India post
    named = {st for st in STATES if re.search(r"\b" + re.escape(st) + r"\b", desc, re.I)}
    if len(named) >= 3:
        return "All India"
    return _location_in(desc) or "All India"


def find_category(title):
    t = title.lower()
    rec = re.search(r"recruitment|vacanc|walk[\s-]*in|\bposts?\b|bharti", t)
    if re.search(r"scholarship|fellowship scheme|stipend scheme|merit[\s-]*cum[\s-]*means", t):
        return "scholarship"
    if re.search(r"counsell?ing|seat allotment|choice filling|\badmission|prospectus", t) and not rec and "admit card" not in t:
        return "admission"
    if re.search(r"\bresult|merit list|rank list|cut ?off|selection list|final list|selected candidates|score ?card|marks? (list|obtained)|"
                 r"(service|cadre|post|state|zone|department)[\s-]*(allocation|allotment)|allocation list|allotment list|"
                 r"recommended candidates|reserve list|waiting list", t) and not re.search(r"apply online|applications are invited|walk[\s-]*in", t):
        return "result"
    if re.search(r"admit card|hall ticket|call letter|e-?admit", t):
        return "admit"
    if re.search(r"answer key|question paper|previous year paper|model paper|sample paper|solved paper|mock test|practice set|\bpyq", t):
        return "qpaper"
    if re.search(r"syllabus|exam pattern|selection process and syllabus", t):
        return "syllabus"
    if re.search(r"exam date|exam schedule|exam calendar|exam city|routine|time ?table|date ?sheet|exam programme|examination,? \d{4} programme|interview schedule|schedule of (interview|exam)|postpone|reschedul", t) and not re.search(r"apply online|applications are invited", t):
        return "examdate"
    if re.search(r"general knowledge|\bgk\b|current affairs|quiz|study material|important questions|preparation tips|exam analysis|how to prepare|books? for", t):
        return "competitive"
    if re.search(r"\b(neet|jee|cuet|gate|cat|clat|cee|pat|cet|tet|ctet|polytechnic|entrance|nift|nchm|icar aieea|jelet|b\.?ed cet|pg cet|ugc net|csir net|set exam|slet)\b", t) and not rec:
        if re.search(r"admission|counselling|prospectus|seat allotment", t):
            return "admission"
        return "entrance"
    if re.search(r"\badmission|counselling|prospectus|seat allotment|application form for (class|b\.|m\.)", t) and "recruitment" not in t:
        return "admission"
    if re.search(r"yojana|\bscheme\b|orunodoi|nijut moina|jibon prerana|installment|instalment|kisan|ayushman|pension scheme|abhiyan|mission\s+basundhara|ration card", t) and not rec:
        return "scheme"
    if re.search(r"\b(pvt|private|tcs|infosys|wipro|accenture|cognizant|hcl|amazon|flipkart|off ?campus|work from home)\b", t):
        return "private"
    if re.search(r"form fill|notice|notification out|corrigendum|addendum|extension|extended|list of (eligible|candidates)|eligible (&|and) non|shortlist|short-list|document verification|\bdv\b|venue|important (notice|update)", t) and not re.search(r"recruitment 20\d\d|apply online|applications are invited|vacanc", t):
        return "notify"
    return "govt"


def source_category(j, src):
    """Category with the source's own rules (GK feed → Competitive Exam, education news → never a job ad)."""
    cat = find_category(j.get("title", ""))
    if src.get("cat") and cat in ("govt", "notify"):
        cat = src["cat"]
    return cat


STOP = {"the", "and", "for", "with", "out", "check", "here", "link", "direct", "today", "2025", "2026", "2027", "now", "how", "details", "download"}


def _sig(title):
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2 and w not in STOP}


def tidy_source_items(items, src):
    out, sigs = [], []
    oldest = (datetime.now(IST) - timedelta(days=src["maxAge"])).date().isoformat() if src.get("maxAge") else ""
    for j in items:
        if oldest and j.get("posted", "") < oldest:
            continue
        if ROUNDUP.search(j.get("title", "")):
            continue                                     # round-up list page, not a genuine notice
        if src.get("kind") == "news":
            m = re.match(r"^(.*\S)\s+-\s+([^-]{2,60})$", j["title"])        # "Headline - Publisher"
            if m:
                j["title"], pub = m.group(1), m.group(2).strip()
                j["org"] = pub
                j.setdefault("details", {})["Source"] = f"{pub} (via Google News)"
                j["details"].pop("Organization", None)
            if not EDU_KEEP.search(j["title"]) or EDU_DROP.search(j["title"]):
                continue
            sg = _sig(j["title"])                         # same story from many newspapers → keep the first one
            if any(len(sg & o) / max(1, len(sg | o)) >= 0.4 for o in sigs):
                continue
            sigs.append(sg)
        j["category"] = source_category(j, src)
        if src.get("kind") == "news" and j["category"] in ("govt", "private", "notify") and not src.get("cat"):
            continue                                     # job adverts come from the job feeds, not from news
        if src.get("cat") == "competitive" and j["category"] == "competitive":
            j["org"] = "Exam Preparation Notes"
            j.get("details", {}).pop("Organization", None)
        if src.get("group"):
            j["source"] = src["group"]
        out.append(j)
    return out[: src.get("max", 100)]


def make_id(link):
    # stable numeric id from link (so ids stay the same between updates)
    h = 0
    for ch in link:
        h = (h * 131 + ord(ch)) % 2_000_000_000
    return 100000 + h


def parse_feed(xml_bytes, source_name):
    root = ET.fromstring(xml_bytes)
    jobs = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not title or not link:
            continue
        desc = clean(it.findtext("description"))
        try:
            posted_dt = parsedate_to_datetime(it.findtext("pubDate")).astimezone(IST)
        except Exception:
            posted_dt = datetime.now(IST)
        posted = posted_dt.date()
        last = find_last_date(desc, posted)
        org = find_org(title, desc)
        posts = find_posts(title, desc)
        site = find_site(desc)
        details = {
            "Organization": org,
            "Total Posts": posts,
            "Apply Mode": find_mode(title),
        }
        if site:
            details["Official Website"] = site
        details["Summary"] = desc[:400] + ("…" if len(desc) > 400 else "")
        details["Source"] = source_name
        job = {
            "id": make_id(link),
            "title": title,
            "org": org,
            "location": find_location(title, desc),
            "posts": posts,
            "lastDate": last.isoformat() if last else "—",
            "category": find_category(title),
            "posted": posted.isoformat(),
            "postedAt": posted_dt.isoformat(),
            "applyLink": link,
            "source": source_name,
            "auto": True,
            "details": details,
        }
        jobs.append(job)
    return jobs


def drop_same_notice(jobs):
    """Two posts that open the SAME official notice document are one news item → keep one.
    Only for real documents (PDF / long page address), never for a plain home page that many posts share."""
    has_date = lambda j: j.get("lastDate") not in (None, "", "—")
    rank = lambda j: (0 if j.get("pinned") else 1, 0 if has_date(j) and j.get("dv") else (1 if has_date(j) else 2),
                      1 if j.get("source") == official_sources.SOURCE_NAME else 0,          # job website's post is kept
                      0 if j.get("source") == jobassam.SOURCE_NAME else 1, str(j.get("firstSeen") or j.get("postedAt") or ""))
    seen, out = {}, []
    for j in sorted(jobs, key=rank):
        off = str(j.get("off") or "").split("#")[0].rstrip("/").lower()
        path = re.sub(r"^https?://[^/]+", "", off)
        doc = off and (path.endswith(".pdf") or len(path) > 30) and j.get("category") != "scheme"   # scheme news share one guideline PDF
        key = (off, j.get("category"))
        if doc and key in seen and not j.get("pinned"):
            continue
        if doc:
            seen[key] = j
        out.append(j)
    # the same recruitment from two job websites with different notice links: same type, same last date,
    # same number of posts (3+) and mostly the same name words → one post (JobAssam / dated one kept, see rank)
    out2, fp = [], {}
    for j in sorted(out, key=rank):
        last = str(j.get("lastDate") or "")
        m = re.search(r"(?i)(\d[\d,]{0,6})\s*(?:\+\s*)?(?:posts?|vacanc)", j.get("title", ""))
        n = int(m.group(1).replace(",", "")) if m else 0
        if not n and str(j.get("posts") or "").replace(",", "").isdigit() and str(j.get("posts")).replace(",", "") in j.get("title", "").replace(",", ""):
            n = int(str(j["posts"]).replace(",", ""))           # "Apply Online for 13 Lecturer Vacancy"
        if re.match(r"\d{4}-\d\d-\d\d$", last) and n >= 3 and not j.get("pinned") and j.get("category") != "scheme":
            words = set(cross_check.core_words(j.get("title", "")))
            k = (j.get("category"), last, n)
            if any(len(words & w) >= max(2, 0.6 * min(len(words), len(w))) for w in fp.get(k, [])):
                continue
            fp.setdefault(k, []).append(words)
        out2.append(j)
    out = out2
    order = {id(j): i for i, j in enumerate(jobs)}
    return sorted(out, key=lambda j: order[id(j)])


CAT_WORDS = {"govt": "government job notification", "private": "private job opening",
             "result": "result", "admit": "admit card", "notify": "notification",
             "admission": "admission notice", "scholarship": "scholarship notice", "entrance": "entrance exam update",
             "scheme": "government scheme update", "examdate": "exam date / schedule", "syllabus": "syllabus",
             "qpaper": "answer key / question paper", "competitive": "competitive exam study note"}


def nice_date(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return ""


def add_own_summary(job):
    """Build a short summary from the extracted facts (our own wording, no copied text)."""
    d = job.setdefault("details", {})
    d.pop("Summary", None)                       # remove copied text kept by older versions
    org = job.get("org") or "The recruiting organisation"
    what = CAT_WORDS.get(job.get("category"), "update")
    posts = job.get("posts")
    loc = job.get("location")
    parts = [f"{org} has announced a new {what}"]
    if posts and posts != "—":
        parts[0] += f" for {posts} posts"
    if loc and loc != "All India":
        parts[0] += f" in {loc}"
    parts[0] += "."
    last = nice_date(job.get("lastDate", ""))
    if last and job.get("category") in ("govt", "private", "admission", "scholarship"):
        parts.append(f"The last date we found is {last}.")
    parts.append("Open the full notice, read the official notification carefully and "
                 "confirm the dates, eligibility and fee on the official website before you apply.")
    d["Quick Summary"] = " ".join(parts)
    # keep "Source" as the last row
    if "Source" in d:
        d["Source"] = d.pop("Source")
    return job


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


CATEGORIES = ["govt", "private", "result", "admit", "entrance", "admission", "scholarship", "scheme",
              "examdate", "syllabus", "qpaper", "competitive", "notify"]


def load_settings():
    """Owner's ON/OFF switches. Anything missing means ON."""
    st = load_json(SETTINGS_FILE, {})
    if not isinstance(st, dict):
        st = {}
    srcs = st.get("sources") if isinstance(st.get("sources"), dict) else {}
    cats = st.get("categories") if isinstance(st.get("categories"), dict) else {}
    extra = []
    for x in (st.get("extraSources") or [])[:15]:
        if isinstance(x, dict) and str(x.get("url", "")).startswith("https://") and str(x.get("name", "")).strip():
            extra.append({"name": str(x["name"]).strip()[:40], "url": str(x["url"]).strip()[:500]})
    return {
        "autoJobs": st.get("autoJobs", True) is not False,
        "schemeNews": st.get("schemeNews", True) is not False,
        "sourceOn": lambda name: srcs.get(name, True) is not False,
        "catOn": lambda c: cats.get(c, True) is not False,
        "extra": extra,
        "raw": st,
    }


def _seo():
    try:
        seo_pages.build(HERE, HERE, log)
    except Exception as e:
        log("  ! SEO pages failed:", e)


def update():
    """One full update, with the 🩺 Auto Doctor before (repairs broken files) and after (repairs sources)."""
    try:
        auto_doctor.before(log)
    except Exception as e:
        log("  ! auto doctor (before) failed:", e)
    try:
        return _update()
    finally:
        try:
            auto_doctor.after(log)
        except Exception as e:
            log("  ! auto doctor (after) failed:", e)
        try:
            import india_route
            ist = india_route.save(log)    # list of blocked official pages for the India helper + what came from India
            qp = os.path.join(HERE, "quality.json")
            q = load_json(qp, {})
            if isinstance(q, dict):
                q["india"] = ist           # ⚙️ Dashboard → Accuracy shows the India helper status
                js = sys.modules.get("job_scope")
                if js is not None and js.LAST_LEFT_OUT is not None:
                    q["otherStateLeftOut"] = js.LAST_LEFT_OUT
                with open(qp, "w", encoding="utf-8") as f:
                    json.dump(q, f, ensure_ascii=False, separators=(",", ":"))
        except Exception as e:
            log("  ! India route failed:", e)



_CAT_GROUPS = ({"govt", "private"}, {"admit", "examdate"}, {"result", "qpaper"}, {"admission", "entrance"})


def _num(v):
    m = re.search(r"\d[\d,]*", str(v or ""))
    return int(m.group(0).replace(",", "")) if m else 0



_ACR_STOP = {"LIVE", "OUT", "PDF", "NEW", "CBT", "OMR", "UR", "SC", "ST", "OBC", "EWS", "AND", "THE", "FOR", "DIRECT", "LINK", "CHECK", "NOW"}
_BODIES = {"SSC", "UPSC", "RRB", "CBSE", "NTA", "IBPS", "SBI", "RBI", "NIC", "APSC", "SLPRB", "SEBA", "AHSEC", "ASSEB", "DME", "ISRO",
           "DRDO", "BPSC", "MPSC", "OSSSC", "TNPSC", "KPSC", "HPSC", "UPPSC", "RPSC", "GPSC", "WBPSC", "OPSC", "JPSC", "CGPSC", "PSC",
           "SLRC", "DSE", "DEE", "AAU", "IIT", "NIT", "AIIMS", "ICAR", "CSIR", "NHM", "BSF", "CRPF", "ITBP", "CISF", "SSB", "IAF", "BEL"}
_NEWS_KINDS = (r"admit|hall\s*ticket|call\s*letter", r"city\s*(intimation|slip|details)|exam\s*city", r"result|merit\s*list|score\s*card",
               r"answer\s*key", r"routine|time\s*table|schedule|exam\s*date", r"syllabus|exam\s*pattern", r"question\s*paper")


def _same_news(o, j):
    """Admit card / result / routine news about the SAME exam from two websites (the titles are often worded very
    differently, e.g. "CTET 2026 City Intimation Slip LIVE: …" and "CTET Admit Card 2026 – Exam City Slip Out …")."""
    ca, cb = o.get("category"), j.get("category")
    if ca not in ("admit", "result", "examdate", "syllabus", "qpaper") or cb not in ("admit", "result", "examdate", "syllabus", "qpaper"):
        return False
    try:
        da = datetime.fromisoformat(str(o.get("posted"))[:10]); db = datetime.fromisoformat(str(j.get("posted"))[:10])
        if abs((da - db).days) > 5:
            return False
    except Exception:
        return False
    ta, tb = str(o.get("title", "")), str(j.get("title", ""))
    acr = lambda t: {w for w in re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", t) if w not in _ACR_STOP and not w.isdigit()}
    A, B = acr(ta) - _BODIES, acr(tb) - _BODIES        # exam names (CTET, CHSL …), not the board (SSC, CBSE …)
    if not (A & B) or ((A - B) and (B - A)):
        return False
    ya, yb = set(re.findall(r"\b20\d\d\b", ta)), set(re.findall(r"\b20\d\d\b", tb))
    if ya and yb and not (ya & yb):
        return False
    return any(re.search(k, ta, re.I) and re.search(k, tb, re.I) for k in _NEWS_KINDS)


def coverage_check(all_jobs, ja_items, log=print, days=21):
    """Every recent post of the trusted Assam website must be on the site (itself, or the same news from another
    source). Anything missing is written to coverage.json → shown in the e-mail report + Dashboard health."""
    shown = [j for j in all_jobs if not (j.get("auto") and not j.get("off")) and not j.get("hold")]
    ids = {j.get("id") for j in shown}
    by_id = {j.get("id"): j for j in all_jobs}
    cut = (datetime.now(IST) - timedelta(days=days)).date().isoformat()
    today = datetime.now(IST).date().isoformat()
    missing = []
    for it in ja_items:
        if (it.get("posted") or "") < cut or it.get("id") in ids:
            continue
        if re.match(r"\d{4}-\d\d-\d\d$", str(it.get("lastDate") or "")) and it["lastDate"] < today:
            continue                                         # applications closed – not needed any more
        if any(cross_check.same_post(s, it["title"], it["title"], it.get("posted")) or _same_news(s, it) for s in shown):
            continue
        j = by_id.get(it.get("id"))
        why = ("waiting for confirmation (" + str(j.get("hold"))[:60] + ")") if j and j.get("hold") else \
              ("no official link found yet" if j else "not on the list")
        missing.append({"id": it.get("id"), "title": it.get("title", "")[:140], "posted": it.get("posted"), "why": why})
    rep = {"checkedAt": datetime.now(IST).isoformat(timespec="seconds"), "checked": len(ja_items), "missing": missing}
    path = os.path.join(HERE, "coverage.json")
    old = load_json(path, {})
    if old.get("missing") != missing:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=0)
    log(f"Coverage check: {len(missing)} recent posts of the trusted Assam website are NOT on the site"
        + (": " + "; ".join(m["title"][:50] for m in missing[:5]) if missing else " – all there ✔"))
    return missing

def _clean_title(t):
    """'Coal India … 50 Posts | Last Date 02-12-2026' → 'Coal India … 50 Posts' (the date is shown in its own box)."""
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    t2 = re.sub(r"\s*\|\s*(?:last date|closing date|apply (?:before|by|till)|apply now)\b[^|]*", "", t, flags=re.I)
    t2 = t2.strip(" |-–")
    return t2 if len(t2) >= 15 else t


_ORG_END = (r"Limited|Ltd\.?|Corporation|Bank(?: of [A-Z][a-z]+)?|University|Institute(?: of [A-Z][\w&]*(?: [A-Z][\w&]*)*)?|"
            r"Board|Commission|Authority|Council|Department|Society|Hospital|College|Mission|Directorate|Court")


def _clean_org(org, title=""):
    """'27 Apply Online for 20 Posts: State Bank of India (SBI)' → 'State Bank of India (SBI)';
    'CSIR Recruitment 2026 for MTS (CSIR)' → 'CSIR'. A normal office name is returned unchanged."""
    o = re.sub(r"\s+", " ", str(org or "")).strip()
    if not o:
        return o
    if re.search(r"^(?:apply|online|offline|posts?|vacanc|last date|\d+ posts?)\b|\blast date\b|\|", o, re.I) and title:
        t = _clean_title(title)                       # office name taken from a broken bit of the title → read it again
        m = re.match(r"^(.{3,90}?\b(?:" + _ORG_END + r"))\b", t)
        if not m:
            m = re.match(r"^(.{2,90}?)\s+(?:Recruitment|Vacancy|Vacancies|Jobs?|Notification|Result|Admit Card|Answer Key|Exam|"
                         r"Office Intern|Internship|Apprentice)\b", t, re.I)
        if m and not re.search(r"apply|posts?\b|last date", m.group(1), re.I):
            return m.group(1).strip(" -–:|")
        return o
    m = re.match(r"^(?:\d+\s.*?|.*?\b(?:apply|posts?|vacanc\w*|notification|professionals?)\b[^:]*):\s*(.{4,})$", o, re.I)
    if m and re.search(r"[A-Za-z]{3}", m.group(1)):
        o = m.group(1).strip()
    if re.search(r"\brecruitment\s+20\d\d\b|\bapply\s+online\b|\badmit\s+card\b|\bresult\s+20\d\d\b", o, re.I):
        ab = re.findall(r"\(([A-Z][A-Za-z&.\- ]{1,15})\)\s*$", o)
        head = re.split(r"\s+(?:recruitment|apply|admit|result)\b", o, 1, flags=re.I)[0].strip(" -–:|")
        o = ab[0] if ab else (head if len(head) >= 2 else o)
    m = re.match(r"^.{2,60}?\bjobs?\s+(?:in|at)\s+(.{4,})$", o, re.I)      # "Asst Prof jobs in Women's College Silchar" → "Women's College Silchar"
    if m:
        o = m.group(1)
    o = re.sub(r"^\d+\s+", "", o).strip(" -–:|")
    return o


def drop_owner_duplicates(merged, manual, log=print):
    """Auto posts that are the same recruitment as an owner's post (manual_jobs.json) are left out."""
    if not manual:
        return merged
    out, gone = [], []
    for a in merged:
        dup = None
        if a.get("auto") and not a.get("news"):
            for m in manual:
                ca, cm = a.get("category"), m.get("category")
                if not (ca == cm or any({ca, cm} <= g for g in _CAT_GROUPS)):
                    continue
                try:
                    if cross_check.same_post(m, a.get("title", ""), a.get("title", ""), a.get("posted")):
                        dup = m; break
                except Exception:
                    pass
                la, lm = str(a.get("lastDate") or ""), str(m.get("lastDate") or "")
                pa, pm = _num(a.get("posts")) or _num(a.get("title")), _num(m.get("posts")) or _num(m.get("title"))
                if re.match(r"\d{4}-\d\d-\d\d$", la) and la == lm and pa > 2 and pa == pm \
                        and str(pa) in a.get("title", "").replace(",", "") and str(pm) in m.get("title", "").replace(",", ""):
                    dup = m; break                       # same last date + same number of posts in both titles
        if dup:
            gone.append(f'{a.get("id")} (= your post {dup.get("id")})')
        else:
            out.append(a)
    if gone:
        log("Same as your own post – left out: " + ", ".join(gone))
    return out

def _update():
    """Fetch all sources, merge with previous jobs.json, write the result. Returns number of new jobs."""
    ST = load_settings()
    try:
        update_schemes(ST)        # Assam govt schemes (separate file, never blocks the job update)
    except Exception as e:
        log("  ! schemes update failed:", e)
    active = [s for s in SOURCES + ST["extra"] if ST["sourceOn"](s.get("group", s["name"]))] if ST["autoJobs"] else []
    active_names = {s.get("group", s["name"]) for s in active}
    cats_on = [c for c in CATEGORIES if ST["catOn"](c)]
    old = load_json(OUT_FILE, {"jobs": []})
    by_id = {j["id"]: j for j in old.get("jobs", []) if j.get("auto") and not j.get("news")}   # scheme news is re-added below
    src_by_name = {s["name"]: s for s in SOURCES + ST["extra"]}
    src_by_name.update({s["group"]: s for s in SOURCES if s.get("group")})
    for j in by_id.values():          # re-sort older posts with the newest category rules
        if j.get("source") == official_sources.SOURCE_NAME:
            j["category"] = official_sources._category(j.get("title", ""))
        elif j.get("source") in src_by_name:
            j["category"] = source_category(j, src_by_name[j["source"]])
    for j in by_id.values():          # drop the "Quick Summary" row added by a short-lived version
        j.get("details", {}).pop("Quick Summary", None)
    before = set(by_id)
    ok_sources = []
    for src in active:
        try:
            items = tidy_source_items(parse_feed(fetch(src["url"]), src["name"]), src)
            for j in items:
                prev = by_id.get(j["id"])
                if prev:
                    j["firstSeen"] = prev.get("firstSeen", j["postedAt"])
                else:
                    j["firstSeen"] = datetime.now(IST).isoformat()
                by_id[j["id"]] = j
            ok_sources.append(f'{src["name"]} ({len(items)})')
        except Exception as e:
            log("  ! failed:", src["name"], "-", e)

    # jobs straight from official websites (SLPRB, SEBA, universities, MPSC …) – no RSS needed
    if ST["autoJobs"] and ST["sourceOn"](official_sources.SOURCE_NAME):
        active_names.add(official_sources.SOURCE_NAME)
        try:
            off_new, off_ok = official_sources.fetch_official(make_id, find_posts, log)
            for j in off_new:
                if j["id"] not in by_id:
                    by_id[j["id"]] = j
            ok_sources.append(f"{official_sources.SOURCE_NAME} ({len(off_ok)} sites, {len(off_new)} new)")
            log(f"Official websites: {len(off_ok)} of {len(official_sources.OFFICIAL_SITES)} reachable, {len(off_new)} new notices")
        except Exception as e:
            log("  ! official websites failed:", e)

    # jobassam.in – Assam jobs / results / admit cards (REST API, its RSS is switched off). Same recruitment already
    # here from another source → not added again (jobassam.in then works as the date checker for it)
    if ST["autoJobs"]:
        active_names.update(office_match.SOURCES)      # posts made from a job website when an office notice was found there
    if ST["autoJobs"] and ST["sourceOn"](jobassam.SOURCE_NAME):
        active_names.add(jobassam.SOURCE_NAME)
        try:
            ja_cache = jobassam.refresh(HERE, log)
            ja_items = jobassam.source_items(ja_cache, make_id, find_org, find_posts, find_location, MAX_AGE_DAYS)
            others = [o for o in by_id.values() if o.get("source") not in (jobassam.SOURCE_NAME, official_sources.SOURCE_NAME)
                      and o.get("posted", "") >= (datetime.now(IST) - timedelta(days=MAX_AGE_DAYS)).date().isoformat()]
            added = dup = 0
            for j in ja_items:
                same = [o for o in others if cross_check.same_post(o, j["title"], j["title"], j["posted"]) or _same_news(o, j)]
                if same and j.get("off"):
                    # the trusted Assam website is preferred (clear title, full details, official link): the other
                    # websites' copies of the same news are left out – but only while this post is really on the list
                    dup += 1
                    for o in same:
                        o["_dupOf"] = sorted(set(o.get("_dupOf", []) + [j["id"]]))
                elif same:
                    dup += 1
                    j["_dupOf"] = [o["id"] for o in same]   # kept for now: dropped at the end ONLY if that other post is still on the list
                prev = by_id.get(j["id"])
                j["firstSeen"] = prev.get("firstSeen", j["postedAt"]) if prev else datetime.now(IST).isoformat()
                added += 0 if prev else 1
                by_id[j["id"]] = j
            ok_sources.append(f"{jobassam.SOURCE_NAME} ({len(ja_items) - dup}, {dup} already here)")
        except Exception as e:
            log("  ! jobassam.in failed:", e)

    # every post of every source BEFORE duplicates are removed: the same job on two of our sources = 2 websites agree
    try:
        seen_path = os.path.join(HERE, "source_seen.json")
        seen = {str(x.get("id")): x for x in load_json(seen_path, [])}
        lim = (datetime.now(IST) - timedelta(days=60)).date().isoformat()
        for o in list(by_id.values()) + list(locals().get("ja_items") or []):
            if o.get("lastDate") not in (None, "", "—") and o.get("source") and not o.get("news"):
                seen[str(o.get("id"))] = {"id": o.get("id"), "s": o["source"], "t": str(o.get("title", ""))[:160],
                                          "last": o["lastDate"], "day": o.get("posted") or ""}
        seen = [x for x in seen.values() if (x.get("day") or "") >= lim]
        with open(seen_path, "w", encoding="utf-8") as f:
            json.dump(seen, f, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        log("  ! source list:", e)

    # de-duplicate same title from different sources
    seen_titles, merged = set(), []
    for j in sorted(by_id.values(), key=lambda x: x.get("postedAt", ""), reverse=True):
        key = re.sub(r"[^a-z0-9]", "", j["title"].lower())[:70]
        if key in seen_titles:
            continue
        seen_titles.add(key)
        merged.append(j)

    cutoff = (datetime.now(IST) - timedelta(days=MAX_AGE_DAYS)).date().isoformat()
    # owner's switches: drop jobs from sources / job types that are turned OFF
    long_cut = {c: (datetime.now(IST) - timedelta(days=d)).date().isoformat() for c, d in LONG_LIFE.items()}
    merged = [j for j in merged if j["posted"] >= long_cut.get(j.get("category"), cutoff) and j.get("source") in active_names
              and j.get("category", "govt") in cats_on
              and not (j.get("source") == official_sources.SOURCE_NAME and official_sources.is_junk(j.get("title", "")))
              and not ROUNDUP.search(j.get("title", ""))
              and not ((src_by_name.get(j.get("source")) or {}).get("kind") == "news" and EDU_DROP.search(j.get("title", "")))]

    # owner's rule: Assam + Central Government (all India) only – other states' own jobs/exams are left out (job_scope.py)
    try:
        import job_scope
        _ok_ids = {int(x) for x in ST["raw"].get("allowedJobs", []) if str(x).isdigit()}
        merged, _other = job_scope.apply(merged, log, allowed=_ok_ids)
        quality_scope = {"otherStateLeftOut": len(_other)}
    except Exception as e:
        log("  ! Assam + Central filter failed:", e)
    # fake / scam check – removes fake posts, marks ✅ verified and ⚠️ check ones
    prev_flagged = load_json(FLAGGED_FILE, {})
    present = {j["id"] for j in merged}
    merged += [j for j in fake_check.restore_allowed(prev_flagged, ST["raw"], present) if j.get("category", "govt") in cats_on]
    cache = load_json(TRUST_CACHE_FILE, {})
    cache_before = json.dumps(cache, sort_keys=True)
    merged, flagged = fake_check.check_jobs(merged, list(by_id.values()), ST["raw"], cache, prev_flagged, log)
    # keep the newest MAX_JOBS, but always keep a few posts of every small section (Entrance, Syllabus, GK …)
    kept, rest = merged[:MAX_JOBS], merged[MAX_JOBS:]
    have = {}
    for j in kept:
        have[j.get("category")] = have.get(j.get("category"), 0) + 1
    for j in rest:
        c = j.get("category")
        if have.get(c, 0) < 15 and c not in ("govt", "private"):
            kept.append(j); have[c] = have.get(c, 0) + 1
        elif j.get("source") == jobassam.SOURCE_NAME and j.get("off"):
            kept.append(j)                       # Assam posts from the trusted Assam job website are always kept
        elif j.get("fromOffice") and j.get("off"):
            kept.append(j)                       # job website post found for an office notice (office_match.py) – always kept
        elif c in ("govt", "private", "admission", "scholarship", "entrance") and \
                str(j.get("lastDate") or "")[:10] >= datetime.now(IST).date().isoformat():
            kept.append(j)                       # a job that is still OPEN is never dropped just because the list is full
    merged = kept
    # a trusted-Assam-website post that is the same recruitment as another post: the other post is used and gets its
    # full details. But when that other post was dropped (too old, junk, fake, list full …) this one is KEPT instead,
    # so the job is never lost.
    _present = {x["id"] for x in merged if not x.get("_dupOf")}
    _gone = [x for x in merged if x.get("_dupOf") and any(i in _present for i in x["_dupOf"])]
    merged = [x for x in merged if not (x.get("_dupOf") and any(i in _present for i in x["_dupOf"]))]
    if _gone:
        log(f"Same news on the trusted Assam website and another website: {len(_gone)} copies left out")
    for x in by_id.values():
        x.pop("_dupOf", None)
    if json.dumps(cache, sort_keys=True) != cache_before:
        with open(TRUST_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=0, sort_keys=True)
    old_cmp = {k: prev_flagged.get(k) for k in ("stats", "check", "removed")}
    if old_cmp != flagged:
        flagged["updatedAt"] = datetime.now(IST).isoformat(timespec="seconds")
        with open(FLAGGED_FILE, "w", encoding="utf-8") as f:
            json.dump(flagged, f, ensure_ascii=False, separators=(",", ":"))
    log("Fake check: " + ", ".join(f"{k} {v}" for k, v in flagged["stats"].items()))

    # manual (pinned) jobs that you add yourself in manual_jobs.json
    manual = load_json(MANUAL_FILE, [])
    today = datetime.now(IST).date().isoformat()
    # drop manual entries whose "expires" date (YYYY-MM-DD) has passed
    manual = [m for m in (manual if isinstance(manual, list) else [])
              if isinstance(m, dict) and str(m.get("expires", "9999-12-31")) >= today]
    for i, m in enumerate(manual):
        m.setdefault("id", 900000 + i)
        m.setdefault("pinned", True)
        m.setdefault("details", {})
        m.setdefault("posted", datetime.now(IST).date().isoformat())

    # the same recruitment as one of the owner's own posts → only the owner's post is shown (no double posts)
    merged = drop_owner_duplicates(merged, manual, log)
    # office notice → shown only as the job website's post (searched inside 12 job websites every 6 hours)
    if ST["autoJobs"]:
        try:
            merged = office_match.run(merged, HERE, make_id, find_posts, log)
        except Exception as e:
            log("  ! office → job website search failed:", e)

    for j in manual + merged:          # address of each job's own Google-friendly page (seo_pages.py)
        j["page"] = seo_pages.slug(j)
    for j in merged:                   # speed: smaller jobs.json (shorter copied summary, no repeated organisation)
        if j.get("source") == official_sources.SOURCE_NAME:     # tidy titles of notices saved by older versions
            j["title"] = official_sources.retitle(j)
            j["page"] = seo_pages.slug(j)
        else:
            m = re.search(r"\b(" + "|".join(BENCH) + r")\s+Bench\b", j.get("title", ""), re.I)
            if m:
                j["location"] = BENCH[m.group(1).capitalize()]
        d = j.get("details") or {}
        sm = d.get("Summary")
        if isinstance(sm, str) and len(sm) > 230:
            d["Summary"] = sm[:220].rsplit(" ", 1)[0] + "…"
        if d.get("Organization") == j.get("org"):
            d.pop("Organization", None)

    scheme_items = []
    if ST["schemeNews"] and ST["catOn"]("scheme"):
        have_ids = {j.get("id") for j in merged + manual}
        for x in (load_json(SCHEMES_FILE, {}).get("items") or [])[:40]:
            if not isinstance(x, dict) or not x.get("title") or not str(x.get("link", "")).startswith("http") or x.get("id") in have_ids:
                continue
            day = str(x.get("date") or "")[:10] or datetime.now(IST).date().isoformat()
            scheme_items.append({"id": x.get("id") or make_id(x["link"]), "title": x["title"], "org": x.get("source") or "Assam scheme news",
                                 "location": "Assam", "posts": "—", "lastDate": "—", "category": "scheme", "posted": day,
                                 "postedAt": str(x.get("date") or day), "applyLink": x["link"], "source": "Scheme news",
                                 "auto": True, "news": True, "details": {"Source": x.get("source") or "Scheme news"}})

    # strong date check – reads the start / last date from the full notice and compares (date_check.py)
    drep = {}
    old_off = {j.get("id"): (j.get("off") or j.get("offH")) for j in old.get("jobs", []) if j.get("off") or j.get("offH")}
    for j in merged:                   # official notice link found in an earlier run (official_link.py runs later)
        if not j.get("off") and old_off.get(j.get("id")):
            j["off"] = old_off[j["id"]]
    try:
        drep = date_check.run(merged, manual, HERE, ST["raw"], log)
    except Exception as e:
        log("  ! date check failed:", e)

    # accuracy guard – fixes small mistakes, hides misleading posts, tests links (accuracy_check.py)
    quality = {}
    try:
        merged, manual, scheme_items, qrep = accuracy_check.run(merged, manual, scheme_items, ST["raw"], HERE, log)
        visible = {j.get("id") for j in merged}
        if drep:
            drep["dateIssues"] = [x for x in drep.get("dateIssues", []) if x.get("own") or x.get("id") in visible]
            qrep.update(drep)
            qrep.setdefault("stats", {})["dateIssues"] = len(drep["dateIssues"])
            qrep["stats"]["dateOk"] = drep.get("dateOk", 0)
        accuracy_check.save_report(qrep, HERE)
        cache = load_json(os.path.join(HERE, "link_cache.json"), {})
        for j in manual + merged + scheme_items:
            if not j.get("news"):
                j["page"] = seo_pages.slug(j)          # title may have been corrected
            if cache.get(j.get("applyLink"), {}).get("state") == "ok":
                j["lk"] = 1                            # link opened on the last test
            else:
                j.pop("lk", None)
        quality = {k: qrep["stats"][k] for k in ("fixed", "hidden", "linksOk")}
    except Exception as e:
        log("  ! accuracy check failed:", e)

    # visitors see ONLY official websites: find the official link of every post, hide the rest
    try:
        merged, scheme_items, ostats = official_link.apply(merged, manual, scheme_items, HERE, ST["raw"], log)
        quality.update(ostats)
    except Exception as e:
        log("  ! official links failed:", e)
    merged = drop_same_notice(merged)
    try:
        merged = auto_doctor.heal_jobs(merged, log)       # 🩺 junk titles, impossible dates, same post twice
    except Exception as e:
        log("  ! auto doctor (posts) failed:", e)
    try:                                # 2nd Assam + Central check: the auto doctor may have found the real state just now
        import job_scope
        _ok_ids = {int(x) for x in ST["raw"].get("allowedJobs", []) if str(x).isdigit()}
        merged, _other2 = job_scope.apply(merged, log, again=True, allowed=_ok_ids)
    except Exception as e:
        log("  ! Assam + Central filter (2nd) failed:", e)
    try:                                # ✅ 100% confirmed only: jobs not yet found / confirmed on other websites wait (publish_gate.py)
        import publish_gate
        try:
            import job_scope as _js
            _other_list = list(_js.LEFT_OUT_LIST or [])
        except Exception:
            _other_list = None
        _held, _shown = publish_gate.apply(merged, HERE, ST["raw"], log, other_state=_other_list)
        quality["held"] = len(_held)
        quality.update(locals().get("quality_scope") or {})
    except Exception as e:
        log("  ! publish gate failed:", e)
    for j in merged + scheme_items:     # hidden posts (no official link) get no page of their own
        if j.get("auto") and not j.get("off"):
            j.pop("page", None)
    try:                                # 🔎 self-check: is every recent post of the trusted Assam website on our site?
        coverage_check(merged + manual, ja_items if "ja_items" in locals() else [], log)
    except Exception as e:
        log("  ! coverage check failed:", e)
    try:                                # 📖 full details of every post (dates, vacancy, eligibility, links …) → d/<id>.json
        import rich_details
        rich_details.update(merged, HERE, log, extra=manual)     # owner's posts: full details too (when the trusted website has them)
    except Exception as e:
        log("  ! full details failed:", e)
    try:                                # 🔗 DIRECT Apply Online / Login / Registration / Form link – read inside every job website post
        import apply_finder
        apply_finder.run(merged, HERE, log)
    except Exception as e:
        log("  ! apply link finder failed:", e)
    try:                                # 🏢 office name read wrongly from a title ("27 Apply Online for 20 Posts: State Bank of India (SBI)")
        for _j in merged:
            for _k in ("off", "offH", "ap", "applyLink"):     # "…?dir=Notice&amp;rid=…" (HTML text) → a link that opens
                if isinstance(_j.get(_k), str) and "&amp;" in _j[_k]:
                    _j[_k] = _j[_k].replace("&amp;", "&")
            if _j.get("auto") and _j.get("category") in ("govt", "private") and find_category(_j.get("title", "")) == "result":
                log(f"  🗂️ not a job ad – moved to Results: “{str(_j.get('title'))[:60]}”")
                _j["category"] = "result"           # "Service Allocation List Released" is a result, its date is not a last date
            _t = _clean_title(_j.get("title"))
            if _t and _t != _j.get("title"):
                log(f"  ✂️ title tidied: “{str(_j.get('title'))[:70]}” → “{_t[:70]}”")
                _j["title"] = _t
            _o = _clean_org(_j.get("org"), _j.get("title"))
            if _o and _o != _j.get("org"):
                log(f"  🏢 office name fixed: “{str(_j.get('org'))[:50]}” → “{_o}”")
                _j["org"] = _o
    except Exception as e:
        log("  ! office name check failed:", e)
    try:                                # 🚶 walk-in held AFTER the last date (apply / email first) → the last date is NOT the walk-in date
        for _j in merged:
            _j.pop("wl", None)
            _j.pop("wlm", None)
            _w = str((_j.get("details") or {}).get("Walk-in / Interview Date") or "")
            _ds = sorted(d for d in (_walk_iso(x) for x in _w.split(",")) if d)
            _l = str(_j.get("lastDate") or "")
            if _ds and re.match(r"^\d{4}-\d\d-\d\d$", _l) and _ds[0] > _l:
                _j["wl"] = _ds[0]
                if len(_ds) > 1:
                    _j["wlm"] = 1                     # more dates (post-wise) – "onwards", the full list is in the details table
                _j.pop("wk", None)
                log(f"  🚶 walk-in on {_j['wl']} – after the last date {_l}: “{str(_j.get('title'))[:60]}”")
    except Exception as e:
        log("  ! walk-in date check failed:", e)
    try:                                # ✍️ the owner's own corrections (Dashboard → All posts) – applied last, they always win
        import owner_edits
        owner_edits.apply(merged + scheme_items, HERE, ST["raw"], log)
    except Exception as e:
        log("  ! owner corrections failed:", e)
    try:                                # 🔁 the same job from two websites (other title) → shown only once
        import publish_gate as _pg
        _pg.final_dupes(merged, ST["raw"], log)
    except Exception as e:
        log("  ! final duplicate check failed:", e)
    try:                                # 🔗 page address follows the FINAL title (tidied / owner-edited) – else the link opens "not found"
        for _j in (manual if isinstance(manual, list) else []) + merged + scheme_items:
            if _j.get("page") and not _j.get("news"):
                _j["page"] = seo_pages.slug(_j)
    except Exception as e:
        log("  ! page address check failed:", e)

    new_count = len(set(j["id"] for j in merged) - before) if before else 0
    data = {
        "updatedAt": datetime.now(IST).isoformat(timespec="seconds"),
        "sources": ok_sources,
        "count": len(merged) + len(manual) + len(scheme_items),
        "auto": {"enabled": ST["autoJobs"], "sourcesOn": len(active), "categoriesOn": cats_on},
        "quality": quality,
        "jobs": (manual if isinstance(manual, list) else []) + merged + scheme_items,
    }
    try:
        last = datetime.fromisoformat(old.get("updatedAt", ""))
        heartbeat_due = (datetime.now(IST) - last).total_seconds() > 2 * 3600
    except Exception:
        heartbeat_due = True
    heartbeat_due = heartbeat_due and bool(ok_sources or not active)   # never hide a total outage
    if old.get("jobs") == data["jobs"] and old.get("auto") == data["auto"] and not heartbeat_due:
        log(f"No changes ({len(merged)} auto jobs) · sources: " + ", ".join(ok_sources))
        if not os.path.isdir(os.path.join(HERE, "job")):
            _seo()
        return 0
    # write unless every source failed this time (then keep the old list)
    if merged or ok_sources or not active or not cats_on or not old.get("jobs"):
        tmp = OUT_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))   # compact = smaller download
        os.replace(tmp, OUT_FILE)
    log(f"Updated jobs.json: {len(merged)} auto jobs, {new_count} new · sources: {', '.join(ok_sources) or 'none'}")
    _seo()
    return new_count


if __name__ == "__main__":
    try:
        update()
    except Exception as e:
        log("Update failed:", e)
        sys.exit(1)
