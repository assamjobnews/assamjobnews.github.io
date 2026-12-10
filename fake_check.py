#!/usr/bin/env python3
"""
Fake / scam job checker for JobNews
-----------------------------------
Every automatic job gets a safety score (0-100) from many signals:

  + official website is a government / university / known official site
  + the same news is found on 2 or more job websites
  + the organisation is a well-known recruiter
  - scam words (joining fee, security deposit, pay by UPI, earn per day, job guarantee …)
  - short links (bit.ly …), personal e-mail (gmail / yahoo) for a govt job
  - very new website (domain registered in the last 6 months – checked with RDAP)
  - cheap / throw-away website endings (.xyz, .top …) or copy-cat govt names
  - words / websites that the owner blocked in admin.html

  score >= 75  → "verified"  (✅ shown on the website)
  45 … 74      → "ok"
  30 … 44      → "check"     (⚠️ "verify first" shown on the website)
  below 30     → "fake"      → removed automatically (owner can restore it)

No checker can be 100 % sure. The owner always has the last word:
"hidden" ids are always removed, "allowed" ids are always kept.
Only uses the Python standard library.
"""
import json
import re
import time
import urllib.request
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))

GOV_SUFFIXES = (".gov.in", ".nic.in", ".gov", ".ac.in", ".edu.in", ".res.in", ".mil.in", ".gov.in.", ".ernet.in")
KNOWN_OFFICIAL = {
    "iffco.in", "iffco-recruitments.in",          # IFFCO careers portal (linked from IFFCO's own advertisement PDF, checked 10 Dec 2026)
    "sbi.co.in", "bank.sbi", "ibps.in", "bankofbaroda.in", "pnbindia.in", "canarabank.com", "unionbankofindia.co.in",
    "bankofindia.co.in", "indianbank.in", "iob.in", "centralbankofindia.co.in", "ucobank.com", "idbibank.in",
    "licindia.in", "newindia.co.in", "nationalinsurance.nic.co.in", "ongcindia.com", "iocl.com", "ntpc.co.in",
    "bhel.com", "gailonline.com", "oil-india.com", "nhpcindia.com", "coalindia.in", "hal-india.co.in", "bel-india.in",
    "bemlindia.in", "powergrid.in", "sail.co.in", "nrl.co.in", "aai.aero", "nabard.org", "rbi.org.in", "sidbi.in",
    "cdac.in", "becil.com", "aiimsexams.ac.in", "ncs.gov.in", "slprbassam.in", "sebaonline.org", "nhm.assam.gov.in",
    "konkanrailway.com", "dmrc.org", "airindia.com", "cochinshipyard.in", "mazagondock.in", "grse.in", "nlcindia.in",
    "hpcl.co.in", "bharatpetroleum.in", "eil.co.in", "rites.com", "ircon.org", "nbccindia.in", "nmdc.co.in",
    "aweil.in", "bel-thales.in", "ecil.co.in", "isro.gov.in", "drdo.gov.in", "barc.gov.in",
}
AGGREGATORS = {"freejobalert.com", "indgovtjobs.in", "govtjobsblog.in", "assamjobalert.com", "dailyassamjob.in",
               "gyaanjob.com", "nenow.in", "sarkariresult.com", "sarkariyojana.com", "jobassam.in"}
SHORTENERS = re.compile(r"\b(bit\.ly|tinyurl\.com|cutt\.ly|t\.ly|shorturl\.at|rb\.gy|is\.gd|goo\.gl|ow\.ly|tiny\.cc|rebrand\.ly|shorte\.st)\b", re.I)
CHEAP_TLDS = (".xyz", ".top", ".online", ".site", ".buzz", ".click", ".live", ".icu", ".club", ".shop", ".work", ".rest", ".fun", ".monster", ".cfd", ".sbs")
COPYCAT = re.compile(r"gov|sarkari|naukri|bharti|recruit|yojana|rojgar|vacanc", re.I)
KNOWN_ORG = re.compile(
    r"\b(SSC|UPSC|IBPS|RRB|RRC|Railway|SBI|LIC|NTPC|ONGC|ISRO|DRDO|AIIMS|IIT|IIM|NIT|IISER|KVS|NVS|Army|Navy|Air Force|BSF|CRPF|"
    r"CISF|ITBP|SSB|Assam Rifles|Coast Guard|India Post|APSC|SLPRB|SEBA|AHSEC|ASSEB|DHS|NHM|High Court|District Court|"
    r"University|Bank|Oil India|NRL|BHEL|HAL|GAIL|Coal India|NHPC|NABARD|RBI|SEBI|ESIC|EPFO|ICAR|CSIR|BEL|BEML|Police|PSC|"
    r"Municipal|Zilla Parishad|Medical College|Directorate|Ministry|Public Service Commission|Selection Board|ICMR|EdCIL|"
    r"Indian Institute|National Institute|Central University|Anganwadi|Court|Cantonment|Kendriya|Navodaya)\b", re.I)

