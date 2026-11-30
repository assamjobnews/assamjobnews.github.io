"""
Every JOB post's full details always show the same 8 parts (owner's rule) – same as index.html fdStructure():
  Notification Overview · Vacancy <year> List · Eligibility Criteria <year> · Selection Process <year> ·
  Important Dates · How to Apply for <name> · Documents Required · Important Links
The post's own text is sorted into these parts; a missing part is filled only with facts we have
(never invented) or with a clear "see the official notification" line.
Used by seo_pages.py (the job's own page).
"""
import re
from datetime import date

SEC = [
    ("links", r"important\s*links|useful\s*links|official\s*source|notification\s*pdf|\bpdf\b|apply\s*link"),
    ("docs", r"document|enclosure|what\s*to\s*bring|certificates?\s*required"),
    ("apply", r"how\s*to\s*apply|where\s*and\s*how|application\s*(process|procedure)|instruction|steps\s*to"),
    ("dates", r"important\s*dates|\bdates?\b|walk.?in.*(time|venue|details)|what\s*happens\s*on\s*the\s*day|schedule"),
    ("select", r"selection|interview|exam\s*pattern|syllabus|merit|skill\s*test|physical|written\s*(test|exam)|\bcbt\b"),
    ("elig", r"eligib|who\s*can\s*apply|qualification|age\s*(limit|relax)|desirable|nationality|experience|essential"),
    ("vacancy", r"vacanc|post.?wise|discipline.?wise|category.?wise|department.?wise|trade.?wise|\blist\b|no\.?\s*of\s*posts|"
                r"posts\s*(and|,|&)|post\s*details|seats?\b|reservation|name\s*of\s*(the\s*)?posts?|\d+\s*posts?\s*$"),
    ("over", r"overview|at\s*a\s*glance|summary|highlights|key\s*points|about|short\s*details|^details$|notification$|"
             r"recruitment\s*20\d\d(-\d\d)?\s*$|^20\d\d$"),
]
SAME = {"dates": r"important\s*dates", "links": r"important\s*links", "apply": r"how\s*to\s*apply", "docs": r"documents?\s*required\s*$",
        "select": r"selection\s*process(\s*20\d\d)?\s*$", "elig": r"eligibility\s*criteria(\s*20\d\d)?(\s*\(summary\))?\s*$",
        "over": r"(overview|at\s*a\s*glance)\s*$|recruitment\s*20\d\d(-\d\d)?\s*$|^20\d\d$", "vacancy": r"vacancy\s*(20\d\d\s*)?(details|list)?\s*$"}
SEE = "(see “Important Links” below)"


def is_job(j):
    return bool(j) and j.get("category") in ("govt", "private")


def _year(j):
    m = re.findall(r"20[2-3]\d", str(j.get("title") or ""))
    return m[-1] if m else str(date.today().year)


def _name(j):
    t = re.split(r"\s+[–—|-]\s+|:\s+|\s+\|\s*", str(j.get("title") or ""))[0].strip()
    return re.sub(r"\s+\S*$", "", t[:90]) + "…" if len(t) > 90 else t


def _day(iso):
    try:
        return date.fromisoformat(str(iso)[:10]).strftime("%-d %B %Y") if re.match(r"^\d{4}-\d\d-\d\d$", str(iso or "")) else ""
    except ValueError:
        return ""


def _is_link_table(x):
    kv = x.get("kv") or []
    n = sum(1 for r in kv if len(r) > 1 and isinstance(r[1], list))
    return bool(kv) and x.get("tb") and (n >= 2 or (n >= 1 and any(re.search(r"official", str(r[0]), re.I) and isinstance(r[1], list) for r in kv))) \
        and not any(re.search(r"whats\s*app|mobile\s*app", str(r[0]), re.I) for r in kv)


