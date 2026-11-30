#!/usr/bin/env python3
"""
Accuracy guard – runs by itself with every job update (every 30 minutes).

Goal: no wrong or misleading detail reaches a visitor.

For every post on the website it:
  1. FIXES small mistakes by itself
       • spelling mistakes in titles / organisation names (Recruitement → Recruitment …)
       • broken characters (â€™, &amp; …), extra spaces, " : ", cut-off brackets
       • very long organisation names cut in the middle
       • "Last Date" that does not match the date written in the title
       • number of posts that does not match the number written in the title
       • a date shown on a Result / Admit Card post that is older than the post itself
       • a "posted" date in the future
  2. HIDES posts that would mislead people
       • apply-type post whose last date passed more than 7 days ago
       • notice whose title is about an old year (2024 or older)
       • the same news twice (near-identical titles)
       • a link that is missing, or dead (404 / site gone) on two checks in a row
  3. WARNS the owner (Dashboard → ✅ Accuracy check, and the health e-mail)
       • any problem found in the owner's OWN posts (never changed in manual_jobs.json)
       • broken official links in the scheme cards / exam tracker on the home page

The owner always has the final say: a post marked "✅ Genuine" / "Bring back" in the
Dashboard (allowedJobs) is never hidden by this guard.
Results are saved in quality.json; dead-link memory in link_cache.json.
"""
import html
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
APPLY_CATS = {"govt", "private", "admission", "scholarship", "entrance"}   # posts with a real "last date to apply"
CLOSED_GRACE_DAYS = 2          # owner: old posts must go – a closed post stays only 2 days with a "⛔ Closed" label
CLOSED_GRACE_UNSURE = 7        # last date not confirmed: 7 days (a wrong early date must not remove a still-open job)
# owner: "old posts must go away by themselves" – how many days a post without a last date stays on the website
CAT_NAME = {"admit": "admit card", "result": "result", "examdate": "exam date", "qpaper": "answer key / paper", "notify": "notice",
            "competitive": "GK / preparation", "syllabus": "syllabus", "scheme_news": "scheme news", "scheme": "scheme"}
SHOW_DAYS = {"admit": 30, "result": 45, "examdate": 45, "qpaper": 30, "notify": 45,
             "syllabus": 120, "scheme_news": 45, "scheme": 150}
LINK_RECHECK_HOURS = 12
LINKS_PER_RUN = 150
LINK_TIME_BUDGET = 70          # seconds for the whole link check
SITE_LINK_RECHECK_HOURS = 24

