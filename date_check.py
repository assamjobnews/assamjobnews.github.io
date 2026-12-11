"""
date_check.py — strong check of the APPLICATION START DATE and LAST DATE of every post.

Why: a wrong last date can make a candidate miss a job (or think a job is closed when it is open).
So a date is only shown as "checked" when it is confirmed, and a post is only shown as "Closed"
when its last date is confirmed.

How (for every automatic post where dates matter – jobs, admissions, scholarships, entrance forms):
  1. The FULL notice page is opened (not only the short feed summary) and the "Important Dates"
     part is read. Only the main article is used (side lists with other jobs' dates are ignored),
     and a date is taken only when it stands next to a clear label such as
     "Last Date to Apply", "Closing Date", "Starting Date", "Application Begin".
  2. The dates found are compared with the date written in the TITLE and with the feed summary.
       • page and title agree / only one clear source       → ✅ checked   (dv = 1)
       • page says the date was EXTENDED (later date)        → ✅ checked, newest date used, "extended"
       • page and title disagree, page has two different last dates without "extended",
         or a rule below fails                               → ⚠️ not confirmed (dv = 0, "dchk" = reason)
       • nothing found                                       → date shown as "not confirmed"
  3. Logic rules: start ≤ last date · notification date ≤ last date · last date not long before
     the post appeared · last date not unrealistically far away.
  4. Open posts are checked again every 12 hours (catches extensions / corrigendum).
  5. The owner can set the right dates in the Dashboard (settings "dateFix") – that always wins (dv = 2).

The website shows "⛔ Closed" only when dv ≥ 1. A post with an unconfirmed date shows
"⚠️ Date not confirmed – check the official notice" instead.
"""
import html
import json
import os
import re
import urllib.request
import net_guard  # noqa – hard time limit for downloads
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_NAME = "date_cache.json"
DETAIL_KEYS = ("Walk-in / Interview Date", "Application Start", "Last Date", "Fee Last Date", "Exam Date", "Hard Copy Last Date", "Online Application Last Date",
               "Last Date for Remote / NE Areas (incl. Assam)", "Last Date with Late Fee")
