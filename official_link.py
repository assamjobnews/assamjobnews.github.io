"""
official_link.py – show visitors ONLY the official website of every post.

For each post the job feeds give us a link to another job portal (FreeJobAlert, GyaanJob …).
This file finds the OFFICIAL link instead:
  1. the post is already from an official website / added by the owner  → keep its link
  2. open the portal page once and pick the official notice PDF / apply page / website from it
  3. "Official Website" written in the post details
  4. well-known exams & Assam schemes (CTET, NEET, Orunodoi …) → their official portal
Posts where no official link can be found are NOT shown on the website.

Results are saved in official_cache.json so each portal page is opened only once.
The name of the portal / newspaper is removed from everything visitors can see.
"""
import json
import os
import re
import urllib.parse
import urllib.request
import net_guard  # noqa – hard time limit for downloads
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_NAME = "official_cache.json"
MAX_FETCH = 300           # portal pages opened per run (the rest next run)
NEG_RETRY_H = 12          # "no official link found" → try that page again after 12 hours
POS_KEEP_D = 45

# job portals, news sites, social media … – never shown as "official"
NOT_OFFICIAL = re.compile(
    r"(^|\.)(freejobalert|gyaanjob|govtjobsblog|indgovtjobs|dailyassamjob|assamjobalert|jobassam|sarkariresult\w*|sarkariexam|"
    r"sarkariyojana|sarkarijob\w*|sarkarinaukri\w*|rojgar\w*|naukri\w*|nenow|careers360|shiksha|collegedunia|collegedekho|jagranjosh|"
    r"adda247|testbook|byjus|unacademy|embibe|aglasem|examstocks|employmentnews|freshersworld|indeed|linkedin|google|goo|"
    r"facebook|fb|twitter|x|t|telegram|whatsapp|wa|youtube|youtu|instagram|reddit|pinterest|tumblr|quora|blogger|blogspot|"
    r"wordpress|wp|medium|bit|tinyurl|cutt|amazon|amzn|flipkart|play|apple|microsoft|cloudflare|gstatic|googleapis|"
    r"doubleclick|newspack|feedburner|addtoany|sharethis|disqus|gravatar|w3|schema|jquery|bootstrapcdn|"
    r"timesofindia|indiatimes|hindustantimes|ndtv|news18|indiatoday|thehindu|indianexpress|livemint|business-standard|"
    r"economictimes|zeenews|abplive|aajtak|jagran|bhaskar|amarujala|financialexpress|deccanherald|thequint|scroll|"
    r"sentinelassam|assamtribune|guwahatiplus|northeastnow|eastmojo|pratidintime|time8|nelive|lokmattimes|lokmat|"
    r"telegraphindia|tribuneindia|newindianexpress|dnaindia|firstpost|outlookindia|thewire|republicworld|msn|yahoo|"
    r"collegementor|careerindia|oneindia|getmyuni|leverageedu|studyiq|vedantu|sarkariprep|resultbharat|freshersnow|"
    r"recruitmentresult|jobriya|assamjobzone|quicksarkari|indiangovtjobs|assamcareer|govtjobsblog|sarkarinaukriblog|naukripatra|sarkarialert|govtjobguru|mysarkarinaukri|allgovernmentjobs|fresherslive|jobsarkari)\.",
    re.I)
OFFICIAL_SUFFIX = re.compile(r"\.(gov\.in|nic\.in|ac\.in|edu\.in|res\.in|ernet\.in|gov|mil|edu|gov\.[a-z]{2})$", re.I)
WORD_NOTICE = re.compile(r"notification|notice|advertisement|advt|\bpdf\b|download|brochure|prospectus|information bulletin|"
                         r"result|admit|hall ticket|answer key|merit|schedule|routine|syllabus|guideline", re.I)
WORD_APPLY = re.compile(r"apply|registration|register|login|application form|online form|portal", re.I)
WORD_SITE = re.compile(r"official (web)?site|visit|home ?page", re.I)