# ---------------------------------------------------------------- spelling
TYPOS = {
    "recruitement": "recruitment", "recuitment": "recruitment", "recrutment": "recruitment",
    "recruitmnet": "recruitment", "recruitmet": "recruitment", "recriutment": "recruitment",
    "notifcation": "notification", "notificaton": "notification", "notication": "notification",
    "notificaiton": "notification", "notifiaction": "notification",
    "vacency": "vacancy", "vacancey": "vacancy", "vaccancy": "vacancy", "vacencies": "vacancies",
    "vacanices": "vacancies", "vaccancies": "vacancies",
    "applicaton": "application", "aplication": "application", "appliction": "application",
    "eligiblity": "eligibility", "eligibilty": "eligibility", "eligibity": "eligibility",
    "exmination": "examination", "examinaton": "examination", "examiantion": "examination",
    "admitcard": "admit card", "hallticket": "hall ticket", "hall tiket": "hall ticket",
    "reslut": "result", "resutl": "result", "rsult": "result", "reults": "results",
    "syllbus": "syllabus", "sylabus": "syllabus", "syllabous": "syllabus", "syallabus": "syllabus",
    "scholorship": "scholarship", "scholarshp": "scholarship", "scolarship": "scholarship",
    "schlorship": "scholarship", "scholership": "scholarship",
    "admision": "admission", "admisson": "admission", "addmission": "admission",
    "goverment": "government", "govermment": "government", "governmnet": "government",
    "universty": "university", "univercity": "university", "unversity": "university",
    "instiute": "institute", "institue": "institute", "intitute": "institute",
    "departmant": "department", "deparment": "department", "depatment": "department",
    "assistent": "assistant", "asistant": "assistant", "assitant": "assistant",
    "enginner": "engineer", "enginer": "engineer", "engeneer": "engineer",
    "constible": "constable", "constabel": "constable", "consatble": "constable",
    "offcer": "officer", "officier": "officer", "oficer": "officer",
    "onlne": "online", "onine": "online", "onlie": "online",
    "intervew": "interview", "interveiw": "interview", "inteview": "interview",
    "qualificaton": "qualification", "qualifcation": "qualification",
    "canditate": "candidate", "candiate": "candidate", "candidtae": "candidate", "candidats": "candidates",
    "schedual": "schedule", "shedule": "schedule", "scheduel": "schedule",
    "anouncement": "announcement", "annoucement": "announcement",
    "registraton": "registration", "registeration": "registration", "regestration": "registration",
    "managment": "management", "mangement": "management",
    "counciling": "counselling", "councelling": "counselling",
    "answar": "answer", "ansewr": "answer", "questin": "question", "qustion": "question",
    "prelimanary": "preliminary", "prelimnary": "preliminary", "priliminary": "preliminary",
    "techer": "teacher", "teahcer": "teacher", "proffesor": "professor", "profesor": "professor",
    "nursing officer": "nursing officer", "clerck": "clerk", "steno grapher": "stenographer",
    "stenograhper": "stenographer", "techinical": "technical", "techincal": "technical",
    "guwahti": "guwahati", "guwhati": "guwahati", "gauwahati": "guwahati",
    "dibrugrah": "dibrugarh", "jorhaat": "jorhat", "silchr": "silchar", "tezpure": "tezpur",
    "recieved": "received", "recived": "received", "realeased": "released", "relesed": "released",
    "declaired": "declared", "decleared": "declared", "availble": "available", "avilable": "available",
    "postion": "position", "posiiton": "position", "advertisment": "advertisement", "advertisemnt": "advertisement",
}
_TYPO_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, TYPOS), key=len, reverse=True)) + r")\b", re.I)


def _keep_case(src, rep):
    if src.isupper() and len(src) > 1:
        return rep.upper()
    if src[:1].isupper():
        return " ".join(w[:1].upper() + w[1:] for w in rep.split(" "))
    return rep


def fix_spelling(text, found):
    def sub(m):
        rep = TYPOS[m.group(0).lower()]
        if rep == m.group(0).lower():
            return m.group(0)
        out = _keep_case(m.group(0), rep)
        found.append(f"spelling: “{m.group(0)}” → “{out}”")
        return out
    return _TYPO_RE.sub(sub, text)


# ---------------------------------------------------------------- text tidy
_MOJI = re.compile(r"â€|Ã.|Â")


def fix_text(text, found_out, what="title"):
    found = []
    t0 = text = str(text or "")
    for _ in range(3):                                   # &amp;amp; → &
        u = html.unescape(text)
        if u == text:
            break
        text = u
    if _MOJI.search(text):                                # UTF-8 read as Windows-1252
        try:
            text = text.encode("cp1252").decode("utf-8")
        except Exception:
            text = text.replace("â€™", "’").replace("â€“", "–").replace("â€œ", "“").replace("â€", "”").replace("Â", "")
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff\x00-\x08\x0b-\x1f]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.:;!?)])", r"\1", text)        # "2026 : Apply" → "2026: Apply"
    text = re.sub(r"([(])\s+", r"\1", text)
    text = re.sub(r"\b([A-Za-z]{3,})\s+\1\b", r"\1", text, flags=re.I)   # "the the" → "the"
    text = re.sub(r"[\s\-–|:,]+$", "", text)
    text = re.sub(r"^[\s\-–|:,.]+", "", text)
    if text.count("(") > text.count(")"):                  # cut-off bracket
        i = text.rfind("(")
        text = (text + ")") if len(text) - i < 45 else text[:i].rstrip(" ,-")
    letters = re.sub(r"[^A-Za-z]", "", text)
    if len(letters) > 25 and sum(c.isupper() for c in letters) / len(letters) > 0.85:   # SHOUTING TITLE
        text = re.sub(r"\b([A-Z])([A-Z]{4,})\b", lambda m: m.group(1) + m.group(2).lower(), text)
        text = re.sub(r"(?<=\s)(FOR|OF|AND|THE|IN|TO|AT|ON|BY|WITH)(?=\s)", lambda m: m.group(1).lower(), text)
        found.append(f"{what}: ALL CAPITALS made readable")
    text = fix_spelling(text, found)
    if text != t0 and not found:
        found.append(f"{what}: tidied (spaces / symbols)")
    found_out.extend(found)
    return text


