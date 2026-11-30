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
        q["dateIssues"] = [x for x in q["dateIssues"] if isinstance(x, dict) and (x.get("own") or x.get("id") in ids)]
        q["stats"]["dateIssues"] = len(q["dateIssues"])
    q["stats"]["confirmedShown"] = shown
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(q, f, ensure_ascii=False, separators=(",", ":"))
    except OSError:
        pass
    return held, shown
