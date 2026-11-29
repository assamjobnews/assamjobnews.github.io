"""
🔎 GOOGLE FINAL CHECK  (owner's idea, 29 Nov 2026: "search it on Google – all the details are there")

For every open job post the robot searches Google, the same way a person does in the search bar, and then
OPENS every result that is about the same recruitment and reads it to the end (PDFs included).
A website found this way that shows the SAME last date counts as one more confirmation; it can bring a
waiting post on to the site (the post is then on 2 websites).

Which Google search?
  The normal google.com page shows robots a "please prove you are not a robot" page (tested 29 Nov 2026 –
  also DuckDuckGo, Bing, Startpage, Brave). Google's own search API is closed to new users since Jan 2026
  and stops on 1 Jan 2027. So the robot uses Google News search (news.google.com/rss/search): the same
  Google index of news and job websites (FreeJobAlert, Times of India, Shiksha …), free, no key needed.
  Google gives a coded link for every result – it is turned back into the real address (2 small requests).

Safety
  • gentle: one search every ~1.3 s, at most GQ_MAX searches per run, stops at once if Google says "too many"
  • every result must pass the same strict "same recruitment" test as the other websites (office, city, number
    of posts, year …) and its page must really contain a last date
  • a Google result can only CONFIRM our date (one more website with the same date); a different date is only
    shown to the owner in the Dashboard – it never changes a date or hides a post by itself
  • the post's own source never counts as its own witness
  • names of the websites are only for the owner's Dashboard – never shown on the public site
"""
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

GQ_MAX = 45            # Google searches per run (48 runs a day)
GDEC_MAX = 70          # result links turned back into real addresses per run
G_BUDGET_S = 170       # seconds for this check in one run
PACE_S = 1.3           # pause between two Google requests
RECHECK_H = 24         # search the same post again after 24 h (12 h when nothing was found)
PER_JOB = 3            # matching results opened per post
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# results from these hosts are JOB websites (full witnesses); everything else = news / education (confirm only)
JOB_HOSTS = re.compile(r"(?i)(^|\.)(freejobalert|indgovtjobs|gyaanjob|dailyassamjob|assamjobalert|assamcareer|assamjobzone|"
                       r"govtjobsblog|sarkariexam|sarkariresult\w*|rojgarresult|rojgarpulse|naukripatra|quicksarkari|jobriya|"
                       r"indiangovtjobs|sarkarinaukriblog|freshersnow|sarkarijobfind|employmentnews|rojgarlive|jobassam|"
                       r"mysarkarinaukri|sarkarinaukridaily|govtjobguru|recruitmentresult|jobsarkari|careerpower|adda247|testbook)\.")
NAME = {"freejobalert": "FreeJobAlert", "indgovtjobs": "IndGovtJobs", "gyaanjob": "GyaanJob", "dailyassamjob": "DailyAssamJob",
        "assamjobalert": "AssamJobAlert", "assamcareer": "AssamCareer", "assamjobzone": "AssamJobZone", "govtjobsblog": "GovtJobsBlog",
        "sarkariexam": "SarkariExam", "rojgarresult": "RojgarResult", "naukripatra": "NaukriPatra", "quicksarkari": "QuickSarkari",
        "jobriya": "Jobriya", "indiangovtjobs": "IndianGovtJobs", "sarkarinaukriblog": "SarkariNaukriBlog", "jobassam": "JobAssam"}
SKIP_HOSTS = re.compile(r"(?i)(youtube|facebook|instagram|twitter|x\.com|t\.me|whatsapp|linkedin|quora|reddit|pinterest|"
                        r"news\.google|play\.google|apps\.apple)")


class _Stop(Exception):
    pass