EXAM_BODY = [(r"\b(jee main|neet ug|neet\b|cuet|ugc net|csir net|ncet)", "National Testing Agency (NTA)"),
             (r"\bctet\b", "CBSE (CTET)"), (r"\bgate\b", "GATE Organising Institute"), (r"\bclat\b", "Consortium of NLUs (CLAT)")]


def fix_org(org, found, title=""):
    f = []
    org = str(org or "")
    was_long = len(org) >= 100
    if org.count("(") > org.count(")"):                    # name cut off inside a bracket → drop the broken part
        org = org[:org.rfind("(")].rstrip(" ,-:")
        f.append("organisation: cut-off name repaired")
    org = fix_text(org, f, "organisation")
    m = re.match(r"^(?:[A-Za-z ]{0,30}?(?:Recruitment|Career|Jobs?|Govt Job)\s+20\d\d\s*:\s*)(.+)$", org)
    if m:                                                  # "Assam Career 2026: CPP IPR Sonapur" → "CPP IPR Sonapur"
        org = m.group(1)
        m2 = re.search(r"\b(?:in|at)\s+([A-Z][\w&.\- ]{1,60})$", org) if re.match(r"apply\b", org, re.I) else None
        if m2:
            org = m2.group(1)
        f.append("organisation: heading text removed from the name")
    if re.search(r"application form|apply online|notification|exam date|eligibility", org, re.I):
        for pat, body in EXAM_BODY:
            if re.search(pat, (title or org), re.I):
                org = body
                f.append("organisation: exam body name used")
                break
    if len(org) > 100 or (was_long and ", " in org):        # long name → main name + short name
        first = org.split(", ")[0]
        tail = re.search(r"\(([^()]{2,40})\)$", org)
        if len(first) >= 12:
            if tail and "(" not in first:
                first = f"{first} ({tail.group(1)})"
            elif "(" not in first:
                m = re.search(r"\(([A-Z][A-Za-z.&\- ]{1,15})\)", org)
                if m:
                    first = f"{first} ({m.group(1)})"
            f.append("organisation: very long name shortened")
            org = first
    found.extend(f)
    return org.strip(" ,-:")


# ---------------------------------------------------------------- facts
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TITLE_LAST = re.compile(r"last\s*date\s*[:\-–]?\s*(\d{1,2})[-./](\d{1,2})[-./](\d{4})", re.I)
_TITLE_POSTS = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{1,6})\s*(?:\+\s*)?(?:posts?|vacanc(?:y|ies)|seats?)\b", re.I)


def _valid(iso):
    try:
        datetime.strptime(iso, "%Y-%m-%d")
        return True
    except Exception:
        return False