# (pattern, penalty, reason) – searched in title + summary
RED_FLAGS = [
    (r"joining fee|registration fee (?:for|to get) (?:the )?(?:job|offer)|processing fee (?:for|to get) (?:the )?(?:job|offer|appointment)", 40, "Asks for a joining / processing fee"),
    (r"security deposit|refundable deposit|caution money for (?:job|joining)", 40, "Asks for a security deposit"),
    (r"(?:pay|send|transfer)\b.{0,40}\b(?:upi|phonepe|phone pe|paytm|g ?pay|google pay)\b|(?:upi|phonepe|paytm|google pay)\b.{0,30}\b(?:fee|charge|payment for job)", 40, "Asks to pay money by UPI / PhonePe / Paytm"),
    (r"earn\s*(?:rs\.?|₹|inr)?\s*[\d,]+\s*(?:\+\s*)?(?:per|a|/|every)\s*(?:day|daily|hour|week)|daily (?:income|earning|payout)", 35, "Promises easy daily earnings"),
    (r"(?:like|subscribe|rate|review)\b.{0,30}\b(?:earn|paid|money)|telegram task|task based (?:job|earning)|prepaid task", 40, "Task / like-and-earn scam pattern"),
    (r"\b100\s*%\s*(?:job|placement|selection)\b|job guarantee|guaranteed (?:govt |government )?job|money back guarantee", 35, "Promises a guaranteed job"),
    (r"backdoor (?:entry|job|recruitment)|setting (?:job|naukri)|direct (?:joining|appointment) (?:after|on) payment|pay after selection", 40, "Backdoor / pay-for-job offer"),
    (r"investment (?:required|plan|needed)|invest (?:rs|₹)|mlm\b|network marketing|chain marketing", 30, "Asks for investment / MLM"),
    (r"work from home\b.{0,40}\b(?:earn|income|per day)|part[ -]?time job\b.{0,40}\b(?:earn|income|per day)|data entry\b.{0,30}\b(?:earn|per day|per page)", 25, "Work-from-home earning offer"),
    (r"no interview|without (?:any )?(?:exam|interview)\b.{0,25}\b(?:direct|permanent|confirm)", 12, "No exam / no interview direct job claim"),
    (r"whatsapp (?:no|number|on)\b.{0,30}\b(?:apply|send (?:cv|resume|documents)|for job)|send (?:cv|resume|documents) (?:on|to) whatsapp", 15, "Apply by WhatsApp number"),
    (r"urgent(?:ly)? (?:hiring|requirement)\b.{0,40}\b(?:call|whatsapp)|limited seats? (?:left|only)|hurry up", 10, "Pressure words (urgent / limited seats)"),
]
RED_FLAGS = [(re.compile(p, re.I), pen, why) for p, pen, why in RED_FLAGS]
PERSONAL_MAIL = re.compile(r"[\w.+-]+@(?:gmail|yahoo|rediffmail|hotmail|outlook|ymail)\.com", re.I)


def host_of(site):
    s = (site or "").strip().lower()
    s = re.sub(r"^[a-z]+://", "", s).split("/")[0].split(":")[0]
    return re.sub(r"^www\.", "", s).strip(".")


