"""
publish_gate.py – 100 % CONFIRMED JOBS ONLY
============================================
Owner's rule: "if a job is not found on the other job websites, do not show it until
everything is 100 % confirmed".

An automatic JOB post (govt / private / admission / scholarship / entrance) is shown on the
website ONLY when ALL of these are true:
  1. the last date is confirmed (dv) and no website / the official notice gives another date,
  2. the start date does not differ between websites / the official notice,
  3. the post is confirmed outside the page we copied it from:
       • at least one OTHER job website has the same post with the same last date   (dm), or
       • the post came from a job website AND the official notice itself shows the same last date (doff).
Otherwise the post is put "on hold": it stays in jobs.json (so it is checked again with every
update – searched again every 6 hours) but it has no official link (field "off" is parked in
"offH"), so the website, the job pages, the sitemap and the offline copy do not show it.
As soon as it is confirmed it appears by itself.

The owner can still show a held post at once: ⚙️ Dashboard → Accuracy → "⏳ Waiting for
confirmation" → ✅ Show it (saved in settings.allowedJobs). The owner's own posts are never held.
"""
import json
import re
from urllib.parse import urlparse
import os
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
JOB_CATS = {"govt", "private", "admission", "scholarship", "entrance"}
OFFICIAL_SOURCE = "Official websites"            # notices read straight from office websites (official_sources.py)
# websites we copy posts from (a post from one of them that the official notice confirms = 2 sources agree)
JOB_SITES = {"FreeJobAlert", "JobAssam", "IndGovtJobs", "DailyAssamJob", "GyaanJob", "GovtJobsBlog",
             "AssamJobAlert", "SarkariNaukriBlog", "RojgarResult", "SarkariExam", "Jobriya",
             "AssamJobZone", "NaukriPatra", "QuickSarkari", "IndianGovtJobs", "AssamCareer"}


def _open(j, today):
    ld = j.get("lastDate")
    return ld in (None, "", "—") or str(ld) >= today


def reason(j, today, allowed=()):
    """None = may be shown, otherwise the reason (for the owner) why it waits."""
    if j.get("auto") and j.get("source") == OFFICIAL_SOURCE:
        # owner's rule: nothing is posted straight from an office website. The office notice is only an early
        # signal; the job is shown when a job website has posted it (that post is used, with its full details).
        try:
            if int(j.get("id")) in allowed:
                return None
        except (TypeError, ValueError):
            pass
        return "office website only – shown when a job website posts it"
    if not j.get("auto") or j.get("news") or j.get("category") not in JOB_CATS:
        return None
    try:
        if int(j.get("id")) in allowed:
            return None                                                # owner said: it is correct
    except (TypeError, ValueError):
        pass
    # a post that was ALREADY closed when it appeared, with an unconfirmed date, is almost always a wrong / old date
    # (e.g. a corrigendum date read as the last date, or an interview that was postponed) → wait for the owner / a check
    try:
        ld, pdt = str(j.get("lastDate") or "")[:10], str(j.get("posted") or "")[:10]
        if not j.get("dv") and len(ld) == 10 and len(pdt) == 10 and \
                datetime.fromisoformat(ld) < datetime.fromisoformat(pdt) - timedelta(days=3):
            return "last date is before the post appeared – probably a wrong / old date (owner can ✅ it)"
    except ValueError:
        pass
    if not _open(j, today):
        if any(str(d)[:10] >= today for d in (j.get("dalt") or []) if str(d)[:4].isdigit()):
            return "last date differs between websites – one says it is still open"   # never shown as "closed" by mistake
        return None                                                    # closed – the accuracy guard decides
    if j.get("dalt") or j.get("dchk"):
        return "last date differs between websites / official notice"
    if j.get("dschk"):
        return "start date differs between websites / official notice"
    if j.get("lastDate") in (None, "", "—"):
        return "no last date confirmed yet"
    if not j.get("dv"):
        return "last date not confirmed yet"
    if (j.get("dm") or 0) >= 1:
        return None                                                    # another job website: same post, same date
    if j.get("doff") and j.get("source") in JOB_SITES:
        return None                                                    # job website + official notice agree
    return "not found on any other job website yet (searched again every 6 hours)"