# well-known exams / scholarships / Assam schemes → official portal (used when nothing better is found)
KNOWN = [
    (r"\bctet\b", "CBSE – CTET", "https://ctet.nic.in"),
    (r"\bjee main", "NTA – JEE Main", "https://jeemain.nta.nic.in"),
    (r"\bjee advanced", "IIT – JEE Advanced", "https://jeeadv.ac.in"),
    (r"\bneet[\s-]*(ug)?\b(?!.*\bpg\b)", "NTA – NEET UG", "https://neet.nta.nic.in"),
    (r"\bneet[\s-]*pg\b", "NBEMS – NEET PG", "https://natboard.edu.in"),
    (r"\bcuet[\s-]*(ug)?\b(?!.*\bpg\b)", "NTA – CUET UG", "https://cuet.nta.nic.in"),
    (r"\bcuet[\s-]*pg\b", "NTA – CUET PG", "https://exams.nta.ac.in/CUET-PG/"),
    (r"\bugc[\s-]*net\b", "NTA – UGC NET", "https://ugcnet.nta.ac.in"),
    (r"\bcsir[\s-]*net\b", "NTA – CSIR NET", "https://csirnet.nta.ac.in"),
    (r"\bgate\b 20\d\d", "GATE", "https://gate2027.iitg.ac.in"),
    (r"\bcat\b 20\d\d|\bcat (cut ?off|result|exam)", "IIM – CAT", "https://iimcat.ac.in"),
    (r"\bclat\b", "Consortium of NLUs – CLAT", "https://consortiumofnlus.ac.in"),
    (r"\bnift\b", "NIFT", "https://www.nift.ac.in"),
    (r"\bcbse\b", "CBSE", "https://www.cbse.gov.in"),
    (r"\bnios\b", "NIOS", "https://www.nios.ac.in"),
    (r"\bkvs\b|kendriya vidyalaya", "Kendriya Vidyalaya Sangathan", "https://kvsangathan.nic.in"),
    (r"navodaya|\bjnvst\b", "Navodaya Vidyalaya Samiti", "https://navodaya.gov.in"),
    (r"\bnsp\b|national scholarship portal", "National Scholarship Portal", "https://scholarships.gov.in"),
    (r"\binspire\b", "DST – INSPIRE", "https://online-inspire.gov.in"),
    (r"\bnmms\b", "National Scholarship Portal – NMMS", "https://scholarships.gov.in"),
    (r"\byasasvi\b", "PM YASASVI", "https://yet.nta.ac.in"),
    (r"pragati scholarship|saksham scholarship|swanath scholarship|\baicte\b", "AICTE", "https://www.aicte.gov.in"),
    (r"\bpm[\s-]*(usp|special scholarship)|\bpmsss\b", "AICTE – PMSSS", "https://www.aicte.gov.in"),
    (r"\bseba\b|\bhslc\b|asseb division[\s-]*i\b", "ASSEB Division-I (SEBA)", "https://site.sebaonline.org"),
    (r"\bahsec\b|\bhs (final|1st|2nd|first|second)\b|asseb division[\s-]*ii\b|asseb hs", "ASSEB Division-II (AHSEC)", "https://ahsec.assam.gov.in"),
    (r"\badre\b|\bslrc\b", "SEBA / SLRC", "https://sebaonline.org"),
    (r"\bslprb\b|assam police", "SLPRB Assam", "https://slprbassam.in"),
    (r"\bapsc\b", "APSC", "https://apsc.nic.in"),
    (r"\bdme\b assam|assam (medical|mbbs|bds)", "DME Assam", "https://dme.assam.gov.in"),
    (r"orunodoi|swahid kushal konwar|sarbajanin bardhakya", "Finance Department, Assam", "https://finance.assam.gov.in/portlets/orunodoi-30"),
    (r"nijut moina", "Directorate of Higher Education, Assam", "https://directorateofhighereducation.assam.gov.in"),
    (r"jibon prerana|jibon prerona", "Govt of Assam – CM Jibon Prerana", "https://dids.assam.gov.in"),
    (r"atmanirbhar asom|\bcmaaa\b", "Govt of Assam – CMAAA", "https://cmaaa.assam.gov.in"),
    (r"mahila udyamita|\bmmua\b|lakhpati baideo", "Govt of Assam – MMUA", "https://mmua.in"),
    (r"ayushman asom|\bmmjay\b|atal amrit", "Atal Amrit Abhiyan Society", "https://atalamritabhiyan.assam.gov.in"),
    (r"\bmmlsay\b|lok ?sevak arogya|mmls arogya", "Govt of Assam – MMLSAY", "https://mmlsay.assam.gov.in"),
    (r"pragyan bharati|banikanta kakati|free scooty", "Pragyan Bharati – Banikanta Kakati Award", "https://banikantakakatiaward.org"),
    (r"apun ghar", "Govt of Assam – Apun Ghar", "https://finance.assam.gov.in"),
    (r"apun bahan", "Govt of Assam – Apun Bahan", "https://finance.assam.gov.in"),
    (r"\bassam\b.*\bscheme\b|\bscheme\b.*\bassam\b", "Government of Assam", "https://assam.gov.in"),
]
KNOWN_RE = [(re.compile(p, re.I), n, u) for p, n, u in KNOWN]


def host_of(u):
    try:
        h = urllib.parse.urlsplit(u if "//" in u else "https://" + u).hostname or ""
    except Exception:
        return ""
    return h.lower().strip(".")


