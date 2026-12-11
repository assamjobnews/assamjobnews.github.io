"""
office_match.py – office notice → job website post
==================================================
Owner's rule: nothing is posted straight from an office website. A notice read from an office
website (official_sources.py) waits until a JOB WEBSITE has written the same job; then that job
website's post is shown, with its own full details copied inside.

Every 6 hours each waiting office notice is searched on 12 job websites (their own search), and
every found post is opened and READ INSIDE. It counts as the same job only with hard proof:
  1. the job website's post links the SAME office document (same PDF / notice page), or
  2. it names the same advertisement number (e.g. "Advt No. 20/2026") and the same organisation.
Titles alone are never enough (many posts look alike: "Project Associate", "Admit Card" …).

When found: a new post is made from the job website's post (its title, its link, its dates, its
full article → d/<id>.json); the office notice itself is removed. Saved in office_match.json.
"""
import html
import json
import os
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeout
from datetime import datetime, timedelta, timezone

import cross_check as C
import date_check as D

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_NAME = "office_match.json"
OFFICIAL_SOURCE = "Official websites"
RECHECK_H = 6
MAX_PER_RUN = int(os.environ.get("JN_OFFICE_MAX") or 25)      # notices searched per run (the rest next run)
BUDGET_S = int(os.environ.get("JN_OFFICE_BUDGET") or 240)    # seconds for this search in one run (the rest next run)
SOURCES = [w["name"] for w in C.WITNESSES]                      # posts made here keep the job website's name (private)

_SKIP_WORDS = set("""notice list candidates candidate regarding post posts the for and of in at to on advt dated link download
provisional result results shortlisted selected notification interview admit card eligible non from with is are
invited applications application inviting indian citizens department dept engagement basis contractual one two
""".split())


def _norm(u):
    u = html.unescape(urllib.parse.unquote(str(u or ""))).lower().split("#")[0].split("?")[0].rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", u)


def _doc_key(link):
    """the office document part that a copy would contain (file name / long path) – None for a plain home page"""
    n = _norm(link)
    path = n.split("/", 1)[1] if "/" in n else ""
    if not path:
        return None
    name = path.rsplit("/", 1)[-1]
    if name.endswith(".pdf") and len(name) >= 10:
        return name
    return path if len(path) >= 25 else None


_ADVT = re.compile(r"(?i)\badv(?:t|ertisement)?\.?\s*(?:no\.?|number)?\s*[:.\-]?\s*([A-Z]{0,8}[\s:/\-_.]*\d{1,3}\s*[\s:/\-_(.]+\s*(?:20)?\d\d)\b")


def _advt_codes(*texts):
    """{"ISTRAC 2/2026", "20/2026" …} – the letters before the number (ISTRAC, URSC …) are part of the number"""
    out = set()
    for t in texts:
        t = urllib.parse.unquote(str(t or "")).replace("_", " ")
        for m in _ADVT.finditer(t):
            nums = re.findall(r"\d+", m.group(1))
            pre = "".join(re.findall(r"[A-Za-z]+", m.group(1).split(nums[0])[0] if nums else "")).upper()
            if len(nums) >= 2:
                yr = nums[-1] if len(nums[-1]) == 4 else "20" + nums[-1]
                out.add((pre + " " if pre else "") + f"{int(nums[-2])}/{yr}")
    return out


# what kind of news a title is – a job website post must be the SAME kind as the office notice
# (an office "admit card" notice is not the job website's old "apply online" post of that recruitment)
_KINDS = [("admit", r"admit\s*card|hall\s*ticket|call\s*letter|e-?admit"),
          ("result", r"result|selected|selection\s*list|final\s*list|merit\s*list|marks|score"),
          ("interview", r"interview\s*(schedule|date|list)|schedule\s*of\s*interview|shortlist|short-list|skill\s*test|document\s*verification"),
          ("key", r"answer\s*key"),
          ("change", r"extension|extended|corrigendum|addendum|cancel"),
          ("routine", r"routine|time\s*table|exam\s*(date|schedule|programme)")]


def _kind(t):
    t = str(t or "")
    return {k for k, rx in _KINDS if re.search(rx, t, re.I)}


def _org_words(j):
    t = j.get("title", "")
    org = t.split(":")[0] if ":" in t[:60] else (j.get("org") or "")
    return [w for w in re.findall(r"[a-z]{3,}", org.lower()) if w not in ("the", "and", "university", "assam")] or \
           [w for w in re.findall(r"[a-z]{3,}", org.lower())]


def _query(j):
    t = j.get("title", "")
    org = t.split(":")[0] if ":" in t[:60] else (j.get("org") or "")
    rest = t.split(":", 1)[1] if ":" in t[:60] else t
    words = [w for w in re.findall(r"[A-Za-z]{3,}", rest) if w.lower() not in _SKIP_WORDS and w.lower() not in C.STOP][:3]
    return (org + " " + " ".join(words)).strip()


def proof(off_job, cand_title, cand_html):
    """'doc' / 'advt' when the job website's post is surely about this office notice, else None"""
    link = off_job.get("offH") or off_job.get("off") or ""
    ko, kc = _kind(off_job.get("title")), _kind(cand_title)
    if ko != kc and not (ko and kc and ko & kc):
        return None                                    # different kind of news (apply online ≠ admit card ≠ result …)
    body = html.unescape(urllib.parse.unquote(cand_html or "")).lower()
    key = _doc_key(link)
    if key and key in body.replace("%20", " "):
        return "doc"
    codes = _advt_codes(off_job.get("title", ""), link)
    if codes:
        text = cand_title + " " + C.text_of(cand_html or "")
        orgw = _org_words(off_job)
        cc = _advt_codes(text)
        same = {c for c in codes & cc}
        if same and orgw and all(w in text.lower() for w in orgw):
            return "advt"
    return None