_GEN = set("""recruitment recruitments apply online offline posts post vacancy vacancies notification out for and the of in to
2025 2026 2027 last date form various other more new job jobs walk walkin interview check details advt advertisement no""".split())


def _host(u):
    try:
        return urlparse(str(u or "")).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def _words(t):
    return {w for w in re.findall(r"[a-z]+", str(t or "").lower()) if w not in _GEN and len(w) > 1}


def same_recruitment(h, s):
    """h (waiting post) and s (shown post) are most likely the SAME recruitment written by two websites."""
    oh, os_ = h.get("off") or h.get("offH") or "", s.get("off") or s.get("offH") or ""
    if not oh or not os_ or _host(oh) != _host(os_):
        return False
    same_notice = oh == os_ and len(urlparse(oh).path.strip("/")) > 3 and not oh.rstrip("/").endswith((".in", ".org", ".com"))
    if not same_notice and not (h.get("startDate") and h.get("startDate") == s.get("startDate")):
        return False
    return len(_words(h.get("title")) & _words(s.get("title"))) >= 2


def owner_checked(raw_settings):
    """Post ids whose dates the owner set himself in the Dashboard (dateFix, or a date in postEdits)."""
    raw = raw_settings or {}
    ids = set()
    fx = raw.get("dateFix") if isinstance(raw.get("dateFix"), dict) else {}
    ids |= {int(k) for k, v in fx.items() if str(k).isdigit() and isinstance(v, dict) and v.get("last")}
    pe = raw.get("postEdits") if isinstance(raw.get("postEdits"), dict) else {}
    ids |= {int(k) for k, v in pe.items() if str(k).isdigit() and isinstance(v, dict) and (v.get("last") or v.get("start"))}
    return ids


def apply(jobs, here, raw_settings=None, log=print, other_state=None):
    """Marks / un-marks held posts in place. Returns (held_list, n_shown_jobs)."""
    today = datetime.now(IST).date().isoformat()
    allowed = {int(x) for x in (raw_settings or {}).get("allowedJobs", []) if str(x).isdigit()}
    # the owner checked the notice and set the date himself (Dashboard → 📅 Dates / ✏️ Edit) = the owner confirmed the post
    allowed |= owner_checked(raw_settings)
    held, shown = [], 0
    for j in jobs:
        why = reason(j, today, allowed)
        if why:
            if j.get("off"):
                j["offH"] = j.pop("off")                               # parked – the site shows only posts with "off"
            j["hold"] = 1
            j.pop("page", None)
            held.append({"id": j.get("id"), "title": str(j.get("title", ""))[:140], "why": why,
                         "last": j.get("lastDate") if j.get("lastDate") != "—" else "",
                         "start": j.get("startDate") or "", "link": j.get("offH") or "",
                         "cat": j.get("category")})
        else:
            if j.get("offH"):
                if not j.get("off"):
                    j["off"] = j["offH"]
                j.pop("offH", None)
            j.pop("hold", None)
            if j.get("auto") and j.get("off") and j.get("category") in JOB_CATS and _open(j, today) and j.get("source") != OFFICIAL_SOURCE:
                shown += 1
    # a waiting post that is the SAME recruitment as a post already on the website (another website wrote it with other
    # numbers / dates) never asks the owner for a date – fixing it would show the same job twice
    live = [j for j in jobs if j.get("auto") and j.get("off") and not j.get("hold") and j.get("category") in JOB_CATS]
    by_id = {j.get("id"): j for j in jobs}
    dup_ids = set()
    for h in held:
        j = by_id.get(h.get("id"))
        if not j or j.get("category") not in JOB_CATS:
            continue
        s = next((x for x in live if x is not j and same_recruitment(j, x)), None)
        if s:
            dup_ids.add(h["id"])
            h["why"] = f"same recruitment is already on the website (“{str(s.get('title', ''))[:70]}”) – not shown twice"
            h["dup"] = s.get("id")
    log(f"Publish gate (100% confirmed only): {shown} open job posts shown · {len(held)} waiting for confirmation")
    # owner's list in quality.json (⚙️ Dashboard → Accuracy)
    path = os.path.join(here, "quality.json")
    try:
        q = json.load(open(path, encoding="utf-8"))
    except Exception:
        q = {}
    q["held"] = held[:400]
    q.setdefault("stats", {})["held"] = len(held)
    if other_state is not None:                 # other-state posts left out this run – the owner can still ✅ Show one
        q["otherState"] = [x for x in other_state if isinstance(x, dict)][:300]
    # the owner's "check these dates" list: only posts that can really appear on the website
    # (other-state posts dropped by the 2nd Assam + Central check must not ask the owner for a date)
    ids = {j.get("id") for j in jobs}
    if isinstance(q.get("dateIssues"), list):
        q["dateIssues"] = [x for x in q["dateIssues"] if isinstance(x, dict) and (x.get("own") or (x.get("id") in ids and x.get("id") not in dup_ids))]
        q["stats"]["dateIssues"] = len(q["dateIssues"])
    q["stats"]["confirmedShown"] = shown
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(q, f, ensure_ascii=False, separators=(",", ":"))
    except OSError:
        pass
    return held, shown


