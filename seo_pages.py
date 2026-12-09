"""
Google-friendly pages (SEO).

For every job in jobs.json this makes its own small HTML page  job/<title>-<id>.html  with:
  * a clear title + description for Google, canonical link, social-share tags
  * Google "JobPosting" data (open govt / private jobs) → can appear in Google's job search box
  * breadcrumb data, key facts, how-to-apply steps, important dates & links, safety check, FAQ,
    and links to related jobs (helps Google find every page)
It also writes sitemap.xml (list of all pages for Google) and robots.txt.

    python3 seo_pages.py            # build into this folder (for the local server)
    python3 seo_pages.py public     # build into ./public (GitHub workflow)

Website address: config.js → siteUrl, or a CNAME file, or (on GitHub) https://<user>.github.io/<repo>/
"""
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
IST = timezone(timedelta(hours=5, minutes=30))
STATIC_PAGES = ["", "tools.html", "guides.html", "guide-apply-online.html", "guide-documents.html",
                "guide-fake-jobs.html", "guide-photo-size.html", "about.html", "contact.html",
                "privacy.html", "disclaimer.html", "terms.html"]
CAT = {"govt": ("Govt Job", "government job"), "private": ("Private Job", "private job"),
       "result": ("Result", "result"), "admit": ("Admit Card", "admit card"),
       "notify": ("Notification", "notification"), "admission": ("Admission", "admission notice"),
       "scholarship": ("Scholarship", "scholarship"), "entrance": ("Entrance Exam", "entrance exam update"),
       "scheme": ("Scheme", "scheme update"), "examdate": ("Exam Date", "exam date / schedule"),
       "syllabus": ("Syllabus", "syllabus"), "qpaper": ("Answer Key / Question Paper", "answer key / question paper"),
       "competitive": ("Competitive Exam", "study note")}
e = lambda s: html.escape(str(s if s is not None else ""), quote=True)


def slug(job):
    s = re.sub(r"[^a-z0-9]+", "-", str(job.get("title", "")).lower()).strip("-")[:70].rstrip("-") or "job"
    return f"job/{s}-{int(job.get('id', 0))}.html"


def site_name(src=HERE):
    m = re.search(r'\bname:\s*"([^"]*)"', _read(os.path.join(src, "config.js")))
    return (m.group(1) if m else "") or "JobNews"


def site_url(src=HERE):
    m = re.search(r'\bsiteUrl:\s*"([^"]*)"', _read(os.path.join(src, "config.js")))
    url = (m.group(1).strip() if m else "")
    if not url:
        url = (os.environ.get("SITE_URL") or "").strip()                 # GitHub → Settings → Variables → SITE_URL
    if not url:
        cname = _read(os.path.join(src, "CNAME")).strip()
        if cname:
            url = "https://" + cname
    if not url and os.environ.get("GITHUB_REPOSITORY"):
        owner, repo = os.environ["GITHUB_REPOSITORY"].split("/", 1)
        url = f"https://{owner.lower()}.github.io/" if repo.lower() == f"{owner.lower()}.github.io" else f"https://{owner.lower()}.github.io/{repo}/"
    if url and not re.match(r"^https?://[^\s/]+\.[^\s/]+", url):
        return ""
    return (url.rstrip("/") + "/") if url else ""