def _search(job):
    q = _query(job)
    hits = []
    for w in C.WITNESSES:
        try:
            items = C.search_witness(w, q)
        except Exception:
            continue
        for t, l, d, h in items:
            why = proof(job, t, h)
            if why:
                hits.append({"site": w["name"], "t": re.sub(r"\s+", " ", html.unescape(t)).strip(), "u": l, "day": d, "h": h, "why": why})
    return hits


def run(merged, here, make_id, find_posts, log=print):
    """Replaces office notices by the job website's post when one is found. Returns the new list."""
    path = os.path.join(here, CACHE_NAME)
    try:
        cache = json.load(open(path, encoding="utf-8"))
    except Exception:
        cache = {}
    now = datetime.now(IST)
    have = {j.get("id") for j in merged}
    offices = [j for j in merged if j.get("source") == OFFICIAL_SOURCE]
    due = [j for j in offices if (cache.get(str(j.get("id"))) or {}).get("ts", "") < (now - timedelta(hours=RECHECK_H)).isoformat()]
    due.sort(key=lambda j: j.get("posted") or "", reverse=True)
    due = due[:MAX_PER_RUN]
    found = {}
    late = 0
    if due:
        ex = ThreadPoolExecutor(6)
        futs = {ex.submit(_search, j): j for j in due}
        try:
            for f in as_completed(futs, timeout=BUDGET_S):     # time budget: a slow job website never holds up the robot
                j = futs[f]
                try:
                    hits = f.result()
                except Exception:
                    continue
                cache[str(j.get("id"))] = {"ts": now.isoformat(timespec="seconds"), "t": j.get("title", "")[:120],
                                           "hit": [{k: x[k] for k in ("site", "t", "u", "day", "why")} for x in hits[:3]]}
                if hits:
                    found[j.get("id")] = hits
        except FuturesTimeout:
            late = sum(1 for f in futs if not f.done())        # these are searched again in the next run
        ex.shutdown(wait=False, cancel_futures=True)
    # rich details of the new posts → read by rich_details.py (pre-made blocks, no download needed)
    rpath = os.path.join(here, "rich_details_pre.json")
    try:
        pre = json.load(open(rpath, encoding="utf-8"))
    except Exception:
        pre = {}
    out, made, gone = [], 0, 0
    try:
        import rich_details as R
    except Exception:
        R = None
    for j in merged:
        hits = found.get(j.get("id"))
        if not hits:
            out.append(j)
            continue
        hits.sort(key=lambda x: (x["why"] != "doc", x["day"] or ""), reverse=False)
        h = hits[0]
        nid = make_id(h["u"])
        gone += 1
        if nid in have:
            continue                                     # that job website post is already on the list
        page = h["h"]
        dates = D.read_dates(page, h["t"])
        cat = j.get("category") or "notify"
        last = (dates.get("last") or dates.get("reg") or dates.get("walkin") or [None])[0]
        if last and last < now.date().isoformat() and cat in ("govt", "private", "admission", "scholarship", "entrance"):
            out.append(j)                                # the job website's post is about an old, closed recruitment
            gone -= 1
            continue
        new = {
            "id": nid, "title": h["t"][:200], "org": j.get("org") or "", "location": j.get("location") or "",
            "posts": find_posts(h["t"], C.text_of(page)[:30000]), "lastDate": last or "—", "category": cat,
            "posted": h["day"] or now.date().isoformat(),
            "postedAt": (h["day"] + "T09:00:00+05:30") if h["day"] else now.isoformat(timespec="seconds"),
            "applyLink": h["u"], "source": h["site"], "auto": True, "firstSeen": now.isoformat(timespec="seconds"),
            "off": j.get("offH") or j.get("off"), "offPre": j.get("offH") or j.get("off"), "offO": j.get("offH") or j.get("off"), "fromOffice": j.get("id"),
            "details": {"Organization": j.get("org") or "", "Official Website": urllib.parse.urlsplit(j.get("offH") or j.get("off") or "").hostname or "",
                        "Source": h["site"]},
        }
        if dates.get("start"):
            new["startDate"] = dates["start"][0]
        if R:
            try:
                b = R.blocks_from(page, h["t"])
                if R.size_ok(b):
                    pre[str(nid)] = {"u": h["u"], "b": b}
            except Exception:
                pass
        out.append(new)
        have.add(nid)
        made += 1
        log(f"  office notice found on {h['site']} ({'same document' if h['why'] == 'doc' else 'same advertisement no.'}): {h['t'][:70]}")
    keep = {str(j.get("id")) for j in out}
    cache = {k: v for k, v in cache.items() if k in keep or v.get("hit")}
    pre = {k: v for k, v in pre.items() if k in keep}
    for p, d in ((path, cache), (rpath, pre)):
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
        except OSError:
            pass
    log(f"Office → job website: {len(offices)} office notices waiting · {len(due)} searched on {len(C.WITNESSES)} job websites now"
        f" · {gone} found (proof: same document / advt no.) · {made} new posts from job websites"
        + (f" · {late} not finished in {BUDGET_S} s (slow websites) – next run" if late else ""))
    return out