def structure(blocks, j):
    yr, name, det = _year(j), _name(j), (j.get("details") or {})
    T = {"over": "Notification Overview", "vacancy": f"Vacancy {yr} List", "elig": f"Eligibility Criteria {yr}", "select": f"Selection Process {yr}",
         "dates": "Important Dates", "apply": f"How to Apply for {name}", "docs": "Documents Required", "links": "Important Links"}
    S = {k: [] for k in ("over", "vacancy", "elig", "extra", "select", "dates", "apply", "docs", "faq", "links")}
    cur = "over"
    for x in blocks or []:
        if "h" not in x:
            S[cur].append(x)
            continue
        h = re.sub(r"^[^\w(₹]+\s*", "", str(x["h"])).strip()
        k = None
        if re.search(r"\?\s*$|\bfaqs?\b|frequently", h, re.I):
            k = "faq"
        else:
            for key, rx in SEC:
                if re.search(rx, h, re.I):
                    k = key
                    break
        prev = cur
        if not k:
            k = cur if (x.get("l") == 3 and cur != "over") else "extra"
        cur = k
        if k == "extra":
            S["extra"].append({"h": h, "l": 3 if (x.get("l") == 3 and prev == "extra") else 2})
            continue
        if k == "faq":
            S["faq"].append({"h": h, "l": 3})
            continue
        if re.search(SAME[k], h, re.I) or h.lower() == name.lower():
            continue
        S[k].append({"h": h, "l": 3})

    if not any(_is_link_table(x) for x in S["links"]):       # links sitting inside another table → moved to "Important Links"
        for k in ("over", "vacancy", "elig", "dates", "apply"):
            new = []
            for x in S[k]:
                if not _is_link_table(x):
                    new.append(x)
                    continue
                S["links"].append({"kv": [r for r in x["kv"] if isinstance(r[1], list)], "tb": 1})
                rest = [r for r in x["kv"] if not isinstance(r[1], list)]
                if rest:
                    new.append({"kv": rest, "tb": 1})
            S[k] = new

    def has(k):
        return any("h" not in x for x in S[k])

    posts = str(j["posts"]) if j.get("posts") not in (None, "", "—") else (det.get("Total Posts") or det.get("Total Vacancies") or "")
    if not any(x.get("kv") and x.get("tb") for x in S["over"]):
        rows, skip = [], re.compile(r"^(summary|last\s*date|application\s*start|official\s*website|apply\s*mode|total\s*(posts|vacancies))$", re.I)
        if j.get("org"):
            rows.append(["Organisation", j["org"]])
        rows.append(["Recruitment", name])
        if posts:
            rows.append(["Total Posts", posts])
        if j.get("location"):
            rows.append(["Job Location", j["location"]])
        for k, v in det.items():
            if not skip.match(k) and isinstance(v, str) and v and len(rows) < 12:
                rows.append([k, v])
        mode = det.get("Apply Mode") or ("Walk-in Interview" if j.get("wk") else "Offline (Application Form)" if j.get("apk") == "form" else "Online" if j.get("ap") else "")
        if mode:
            rows.append(["Application Mode", mode])
        alone = not has("over")
        S["over"].insert(0, {"kv": rows, "tb": 1})
        if alone and det.get("Summary"):
            S["over"].append({"p": det["Summary"]})
    if not has("vacancy"):
        if posts:
            S["vacancy"].append({"kv": [["Total Posts", posts]], "tb": 1})
        in_elig = any(x.get("t") and re.search(r"vacanc|posts?\b|no\.?\s*of", " ".join(map(str, x["t"].get("head") or [])), re.I) for x in S["elig"])
        S["vacancy"].append({"p": "The post-wise vacancies are shown in the table under “Eligibility Criteria” below." if in_elig
                             else f"The post-wise / category-wise vacancy list is given in the official notification {SEE}."})
    if not has("elig"):
        rows = [[k, v] for k, v in det.items() if re.search(r"qualif|educat|age|eligib|experience", k, re.I)]
        if rows:
            S["elig"].append({"kv": rows, "tb": 1})
        S["elig"].append({"p": f"The full eligibility (educational qualification, age limit and age relaxation) is given in the official notification {SEE}. Please read it before you apply."})
    walk = bool(j.get("wk")) or bool(re.search(r"walk.?in", str(j.get("title") or ""), re.I))
    if not has("select"):
        S["select"].append({"p": f"Selection is through a walk-in interview, as given in the official notification {SEE}." if walk
                            else f"The selection process for this recruitment is given in the official notification {SEE}."})
    if not has("dates"):
        rows = []
        if j.get("startDate"):
            rows.append(["Application Start", _day(j["startDate"])])
        elif j.get("dnote"):
            rows.append(["Notification Date", _day(j["dnote"]) or j["dnote"]])
        if re.match(r"^\d{4}-", str(j.get("lastDate") or "")):
            rows.append(["Walk-in Interview Date" if j.get("wk") else "Last Date", _day(j["lastDate"])])
        S["dates"].append({"kv": rows, "tb": 1} if rows else {"p": f"The dates are given in the official notification {SEE}."})
    if not has("apply"):
        mode, last = str(det.get("Apply Mode") or "").lower(), _day(j.get("lastDate"))
        walk = walk or "walk" in mode
        off = not walk and (j.get("apk") == "form" or "offline" in mode or bool(re.search(r"offline", str(j.get("title") or ""), re.I)))
        if walk:
            steps = ["Read the official notification carefully and check that you are eligible.",
                     "Prepare your application / bio-data in the format given in the notification and keep the original documents with self-attested copies.",
                     f"Go to the interview venue on the date and time given{' (' + last + ')' if last else ''}. Reach early for registration.",
                     "Carry a photo ID proof and passport-size photographs."]
        elif off:
            steps = ["Read the official notification carefully and check that you are eligible.",
                     f"Download the Application Form {SEE} or from the notification.",
                     "Fill in the form neatly with correct details and paste a recent photograph.",
                     "Attach self-attested copies of the required documents.",
                     f"Send / submit the form to the address given in the notification{' on or before ' + last if last else ''}.",
                     "Keep a copy of the form and the postal receipt for future reference."]
        else:
            steps = ["Read the official notification carefully and check that you are eligible.",
                     f"Open the “Apply Online” link {SEE}.",
                     "Register with your mobile number and email ID, then log in.",
                     "Fill in the application form with correct details.",
                     "Upload your photo, signature and the required documents.",
                     "Pay the application fee online (if any).",
                     f"Submit the form{' before the last date (' + last + ')' if last else ''} and take a printout for future reference."]
        S["apply"].append({"ol": steps})
    if not has("docs"):
        S["docs"] += [{"p": "Keep these ready (the exact list is given in the official notification):"},
                      {"ul": ["Recent passport-size photograph and signature", "Age proof (HSLC / 10th admit card or certificate)",
                              "Educational certificates and mark sheets", "Caste / category certificate (if applicable)",
                              "PwD / Ex-Servicemen certificate (if applicable)", "Experience certificate (if asked in the notification)",
                              "Photo ID proof (Aadhaar / PAN / Voter ID)", "Valid mobile number and email ID"]}]
    out = []

    def part(k):
        out.append({"h": T[k], "l": 2})
        out.extend(S[k])

    part("over"); part("vacancy"); part("elig")
    out.extend(S["extra"])
    part("select"); part("dates"); part("apply"); part("docs")
    if S["faq"]:
        out.append({"h": "Frequently Asked Questions", "l": 2})
        out.extend(S["faq"])
    if any(_is_link_table(x) for x in S["links"]) or any("h" not in x and "http" in str(x) for x in S["links"]):
        part("links")
    return out