def _read(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def _d(iso):
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def _nice(iso):
    d = _d(iso)
    return d.strftime("%d %B %Y").lstrip("0") if d else "Not announced / see notice"


def _host(u):
    u = str(u or "").strip()
    m = re.match(r"^(?:https?://)?([a-z0-9.-]+\.[a-z]{2,})", u, re.I)
    if not m:
        return ""
    h = m.group(1).lower()
    parts = h.split(".")
    # "B.Com", "M.Sc", "B.Tech" etc. are degrees, not websites
    if len(parts) == 2 and len(parts[0]) <= 2 and not u.lower().startswith("http"):
        return ""
    return h


def _safe_url(u):
    u = str(u or "").strip()
    return u if re.match(r"^https?://", u, re.I) else "#"


CANCEL_RX = re.compile(r"\b(cancell?ed|withdrawn|scrapped)\b", re.I)
REOPEN_RX = re.compile(r"\b(re-?advertis\w*|re-?open\w*|fresh\s+notification)\b", re.I)


def cancelled(j):
    """'Recruitment 2026 (Cancelled) – Notification Withdrawn': the office cancelled it – never an open job"""
    t = str(j.get("title") or "")
    return bool(CANCEL_RX.search(t)) and not REOPEN_RX.search(t)


def _summary(j, today):
    org = j.get("org") or "The organisation"
    cat = j.get("category", "govt")
    word = CAT.get(cat, ("Update", "update"))[1]
    loc = j.get("location") or ""
    posts = j.get("posts") if j.get("posts") not in (None, "", "—") else ""
    last = _d(j.get("lastDate"))
    posted = _d(j.get("posted"))
    s = [f"{org} has published a new {word}" + (f" for {posts} posts" if posts and cat in ('govt', 'private') else "")
         + (f" ({loc})" if loc and loc != "All India" else (" (all India)" if loc == "All India" else "")) + "."]
    if posted:
        pass                                    # owner: the date we posted it is not shown
    if cat in ("govt", "private") and cancelled(j):
        s.append("❌ The office has cancelled / withdrawn this recruitment notification – do not apply or pay any fee. Read the official notice for details.")
    elif cat in ("govt", "private", "admission", "scholarship") and last and j.get("auto") and (j.get("dv") or 0) < 1:
        s.append(f"The last date we found is {_nice(last.isoformat())}, but it could not be confirmed – please check it in the official notice.")
    elif cat in ("govt", "private", "admission", "scholarship"):
        if last and last >= today:
            n = (last - today).days
            s.append(f"The last date to apply is {_nice(last.isoformat())}" + (" – that is today." if n == 0 else f" – {n} day{'s' if n != 1 else ''} left."))
        elif last:
            s.append(f"The last date ({_nice(last.isoformat())}) is over, so applications are closed.")
        else:
            s.append("The last date is given in the official notice – open it and note the date.")
    elif cat == "result":
        s.append("Candidates who appeared can check their result / selection list from the official link below.")
    elif cat == "admit":
        s.append("Candidates can download their admit card / call letter from the official link below. Keep a printed copy for the exam day.")
    elif cat in ("notify", "examdate", "scheme"):
        s.append("Read the official notice below for the full details, dates and instructions.")
    elif cat == "entrance":
        s.append("Check the eligibility, important dates and exam pattern in the official notice before you register.")
    elif cat == "syllabus":
        s.append("Download the syllabus and exam pattern from the official link below and plan your study topic by topic.")
    elif cat == "qpaper":
        s.append("Match your answers with the official key / paper from the link below. If you find a mistake, raise an objection before the last date.")
    elif cat == "competitive":
        s.append("Use this note for revision before your competitive exam.")
    if j.get("official"):
        s.append(f"We took this notice directly from the official website of {org}.")
    return " ".join(s)


def _steps(j, host):
    cat = j.get("category", "govt")
    site = f"the official website ({host})" if host else "the official website"
    if cat == "result":
        return [f"Open {site} or the result link given below.", "Find the result / selection list for this exam.",
                "Enter your roll number / registration number if asked, or search your name in the PDF (Ctrl+F).",
                "Download and keep a copy for document verification."]
    if cat == "admit":
        return [f"Open {site} or the admit card link given below.", "Log in with your registration number and date of birth / password.",
                "Check your name, photo, exam date, time and centre carefully.", "Download and print the admit card. Carry a valid photo ID to the exam."]
    if cat == "syllabus":
        return [f"Open {site} or the syllabus link given below.", "Download the syllabus / exam pattern PDF.",
                "Make a topic list and a daily study plan.", "Practise previous year question papers for the same exam."]
    if cat == "qpaper":
        return ["Open the answer key / question paper from the link below.", "Match your answers and count your likely marks.",
                "If an answer looks wrong, raise an objection with proof before the last date (fee, if any, is given in the notice).",
                f"Watch {site} for the final key and result."]
    if cat == "entrance":
        return ["Read the official information bulletin / prospectus fully.", f"Register on {site} with your own mobile number and e-mail.",
                "Fill the form, upload photo and signature (use our free Photo Tools) and pay the fee before the last date.",
                "Download the confirmation page, then watch for the admit card and exam date."]
    if cat in ("notify", "examdate", "scheme", "competitive"):
        return ["Open the official notice from the link below.", "Read the dates, venue and instructions carefully.",
                "Note any documents you must bring or submit.", f"Visit {site} again for later updates."]
    return ["Read the official notification fully – eligibility, age limit, fee and selection process.",
            f"Open the apply link / {site} given below.", "Register with a working mobile number and e-mail, then fill the form carefully.",
            "Upload photo and signature in the asked size (use our free Photo Tools), pay the fee if any, and submit before the last date.",
            "Download / print the final application form for your records."]


def _faq(j, host, today):
    cat = j.get("category", "govt")
    org = j.get("org") or "the organisation"
    q = []
    last = _d(j.get("lastDate"))
    if cat in ("govt", "private"):
        q.append(("What is the last date to apply?", f"The last date is {_nice(last.isoformat())}." if last else "The last date is written in the official notification. Please check it before applying."))
        if j.get("posts") not in (None, "", "—"):
            q.append(("How many posts are there?", f"There are {j['posts']} posts as per the notice."))
        q.append(("Where can I apply?", f"Apply only on the official website{(' (' + host + ')') if host else ''} or through the official link given on this page."))
    if cat == "result":
        q.append(("How can I check the result?", f"Open the official result link on this page or the website of {org}, then search with your roll number or name."))
    if cat == "admit":
        q.append(("How do I download the admit card?", "Open the official link on this page and log in with your registration number and date of birth / password."))
    q.append(("Is this news genuine?", "We check every post automatically for fake / scam signs (official website, website age, money requests). "
              "Still, always confirm on the official website. Never pay money to anyone who promises a job."))
    return q


CSS = """*{box-sizing:border-box}body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;background:#f4f6fb;color:#1f2937;line-height:1.6}
a{color:#1b3a6b}.wrap{max-width:860px;margin:0 auto;padding:0 16px}header{background:#1b3a6b;color:#fff}header .wrap{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;gap:10px;flex-wrap:wrap}
header a{color:#fff;text-decoration:none}.logo{font-weight:800;font-size:1.3rem}.logo em{font-style:normal;color:#f59e0b}nav a{margin-left:12px;font-size:.92rem;opacity:.92}
.crumb{font-size:.84rem;color:#6b7280;margin:14px 0 6px}.crumb a{color:#6b7280}main{padding-bottom:30px}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:14px;padding:18px 20px;margin:14px 0}h1{font-size:1.45rem;line-height:1.3;margin:4px 0 6px;color:#12294d}
h2{font-size:1.12rem;margin:0 0 10px;color:#12294d}.org{color:#4b5563;font-weight:600}.tags span{display:inline-block;font-size:.74rem;font-weight:700;padding:3px 9px;border-radius:7px;margin:8px 6px 0 0;background:#e0e7ff;color:#3730a3}
.tags .ok{background:#dcfce7;color:#166534}.tags .warn{background:#fef3c7;color:#92400e}.tags .closed{background:#fee2e2;color:#991b1b}
table{width:100%;border-collapse:collapse;font-size:.94rem}td,th{border:1px solid #e5e7eb;padding:8px 10px;text-align:left;vertical-align:top}th{background:#f8fafc;width:38%;font-weight:600}
.btns{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}.btn{display:inline-block;padding:11px 18px;border-radius:10px;font-weight:700;text-decoration:none}.b1{background:#059669;color:#fff}.b2{background:#eef2ff;color:#1b3a6b}.dis{background:#e5e7eb;color:#6b7280}
ol{padding-left:20px;margin:0}li{margin:4px 0}.safe{background:#f0fdf4;border-color:#bbf7d0}.warnbox{background:#fffbeb;border-color:#fde68a}.faq b{display:block;margin-top:10px}
.rel a{display:block;padding:8px 0;border-bottom:1px solid #f1f5f9;text-decoration:none}.rel small{color:#6b7280}footer{background:#12294d;color:#cbd5e1;font-size:.85rem;padding:18px 0;text-align:center}footer a{color:#cbd5e1;margin:0 6px}
@media(max-width:600px){h1{font-size:1.2rem}nav a{margin-left:8px}.card{padding:14px}}"""


JD_CSS = (".jd{display:grid;gap:5px;margin:12px 0;padding:10px 14px;border:1px solid #e5e7eb;border-radius:10px;background:#f8fafc;font-size:.95rem;line-height:1.45}"
          ".jd-r{display:flex;flex-wrap:wrap;gap:3px 10px}.jd-k{min-width:120px;color:#64748b;font-weight:600}.jd b{color:#111827}.jd-last b{color:#dc2626}")
FD_CSS = (".fd{color:#4b5563;line-height:1.75;font-size:1rem;min-width:0;max-width:100%}.fd p,.fd li{overflow-wrap:anywhere}.fd-tw{max-width:100%}.fd-tw table.kv td{overflow-wrap:anywhere}"
          ".fd-tw td{max-width:420px}.fd p{text-align:justify;margin:0 0 14px}"
          ".fd-h{background:#dc2626;color:#fff!important;font-weight:800;font-size:1.08rem;line-height:1.35;padding:11px 14px;margin:22px 0 14px;border-radius:0}"
          ".fd-kvp b{color:#111827}.fd-tw{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 0 16px}"
          ".fd-tw table{border-collapse:collapse;width:100%;margin:0;border:1.5px solid #4b5563;border-radius:0;overflow:visible}"
          ".fd-tw th,.fd-tw td{border:1.5px solid #4b5563;padding:10px 12px;text-align:left;vertical-align:middle;color:#4b5563;background:#fff;overflow-wrap:normal;word-break:normal}"
          ".fd-tw th{background:#f3f4f6!important;color:#111827;font-weight:700;white-space:nowrap}.fd-tw tr.b td{background:#f3f4f6;color:#111827;font-weight:700}"
          ".fd-tw table.kv td:first-child{color:#111827;font-weight:700;width:36%;min-width:110px}"
          ".fd a{color:#dc2626;font-weight:600;text-decoration:none;overflow-wrap:anywhere}.fd a.s{white-space:nowrap}.fd-soon{color:#dc2626;font-weight:600}.fd-l{padding-left:22px}.fd-l li{margin:5px 0}"
          "h3.fd-h{font-size:1rem;background:#fef2f2;color:#991b1b!important;border-left:5px solid #dc2626}"
          "@media(max-width:560px){.fd-h{font-size:1rem;padding:10px 12px}.fd-tw th,.fd-tw td{padding:9px 10px}}")


BOLD_TR = '<tr class="b">'


def _fd_cell(c):
    if isinstance(c, list) and len(c) == 2:
        u = _safe_url(c[1])
        cls = ' class="s"' if len(str(c[0] or "Click Here")) <= 24 else ""
        return f'<a{cls} href="{e(u)}" target="_blank" rel="noopener nofollow">{e(c[0] or "Click Here")}</a>' if u else e(c[0])
    return e(c)


def _whatsapp(src=HERE):
    m = re.search(r'\bwhatsapp:\s*"([^"]*)"', _read(os.path.join(src, "config.js")))
    u = (m.group(1).strip() if m else "")
    return u if u.startswith("https://") else ""


def _app_rows():
    wa = _whatsapp()
    cell = f'<a class="s" href="{e(wa)}" target="_blank" rel="noopener">Click Here</a>' if wa else '<span class="fd-soon" data-wa>Coming Soon</span>'
    return (f"<tr><td>WhatsApp Channel</td><td>{cell}</td></tr><tr><td>Install Mobile App</td><td>"
            '<a href="#" class="s" data-app="android">Android</a> | <a href="#" class="s" data-app="ios">iOS</a></td></tr>')


def _is_link_table(x):
    kv = x.get("kv") or []
    n = sum(1 for r in kv if isinstance(r[1], list))
    return bool(x.get("tb") and kv and (n >= 2 or (n >= 1 and any(re.search(r"(?i)official", str(r[0])) and isinstance(r[1], list) for r in kv)))
                and not any(re.search(r"(?i)whats\s*app|mobile\s*app", str(r[0])) for r in kv))


def _link_table(rows):
    at = next((i for i, r in enumerate(rows) if re.match(r"(?i)official\s*(web\s*site|site|portal)", str(r[0]))), len(rows))
    soon = lambda v: isinstance(v, str) and re.match(r"(?i)(coming|available|link\s+activ|activate)", v.strip())
    tr = lambda r: f"<tr><td>{e(r[0])}</td><td>{f'<span class=fd-soon>{e(r[1])}</span>' if soon(r[1]) else _fd_cell(r[1])}</td></tr>"
    return ('<div class="fd-tw"><table class="kv"><tbody>' + "".join(tr(r) for r in rows[:at]) + _app_rows()
            + "".join(tr(r) for r in rows[at:]) + "</tbody></table></div>")


APP_JS = """<script>
document.addEventListener("DOMContentLoaded",function(){var c=window.SITE_CONFIG||{};if(/^https:\\/\\//i.test(c.whatsapp||""))document.querySelectorAll("[data-wa]").forEach(function(s){var a=document.createElement("a");a.href=c.whatsapp;a.target="_blank";a.rel="noopener";a.className="s";a.textContent="Click Here";s.replaceWith(a);});});
var installEvt=null;window.addEventListener("beforeinstallprompt",function(e){e.preventDefault();installEvt=e;});
document.addEventListener("click",function(e){var a=e.target.closest&&e.target.closest("[data-app]");if(!a)return;e.preventDefault();var ios=a.getAttribute("data-app")==="ios";
if(!ios&&installEvt){installEvt.prompt();installEvt=null;return;}
var t=document.getElementById("appTip");if(!t){t=document.createElement("div");t.id="appTip";t.setAttribute("role","status");t.style.cssText="position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:9999;background:#111827;color:#fff;padding:12px 16px;border-radius:12px;max-width:min(92vw,420px);font-size:.92rem;line-height:1.5";document.body.appendChild(t);}
t.innerHTML=ios?"&#128241; <b>iPhone:</b> open this site in <b>Safari</b> &rarr; tap <b>Share</b> &rarr; <b>Add to Home Screen</b>.":"&#128241; <b>Android:</b> open this site in <b>Chrome</b> &rarr; tap <b>&#8942;</b> (top right) &rarr; <b>Install app</b> / <b>Add to Home screen</b>.";
t.style.display="block";clearTimeout(t._h);t._h=setTimeout(function(){t.style.display="none";},7000);});
</script>"""


def full_html(blocks, j=None):
    """the full details (d/<id>.json, made by rich_details.py) as plain HTML – same layout as the popup, Google can read it"""
    h, links = [], False
    try:
        import fd_structure                    # job posts: always the same 8 parts (Overview … Important Links)
        if j and fd_structure.is_job(j):
            blocks = fd_structure.structure(blocks or [], j)
    except Exception:
        pass
    for x in blocks or []:
        if "h" in x:
            tag = "h3" if x.get("l") == 3 else "h2"
            h.append(f'<{tag} class="fd-h">{e(re.sub(r"^[^\w(₹]+\s*", "", x["h"]))}</{tag}>')
        elif not links and _is_link_table(x):
            links = True
            h.append(_link_table(x["kv"]))
        elif "kv" in x and x.get("tb"):
            h.append('<div class="fd-tw"><table class="kv"><tbody>' + "".join(f"<tr><td>{e(k)}</td><td>{_fd_cell(v)}</td></tr>" for k, v in x["kv"]) + "</tbody></table></div>")
        elif "kv" in x:
            h.append("".join(f'<p class="fd-kvp"><b>{e(k)}</b>: {_fd_cell(v)}</p>' for k, v in x["kv"]))
        elif "t" in x:
            head, bold = x["t"].get("head") or [], set(x["t"].get("b") or [])
            h.append('<div class="fd-tw"><table>' + ("<thead><tr>" + "".join(f"<th>{e(c)}</th>" for c in head) + "</tr></thead>" if head else "")
                     + "<tbody>" + "".join((BOLD_TR if i in bold else "<tr>") + "".join(f"<td>{_fd_cell(c)}</td>" for c in r) + "</tr>"
                                         for i, r in enumerate(x["t"]["rows"])) + "</tbody></table></div>")
        elif "p" in x:
            h.append(f"<p>{e(x['p'])}</p>")
        elif "ul" in x or "ol" in x:
            t = "ul" if "ul" in x else "ol"
            h.append(f'<{t} class="fd-l">' + "".join(f"<li>{_fd_cell(i)}</li>" for i in x[t]) + f"</{t}>")
    if h and not links and j:                  # no links table in the article → make one (official links + app rows)
        off = _safe_url(j.get("off") or ("" if j.get("auto") else j.get("applyLink")))
        off = "" if off == "#" else off
        m = re.match(r"(https?://[^/?#]+)", off or "")
        root = m.group(1) + "/" if m else ""
        rows = ([["Official Notification", ["Click Here", off]]] if off and off.rstrip("/") != root.rstrip("/") else []) + \
               ([["Official Website", ["Click Here", root]]] if root else [])
        has_head = any("h" in x and re.search(r"important\s*links", str(x["h"]), re.I) for x in blocks or [])
        h.append(("" if has_head else '<h2 class="fd-h">Important Links</h2>') + _link_table(rows))
    return '<div class="fd">' + "".join(h) + "</div>" if h else ""


def page_html(j, all_jobs, base, name, today):
    pg = slug(j)
    url = base + pg if base else ""
    cat = j.get("category", "govt")
    cat_label = CAT.get(cat, ("Update", "update"))[0]
    d = j.get("details") or {}
    host = _host(d.get("Official Website", "")) or (_host(j.get("applyLink")) if j.get("official") else "")
    last = _d(j.get("lastDate"))
    is_job = cat in ("govt", "private")
    date_ok = not j.get("auto") or (j.get("dv") or 0) >= 1          # checked by date_check.py / set by the owner
    closed = is_job and ((date_ok and last is not None and last < today) or cancelled(j))
    start = _d(j.get("startDate"))
    alt = [x for x in (j.get("dalt") or []) if _d(x)]
    summary = _summary(j, today)
    desc = (f"{j.get('title', '')} – {j.get('org', '')}. "
            + (f"Posts: {j['posts']}. " if j.get("posts") not in (None, "", "—") else "")
            + (f"Last date: {_nice(last.isoformat())}. " if last and is_job else "")
            + "Eligibility, how to apply, dates and official links.")[:300]
    trust = j.get("trust") or {}
    tags = [f"<span>{e(cat_label)}</span>"]
    if j.get("location"):
        tags.append(f"<span>📍 {e(j['location'])}</span>")
    if trust.get("l") == "verified" or j.get("official"):
        tags.append('<span class="ok">✅ Official source checked</span>')
    elif trust.get("l") in ("check", "fake"):
        tags.append('<span class="warn">⚠️ Verify on official website</span>')
    if closed:
        tags.append('<span class="closed">❌ Cancelled</span>' if cancelled(j) else '<span class="closed">⛔ Applications closed</span>')
    if cat in ("govt", "private", "admission", "scholarship", "entrance") and last:
        tags.append(('<span class="ok">📅 Last date matches the official notice</span>' if j.get("doff") else '<span class="ok">📅 Dates checked with the full notice</span>') if date_ok and j.get("auto")
                    else ('<span class="warn">⚠️ Last date not confirmed – check the official notice</span>' if not date_ok else ""))

    facts = [("Organisation", j.get("org")), ("Type", cat_label), ("Location", j.get("location")),
             ("Total posts", j.get("posts") if j.get("posts") not in (None, "", "—") else None),
             ("Start date", (" or ".join(_nice(x) for x in j.get("dsalt") or []) if j.get("dschk") and len(j.get("dsalt") or []) > 1 else _nice(start.isoformat())) + (" (not confirmed – check the official notice)" if j.get("dschk") else (" ✔ matches the official notice" if j.get("dsoff") else "")) if start else None),
             ("Last date", (" or ".join(_nice(x) for x in alt) if len(alt) > 1 else _nice(last.isoformat())) + ("" if date_ok else " (not confirmed – check the official notice)")
              + (" (extended)" if j.get("dext") and date_ok else "") if last else ("See official notice" if is_job else None)),
             ("Official website", host or None)]
    skip = {"Summary", "Quick Summary", "Source", "Organization", "Organisation", "Total Posts", "Official Website", "Notice", "Published on",
            "Last Date", "Application Start"}
    have = {k.lower() for k, _ in facts}
    for k, v in d.items():
        if k not in skip and k.lower() not in have and v not in (None, "", "—") and len(str(v)) < 300:
            facts.append((k, v)); have.add(k.lower())
    facts_html = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in facts if v)

    notice = _safe_url(j.get("off") or ("" if j.get("auto") else j.get("applyLink")))
    apply = _safe_url(j.get("ap") or "") or notice                # the real "Apply Online" / "Application Form" link first
    btn_txt = {"result": "Check Result (official link)", "admit": "Download Admit Card (official link)",
               "notify": "Open Official Notice", "examdate": "Open Exam Schedule", "syllabus": "Download Syllabus",
               "qpaper": "Open Answer Key / Paper", "entrance": "Read Notice & Register", "scheme": "Open Official Website",
               "competitive": "Open Official Link"}.get(cat, "Read Notice & Apply (official link)")
    if j.get("ap"):
        btn_txt = "📝 Download Application Form" if j.get("apk") == "form" else "📝 Apply Online (official link)"
    btns = (f'<span class="btn dis">⛔ Closed</span>' if closed else (f'<a class="btn b1" href="{e(apply)}" target="_blank" rel="noopener nofollow">{e(btn_txt)} →</a>' if apply else ""))
    if j.get("ap") and apply != notice and notice and not closed:
        btns += f'<a class="btn b2" href="{e(notice)}" target="_blank" rel="noopener nofollow">📄 Official Notification</a>'
    if host:
        btns += f'<a class="btn b2" href="https://{e(host)}" target="_blank" rel="noopener nofollow">🌐 Official website</a>'

    steps = "".join(f"<li>{e(s)}</li>" for s in _steps(j, host))
    faq = _faq(j, host, today)
    faq_html = "".join(f"<b>{e(q)}</b><span>{e(a)}</span>" for q, a in faq)
    reasons = "".join(f"<li>{e(r)}</li>" for r in (trust.get("r") or [])[:4])
    safe_cls = "warnbox" if trust.get("l") in ("check", "fake") else "safe"
    safe_head = ("⚠️ Some warning signs – please confirm on the official website before applying or paying any fee."
                 if trust.get("l") in ("check", "fake") else "🛡️ Safety check: no warning signs found.")

    # related: same location first, then same type
    rel = [x for x in all_jobs if x is not j and x.get("location") == j.get("location")][:5]
    rel += [x for x in all_jobs if x is not j and x not in rel and x.get("category") == cat][: 8 - len(rel)]
    rel_html = "".join(f'<a href="../{e(slug(x))}">{e(x.get("title"))}<br><small>{e(x.get("org"))} · {e(CAT.get(x.get("category"), ("",))[0])}</small></a>' for x in rel)

    ld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": base or "../index.html"},
        {"@type": "ListItem", "position": 2, "name": j.get("title", "")[:110], **({"item": url} if url else {})}]}]
    posted = _d(j.get("posted")) or today
    if is_job and not closed and (last or (today - posted).days <= 30):
        jp = {"@context": "https://schema.org", "@type": "JobPosting", "title": j.get("title", "")[:150],
              "description": f"<p>{e(summary)}</p><ul>" + "".join(f"<li><b>{e(k)}:</b> {e(v)}</li>" for k, v in facts if v) + "</ul>",
              "datePosted": posted.isoformat(),
              "hiringOrganization": {"@type": "Organization", "name": j.get("org") or "Government of India", **({"sameAs": "https://" + host} if host else {})},
              "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressCountry": "IN",
                                                            **({"addressRegion": j["location"]} if j.get("location") and j["location"] != "All India" else {})}},
              "directApply": False}
        if last and date_ok:
            jp["validThrough"] = last.isoformat() + "T23:59:59+05:30"
        if j.get("posts") and re.fullmatch(r"[\d,]+", str(j["posts"])):
            jp["totalJobOpenings"] = int(str(j["posts"]).replace(",", ""))
        if url:
            jp["url"] = url
        ld.append(jp)
    ld_html = "".join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace("</", "<\\/") + "</script>" for x in ld)

    try:
        import rich_details
        fd = full_html(rich_details.load(HERE, j.get("id")) if j.get("rx") else [], j) if (j.get("rx") or is_job) else ""
    except Exception:
        fd = ""
    fd_card = (f'<div class="card fd-wrap">{fd}<p style="font-size:.84rem;color:#64748b;margin:6px 0 0">'
               "Please confirm every detail in the official notification before you apply or pay any fee.</p></div>") if fd else ""
    has_last = cat in ("govt", "private", "admission", "scholarship", "entrance")
    if not j.get("startDate") and not j.get("wl") and re.search(r"(?i)walk\s*-?\s*in", j.get("title") or ""):
        j = dict(j, wk=1)
    def _row(k, v, cls=""):
        return f'<div class="jd-r{cls}"><span class="jd-k">{k}</span><b>{v}</b></div>'
    dates_box = ""
    if has_last:
        dates_box += _row("🟢 Start Date", e((" or ".join(_nice(x) for x in j.get("dsalt") or []) if j.get("dschk") and len(j.get("dsalt") or []) > 1 else _nice(start.isoformat()))
                                              + (" (not confirmed – check the official notice)" if j.get("dschk") else "")) if start
                                             else ("No form – walk-in interview" if j.get("wk") else (f"From {_nice(j['dnote'])} (notice date)" if _d(j.get("dnote")) else "See official notice")))
        dates_box += _row("🔴 Walk-in Date" if j.get("wk") else "🔴 Last Date", e(((" or ".join(_nice(x) for x in alt) if len(alt) > 1 else _nice(last.isoformat()))
                                              + ("" if date_ok else " (not confirmed – check the official notice)") + (" (extended)" if j.get("dext") and date_ok else "")) if last else "See official notice"), " jd-last")
        if _d(j.get("wl")):
            dates_box += _row("🚶 Walk-in Date", e(_nice(j["wl"]) + (" onwards" if j.get("wlm") else "")))
    elif last:
        dates_box += _row("📅 Date", e(_nice(last.isoformat())))
    dates_box = f'<div class="jd">{dates_box}</div>' if dates_box else ""
    generic_cards = (f'<div class="card"><h2>📋 Key details</h2><table>{facts_html}</table></div>'
                     f'<div class="card"><h2>📝 {"How to apply" if is_job else ("How to check" if cat == "result" else ("How to download" if cat == "admit" else "What to do"))}</h2><ol>{steps}</ol></div>'
                     f'<div class="card"><h2>📅 Important dates</h2><table><tr><th>Start date</th><td>{e(_nice(start.isoformat()) if start else "See official notice")}</td></tr>'
                     + (f'<tr><th>Last date</th><td>{e(_nice(last.isoformat()))}</td></tr>' if last else '')
                     + '<tr><th>Exam / other dates</th><td>As given in the official notice</td></tr></table></div>')
    title_tag = f"{j.get('title', '')[:90]} | {name}"
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="../favicon.svg" type="image/svg+xml"><link rel="icon" href="../icons/icon-192.png" sizes="192x192" type="image/png"><meta http-equiv="Content-Security-Policy" content="upgrade-insecure-requests; object-src 'none'; base-uri 'self'"><meta name="referrer" content="strict-origin-when-cross-origin"><link rel="manifest" href="../manifest.webmanifest"><link rel="apple-touch-icon" href="../icons/apple-touch-icon.png"><meta name="apple-mobile-web-app-title" content="JobNews"><meta name="mobile-web-app-capable" content="yes"><meta name="theme-color" content="#1b3a6b">
<title>{e(title_tag)}</title>
<meta name="description" content="{e(desc[:160])}">
{f'<link rel="canonical" href="{e(url)}">' if url else ''}
<meta property="og:type" content="article"><meta property="og:title" content="{e(j.get('title', ''))}">
<meta property="og:description" content="{e(desc[:200])}">{f'<meta property="og:url" content="{e(url)}">' if url else ''}
<meta property="og:site_name" content="{e(name)}"><meta name="twitter:card" content="summary_large_image"><meta property="og:image" content="{e(base + 'og-image.png') if base else '../og-image.png'}">
{'<meta name="robots" content="noindex,follow">' if closed and last is not None and (today - last).days > 20 else ''}
<style>{CSS}{JD_CSS}{FD_CSS if fd else ""}</style>
<style id="modern-ui">body{{font-family:"Inter","Segoe UI Variable","Segoe UI",system-ui,-apple-system,Roboto,"Noto Sans","Noto Sans Bengali",Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased;background:radial-gradient(1000px 420px at 100% -10%,#eef2ff 0%,transparent 60%),#f5f7fb}}::selection{{background:#c7d2fe;color:#1e1b4b}}:focus-visible{{outline:3px solid #818cf8;outline-offset:2px;border-radius:10px}}h1,h2,h3{{letter-spacing:-.015em}}.logo em{{background:linear-gradient(135deg,#fb923c,#ea580c);-webkit-background-clip:text;background-clip:text;color:transparent}}@media (prefers-reduced-motion:reduce){{*{{transition:none!important;animation:none!important}}}}header{{position:sticky;top:0;z-index:50;color:#fff;background:linear-gradient(135deg,rgba(11,21,51,.94),rgba(30,58,138,.94) 60%,rgba(49,46,129,.94));-webkit-backdrop-filter:saturate(1.5) blur(12px);backdrop-filter:saturate(1.5) blur(12px);box-shadow:0 6px 20px rgba(15,23,42,.12)}}header .logo em{{background:linear-gradient(90deg,#fde68a,#fb923c);-webkit-background-clip:text;background-clip:text}}header nav a{{padding:6px 11px;border-radius:999px;margin-left:4px;opacity:.95;transition:background .15s}}header nav a:hover{{background:rgba(255,255,255,.14);text-decoration:none!important}}article,.card{{border-radius:20px;border:1px solid #e6e9f2;box-shadow:0 1px 2px rgba(16,24,40,.04),0 8px 24px rgba(16,24,40,.06)}}article .card,.cards .card{{box-shadow:0 1px 2px rgba(16,24,40,.04);transition:transform .18s,box-shadow .18s,border-color .18s}}.cards .card:hover,a.card:hover{{transform:translateY(-3px);box-shadow:0 10px 28px rgba(30,58,138,.14);border-color:#c7d2fe}}h1{{font-weight:800;color:#0b1533}}h2{{color:#1e3a8a}}.btn{{border-radius:12px;font-weight:700;background:linear-gradient(135deg,#4f46e5,#7c3aed);box-shadow:0 6px 16px rgba(79,70,229,.28);transition:transform .15s,filter .15s}}.btn:hover{{transform:translateY(-1px);filter:brightness(1.06)}}.b1{{background:linear-gradient(135deg,#fb923c,#ea580c)!important;box-shadow:0 6px 16px rgba(234,88,12,.3)}}.b2{{background:#eef2ff!important;color:#3730a3!important;box-shadow:none}}.dis{{background:#e5e7eb!important;color:#6b7280!important;box-shadow:none}}.note,.safe,.warnbox{{border-radius:14px}}th{{background:#eef2ff}}table{{border-radius:12px;overflow:hidden}}footer{{background:linear-gradient(180deg,#0b1533,#070d22)}}article{{border:none;box-shadow:none;border-radius:0;background:none;padding:0}}article .card{{box-shadow:0 1px 2px rgba(16,24,40,.04),0 8px 24px rgba(16,24,40,.06)}}.rel a:hover{{color:#4f46e5}}</style>
<style id="device-fix">html{{-webkit-text-size-adjust:100%;text-size-adjust:100%}}@supports (-webkit-touch-callout:none){{input,select,textarea{{font-size:max(16px,1em)!important}}}}</style><style id="phone-fix">@media(max-width:760px){{header{{-webkit-backdrop-filter:none!important;backdrop-filter:none!important;background:#13245c!important}}header .wrap{{flex-direction:column;align-items:flex-start;gap:2px;padding:8px 12px 6px}}header nav{{display:flex;flex-wrap:nowrap;overflow-x:auto;width:100%;scrollbar-width:none}}header nav::-webkit-scrollbar{{display:none}}header nav a{{flex:0 0 auto;margin:0 2px 0 0!important;padding:6px 10px;font-size:.88rem}}}}</style>
{ld_html}
</head><body>
<header><div class="wrap"><a class="logo" href="../index.html">Job<em>News</em></a>
<nav><a href="../index.html">Home</a><a href="../index.html#assam">Assam</a><a href="../index.html#jobs">Latest Jobs</a><a href="../tools.html">Photo Tools</a><a href="../guides.html">Guides</a><a href="../admin.html" rel="nofollow" title="Website owner only" style="opacity:.75">⚙️ Dashboard</a></nav></div></header>
<main class="wrap">
<div class="crumb"><a href="../index.html">Home</a> › {e(cat_label)}s › {e(j.get('title', '')[:60])}…</div>
<article>
<div class="card"><h1>{e(j.get('title'))}</h1><div class="org">{e(j.get('org'))}</div>
<div class="tags">{''.join(tags)}</div>
{dates_box}
<p>{e(summary)}</p><div class="btns">{btns}</div></div>
{fd_card or generic_cards}
<div class="card {safe_cls}"><h2>{e(safe_head)}</h2>{f'<ul>{reasons}</ul>' if reasons else ''}
<p style="margin:8px 0 0"><b>Never pay money to anyone for a job.</b> Real government jobs are given only through the official exam / selection process.</p></div>
<div class="card faq"><h2>❓ Frequently asked questions</h2>{faq_html}</div>
{f'<div class="card rel"><h2>🔗 Related updates</h2>{rel_html}</div>' if rel_html else ''}
</article>
<p style="font-size:.82rem;color:#6b7280">Disclaimer: {e(name)} is not a government website. We share updates from official notices to help job seekers; always confirm the details on the official website.</p>
</main>
<script src="../config.js" defer></script>{APP_JS}
<footer><a href="../index.html">Home</a>·<a href="../about.html">About</a>·<a href="../contact.html">Contact</a>·<a href="../privacy.html">Privacy</a>·<a href="../disclaimer.html">Disclaimer</a><br>© {today.year} {e(name)}</footer>
</body></html>
"""


def build(out_dir=None, src_dir=HERE, log=print):
    out_dir = out_dir or src_dir
    data = _read(os.path.join(src_dir, "jobs.json"))
    try:
        jobs = json.loads(data).get("jobs", []) if data else []
    except Exception:
        jobs = []
    base, name = site_url(src_dir), site_name(src_dir)
    today = datetime.now(IST).date()
    jdir = os.path.join(out_dir, "job")
    os.makedirs(jdir, exist_ok=True)
    keep = set()
    shown = [j for j in jobs if isinstance(j, dict) and j.get("title") and j.get("id") and not j.get("news")
             and not (j.get("auto") and not j.get("off"))]          # only these get a page → related links never 404
    for j in shown:
        rel = slug(j)
        keep.add(os.path.basename(rel))
        text = page_html(j, shown, base, name, today)
        path = os.path.join(out_dir, rel)
        if _read(path) != text:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
    if base and os.path.abspath(out_dir) != os.path.abspath(src_dir):   # share image: Facebook / WhatsApp need the full address
        for fn in os.listdir(out_dir):
            if fn.endswith(".html"):
                p = os.path.join(out_dir, fn)
                t = _read(p) or ""
                if 'content="og-image.png"' in t:
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(t.replace('content="og-image.png"', f'content="{base}og-image.png"'))
    for f in os.listdir(jdir):                      # remove pages of jobs that left the list
        if f.endswith(".html") and f not in keep:
            os.remove(os.path.join(jdir, f))
    if base:
        urls = [(base + p, today.isoformat(), "hourly" if p == "" else "monthly", "1.0" if p == "" else "0.5") for p in STATIC_PAGES
                if p == "" or os.path.exists(os.path.join(src_dir, p))]
        for j in jobs:
            if isinstance(j, dict) and j.get("title") and j.get("id") and not j.get("news") and not (j.get("auto") and not j.get("off")):
                last = _d(j.get("lastDate"))
                if j.get("category") in ("govt", "private") and last and (today - last).days > 20:
                    continue                          # long-closed jobs are left out of the sitemap
                urls.append((base + slug(j), (_d(j.get("posted")) or today).isoformat(), "daily", "0.8"))
        xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        xml += [f"<url><loc>{e(u)}</loc><lastmod>{m}</lastmod><changefreq>{c}</changefreq><priority>{p}</priority></url>" for u, m, c, p in urls]
        xml.append("</urlset>")
        with open(os.path.join(out_dir, "sitemap.xml"), "w", encoding="utf-8") as f:
            f.write("\n".join(xml) + "\n")
        if os.path.abspath(out_dir) != os.path.abspath(src_dir):
            with open(os.path.join(out_dir, "robots.txt"), "w", encoding="utf-8") as f:
                f.write(f"User-agent: *\nAllow: /\nDisallow: /admin.html\n\nSitemap: {base}sitemap.xml\n")
    log(f"SEO pages: {len(keep)} job pages" + (f", sitemap.xml with {len(urls)} links ({base})" if base else " (sitemap skipped: website address not known yet – set siteUrl in config.js)"))
    return len(keep)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else HERE
    if not os.path.isabs(out):
        out = os.path.join(os.getcwd(), out)
    build(out, HERE)