def nice(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return iso


# job-website names that some posts put in front of the title ("Assam Career 2026: …", "Assam Jobs 2026: …").
# Owner's rule: never show where a post came from → the name is taken out of the title.
_SRC_PREFIX = re.compile(r"^\s*(?:assam\s*career|assam\s*jobs?(?:\s*(?:alert|zone|news|portal))?|job\s*assam|daily\s*assam\s*jobs?|"
                         r"free\s*job\s*alert|sarkari\s*(?:result|exam|naukri|job)s?|rojgar\s*result|quick\s*sarkari)"
                         r"\s*(?:\(?\s*(20\d\d)\s*\)?)?\s*[:|\-\u2013\u2014]\s*", re.I)


def clean_source_title(t):
    m = _SRC_PREFIX.match(t or "")
    if not m:
        return t
    yr, rest = m.group(1), t[m.end():].strip()
    if len(rest) < 12:
        return t
    a = re.match(r"(?i)^(apply(?:\s+online|\s+offline)?\s+for\s+.+?)\s+(?:in|at)\s+(.{4,80})$", rest)
    if a and not re.search(r"(?i)recruitment", rest):            # "Apply for X in Y College" → "Y College Recruitment 2026: Apply for X"
        return f"{a.group(2).strip()} Recruitment{' ' + yr if yr else ''}: {a.group(1).strip()}"
    if yr and yr not in rest:                                     # "Pragjyotish College Guwahati Recruitment" → "… Recruitment 2026"
        rest = re.sub(r"(?i)\b(recruitment|vacancy|notification)\b", lambda x: x.group(0) + " " + yr, rest, count=1) if re.search(r"(?i)\b(recruitment|vacancy|notification)\b", rest) else rest + " " + yr
    return rest[0].upper() + rest[1:]


def fix_facts(j, today, found, is_manual=False):
    cat = j.get("category", "govt")
    if not is_manual:
        t0 = j.get("title", "")
        t1 = clean_source_title(t0)
        if t1 != t0:
            found.append(f"job-website name taken out of the title → “{t1}”")
            j["title"] = t1
    posted = str(j.get("posted") or "")
    if not _ISO.match(posted) or not _valid(posted):
        found.append("posted date was not valid → set to today")
        j["posted"] = posted = today
    elif posted > today:
        found.append(f"posted date was in the future ({nice(posted)}) → set to today")
        j["posted"] = posted = today

    ld = str(j.get("lastDate") or "—")
    if ld != "—" and (not _ISO.match(ld) or not _valid(ld)):
        found.append(f"last date “{ld}” was not a real date → removed")
        ld = "—"
    m = _TITLE_LAST.search(j.get("title", "")) if "dv" not in j else None   # date_check.py already compared title + notice
    if m:                                                   # the title is the most reliable place
        try:
            t_iso = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
            if t_iso != ld:
                found.append(f"last date {nice(ld) if ld != '—' else '(empty)'} did not match the title → {nice(t_iso)}")
                ld = t_iso
        except ValueError:
            pass
    if ld != "—":
        try:
            far = (datetime.strptime(posted, "%Y-%m-%d") + timedelta(days=400)).date().isoformat()
        except Exception:
            far = "9999"
        if ld > far:
            found.append(f"last date {nice(ld)} is more than a year away (wrongly read) → removed")
            ld = "—"
        elif cat not in APPLY_CATS and ld < posted and not is_manual:
            found.append(f"old date {nice(ld)} shown on a {cat} post → removed (posted date shown instead)")
            ld = "—"
    j["lastDate"] = ld
    d = j.get("details") if isinstance(j.get("details"), dict) else None
    if d is not None and ld != "—" and "Last Date" in d:
        if ld[:4] not in str(d["Last Date"]) or not re.search(r"\b0?%d\b" % int(ld[8:]), str(d["Last Date"])):
            found.append(f"“Last Date” box ({d['Last Date']}) did not match → {nice(ld)}")
            d["Last Date"] = nice(ld)

    org = str(j.get("org") or "").strip()
    if re.fullmatch(r"(?i)assam|india|all india", org) and not j.get("news") and j.get("category") in APPLY_CATS:
        # the office name was not read (only "Assam") → take it from the title: "Assam Jobs 2026: Pragjyotish College Guwahati Recruitment"
        t = re.sub(r"(?i)^\s*(assam\s+(jobs?|career|govt\s+jobs?)|latest\s+jobs?|govt\s+jobs?)\s*(20\d\d)?\s*[:\-–|]\s*", "", j.get("title", ""))
        t = re.split(r"(?i)\s+(recruitment|notification|vacancy|vacancies|apply|job|jobs|bharti|walk[\s-]*in|admit|result)\b|\s+20\d\d\b|\s*[:\-–|(]", t)[0].strip()
        if 4 <= len(t) <= 80 and t.lower() != org.lower() and not re.fullmatch(r"(?i)assam|india|govt", t):
            found.append(f"office name “{org}” was only a place → “{t}”")
            j["org"] = t

    posts = str(j.get("posts") or "—").strip()
    pm = _TITLE_POSTS.search(j.get("title", ""))
    if pm and cat in ("govt", "private"):
        n = int(pm.group(1).replace(",", ""))
        if 0 < n < 500000 and not 2015 <= n <= 2035 and posts.replace(",", "") != str(n):
            if posts != "—" and posts.replace(",", "").lstrip("0") != str(n):
                found.append(f"number of posts {posts} did not match the title → {n}")
            j["posts"] = posts = str(n)
    if posts != "—":
        digits = posts.replace(",", "")
        if not digits.isdigit() or int(digits) == 0 or int(digits) > 500000:
            found.append(f"number of posts “{posts}” looked wrong → removed")
            j["posts"] = "—"
        elif digits != posts:
            j["posts"] = str(int(digits))
    return j


# ---------------------------------------------------------------- duplicates
_FILLER = set("out download check online apply pdf link here direct released release now new latest the of for and in to at on a an by with notice".split())


_GENERIC = set("""notification official website card list merit provisional final form recruitment exam declared date
details notice update updates sarkari job jobs vacancy vacancies post posts result results soon available pdfs out
released declare announced""".split())


def _tokens(title):
    toks = re.findall(r"[a-z0-9]+", title.lower())
    return {t for t in toks if t not in _FILLER}


def _numbers(toks):
    return {t for t in toks if t.isdigit() or re.fullmatch(r"(?:i{1,3}|iv|v|vi{0,3}|ix|x)", t)}


def _rank(j):
    src = j.get("source") or ""
    # owner: posts come from job websites (the trusted Assam one first), never straight from an office website
    return (bool(j.get("pinned")), src != "Official websites", src == "JobAssam", (j.get("trust") or {}).get("l") == "verified",
            -len(j.get("title", "")))


# ---------------------------------------------------------------- links
_CTX = ssl.create_default_context()
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def probe(url):
    """'ok', 'dead' (404/410/gone) or 'unknown' (blocked, slow, server busy – not counted as dead)."""
    url = urllib.parse.quote(url, safe=":/?&=%#,;+@!$'()*~-._[]")
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": _UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=10, context=_CTX) as r:
                if method == "GET":
                    r.read(2048)
                return "ok", r.status
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                if method == "HEAD":
                    continue                     # some servers answer HEAD wrongly – confirm with GET
                return "dead", e.code
            if e.code in (405, 501) and method == "HEAD":
                continue
            return "unknown", e.code
        except urllib.error.URLError as e:
            reason = str(getattr(e, "reason", e))
            if re.search(r"Name or service not known|nodename nor servname|getaddrinfo failed|No address associated", reason):
                return "dead", "site not found"
            return "unknown", reason[:60]
        except Exception as e:
            return "unknown", str(e)[:60]
    return "unknown", "?"


def check_links(urls, cache, now, recheck_hours, limit, log):
    due = []
    for u in urls:
        c = cache.get(u)
        if not c:
            due.append(u)
        else:
            try:
                age = (now - datetime.fromisoformat(c["at"])).total_seconds() / 3600
            except Exception:
                age = 999
            if age >= (2 if c.get("fails") else recheck_hours):    # failing links are re-tested sooner
                due.append(u)
    due = due[:limit]
    if not due:
        return 0
    start = time.time()

    def run(u):
        if time.time() - start > LINK_TIME_BUDGET:
            return u, ("skip", None)
        return u, probe(u)
    with ThreadPoolExecutor(max_workers=16) as ex:
        for u, (state, code) in ex.map(run, due):
            if state == "skip":
                continue
            c = cache.get(u, {})
            c["fails"] = c.get("fails", 0) + 1 if state == "dead" else 0
            c.update({"at": now.isoformat(timespec="seconds"), "state": state, "code": code})
            cache[u] = c
    return len(due)


def site_links(index_html):
    links = set(re.findall(r"""(?:href=|site:\s*|url:\s*|link:\s*)["'](https://[^"'\s<>]+)["']""", index_html))
    skip = ("googlesyndication", "goatcounter", "fonts.", "cdn.", "github.com", "wa.me", "t.me", "whatsapp",
            "facebook", "youtube", "schema.org")
    return sorted(u for u in links if not any(s in u for s in skip))


# ---------------------------------------------------------------- main
def run(auto_jobs, manual_jobs, extra_items, raw_settings, here, log=print, check_net=True):
    """Returns (auto_jobs_kept, manual_jobs_fixed, extra_items_kept, report)."""
    now = datetime.now(IST)
    today = now.date().isoformat()
    allowed = {int(x) for x in (raw_settings or {}).get("allowedJobs", []) if str(x).isdigit()}
    old_year = now.year - 2
    report = {"fixed": [], "hidden": [], "warnings": [], "own": []}

    def note(kind, j, why):
        report[kind].append({"id": j.get("id"), "title": j.get("title", "")[:160], "why": why,
                             "link": j.get("applyLink", ""), "source": j.get("source") or ("Your post" if j.get("pinned") or kind == "own" else "")})

    # 1) fix small mistakes ---------------------------------------------------------
    def tidy(j, is_manual):
        found = []
        title = fix_text(j.get("title", ""), found)
        org = fix_org(j.get("org", ""), found, j.get("title", "")) if j.get("org") else j.get("org")
        if not is_manual:
            j["title"], j["org"] = title, org
        else:   # show the corrected text, and tell the owner to fix it at the source
            if title != j.get("title"):
                j["title"] = title
            if org and org != j.get("org"):
                j["org"] = org
        d = j.get("details") if isinstance(j.get("details"), dict) else {}
        for k, v in list(d.items()):
            if isinstance(v, str):
                f2 = []
                nv = fix_text(v, f2, k)
                if nv != v:
                    d[k] = nv
                    found += [x for x in f2 if x.startswith("spelling")]
        fix_facts(j, today, found, is_manual)
        return found

    for j in auto_jobs + extra_items:
        f = tidy(j, False)
        if f:
            note("fixed", j, "; ".join(dict.fromkeys(f)))
    for j in manual_jobs:
        f = tidy(j, True)
        for x in dict.fromkeys(f):
            note("own", j, x + " — shown corrected on the website; please correct it in “📝 My jobs” too")

    # 2) things the owner must look at in HIS OWN posts --------------------------------
    for j in manual_jobs:
        link = str(j.get("applyLink") or "")
        if not link.startswith(("https://", "http://")):
            note("own", j, "apply / official link is missing or not a full web address")
        elif link.startswith("http://"):
            note("own", j, "link starts with http:// – use the https:// address if the site has one")
        ld = j.get("lastDate", "—")
        if j.get("category", "govt") in APPLY_CATS and ld not in ("—", "") and ld < j.get("posted", today):
            note("own", j, f"last date {nice(ld)} is BEFORE the posted date {nice(j.get('posted', ''))} – please check")
        if ld not in ("—", "") and ld < today and j.get("category", "govt") in APPLY_CATS:
            note("own", j, f"last date {nice(ld)} has passed – the post shows “⛔ Closed”; remove it or add the new date")
        if len(j.get("title", "")) < 15:
            note("own", j, "title is very short – visitors may not understand it")

    # 3) hide misleading automatic posts -------------------------------------------------
    keep = []
    grace = (now - timedelta(days=CLOSED_GRACE_DAYS)).date().isoformat()
    grace_unsure = (now - timedelta(days=CLOSED_GRACE_UNSURE)).date().isoformat()   # date not confirmed → not hidden too quickly

    def too_old(j):
        c = j.get("category", "govt")
        # scheme NEWS ("Assam releases / launches / approves …") is short-lived; scheme GUIDES (how to apply, list, form) stay longer
        k = "scheme_news" if c == "scheme" and re.search(r"(?i)\b(releas|launch|approv|announc|pledg|expand|unveil|cabinet|sanction|inaugurat|distribut|disburs|rolls? out|flows?)", j.get("title", "")) else c
        days = SHOW_DAYS.get(k)
        if not days or c in APPLY_CATS:
            return None
        if c == "examdate" and re.search(r"\b(20\d\d)\b", j.get("title", "")) and max(int(y) for y in re.findall(r"\b(20\d\d)\b", j.get("title", ""))) > now.year:
            return None                                       # a routine for next year's exam stays until that exam
        p = str(j.get("posted") or "")[:10]
        if re.match(r"\d{4}-\d\d-\d\d$", p) and p < (now - timedelta(days=days)).date().isoformat():
            return f"old post – {CAT_NAME.get(k, c)} posts stay {days} days (posted {nice(p)})"
        return None
    for j in auto_jobs:
        why = None
        t = j.get("title", "")
        years = [int(y) for y in re.findall(r"\b(20\d\d)(?!\s*[-–/]\s*\d)", t)]
        acad = [2000 + int(b) for a, b in re.findall(r"\b20(\d\d)\s*[-–/]\s*(?:20)?(\d\d)\b", t) if int(b) == int(a) + 1]
        all_years = years + acad
        link = str(j.get("applyLink") or "")
        if not link.startswith(("https://", "http://")):
            why = "no working link to open"
        elif len(t) < 12:
            why = "title too short to be useful"
        elif all_years and max(all_years) <= old_year:
            why = f"old notice (about {max(all_years)}) – not current"
        elif j.get("category", "govt") in APPLY_CATS and j.get("lastDate", "—") not in ("—", "") and (
                j["lastDate"] < grace if (j.get("dv") or 0) >= 1 else j["lastDate"] < grace_unsure):
            why = f"last date {nice(j['lastDate'])} passed more than {CLOSED_GRACE_DAYS if (j.get('dv') or 0) >= 1 else CLOSED_GRACE_UNSURE} days ago"
        else:
            why = too_old(j)
        if why and int(j.get("id", 0) or 0) not in allowed:
            note("hidden", j, why)
        else:
            keep.append(j)
    auto_jobs = keep

    # near-identical news from two sources → keep the best one
    groups = []
    for j in sorted(auto_jobs, key=_rank, reverse=True):
        tk = _tokens(j.get("title", ""))
        dup = None
        for g in groups:
            if g["cat"] != j.get("category"):
                continue
            inter = len(tk & g["tk"])
            if inter and inter / len(tk | g["tk"]) >= 0.8 and not ((tk ^ g["tk"]) - _GENERIC):
                dup = g
                break
        if dup and int(j.get("id", 0) or 0) not in allowed:
            note("hidden", j, f"same news is already on the website (“{dup['title'][:70]}”)")
            j["_dup"] = True
        else:
            groups.append({"cat": j.get("category"), "tk": tk, "title": j.get("title", "")})
    auto_jobs = [j for j in auto_jobs if not j.pop("_dup", False)]

    # the SAME recruitment written differently by two websites ("RRB Recruitment 2026: 1250 Station Master Vacancy" /
    # "RRB Station Master Recruitment 2026 – 1,265 Posts"): same office words, same start date AND same last date
    seen = []
    for j in sorted(auto_jobs, key=_rank, reverse=True):
        ld, sd = j.get("lastDate") or "", j.get("startDate") or ""
        if j.get("category") not in APPLY_CATS or not re.match(r"\d{4}-\d\d-\d\d$", ld) or not sd:
            continue
        words = {t for t in _tokens(j.get("title", "")) if not t.isdigit() and t not in _GENERIC and len(t) > 1}
        org = re.sub(r"[^a-z]", "", str(j.get("org") or "").lower())
        org = org if len(org) >= 6 else ""
        posts = re.sub(r"\D", "", str(j.get("posts") or ""))
        posts = posts if posts and int(posts) > 0 else ""
        dup = None
        for g in seen:
            if g["ld"] != ld or g["sd"] != sd or g["grp"] != (j.get("category") in ("govt", "private")):
                continue
            small, big = sorted((words, g["w"]), key=len)
            if len(small) >= 2 and small <= big and len(big - small) <= 2:
                dup = g
                break
            # same office + same number of posts + same start AND last date ("SIDBI Recruitment 2026: 68 Assistant Manager…" /
            # "SIDBI Officers Recruitment 2026 – 68 Posts") = the same recruitment
            if org and posts and g.get("org") == org and g.get("posts") == posts:
                dup = g
                break
        if dup and int(j.get("id", 0) or 0) not in allowed:
            note("hidden", j, f"same recruitment is already on the website (“{dup['title'][:70]}”)")
            j["_dup"] = True
        else:
            seen.append({"ld": ld, "sd": sd, "w": words, "title": j.get("title", ""), "grp": j.get("category") in ("govt", "private"),
                         "org": org, "posts": posts})
    auto_jobs = [j for j in auto_jobs if not j.pop("_dup", False)]

    # 4) live link check (dead links on two checks in a row are hidden) ----------------
    cache_path = f"{here}/link_cache.json"
    try:
        cache = json.load(open(cache_path, encoding="utf-8"))
    except Exception:
        cache = {}
    checked = 0
    site_broken = []
    if check_net:
        own_links = [j["applyLink"] for j in manual_jobs if str(j.get("applyLink", "")).startswith("http")]
        auto_links = [j["applyLink"] for j in auto_jobs + extra_items if str(j.get("applyLink", "")).startswith("http")]
        auto_links += [j["ap"] for j in auto_jobs if str(j.get("ap", "")).startswith("http")]      # "Apply Online" buttons too
        # owner's posts first, then the newest automatic posts
        urls = list(dict.fromkeys(own_links + auto_links))
        checked = check_links(urls, cache, now, LINK_RECHECK_HOURS, LINKS_PER_RUN, log)
        try:
            idx = open(f"{here}/index.html", encoding="utf-8").read()
            sl = site_links(idx)
            checked += check_links(sl, cache, now, SITE_LINK_RECHECK_HOURS, 25, log)
            site_broken = [u for u in sl if cache.get(u, {}).get("fails", 0) >= 2]
        except Exception as e:
            log("  · accuracy: home-page links not checked:", e)
    dead = lambda u: cache.get(u, {}).get("fails", 0) >= 2
    keep = []
    for j in auto_jobs:
        if dead(j.get("applyLink", "")) and int(j.get("id", 0) or 0) not in allowed:
            note("hidden", j, f"link is dead ({cache[j['applyLink']].get('code')}) on two checks in a row")
        else:
            keep.append(j)
    auto_jobs = keep
    extra_items = [j for j in extra_items if not dead(j.get("applyLink", ""))]
    for j in manual_jobs:
        if dead(j.get("applyLink", "")):
            note("own", j, f"YOUR LINK DOES NOT OPEN ({cache[j['applyLink']].get('code')}) – please put the correct link")
    for u in site_broken:
        report["warnings"].append({"id": None, "title": "Home page link", "why": f"official link does not open: {u}", "link": u, "source": "Home page"})
    # forget links not used any more (keeps the file small)
    used = {j.get("applyLink") for j in auto_jobs + manual_jobs + extra_items} | set(site_links(open(f"{here}/index.html", encoding="utf-8").read()) if check_net else [])
    if check_net:
        cache = {u: c for u, c in cache.items() if u in used}
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=0, sort_keys=True)

    ok_links = sum(1 for j in auto_jobs + manual_jobs if cache.get(j.get("applyLink"), {}).get("state") == "ok")
    report["stats"] = {
        "checked": len(auto_jobs) + len(manual_jobs) + len(extra_items) + len(report["hidden"]),
        "fixed": len(report["fixed"]), "hidden": len(report["hidden"]),
        "own": len(report["own"]), "warnings": len(report["warnings"]),
        "linksTested": checked, "linksOk": ok_links,
    }
    for k in ("fixed", "hidden"):
        report[k] = report[k][:150]
    log("Accuracy check: " + ", ".join(f"{k} {v}" for k, v in report["stats"].items()))
    keep = []
    for j in extra_items or []:
        why = too_old(j)
        if why and int(j.get("id", 0) or 0) not in allowed:
            note("hidden", j, why)
        else:
            keep.append(j)
    extra_items = keep
    return auto_jobs, manual_jobs, extra_items, report


def save_report(report, here):
    """Write quality.json only when the result changed (keeps the repository clean)."""
    path = f"{here}/quality.json"
    try:
        old = json.load(open(path, encoding="utf-8"))
    except Exception:
        old = {}
    cmp = lambda r: {k: r.get(k) for k in ("fixed", "hidden", "own", "warnings", "dateIssues", "dateFixed")}
    now = datetime.now(IST).isoformat(timespec="seconds")
    report["checkedAt"] = now
    report["since"] = old.get("since") if cmp(old) == cmp(report) and old.get("since") else now
    stale = True
    try:
        stale = (datetime.now(IST) - datetime.fromisoformat(old.get("checkedAt"))).total_seconds() > 6 * 3600
    except Exception:
        pass
    if cmp(old) != cmp(report) or stale:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=0)
        return True
    return False