def _reg(h):
    p = h.split(".")
    if len(p) >= 3 and p[-2] in ("gov", "nic", "ac", "edu", "res", "co", "org", "net", "ernet") and len(p[-1]) == 2:
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def not_official(u):
    h = host_of(u)
    return not h or bool(NOT_OFFICIAL.search(h + ".")) or h.endswith(("google.com", "googleusercontent.com"))


def _site_host(v):
    """'www.tezu.ernet.in' / 'https://x.gov.in/a' → host, or '' when it is not an official-looking site."""
    v = str(v or "").strip()
    if not v or " " in v:
        return ""
    h = host_of(v)
    if "." not in h or not re.match(r"^[a-z0-9.-]+$", h):
        return ""
    p = h.split(".")
    if len(p) == 2 and len(p[0]) <= 2 and not v.lower().startswith("http"):   # B.Com, M.Sc …
        return ""
    return "" if not_official("https://" + h) else h


def known_for(text):
    for rx, name, url in KNOWN_RE:
        if rx.search(text or ""):
            return name, url
    return None, None


def _fetch(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; JobNewsBot/1.0)",
                                               "Accept": "text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return net_guard.read_capped(r, 1_500_000, timeout).decode("utf-8", "ignore")


A_TAG = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)


def pick_from_html(page, base, want_host=""):
    """Best official link on a portal page → (link, site_host) or ('', '')."""
    page = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", page)
    # skip header / footer / sidebar menus of the portal itself
    m = re.search(r"(?is)<(article|main)\b.*?</\1>", page)
    body = m.group(0) if m else page
    best, best_score = "", 0
    want = _reg(want_host) if want_host else ""
    for href, txt in A_TAG.findall(body):
        u = urllib.parse.urljoin(base, href.strip())
        if not u.startswith("http") or not_official(u):
            continue
        h = host_of(u)
        t = re.sub(r"<[^>]+>", " ", txt)
        t = re.sub(r"\s+", " ", t).strip()
        gov = bool(OFFICIAL_SUFFIX.search(h))
        same = bool(want) and _reg(h) == want
        if not (gov or same) and not re.search(r"\bofficial\b", t, re.I):
            continue        # a .com / .org link counts only when the portal itself calls it "official"
        if not (gov or same or WORD_SITE.search(t) or WORD_NOTICE.search(t) or WORD_APPLY.search(t)):
            continue
        s = 0
        s += 6 if same else 0
        s += 4 if gov else 0
        if re.search(r"\.pdf(\?|$)", u, re.I):
            s += 4
        if WORD_NOTICE.search(t):
            s += 3
        elif WORD_APPLY.search(t):
            s += 2
        elif WORD_SITE.search(t):
            s += 1
        if not (gov or same):
            s -= 3          # a .com / .org that is not the organisation's known website: only if clearly labelled
        if s > best_score:
            best, best_score = u, s
    if best_score >= 3:
        return best, host_of(best)
    return "", ""


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


class Resolver:
    def __init__(self, here, log=print):
        self.path = os.path.join(here, CACHE_NAME)
        self.cache = _load(self.path)
        self.before = json.dumps(self.cache, sort_keys=True)
        self.log = log
        self.used = set()
        self.fetched = 0

    def _fresh(self, e):
        try:
            age = datetime.now(IST) - datetime.fromisoformat(e.get("t", ""))
        except Exception:
            return False
        return age < (timedelta(days=POS_KEEP_D) if e.get("l") else timedelta(hours=NEG_RETRY_H))

    def prefetch(self, links_with_hosts):
        """Open portal pages that are not in the cache yet (in parallel, limited per run)."""
        todo = []
        for link, want in links_with_hosts:
            self.used.add(link)
            e = self.cache.get(link)
            if (e and self._fresh(e)) or link in [x[0] for x in todo]:
                continue
            if host_of(link).endswith("news.google.com"):
                continue
            todo.append((link, want))
        todo = todo[:MAX_FETCH]
        if not todo:
            return

        def work(item):
            link, want = item
            try:
                return link, pick_from_html(_fetch(link), link, want)
            except Exception:
                return link, None
        with ThreadPoolExecutor(max_workers=8) as ex:
            for link, res in ex.map(work, todo):
                self.fetched += 1
                if res is None:
                    old = self.cache.get(link)
                    if old and old.get("l"):
                        continue                         # keep the old good answer when the page fails once
                    res = ("", "")
                self.cache[link] = {"l": res[0], "s": res[1], "t": datetime.now(IST).isoformat(timespec="seconds")}

    def save(self):
        old = datetime.now(IST) - timedelta(days=60)
        def keep(v):
            try:
                return datetime.fromisoformat(v.get("t", "")) > old
            except Exception:
                return False
        self.cache = {k: v for k, v in self.cache.items() if k in self.used or keep(v)}
        if json.dumps(self.cache, sort_keys=True) != self.before:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.cache, f, ensure_ascii=False, indent=0, sort_keys=True)
            os.replace(tmp, self.path)

    def resolve(self, link, title, site_hint=""):
        """→ (official link, official site host, known name)"""
        if link and not not_official(link):
            return link, host_of(link), None
        e = self.cache.get(link) or {}
        if e.get("l"):
            return e["l"], e.get("s") or host_of(e["l"]), None
        h = _site_host(site_hint)
        if h:
            return "https://" + h, h, None
        name, url = known_for(title)
        if url:
            return url, host_of(url), name
        return "", "", None