def final_dupes(jobs, raw_settings=None, log=print):
    """Last check, after every other step has filled office name, posts and dates: two SHOWN job posts with the same
    office + same number of posts + same start date + same last date are the same recruitment written by two websites
    ("SIDBI Recruitment 2026: 68 Assistant Manager…" / "SIDBI Officers Recruitment 2026 – 68 Posts").
    The better one stays; the other is parked (hold) so the website shows the job only once."""
    import re as _re
    from urllib.parse import unquote as _unq
    allowed = {int(x) for x in (raw_settings or {}).get("allowedJobs", []) if str(x).isdigit()} | owner_checked(raw_settings)

    def key(j):
        org = _re.sub(r"[^a-z]", "", str(j.get("org") or "").lower())
        posts = _re.sub(r"\D", "", str(j.get("posts") or ""))
        ld, sd = str(j.get("lastDate") or ""), str(j.get("startDate") or "")
        if len(org) < 6 or not posts or not int(posts) or not _re.match(r"\d{4}-\d\d-\d\d$", ld) or not _re.match(r"\d{4}-\d\d-\d\d", sd):
            return None
        return (org, int(posts), sd[:10], ld)

    def score(j):
        off = str(j.get("off") or "")
        deep = len(urlparse(off).path.strip("/")) > 3
        return (int(j.get("id") or 0) in allowed, bool(j.get("pinned")), j.get("source") == "JobAssam", deep,
                (j.get("dv") or 0), bool(j.get("startDate")), len(j.get("title") or ""))

    def park(keep, j, why):
        if int(j.get("id") or 0) in allowed or j.get("hold"):
            return 0
        j["offH"] = j.pop("off")
        j["hold"] = 1
        j.pop("page", None)
        log(f"  🔁 {why} – kept “{keep.get('title', '')[:60]}”, parked “{j.get('title', '')[:60]}”")
        return 1

    # "posts" that is only the year ("… Recruitment 2026" read as 2026 posts) is not a number of posts
    for j in jobs:
        if _re.fullmatch(r"(19|20)\d\d", str(j.get("posts") or "").strip()):
            j["posts"] = "—"
            if isinstance(j.get("details"), dict) and _re.fullmatch(r"(19|20)\d\d", str(j["details"].get("Total Posts") or "").strip()):
                j["details"]["Total Posts"] = "—"

    groups = {}
    for j in jobs:
        if j.get("auto") and j.get("off") and not j.get("hold") and j.get("category") in JOB_CATS:
            k = key(j)
            if k:
                groups.setdefault(k, []).append(j)
    n = 0
    for k, g in groups.items():
        if len(g) < 2:
            continue
        g.sort(key=score, reverse=True)
        for j in g[1:]:
            n += park(g[0], j, "same recruitment shown twice")

    live = [j for j in jobs if j.get("auto") and j.get("off") and not j.get("hold") and j.get("category") in JOB_CATS
            and _re.match(r"\d{4}-\d\d-\d\d$", str(j.get("lastDate") or ""))]

    # same recruitment written by two websites with a different office spelling (8 Dec check):
    #  "Central Coalfields Limited (CCL), Ranchi" / "Central Coalfields Limited (CCL)" – 1181 posts, same last date
    #  "India Seeds … 177" / "National Seeds Corporation … 177" – same official site, same posts, same last date
    #  two posts pointing to the very same notice page (nitm.ac.in/news_details.php?p=1851), same last date
    #  "Heavy Water Board … GDMO, Nurse" (notice PDF) / "HWB … Scientific Officer, Nurse" (home page) – same site + date + a post name
    def core_org(j):
        o = _re.sub(r"\(.*?\)|,.*$", "", str(j.get("org") or "").lower())
        return _re.sub(r"[^a-z]", "", o)
    def host(j):
        return urlparse(str(j.get("off") or "")).netloc.lower().removeprefix("www.")
    def deep_url(j):
        u = urlparse(str(j.get("off") or ""))
        # "%28CMS%29.pdf" and "(CMS).pdf" are the same file (18 Dec: AITEC Guwahati shown twice) → compare the decoded address
        path = _unq(_unq(u.path)).rstrip("/").replace(" ", "")
        return (u.netloc.lower().removeprefix("www.") + path + ("?" + _unq(u.query) if u.query else "")) if len(u.path.strip("/")) > 3 or u.query else ""
    def is_home(j):
        return not deep_url(j)
    GEN2 = {"recruitment", "apply", "online", "offline", "for", "posts", "post", "vacancy", "vacancies", "notification", "out", "and",
            "the", "of", "in", "at", "to", "last", "date", "various", "other", "more", "walkin", "walk", "interview", "job", "jobs",
            "trainee", "project", "senior", "junior", "assistant", "officer", "grade", "faculty", "guest", "temporary", "recruit"}
    PORTALS = {"apprenticeshipindia.gov.in", "ncs.gov.in", "upsconline.nic.in", "ssc.gov.in"}
    def pwords(j):
        org_w = set(_re.findall(r"[a-z]+", str(j.get("org") or "").lower()))
        return {w for w in _re.findall(r"[a-z]{3,}", str(j.get("title") or "").lower()) if w not in org_w and w not in GEN2}
    by_ld = {}
    for j in live:
        by_ld.setdefault(j["lastDate"], []).append(j)
    for g in by_ld.values():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if a.get("hold") or b.get("hold"):
                    continue
                pa, pb = _re.sub(r"\D", "", str(a.get("posts") or "")), _re.sub(r"\D", "", str(b.get("posts") or ""))
                same_posts = pa and pb and pa == pb and int(pa) >= 2
                same_host = host(a) and host(a) == host(b) and host(a) not in PORTALS
                same_org = len(core_org(a)) >= 8 and core_org(a) == core_org(b)
                why = ""
                if deep_url(a) and deep_url(a) == deep_url(b):
                    why = "two posts for the very same official notice"
                elif same_posts and (same_org or same_host):
                    why = "same recruitment (same posts + last date), office written differently"
                elif same_host and (is_home(a) != is_home(b)) and (pwords(a) & pwords(b)):
                    why = "same office site + last date + same post name"
                if why:
                    keep, drop = sorted((a, b), key=score, reverse=True)
                    n += park(keep, drop, why)

    # one post that adds up two others of the same office and dates ("BHEL 415 ET + ST" = "BHEL ET 200" + "BHEL ST 215"):
    # the two separate posts (each with its own notice) stay, the combined copy is parked
    by_od = {}
    for j in live:
        org = _re.sub(r"[^a-z]", "", str(j.get("org") or "").lower())
        posts = _re.sub(r"\D", "", str(j.get("posts") or ""))
        if len(org) >= 6 and posts and int(posts) and j.get("startDate"):
            by_od.setdefault((org, str(j["startDate"])[:10], j["lastDate"]), []).append((int(posts), j))
    for g in by_od.values():
        if len(g) < 3:
            continue
        for p, j in g:
            rest = [q for q, o in g if o is not j]
            if any(a + b == p for i, a in enumerate(rest) for b in rest[i + 1:]):
                parts = [o for q, o in g if o is not j]
                n += park(parts[0], j, "post that only adds up two other posts of the same office")

    # same office + same last date, and one title is the short form of the other ("WD posts" = "Web Developer")
    def words(j):
        org_w = set(_re.findall(r"[a-z]+", str(j.get("org") or "").lower()))
        gen = {"recruitment", "apply", "online", "offline", "for", "posts", "post", "vacancy", "vacancies", "notification",
               "out", "and", "the", "of", "in", "at", "to", "last", "date", "various", "other", "more", "walkin", "walk"}
        return [w for w in _re.findall(r"[A-Za-z]+", str(j.get("title") or "")) if w.lower() not in org_w and w.lower() not in gen]
    def short_of(a, b):
        ab = [w for w in a if w.isupper() and 2 <= len(w) <= 5 and w.lower() not in {x.lower() for x in b}]
        if not ab or len(a) > 2:
            return False
        bl = [w for w in b]
        for w in ab:
            ini = w.lower()
            if not any("".join(x[0].lower() for x in bl[i:i + len(ini)]) == ini for i in range(len(bl) - len(ini) + 1)):
                return False
        return True
    by_ol = {}
    for j in live:
        if j.get("hold"):
            continue
        org = _re.sub(r"[^a-z]", "", str(j.get("org") or "").lower())
        if len(org) >= 6:
            by_ol.setdefault((org, j["lastDate"]), []).append(j)
    for g in by_ol.values():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if a.get("hold") or b.get("hold"):
                    continue
                if a.get("startDate") and b.get("startDate") and str(a["startDate"])[:10] != str(b["startDate"])[:10]:
                    continue
                pa, pb = _re.sub(r"\D", "", str(a.get("posts") or "")), _re.sub(r"\D", "", str(b.get("posts") or ""))
                if pa and pb and pa != pb:
                    continue
                wa, wb = words(a), words(b)
                if short_of(wa, wb) or short_of(wb, wa):
                    keep, drop = sorted((a, b), key=score, reverse=True)
                    n += park(keep, drop, "same job, one title uses a short form")

    # one post of a bigger notice shown again on its own ("DIC UX Designer" when "DIC … 9 posts" lists
    # Senior Developer, UX Designer, Head - A&C …): the full notice stays, the single-post copy is parked
    import json as _json, os as _os
    here = _os.path.dirname(_os.path.abspath(__file__))
    def post_names(j):
        """names of posts in the vacancy table / 'Post Name(s)' line of the full details"""
        out = []
        try:
            with open(_os.path.join(here, "d", f"{int(j.get('id') or 0)}.json"), encoding="utf-8") as f:
                blocks = _json.load(f).get("b") or []
        except Exception:
            return out
        for bl in blocks:
            t = bl.get("t") if isinstance(bl, dict) else None
            if t and t.get("head") and any(_re.search(r"post|position|designation", str(h), _re.I) for h in t["head"]):
                ci = [i for i, h in enumerate(t["head"]) if _re.search(r"post|position|designation", str(h), _re.I)][0]
                ni = [i for i, h in enumerate(t["head"]) if _re.search(r"no\.?|number|vacanc|total|positions", str(h), _re.I) and i != ci]
                for r in t.get("rows") or []:
                    if len(r) > ci:
                        num = _re.sub(r"\D", "", str(r[ni[-1]])) if ni and len(r) > ni[-1] else ""
                        out.append((str(r[ci]), num))
            for k, v in (bl.get("kv") or []) if isinstance(bl, dict) else []:
                if isinstance(v, str) and _re.search(r"post name|name of (the )?posts?", str(k), _re.I):
                    out += [(x, "") for x in _re.split(r",|;| and ", v)]
        return out
    def norm(x):
        return " " + " ".join(_re.findall(r"[a-z0-9]+", str(x).lower())) + " "
    for g in by_ol.values():
        big = [j for j in g if not j.get("hold") and int(_re.sub(r"\D", "", str(j.get("posts") or "")) or 0) >= 2]
        for a in big:
            names = post_names(a)
            if len(names) < 2:
                continue
            pa = int(_re.sub(r"\D", "", str(a.get("posts"))))
            for b in g:
                if b is a or b.get("hold") or a.get("hold"):
                    continue
                if a.get("startDate") and b.get("startDate") and str(a["startDate"])[:10] != str(b["startDate"])[:10]:
                    continue
                pb = _re.sub(r"\D", "", str(b.get("posts") or ""))
                if pb and int(pb) >= pa:
                    continue
                role = norm(" ".join(words(b)))
                if len(role.strip()) < 2:
                    continue
                hit = [num for nm, num in names if role in norm(nm)]
                if hit and (not pb or pb in hit or str(int(pb)) in [h.lstrip("0") for h in hit]):
                    n += park(a, b, "single post that is already inside a bigger notice")
    return n