DATE_CATS = ("govt", "private", "admission", "scholarship", "entrance")
MAX_FETCH = 400            # pages opened per run (the rest in the next run, newest posts first)
RECHECK_H = 12             # open posts: read the page again after 12 hours
MAX_AHEAD_D = 200          # a last date more than 200 days after the post date is suspicious
UA = "Mozilla/5.0 (compatible; JobNewsDateCheck/1.0)"

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
D_TEXT1 = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-/.,]*" + MON + r"[\s\-/.,']*(\d{4}|\d{2})\b", re.I)    # 10 December 2026
D_TEXT2 = re.compile(r"\b" + MON + r"[\s.]*(\d{1,2})(?:st|nd|rd|th)?[\s,]+(\d{4})\b", re.I)                   # December 10, 2026
D_NUM = re.compile(r"\b(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{4}|\d{2})\b")                                       # 10-12-2026 (Indian order)
D_ISO = re.compile(r"\b(20\d\d)-(\d{2})-(\d{2})\b")
NOT_YET = re.compile(r"notify soon|to be (?:announced|notified)|will be (?:announced|notified|updated)|available soon|\bsoon\b|\btba\b|\bna\b", re.I)

# labels (checked in this order – the first that matches the line wins)
L_IGNORE = re.compile(r"correction|edit\s*window|modification|refund|admit\s*card|hall\s*ticket|result|answer\s*key|counsell?ing|document\s*verification|joining|"
                      r"age\s*(?:limit|as\s*on)|cut[- ]?off|calculated|born|birth|eligib|representation|objection|claims?\b|print(?:ing|out)?\b|"
                      r"internship\s*(?:start|begin)|start\s*(?:of|for)\s*(?:the\s*)?(?:internship|training|course|classes|session|semester)|"
                      r"(?:training|course|classes|session|semester)\s*(?:start|begin|commence)|extension\s*notice|notice\s*\(|click\s*here", re.I)
L_WALKIN = re.compile(r"walk[\s-]*in|interview\s*(?:date|on|schedule)|date\s*(?:of|for)\s*(?:the\s*)?interview|reporting\s*(?:date|time)", re.I)
L_FEE = re.compile(r"(?:last|closing|end)\s*date\s*(?:for|of|to)?\s*(?:the\s*)?(?:online\s*|offline\s*)?(?:fee|fees|payment|pay)\b|fee\s*payment\s*(?:last|closing|end)?\s*date|"
                   r"(?:fee|payment)\s*(?:last|closing)\s*date", re.I)
L_HARD = re.compile(r"hard\s*copy|physical\s*copy|offline\s*(?:submission|form)|receipt\s*of\s*(?:hard|physical)|by\s*post|speed\s*post|registered\s*post|"
                    r"so\s*as\s*to\s*reach|send(?:ing)?\s*(?:the\s*|it\s*|your\s*)?(?:application|form|by)", re.I)
L_LAST = re.compile(r"(?:last|closing|end|final)\s*(?:date|day)\b|\bdeadline\b|apply\s*(?:online\s*)?(?:till|until|before|by)\b|"
                    r"(?:registration|application)s?\s*(?:will\s*)?(?:close|end)s?\b|on\s*or\s*before|walk[- ]?in\s*(?:interview\s*)?date|date\s*of\s*walk[- ]?in", re.I)
L_START = re.compile(r"(?:start(?:ing)?|commencement|opening|begin(?:ning|s)?|open(?:s|ing)?)\s*(?:date|day|from|on)\b|"
                     r"date\s*of\s*(?:start|commencement|opening)|(?:application|registration|apply\s*online|online\s*apply|online\s*application|online\s*registration)\s*"
                     r"(?:process\s*)?(?:will\s*)?(?:start(?:s|ed)?|begin(?:s)?|open(?:s|ed)?|starting|commence(?:s|d)?)\b|apply\s*start|application\s*begin", re.I)
L_NOTIF = re.compile(r"(?:notification|advertisement|advt\.?|notice|short\s*notice)\s*(?:release|issue|published|publication)?\s*(?:date|dated|on)\b|"
                     r"date\s*of\s*(?:notification|advertisement|advt|notice|issue|publication)|notification\s*released\s*on", re.I)
L_EXAM = re.compile(r"(?:exam|examination|written\s*test|cbt|test)\s*(?:date|on)\b|date\s*of\s*(?:exam|examination|written\s*test|test|cbt)", re.I)
L_EXTEND = re.compile(r"extend|revised|re-?open|corrigendum|new\s*last\s*date", re.I)

TITLE_LAST = re.compile(r"last\s*date[:\s\-–]*(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{4})", re.I)
TITLE_LAST_TXT = re.compile(r"last\s*date[:\s\-–]*(\d{1,2}(?:st|nd|rd|th)?\s*" + MON + r"[\s,]*\d{4})", re.I)
# posts that are NOT application forms (lists, results, admit cards …): no last date is shown for them
NON_APPLY = [
    (re.compile(r"eligible\s*(?:&\s*rejection\s*)?(?:candidates?\s*)?list|merit\s*list|selection\s*list|select\s*list|shortlist|short\s*list|rejection\s*list|"
                r"final\s*list|provisional\s*list|waiting\s*list|result|score\s*card|marks\s*(?:list|out)|cut[\s-]*off\s*marks|rank\s*list|"
                r"\bcv\s*list|document\s*verification\s*list|dv\s*list|interview\s*list|qualified\s*candidates", re.I), "result"),
    (re.compile(r"admit\s*card|hall\s*ticket|call\s*letter|city\s*(?:intimation|slip)|exam\s*city", re.I), "admit"),
    (re.compile(r"answer\s*key|question\s*paper", re.I), "qpaper"),
    (re.compile(r"exam\s*date|exam\s*schedule|time\s*table|date\s*sheet|interview\s*schedule", re.I), "examdate"),
]
NOT_NON_APPLY = re.compile(r"apply\s*online|apply\s*offline|recruitment\s*20\d\d\s*[-–:]\s*(?:apply|walk)|walk[\s-]*in|notification\s*out", re.I)


def non_apply_kind(title):
    if NOT_NON_APPLY.search(title or ""):
        return None
    for rx, cat in NON_APPLY:
        if rx.search(title or ""):
            return cat
    return None


OTHER_POST = re.compile(r"(?:recruitment|admit card|result|answer key|notification)\s*20\d\d", re.I)


# ----------------------------------------------------------------------------- dates
def _mk(y, m, d):
    try:
        y = int(y)
        if y < 100:
            y += 2000
        if not 2015 <= y <= 2040:
            return None
        return date(y, int(m), int(d))
    except (ValueError, TypeError):
        return None


def dates_in(s):
    """All real dates in a piece of text, in the order they appear."""
    found = []
    for rx, kind in ((D_ISO, "iso"), (D_TEXT1, "t1"), (D_TEXT2, "t2"), (D_NUM, "num")):
        for m in rx.finditer(s):
            if any(a <= m.start() < b for a, b, _ in found):
                continue
            g = m.groups()
            if kind == "iso":
                dt = _mk(g[0], g[1], g[2])
            elif kind == "t1":
                dt = _mk(g[2], MONTHS[g[1][:3].lower()], g[0])
            elif kind == "t2":
                dt = _mk(g[2], MONTHS[g[0][:3].lower()], g[1])
            else:
                dt = _mk(g[2], g[1], g[0])            # India: day-month-year
            if dt:
                found.append((m.start(), m.end(), dt))
    found.sort()
    return [d for _, _, d in found]


def title_last(title):
    m = TITLE_LAST.search(title or "")
    if m:
        return _mk(m.group(3), m.group(2), m.group(1))
    m = TITLE_LAST_TXT.search(title or "")
    if m:
        d = dates_in(m.group(1))
        return d[0] if d else None
    # "… the last date for receipt of application is extended till 20.11.2026 …"
    m = L_LAST.search(title or "")
    if m and not L_IGNORE.search((title or "")[max(0, m.start() - 40): m.end() + 40]):
        rest = title[m.end(): m.end() + 140]
        d = dates_in(rest)
        if d:
            return max(d) if L_EXTEND.search(title) else d[0]
    return None


# ----------------------------------------------------------------------------- page reading
def _main_part(page):
    """Only the main article of the page – side lists / related posts carry OTHER jobs' dates."""
    page = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|aside|header|form)\b.*?</\1>", " ", page)
    cands = re.findall(r"(?is)<article\b.*?</article>", page)
    for cls in ("entry-content", "post-body", "post-content", "article-content", "td-post-content", "single-content", "story-content"):
        m = re.search(r'(?is)<div[^>]+class="[^"]*\b' + cls + r'\b[^"]*"[^>]*>', page)
        if m:
            cands.append(page[m.start(): m.start() + 200000])
    best = max(cands, key=lambda c: len(re.findall(r"(?i)date", c)), default="") if cands else ""
    if len(re.findall(r"(?i)last\s*date|closing\s*date|start", best)) == 0:
        best = page
    # cut at "related posts" style blocks
    best = re.split(r'(?is)<div[^>]+class="[^"]*\b(?:related|sidebar|widget|you-may|recommended|more-posts|post-navigation)\b', best)[0]
    return best