PORTAL_WORDS = re.compile(r"\b(FreeJobAlert|Free Job Alert|GyaanJob|Gyaan Job|GovtJobsBlog|IndGovtJobs|DailyAssamJob|Daily Assam Job|"
                          r"AssamJobAlert|Assam Job Alert|NENow|Careers360|Shiksha(\.com)?|College ?Mentor|Google News|Sarkari ?Yojana|"
                          r"Sarkari ?Result|JobAssam|Lokmat Times|Sentinel Assam|Assam Tribune|Times of India|Hindustan Times|"
                          r"India Today|NDTV|News18|Jagran Josh|Collegedunia|CollegeDekho|Adda247|Testbook)\b", re.I)


def _clean_text(s, pub=""):
    s = str(s or "")
    if pub and s.rstrip().endswith(pub):
        s = s.rstrip()[: -len(pub)].rstrip(" -–|·")
    if PORTAL_WORDS.search(s):
        parts = re.split(r"(?<=[.!?])\s+", s)
        s = " ".join(p for p in parts if not PORTAL_WORDS.search(p)).strip()
    return s


def apply(merged, manual, scheme_items, here, settings, log=print):
    """Give every post an official link (field "off"). The website and the job pages show only posts that have one."""
    R = Resolver(here, log)
    auto = merged + scheme_items
    R.prefetch([(j.get("applyLink", ""), _site_host((j.get("details") or {}).get("Official Website")))
                for j in auto if j.get("applyLink") and not_official(j.get("applyLink", "")) and not j.get("offPre")])
    out_m, out_s, dropped = [], [], 0
    for lst, out in ((merged, out_m), (scheme_items, out_s)):
        for j in lst:
            d = j.setdefault("details", {})
            pre = j.pop("offPre", "") or j.get("offO", "")      # offO = office notice link of an office_match post (kept)
            if pre and pre.startswith("http") and not not_official(pre):
                link, site, kname = pre, host_of(pre), None          # the source's own "Official Notification" row
            else:
                link, site, kname = R.resolve(j.get("applyLink", ""), j.get("title", ""), d.get("Official Website"))
            pub = j.get("org", "") if (j.get("news") or "news" in str(j.get("source", "")).lower()) else ""
            if not link:
                dropped += 1                 # kept in jobs.json (official link may be found later) but NOT shown
                j.pop("off", None)
            else:
                j["off"] = link
                if site:
                    d["Official Website"] = site
            # nothing that names the portal / newspaper may stay visible
            d.pop("Source", None)
            if isinstance(d.get("Summary"), str):
                d["Summary"] = _clean_text(d["Summary"], pub)
                if not d["Summary"] or d["Summary"].strip(" .…") == j.get("title", "").strip(" .…"):
                    d.pop("Summary")
            if d.get("Official Website") and not _site_host(d["Official Website"]):
                d.pop("Official Website")
            if pub or PORTAL_WORDS.search(str(j.get("org", ""))):
                j["org"] = kname or (known_for(j.get("title", ""))[0]) or (site and re.sub(r"^www\.", "", site)) or "Official notice"
            out.append(j)
    for j in manual:
        if j.get("applyLink"):
            j["off"] = j["applyLink"]
    R.save()
    n_off = sum(1 for j in out_m + out_s if j.get("off"))
    log(f"Official links: {n_off} posts with official link, {dropped} without "
        f"(hidden from visitors), {R.fetched} portal pages opened")
    return out_m, out_s, {"official": n_off, "noOfficial": dropped}


def schemes(items, here, log=print):
    """Same for the Assam scheme news list (schemes.json): adds "off" (official link); the website shows only those."""
    R = Resolver(here, log)
    R.prefetch([(x.get("link", ""), "") for x in items if x.get("link") and not_official(x.get("link", ""))])
    out = []
    for x in items:
        link, site, kname = R.resolve(x.get("link", ""), x.get("title", "") + " " + x.get("summary", ""))
        x = dict(x)
        x.pop("off", None); x.pop("site", None)
        if link:
            x["off"] = link
            x["site"] = re.sub(r"^www\.", "", site or "")
        x["summary"] = _clean_text(x.get("summary", ""), x.get("source", ""))
        out.append(x)
    R.save()
    return out