class Google:
    def __init__(self):
        self.q = self.dec = 0
        self.last = 0.0
        self.blocked = ""

    def _get(self, url, data=None, hdr=None):
        if self.blocked:
            raise _Stop(self.blocked)
        wait = PACE_S - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.time()
        req = urllib.request.Request(url, data=data, headers=dict({"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9"}, **(hdr or {})))
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read(3_000_000).decode("utf-8", "ignore")
        except urllib.error.HTTPError as ex:
            if ex.code in (429, 403, 503):
                self.blocked = f"Google said {ex.code} (too many searches) – rest of this run skipped"
                raise _Stop(self.blocked)
            raise

    def search(self, q):
        """[(title, google_link, host, day)] – Google's results for q (India, English)."""
        if self.q >= GQ_MAX:
            raise _Stop("search limit of this run reached")
        self.q += 1
        x = self._get("https://news.google.com/rss/search?" +
                      urllib.parse.urlencode({"q": q, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}))
        if "<rss" not in x[:500] and "<item>" not in x:
            self.blocked = "Google did not answer with results – rest of this run skipped"
            raise _Stop(self.blocked)
        out = []
        for it in re.findall(r"<item>(.*?)</item>", x, re.S):
            t = re.search(r"<title>(.*?)</title>", it, re.S)
            l = re.search(r"<link>(.*?)</link>", it, re.S)
            s = re.search(r'<source url="([^"]+)"', it)
            d = re.search(r"<pubDate>(.*?)</pubDate>", it)
            day = ""
            try:
                from email.utils import parsedate_to_datetime
                day = parsedate_to_datetime(d.group(1)).date().isoformat() if d else ""
            except Exception:
                pass
            title = _unesc(t.group(1)) if t else ""
            host = urllib.parse.urlparse(s.group(1)).netloc.lower() if s else ""
            title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title)                  # "… - FreeJobAlert.Com"
            if l:
                out.append((title, l.group(1).strip(), host, day))
        return out

    def real_url(self, link):
        """Google's coded result link → the real address of the page."""
        if self.dec >= GDEC_MAX:
            raise _Stop("link limit of this run reached")
        self.dec += 1
        m = re.search(r"/articles/([^?]+)", link)
        if not m:
            return link
        gid = m.group(1)
        h = self._get("https://news.google.com/rss/articles/" + gid)
        sg = re.search(r'data-n-a-sg="([^"]+)"', h)
        ts = re.search(r'data-n-a-ts="([^"]+)"', h)
        if not (sg and ts):
            return ""
        inner = ('["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],"X","X",1,'
                 '[1,1,1],1,1,null,0,0,null,0],"%s",%s,"%s"]' % (gid, ts.group(1), sg.group(1)))
        body = "f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner, None, "generic"]]]))
        r = self._get("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=body.encode(),
                      hdr={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        try:
            arr = json.loads(r.split("\n\n", 1)[1])[:-2]
            u = json.loads(arr[0][2])[1]
            return u if str(u).startswith("http") else ""
        except Exception:
            return ""


def _unesc(s):
    import html
    return html.unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", s or "")).strip()


def site_name(host):
    h = host.lower().replace("www.", "")
    key = h.split(".")[0]
    return NAME.get(key) or h


def query_for(C, j):
    core = C.core_words(j.get("title", ""))
    if len(core) < 2:
        return ""
    q = " ".join(core[:5])
    y = re.search(r"\b20\d\d\b", j.get("title", ""))
    return q + (" " + y.group(0) if y and y.group(0) not in q else "")


def read_page(C, j, url, title, day, today):
    """open one result and read it to the end; a page without a last date → open the notice PDFs inside it"""
    try:
        b, ct = C._get(url, timeout=25, limit=8_000_000)
    except Exception:
        return None
    if b[:5] == b"%PDF-" or "pdf" in (ct or ""):
        texts = [C.pdf_text(b)]
    else:
        texts = [b.decode("utf-8", "ignore")]
    posted = day or j.get("posted") or today
    r = C._decide_plain(title, texts[0], posted, j.get("category")) if texts[0] else {}
    if r.get("ok") and r.get("last"):
        return r
    if texts[0] and not texts[0].startswith("%PDF"):
        for u in C._inner_pdfs(texts[0], url, C.core_words(j.get("title", "")), n=2):
            try:
                b2, _ = C._get(u, timeout=30, lenient=True, limit=25_000_000)
            except Exception:
                continue
            t2 = C.pdf_text(b2) if b2[:5] == b"%PDF-" else ""
            if t2.strip():
                r = C._decide_plain(title, t2, posted, j.get("category"))
                if r.get("ok") and r.get("last"):
                    return r
    return None


def check_job(C, G, j, today):
    """→ {"ts", "q", "w": [witness …], "n": results seen} for one post."""
    e = {"ts": datetime.now(C.D.IST).isoformat(timespec="seconds"), "q": query_for(C, j), "w": [], "n": 0}
    if not e["q"]:
        return e
    items = G.search(e["q"])
    e["n"] = len(items)
    own = str(j.get("source") or "").lower().replace(" ", "")
    seen_sites = set()
    for title, link, host, day in items:
        if len(e["w"]) >= PER_JOB:
            break
        if not host or SKIP_HOSTS.search(host):
            continue
        name = site_name(host)
        if name.lower().replace(" ", "") in own or name in seen_sites:
            continue                                                   # its own source never counts
        if not C.same_post(j, title, "", day or None):
            continue
        e["m"] = e.get("m", 0) + 1
        url = G.real_url(link)
        if not url or SKIP_HOSTS.search(urllib.parse.urlparse(url).netloc):
            continue
        r = read_page(C, j, url, title, day, today)                   # open the page and read it to the end (+ its PDFs)
        if not r:
            continue
        # every Google result may only CONFIRM our date (adds a confirmation); a different date is shown to the owner
        # in the Dashboard but never changes or hides a post by itself (Google also finds OLDER adverts of the office)
        w = {"s": name, "t": title[:120], "u": url, "last": r["last"], "start": r.get("start", ""), "ext": r.get("ext", 0),
             "g": 1, "in": "google", "job": 1 if JOB_HOSTS.search(host) else 0}
        e["w"].append(w)
        seen_sites.add(name)
    return e


def run(C, jobs, cache, now, log=print):
    """Search Google for the open posts that need it most. Writes cache[id]["g"]. Returns a small report."""
    today = now.date().isoformat()
    week = (now.date() + timedelta(days=7)).isoformat()

    def is_open(j):
        ld = j.get("lastDate")
        return ld in (None, "", "—") or ld >= today

    def due(j):
        g = (cache.get(str(j.get("id"))) or {}).get("g")
        if not g:
            return True
        try:
            age = (now - datetime.fromisoformat(g["ts"])).total_seconds() / 3600
        except Exception:
            return True
        return age >= (RECHECK_H if g.get("w") else RECHECK_H / 2)

    need = [j for j in jobs if is_open(j) and j.get("category") in C.D.DATE_CATS and due(j)]
    # not confirmed yet (waiting posts) first, then closing within 7 days, then never searched, newest first
    need.sort(key=lambda j: (bool(j.get("dm") or j.get("doff")),
                             not (j.get("lastDate") not in (None, "", "—") and today <= j["lastDate"] <= week),
                             bool((cache.get(str(j.get("id"))) or {}).get("g")),
                             "" if not j.get("postedAt") else str(j.get("postedAt"))), reverse=False)
    G, t0, done, found, why = Google(), time.time(), 0, 0, ""
    for j in need:
        if time.time() - t0 > G_BUDGET_S:
            why = "time limit of this run reached"
            break
        try:
            g = check_job(C, G, j, today)
        except _Stop as ex:
            why = str(ex)
            break
        except Exception:
            continue
        cache.setdefault(str(j.get("id")), {"ts": "", "w": [], "q": ""})["g"] = g
        done += 1
        found += 1 if g["w"] else 0
    open_n = sum(1 for j in jobs if is_open(j) and j.get("category") in C.D.DATE_CATS)
    fresh = sum(1 for j in jobs if is_open(j) and j.get("category") in C.D.DATE_CATS and not due(j))
    log(f"🔎 Google final check: {done} posts searched on Google now ({G.q} searches) · {found} found on other websites "
        f"through Google and read inside · {fresh} of {open_n} open posts Google-checked in the last {RECHECK_H} h"
        + (f" · stopped: {why}" if why and why != "time limit of this run reached" else ""))
    return {"gDone": done, "gFound": found, "gFresh": fresh, "gOpen": open_n, "gStop": G.blocked}


def witnesses(cache_entry, have):
    """the Google witnesses of one post that are not already counted (same website)"""
    g = (cache_entry or {}).get("g") or {}
    return [w for w in (g.get("w") or []) if w.get("s") not in have]