def page_lines(page):
    h = _main_part(page)
    h = re.sub(r"(?i)</(td|th)>", " | ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(tr|li|p|div|h\d|dt|dd|table|ul|ol|section)>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    out = []
    for line in t.split("\n"):
        line = re.sub(r"[ \t\xa0\u200b]+", " ", line).strip(" |")
        if line:
            out.append(line)
    return out


L_LATE = re.compile(r"late[\s-]*fee|with\s*late|late\s*(?:payment|submission)|penalty|fine\b", re.I)
L_REMOTE = re.compile(r"remote|far[\s-]*flung|hilly|difficult\s*areas?|north[\s-]*east|\bne\s*states|assam,|meghalaya|andaman|lakshadweep|ladakh|abroad|overseas|j\s*&\s*k", re.I)
L_REG = re.compile(r"registration|re-?registration|otr\b|one\s*time\s*registration", re.I)
L_APP = re.compile(r"application|apply|submission|form", re.I)
L_FEEWORD = re.compile(r"\bfees?\b|payment|\bpay\b|challan", re.I)
L_APP_AND_FEE = re.compile(r"application\s*(?:form\s*)?(?:and|&|/|with)\s*(?:making\s*)?(?:fee|payment)|apply\s*(?:online\s*)?(?:and|&)\s*pay", re.I)


def _label_text(line):
    """The words before the first date of the line (that is where the label is)."""
    m = None
    for rx in (D_ISO, D_TEXT1, D_TEXT2, D_NUM):
        x = rx.search(line)
        if x and (m is None or x.start() < m.start()):
            m = x
    return (line[: m.start()] if m else line)[:140]


def _label_of(line):
    head = _label_text(line)
    if L_IGNORE.search(head):
        return None
    if L_WALKIN.search(head):
        return "walkin"
    is_last = L_LAST.search(head)
    if is_last:
        if L_FEEWORD.search(head) and not L_APP_AND_FEE.search(head) and not L_LATE.search(head):
            return "fee"
        if L_LATE.search(head):
            return "late"
        if L_REMOTE.search(head):
            return "remote"
        if L_HARD.search(head):
            return "hard"
        if L_REG.search(head) and not re.search(r"application\s*(?:submission|form)|submission\s*of\s*(?:the\s*)?(?:online\s*)?application|apply\s*online", head, re.I):
            return "reg"
        return "last"
    if L_FEE.search(head):
        return "fee"
    if L_START.search(head) and (L_APP.search(head) or L_REG.search(head) or len(head.strip(" |:-")) <= 26):
        return "start"
    if L_NOTIF.search(head):
        return "notif"
    if L_EXAM.search(head):
        return "exam"
    return None


def read_dates(page, title=""):
    """{"start","last","reg","late","remote","fee","hard","notif","exam": [ISO dates], "extended": bool}"""
    lines = page_lines(page)
    keys = ("start", "last", "reg", "late", "remote", "fee", "hard", "notif", "exam", "walkin")
    res = {k: [] for k in keys}
    votes = {}
    extended = False
    t0 = re.sub(r"\W+", " ", title or "").strip().lower()
    for i, line in enumerate(lines):
        if len(line) > 400:
            continue
        if t0 and re.sub(r"\W+", " ", line).strip().lower().startswith(t0[:60]):
            continue                                            # the post title itself (title is checked separately)
        lab = _label_of(line)
        if not lab:
            continue
        head = _label_text(line)
        if OTHER_POST.search(head) or " · " in line:
            continue                                            # a line that lists ANOTHER post
        seg = line[len(head):]
        ds = dates_in(seg)
        if not ds and i + 1 < len(lines) and len(lines[i + 1]) < 120 and not _label_of(lines[i + 1]):
            nxt = lines[i + 1]                                  # label and value in two cells / lines
            if NOT_YET.search(nxt) and not dates_in(nxt):
                continue
            ds = dates_in(nxt)
        if not ds:
            continue
        ext = bool(L_EXTEND.search(line))
        extended = extended or (ext and lab in ("last", "reg", "hard", "remote"))
        if lab == "walkin":
            pass                                                # several walk-in days (one per post) – keep all
        elif lab != "start" and len(ds) > 1 and ext:
            ds = [max(ds)]                                      # "30 Nov 2026 (extended to 10 Dec 2026)"
        elif lab == "start" and len(ds) > 1:
            ds = [min(ds)]
        else:
            ds = ds[:1]
        for d in ds:
            iso = d.isoformat()
            if iso not in res[lab]:
                res[lab].append(iso)
            votes.setdefault(lab, {})[iso] = votes.get(lab, {}).get(iso, 0) + 1
    res["extended"] = extended
    res["votes"] = votes
    return res


# ----------------------------------------------------------------------------- cache + fetching
def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _fetch(url, timeout=14):
    """normal read; Indian official site that blocks foreign computers → India proxy / India helper"""
    import india_route
    route, v = india_route.fetch(url, lambda: _fetch_direct(url, timeout), timeout, max_age_h=72)
    if route == "direct":
        return v
    b, ct, _ = v
    return "" if "application/pdf" in ct else b[:1_500_000].decode("utf-8", "ignore")


def _fetch_direct(url, timeout=14):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if "pdf" in (r.headers.get("Content-Type") or "").lower():
            return ""
        return net_guard.read_capped(r, 1_500_000, timeout).decode("utf-8", "ignore")


def _can_read(link):
    return link.startswith(("http://", "https://")) and "news.google." not in link and not link.lower().endswith(".pdf")


# ----------------------------------------------------------------------------- decision
def _iso(d):
    return d.isoformat() if isinstance(d, date) else d


def decide(j, found, today):
    """Return (start, last, dv, reason, extended, extra_details)."""
    posted = j.get("posted") or today
    t_last = title_last(j.get("title", ""))
    t_last = t_last.isoformat() if t_last else None
    feed_last = j.get("_feedLast") or (j.get("lastDate") if j.get("lastDate") not in (None, "", "—") else None)
    found = found or {}
    p_last = list(found.get("last") or [])
    p_reg = list(found.get("reg") or [])
    ext = bool(found.get("extended"))
    app_last = None
    if p_reg:
        # new candidates must register first → the registration deadline is the date that matters for them
        if p_last and min(p_reg) < max(p_last):
            app_last = max(p_last)
        p_last = sorted(set(p_reg)) if len(set(p_reg)) == 1 or not ext else [max(p_reg)]
    p_hard = list(found.get("hard") or [])
    p_start = list(found.get("start") or [])
    p_notif = list(found.get("notif") or [])
    ext = bool(found.get("extended"))
    reason = ""
    dv = 0
    last = None

    p_walk = sorted(set(found.get("walkin") or []))
    votes = (found.get("votes") or {}).get("last", {})
    alt = []
    if p_last:
        if len(set(p_last)) == 1:
            last, dv = p_last[0], 1
        elif ext:
            last, dv = max(p_last), 1                             # extended → newest date
        elif t_last and t_last in p_last and votes.get(t_last, 0) >= 2:
            last, dv = t_last, 1                                  # title + page text agree; other date was a side note
        elif p_walk and set(p_last) <= set(p_walk) | {max(p_walk)}:
            last, dv = max(p_last), 1                             # the different dates are only walk-in days
        else:
            # different last dates and no "extended" → NOT confirmed; the EARLIER date is shown (safer for candidates)
            alt = sorted(set(p_last))
            last, dv = alt[0], 0
            reason = "different last dates on the notice page: " + " / ".join(_nice(x) for x in alt)
        if t_last and t_last != last and dv:
            if last > t_last and ext:
                pass                                              # title still shows the old date, page shows the extension
            else:
                alt = sorted({t_last, last})
                dv = 0
                reason = f"title says {_nice(t_last)} but the notice page says {_nice(last)}"
                last = alt[0]
    elif t_last:
        last, dv = t_last, 1                                      # "… | Last Date 03-12-2026" in the title
    elif p_hard:
        last, dv = max(p_hard), 1                                 # offline form: last date to send the form
    elif p_walk:
        last, dv = max(p_walk), 1                                 # walk-in only: the last walk-in day
    elif feed_last:
        last, dv = feed_last, 0
        reason = "last date read only from a short summary – not confirmed"
    start = min(p_start) if p_start else None

    # ---- logic rules ----
    if last:
        try:
            pd = date.fromisoformat(posted)
            ld = date.fromisoformat(last)
        except ValueError:
            pd = ld = None
        if start and start > last:
            dv, reason = 0, f"start date {_nice(start)} is after the last date {_nice(last)}"
            start = None
        notif = min(p_notif) if p_notif else None
        if notif and notif > last:
            dv, reason = 0, f"notification date {_nice(notif)} is after the last date {_nice(last)}"
        if pd and ld:
            strong = sum((found.get("votes") or {}).get("last", {}).values()) >= 2 or ext or t_last == last
            if ld < pd - timedelta(days=3) and not (dv and strong):
                dv, reason = 0, f"last date {_nice(last)} is before the post appeared ({_nice(posted)})"
            elif (ld - pd).days > MAX_AHEAD_D:
                dv, reason = 0, f"last date {_nice(last)} is more than {MAX_AHEAD_D} days away – probably wrongly read"
    extra = {}
    if alt:
        extra["_alt"] = alt
    if p_walk and (len(p_walk) > 1 or p_walk[0] != last):
        extra["Walk-in / Interview Date"] = ", ".join(_nice(x) for x in p_walk[:6])
    if app_last and app_last != last:
        extra["Online Application Last Date"] = app_last
        extra["_reg"] = 1
    if found.get("remote"):
        extra["Last Date for Remote / NE Areas (incl. Assam)"] = max(found["remote"])
    if found.get("late"):
        extra["Last Date with Late Fee"] = max(found["late"])
    if found.get("fee"):
        extra["Fee Last Date"] = max(found["fee"]) if ext else found["fee"][0]
    if found.get("exam"):
        extra["Exam Date"] = found["exam"][0]
    if p_hard and last and p_hard[0] != last:
        extra["Hard Copy Last Date"] = max(p_hard)
    return start, last, dv, reason, ext, extra


def _nice(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return iso


# ----------------------------------------------------------------------------- main
def run(auto_jobs, manual_jobs, here, settings, log=print):
    """Checks the dates of all posts, in place. Returns a report for quality.json."""
    now = datetime.now(IST)
    today = now.date().isoformat()
    path = os.path.join(here, CACHE_NAME)
    cache = _load(path)
    fixes = settings.get("dateFix") if isinstance(settings.get("dateFix"), dict) else {}
    issues, changed = [], []

    todo = [j for j in auto_jobs if j.get("category") in DATE_CATS]
    need = []
    for j in todo:
        link = str(j.get("applyLink") or "")
        if not _can_read(link):
            continue
        e = cache.get(link)
        if e:
            try:
                age_h = (now - datetime.fromisoformat(e["ts"])).total_seconds() / 3600
            except Exception:
                age_h = 1e9
            last = (e.get("d") or {}).get("last") or []
            closed_long = last and max(last) < (now.date() - timedelta(days=3)).isoformat()
            if age_h < RECHECK_H or (closed_long and age_h < 24 * 7) or (e.get("err") and age_h < 6):
                continue
        need.append(j)
    need.sort(key=lambda j: str(j.get("applyLink")) in cache)   # never-read pages first
    need = need[:MAX_FETCH]

    def work(j):
        link = j["applyLink"]
        try:
            page = _fetch(link)
            return link, {"ts": now.isoformat(timespec="seconds"), "d": read_dates(page, j.get("title", "")) if page else {}}
        except Exception as ex:
            return link, {"ts": now.isoformat(timespec="seconds"), "d": (cache.get(link) or {}).get("d", {}), "err": str(ex)[:80]}

    if need:
        with ThreadPoolExecutor(8) as ex:
            for link, e in ex.map(work, need):
                cache[link] = e

    for j in list(todo):
        kind = non_apply_kind(j.get("title", "")) if j.get("category") in ("govt", "private") else None
        if kind:
            # a list / result / admit card is not an application form → no last date, right section
            j["category"] = kind
            j["lastDate"] = "—"
            j["dv"] = 1
            for k in ("startDate", "dchk", "dalt", "dext"):
                j.pop(k, None)
            if isinstance(j.get("details"), dict):
                for k in DETAIL_KEYS:
                    j["details"].pop(k, None)
            todo.remove(j)
            changed.append({"id": j.get("id"), "title": j.get("title", "")[:120], "why": f"not an application form → moved to “{kind}”, no last date shown"})
            continue
    for j in todo:
        found = (cache.get(str(j.get("applyLink") or "")) or {}).get("d") or {}
        old_last = j.get("lastDate")
        start, last, dv, reason, ext, extra = decide(j, found, today)
        tl = j.get("tableLast")            # last date written in the official website's own job table
        if tl and re.match(r"^\d{4}-\d\d-\d\d$", str(tl)) and (not last or last == tl or not dv):
            last, dv, reason = tl, 1, ""
            j["doff"] = 1
        j["lastDate"] = last or "—"
        j["dv"] = dv
        if start:
            j["startDate"] = start
        else:
            j.pop("startDate", None)
        if reason:
            j["dchk"] = reason
        else:
            j.pop("dchk", None)
        if ext and dv:
            j["dext"] = 1
        else:
            j.pop("dext", None)
        if not isinstance(j.get("details"), dict):
            j["details"] = {}
        d = j["details"]
        if True:
            for k in DETAIL_KEYS:
                d.pop(k, None)
            if start:
                d["Application Start"] = _nice(start)
            if last:
                d["Last Date"] = _nice(last) + (" (extended)" if ext and dv else "") + (" (registration)" if extra.get("_reg") else "")
            for k, v in extra.items():
                if not k.startswith("_"):
                    d[k] = _nice(v) if re.match(r"^\d{4}-\d\d-\d\d$", str(v)) else v
        if extra.get("_reg"):
            j["dreg"] = 1
        else:
            j.pop("dreg", None)
        if extra.get("_alt"):
            j["dalt"] = extra["_alt"]
        else:
            j.pop("dalt", None)
        if old_last not in (None, "", "—") and last and old_last != last:
            changed.append({"id": j.get("id"), "title": j.get("title", "")[:120], "why": f"last date {_nice(old_last)} → {_nice(last)} (read from the full notice)"})

    # second opinion: the official notice (PDF too) + other job websites (cross_check.py)
    xrep = {}
    try:
        import cross_check
        xrep = cross_check.run(todo, here, log)
        changed += xrep.get("changed", [])
    except Exception as ex:
        log("  ! cross check failed:", ex)
    for j in todo:
        wit = j.pop("dxw", "")                                  # names of other websites – owner only, never on the site
        if j.get("dchk") or j.get("dschk"):
            issues.append({"id": j.get("id"), "title": j.get("title", "")[:140],
                           "why": " · ".join(x for x in (j.get("dchk"), j.get("dschk")) if x), "link": j.get("off") or "",
                           "page": j.get("applyLink") or "", "last": j.get("lastDate") if j.get("lastDate") != "—" else "",
                           "start": j.get("startDate") or "", "alt": j.get("dalt") or [] if j.get("dchk") else [],
                           "salt": j.get("dsalt") or [], "wit": wit})

    # owner's own posts: only logic checks (his file is never changed)
    for j in manual_jobs:
        if j.get("category") not in DATE_CATS:
            continue
        ld, sd = j.get("lastDate") or "—", j.get("startDate") or ""
        j["dv"] = 2
        if sd and ld != "—" and sd > ld:
            issues.append({"id": j.get("id"), "title": j.get("title", "")[:140], "why": f"YOUR post: start date {sd} is after the last date {ld}", "own": 1})

    # owner corrections from the Dashboard always win
    for j in auto_jobs + manual_jobs:
        fx = fixes.get(str(j.get("id")))
        if not isinstance(fx, dict):
            continue
        if re.match(r"^\d{4}-\d\d-\d\d$", str(fx.get("last") or "")):
            j["lastDate"] = fx["last"]
        if re.match(r"^\d{4}-\d\d-\d\d$", str(fx.get("start") or "")):
            j["startDate"] = fx["start"]
        elif fx.get("start") == "":
            j.pop("startDate", None)
        j["dv"] = 2
        for k in ("dchk", "dalt", "dm", "doff", "dschk", "dsalt", "dsoff", "dsm"):
            j.pop(k, None)
        d = j.get("details")
        if isinstance(d, dict):
            if j.get("lastDate") not in (None, "", "—"):
                d["Last Date"] = _nice(j["lastDate"])
            if j.get("startDate"):
                d["Application Start"] = _nice(j["startDate"])
        issues = [x for x in issues if str(x.get("id")) != str(j.get("id"))]

    # keep the cache small: only links still in use, or read in the last 30 days
    used = {str(j.get("applyLink")) for j in auto_jobs}
    limit = (now - timedelta(days=30)).isoformat()
    cache = {k: v for k, v in cache.items() if k in used or v.get("ts", "") > limit}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    except OSError:
        pass

    n_ok = sum(1 for j in todo if j.get("dv") and j.get("lastDate") not in (None, "", "—"))
    n_none = sum(1 for j in todo if j.get("lastDate") in (None, "", "—"))
    log(f"Date check: {len(todo)} posts · {n_ok} last dates confirmed · {len(issues)} not confirmed · "
        f"{n_none} without date · {len(changed)} corrected · {len(need)} notice pages read")
    return {"dateChecked": len(todo), "dateOk": n_ok, "dateIssues": issues[:300], "dateFixed": changed[:200],
            "dateNone": n_none, "dateAt": now.isoformat(timespec="seconds"),
            "dateCross": xrep.get("dateCross", 0), "dateOfficial": xrep.get("dateOfficial", 0), "dateMatched": xrep.get("dateMatched", 0),
            "startOfficial": xrep.get("startOfficial", 0), "startMatched": xrep.get("startMatched", 0), "startBad": xrep.get("startBad", 0),
            "deep": {k: xrep.get(k) for k in ("deepDue", "deepDone", "deepBehind", "deepOpen")},
            "google": {k: xrep.get(k) for k in ("gDone", "gFound", "gFresh", "gOpen", "gStop")}}