def registrable(host):
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in ("co.in", "org.in", "net.in", "gen.in", "firm.in", "ind.in", "nic.co.in"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def is_gov(host):
    return any(("." + host).endswith(s) for s in GOV_SUFFIXES)


def is_known(host):
    return any(host == k or host.endswith("." + k) for k in KNOWN_OFFICIAL)


def domain_age_days(dom, cache, budget, log=print):
    """Days since the domain was registered, from RDAP (cached). None if unknown."""
    now = datetime.now(timezone.utc)
    c = cache.get(dom)
    if c:
        try:
            checked = datetime.fromisoformat(c["checked"])
            fresh = (now - checked).days < (60 if c.get("reg") else 3)
        except Exception:
            fresh = False
        if fresh:
            if not c.get("reg"):
                return None
            return (now - datetime.fromisoformat(c["reg"].replace("Z", "+00:00"))).days
    if budget[0] <= 0:
        return None
    budget[0] -= 1
    reg = None
    try:
        req = urllib.request.Request("https://rdap.org/domain/" + dom, headers={"User-Agent": "JobNews fake-checker", "Accept": "application/rdap+json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8", "ignore"))
        for ev in data.get("events", []):
            if ev.get("eventAction") == "registration":
                reg = ev.get("eventDate")
    except Exception as e:
        log(f"  · RDAP {dom}: {str(e)[:60]}")
        if "429" in str(e):           # rate-limited: try again next run, do not remember a failure
            budget[0] = 0
            return None
    time.sleep(0.7)
    cache[dom] = {"reg": reg, "checked": now.isoformat(timespec="seconds")}
    if not reg:
        return None
    try:
        return (now - datetime.fromisoformat(reg.replace("Z", "+00:00"))).days
    except Exception:
        return None


def title_key(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())[:50]


def score_job(job, seen_in, opts, cache, budget, log=print):
    d = job.get("details") or {}
    text = " ".join([job.get("title", ""), job.get("org", ""), str(d.get("Summary", ""))])
    score, good, bad = 50, [], []
    strong = False

    # 1. official website
    host = host_of(d.get("Official Website", ""))
    if host and registrable(host) in AGGREGATORS:
        host = ""
    if job.get("official") and host:
        # read by us directly from the official website's own notice page (official_sources.py)
        score += 35; good.append(f"Taken directly from the official website ({host})")
    elif host:
        if is_gov(host):
            score += 30; good.append(f"Official website is a government / university site ({host})")
        elif is_known(host):
            score += 30; good.append(f"Official website is a known official site ({host})")
        else:
            if host.endswith(CHEAP_TLDS):
                score -= 20; bad.append(f"Website ending is often used by fake sites ({host})")
            if COPYCAT.search(registrable(host)):
                score -= 15; bad.append(f"Website name looks like a copy of a govt site, but it is not .gov.in ({host})")
            age = domain_age_days(registrable(host), cache, budget, log)
            if age is not None and age < 180:
                score -= 30; bad.append(f"Website is very new – registered {age} days ago ({registrable(host)})")
            elif age is not None and age > 3 * 365:
                score += 5; good.append(f"Website is old and established ({registrable(host)}, {age // 365} years)")

    # 2. confirmed by other websites
    n = len(seen_in.get(title_key(job.get("title")), ()))
    if n >= 2:
        score += 10; good.append(f"Same news found on {n} job websites")

    # 3. well-known organisation
    if KNOWN_ORG.search(job.get("title", "") + " " + job.get("org", "")):
        score += 10; good.append("Well-known recruiting organisation")

    # 4. scam words
    for rx, pen, why in RED_FLAGS:
        if rx.search(text):
            score -= pen; bad.append(why)
            strong = strong or pen >= 30
    if SHORTENERS.search(text + " " + str(job.get("applyLink", ""))):
        score -= 30; bad.append("Uses a short link (bit.ly etc.) that hides the real website"); strong = True
    if job.get("category") == "govt" and PERSONAL_MAIL.search(text):
        score -= 20; bad.append("Govt job but asks to apply to a personal e-mail (gmail / yahoo)")

    # 5. owner's block lists
    low = (text + " " + str(job.get("applyLink", "")) + " " + host).lower()
    for w in opts["blockWords"]:
        if w and w in low:
            score -= 100; bad.append(f"Contains a word you blocked: “{w}”"); strong = True
    for b in opts["blockDomains"]:
        if b and b in low:
            score -= 100; bad.append(f"From a website you blocked: {b}"); strong = True

    score = max(0, min(100, score))
    level = "verified" if score >= 75 and not bad else "ok" if score >= 45 else "check" if score >= 30 else "fake"
    if level == "verified" and bad:
        level = "ok"
    # only remove automatically when the evidence is strong: a scam phrase / blocked item, or 2+ warning signs
    if level == "fake" and not (strong or len(bad) >= 2):
        level = "check"
    return score, level, bad + good


def load_opts(st):
    def lst(k):
        v = st.get(k) if isinstance(st, dict) else None
        return [str(x).strip().lower() for x in (v or []) if str(x).strip()][:200]
    def ids(k):
        out = set()
        for x in (st.get(k) or []) if isinstance(st, dict) else []:
            try:
                out.add(int(x))
            except Exception:
                pass
        return out
    return {
        "autoDelete": (st or {}).get("autoDeleteFake", True) is not False,
        "strict": (st or {}).get("strictFakeCheck", False) is True,
        "blockWords": lst("blockWords"),
        "blockDomains": [host_of(x) or x for x in lst("blockDomains")],
        "hidden": ids("hiddenJobs"),
        "allowed": ids("allowedJobs"),
    }


def check_jobs(jobs, all_items, raw_settings, cache, prev_flagged, log=print):
    """Returns (kept_jobs, flagged_dict). Adds job["trust"] = {s, l, r}."""
    opts = load_opts(raw_settings or {})
    seen_in = {}
    for j in all_items:
        seen_in.setdefault(title_key(j.get("title")), set()).add(j.get("source"))
    budget = [12]                     # at most 12 new RDAP look-ups per run
    now = datetime.now(IST).isoformat(timespec="minutes")
    kept, removed, check = [], [], []
    cut = 45 if opts["strict"] else 30
    prev_date = {(r.get("job") or {}).get("id"): r.get("date") for r in (prev_flagged or {}).get("removed", [])}
    for j in jobs:
        jid = j.get("id")
        if jid in opts["hidden"]:
            removed.append({"by": "owner", "reasons": ["Removed by you"], "score": None, "job": j, "date": prev_date.get(jid) or now})
            continue
        s, lvl, reasons = score_job(j, seen_in, opts, cache, budget, log)
        if jid in opts["allowed"]:
            lvl = "verified" if lvl == "verified" else "ok"
            reasons = ["Marked genuine by you"] + [r for r in reasons if not r.startswith("Contains a word") and not r.startswith("From a website")]
            s = max(s, 45)
        j["trust"] = {"s": s, "l": lvl, "r": reasons[:4]}
        removable = lvl == "fake" or (opts["strict"] and lvl == "check")
        if s < cut and removable and opts["autoDelete"] and jid not in opts["allowed"]:
            removed.append({"by": "auto", "reasons": reasons[:5], "score": s, "job": j, "date": prev_date.get(jid) or now})
            continue
        if lvl in ("check", "fake"):
            check.append({"id": jid, "title": j.get("title"), "source": j.get("source"), "link": j.get("applyLink"), "score": s, "reasons": reasons[:5]})
        kept.append(j)

    # keep earlier removals (so the owner can still restore them) – max 60 days / 200 items
    ids_now = {r["job"].get("id") for r in removed}
    limit = (datetime.now(IST) - timedelta(days=60)).isoformat()
    for r in (prev_flagged or {}).get("removed", []):
        jid = (r.get("job") or {}).get("id")
        if jid in ids_now or jid in opts["allowed"] or not jid or r.get("date", "") < limit:
            continue
        if r.get("by") == "owner" and jid not in opts["hidden"]:
            continue                  # owner un-hid it
        if any(k.get("id") == jid for k in kept):
            continue
        removed.append(r); ids_now.add(jid)
    removed = removed[:200]
    stats = {"checked": len(jobs), "verified": sum(1 for j in kept if j["trust"]["l"] == "verified"),
             "ok": sum(1 for j in kept if j["trust"]["l"] == "ok"), "check": len(check),
             "removed": len(removed)}
    return kept, {"stats": stats, "check": check, "removed": removed}


def restore_allowed(prev_flagged, raw_settings, present_ids):
    """Jobs the owner marked 'not fake' that are no longer in any feed – bring them back from flagged.json."""
    opts = load_opts(raw_settings or {})
    out = []
    for r in (prev_flagged or {}).get("removed", []):
        j = r.get("job") or {}
        if j.get("id") in opts["allowed"] and j.get("id") not in present_ids:
            out.append(j)
    return out
