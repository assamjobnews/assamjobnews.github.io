#!/usr/bin/env python3
"""
🩺 Auto Doctor – finds problems and FIXES them by itself, every time the jobs are updated.

  python3 auto_doctor.py before   → runs before the update
        • a broken / empty data file (jobs.json, schemes.json, settings.json, manual_jobs.json …)
          is put back from the last good copy
        • a missing or damaged website file (index.html, tools.html, config.js, sw.js …) is put back
  python3 auto_doctor.py after    → runs after the update
        • an official website that changed its address (redesign) and now gives 0 notices:
          the doctor opens the home page, finds the new "Recruitment / Career" page, tests it
          and switches to it automatically (official_overrides.json)
        • saves good copies of every file for next time
  heal_jobs(jobs)                 → called inside update_jobs.py before jobs.json is written
        • junk titles (address, phone number, menu words) are removed
        • &amp; / HTML pieces in titles are cleaned
        • impossible dates are corrected (start after last date, posted in the future, bad format)
        • the same post twice (same id) is kept once

Everything it does is written to doctor.json (⚙️ Dashboard → 🩺 Website health shows it), and
problems it can NOT fix itself are e-mailed to the owner by health_check.py.
The doctor itself can never break the website: every step is wrapped, errors are only logged.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
IST = timezone(timedelta(hours=5, minutes=30))
BACKUP = os.path.join(HERE, "doctor_backup")          # local good copies (not published, not committed)
REPORT = os.path.join(HERE, "doctor.json")
OVERRIDES = os.path.join(HERE, "official_overrides.json")
STATE = os.path.join(HERE, "doctor_state.json")

DATA_FILES = ["jobs.json", "schemes.json", "settings.json", "manual_jobs.json", "official_seen.json",
              "quality.json", "flagged.json", "official_overrides.json"]
# website files and a small "this file is healthy" test for each
SITE_FILES = {
    "index.html": lambda t: "</html>" in t and 'id="jobList"' in t and "function render(" in t,
    "tools.html": lambda t: "</html>" in t and "<body" in t,
    "admin.html": lambda t: "</html>" in t and "<body" in t,
    "config.js": lambda t: "SITE_CONFIG" in t and t.count("{") == t.count("}"),
    "sw.js": lambda t: "addEventListener" in t and "VERSION" in t,
    "404.html": lambda t: "</html>" in t,
    "about.html": lambda t: "</html>" in t, "contact.html": lambda t: "</html>" in t,
    "privacy.html": lambda t: "</html>" in t, "disclaimer.html": lambda t: "</html>" in t,
    "terms.html": lambda t: "</html>" in t, "guides.html": lambda t: "</html>" in t,
    "manifest.webmanifest": lambda t: _is_json(t),
}
CATS = {"govt", "private", "result", "admit", "entrance", "admission", "scholarship", "scheme",
        "examdate", "syllabus", "qpaper", "competitive", "notify"}
MAX_LOG = 60


def now():
    return datetime.now(IST)


def _is_json(t):
    try:
        json.loads(t)
        return True
    except Exception:
        return False


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _git_copy(name):
    """Last saved version of a file in git (works on GitHub; returns None when there is no git)."""
    try:
        out = subprocess.run(["git", "show", "HEAD:" + name], cwd=HERE, capture_output=True, timeout=20)
        return out.stdout if out.returncode == 0 and out.stdout else None
    except Exception:
        return None


# ----------------------------------------------------------------------------- report
class Report:
    def __init__(self):
        self.data = _load(REPORT, {})
        self.data.setdefault("fixed", [])
        self.new_fixed, self.needs = [], []

    def fixed(self, what):
        self.new_fixed.append(what)
        self.data["fixed"] = ([{"at": now().isoformat(timespec="seconds"), "what": what}] + self.data["fixed"])[:MAX_LOG]

    def need(self, what):
        self.needs.append(what)

    def save(self, stage):
        self.data["lastRun"] = now().isoformat(timespec="seconds")
        self.data["stage"] = stage
        if stage == "after" or self.needs:
            self.data["needsOwner"] = self.needs
        _save(REPORT, self.data)


# ----------------------------------------------------------------------------- 1. files
def _healthy_file(name, raw):
    if raw is None or len(raw) < 20:
        return False
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    except Exception:
        return False
    if name.endswith(".json"):
        return _is_json(text)
    test = SITE_FILES.get(name)
    return test(text) if test else True


def check_files(rep, log=print):
    """Puts back any broken / missing file from the last good copy (local backup, then git)."""
    for name in DATA_FILES + list(SITE_FILES):
        path = os.path.join(HERE, name)
        if not os.path.exists(path) and name in ("official_overrides.json", "quality.json", "flagged.json",
                                                  "official_seen.json", "manual_jobs.json", "settings.json"):
            continue                                   # optional files: fine when missing
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except Exception:
            raw = None
        if _healthy_file(name, raw):
            continue
        for src, label in ((os.path.join(BACKUP, name), "last good copy"), (None, "git")):
            good = None
            if src and os.path.exists(src):
                with open(src, "rb") as f:
                    good = f.read()
            elif src is None:
                good = _git_copy(name)
            if _healthy_file(name, good):
                with open(path + ".tmp", "wb") as f:
                    f.write(good)
                os.replace(path + ".tmp", path)
                rep.fixed(f"{name} was {'missing' if raw is None else 'broken'} → put back from the {label}")
                log(f"  🩺 {name} was broken → restored from the {label}")
                break
        else:
            rep.need(f"{name} is broken and no good copy was found – upload this file again from the zip")
            log(f"  🩺 ! {name} is broken and could not be restored")


def backup_files(log=print):
    """After a good run: keep a copy of every healthy file for next time."""
    os.makedirs(BACKUP, exist_ok=True)
    for name in DATA_FILES + list(SITE_FILES):
        path = os.path.join(HERE, name)
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except Exception:
            continue
        if _healthy_file(name, raw):
            shutil.copyfile(path, os.path.join(BACKUP, name))


# ----------------------------------------------------------------------------- 2. job posts
JUNK_TITLE = re.compile(
    r"\+91[\s-]?\d|\b0\d{2,4}[\s-]\d{6,8}\b|\b\d{3}-\d{3}-\d{4}\b|[\w.+-]+@[\w-]+\.[\w.]+|"      # phone / e-mail
    r"[-–]\s*7[89]\d{4}\b.*\bIndia\b|"                                                             # postal address
    r"^\s*(home|contact us|read more|click here|download|view all|more|login|sitemap|about us)\s*$", re.I)


def _iso(d):
    return isinstance(d, str) and re.fullmatch(r"20\d\d-\d\d-\d\d", d) is not None


# city / district / institute → state, used when a post was saved as "All India" although it is clearly in one place
CITY_STATE = {
    "Bihar": "Gopalganj Saran Chapra Jamui Madhepura Rohtas Sasaram Champaran Madhubani Bhagalpur Sabour Muzaffarpur Gaya Darbhanga Purnia Purnea Begusarai Samastipur Siwan Vaishali Nalanda Buxar Arrah Bhojpur Katihar Araria Kishanganj Saharsa Supaul Munger Lakhisarai Sheikhpura Nawada Aurangabad Jehanabad Arwal Kaimur Sitamarhi Sheohar Khagaria Banka BSEB BPSC BSSC Patna",
    "Jharkhand": "Palamau Palamu Daltonganj Khunti Ranchi Dhanbad Jamshedpur Hazaribagh Ramgarh Bokaro Deoghar Dumka Giridih Godda Gumla Koderma Latehar Lohardaga Pakur Sahebganj Simdega Chaibasa Garhwa Chatra JSSC JPSC",
    "Kerala": "Calicut Kozhikode Thalassery Idukki Kochi Cochin Ernakulam Thrissur Kannur Kollam Kottayam Alappuzha Palakkad Malappuram Wayanad Kasaragod Pathanamthitta Thiruvananthapuram Trivandrum KPSC-Kerala",
    "Andhra Pradesh": "Mangalagiri Visakhapatnam Vizag Tirupati Tirumala ANGRAU APTRANSCO APPSC Guntur Vijayawada Nellore Kurnool Kakinada Rajahmundry Anantapur Kadapa Chittoor Srikakulam Vizianagaram Eluru Ongole Chinapavani Utukur",
    "Telangana": "Hyderabad Secunderabad KNRUHS Warangal Karimnagar Nizamabad Khammam TSPSC TGPSC Gokaraju",
    "Tamil Nadu": "Tiruchirappalli Trichy Madurai Coimbatore Salem Tirunelveli Vellore Erode Thanjavur Chennai TNPSC",
    "Puducherry": "JIPMER Pondicherry Puducherry Karaikal",
    "Karnataka": "JNCASR Mangalore Mangaluru Mysuru Mysore Bengaluru Bangalore Hubli Dharwad Belagavi Belgaum Udupi Shivamogga Davanagere Kalaburagi Ballari Tumakuru CMRU",
    "Maharashtra": "Mumbai BMC Pune Wardha Chandrapur Rahuri MPKV Nagpur Nashik Aurangabad-MH Thane ACTREC TISS MBMC Kolhapur Solapur Amravati Akola Latur Nanded Jalgaon Satara Sangli Ratnagiri Sindhudurg Bhandara Gondia Gadchiroli Yavatmal Buldhana Washim Hingoli Parbhani Beed Osmanabad Dharashiv Ahmednagar Ahilyanagar Palghar Raigad",
    "West Bengal": "Kolkata Calcutta UBKV Durgapur CMERI Kalyani Siliguri Howrah Hooghly Bardhaman Burdwan Asansol Darjeeling Jalpaiguri Cooch Kharagpur Midnapore Medinipur Bankura Purulia Malda Murshidabad Nadia WBPSC WBSSC",
    "Odisha": "Rourkela Berhampur Keonjhar Kandhamal Bhubaneswar Phulbani KUU Cuttack Sambalpur Balasore Puri Koraput Ganjam Mayurbhanj Bargarh Bolangir Dhenkanal Jajpur Kendrapara Angul Sundargarh OSSSC OSSC OPSC",
    "Gujarat": "Surat SVNIT Sardarkrushinagar SDAU Vadodara Baroda Rajkot Bhavnagar Jamnagar Junagadh Anand Gandhinagar Ahmedabad Kutch Bhuj GPSC GSSSB",
    "Madhya Pradesh": "Bhopal MANIT Morena Indore Gwalior Jabalpur Ujjain Sagar Rewa Satna Ratlam Chhindwara MPPSC MPESB",
    "Chhattisgarh": "Kirandul Raipur Bilaspur Durg Bhilai Korba Jagdalpur Bastar Dantewada Rajnandgaon CGPSC CGVyapam",
    "Uttar Pradesh": "Varanasi BHU Allahabad Prayagraj Gorakhpur MMMUT Anoopshahr Noida GIMS Ballia JNCU UPPSC UPSSSC Lucknow Kanpur Agra Meerut Aligarh Bareilly Moradabad Jhansi Mathura Ghaziabad Saharanpur Ayodhya",
    "Haryana": "Rohtak MDU Nuh Gurugram Gurgaon Faridabad Panipat Karnal Hisar Ambala Kurukshetra Sonipat HPSC HSSC",
    "Himachal Pradesh": "Chamba Shimla HPRCA Mandi Kullu Dharamshala Kangra Solan Hamirpur Una Bilaspur-HP HPPSC",
    "Punjab": "Patiala Bathinda Ludhiana Amritsar Jalandhar Mohali PSSSB PPSC",
    "Rajasthan": "Jodhpur Udaipur MLSU RBSE Jaipur Kota Ajmer Bikaner Alwar Bhilwara Sikar RPSC RSMSSB",
    "Delhi": "JMI Jamia Tis Hazari NCERT ABVIMS RML DSSSB NDMC",
    "Goa": "Mahadayi Panaji Margao",
    "Uttarakhand": "Almora Haldwani Nainital Haridwar Rishikesh UKSSSC UKPSC GBPNIHE",
    "Andaman & Nicobar": "Andaman Nicobar Port Blair",
}
_CITY_RE = [(st, re.compile(r"\b(" + "|".join(re.escape(w) for w in words.split() if "-" not in w) + r")\b")) for st, words in CITY_STATE.items()]
_ALL_INDIA = re.compile(r"\b(SSC|UPSC|IBPS|RRB|RRBs|NTA|CTET|CBSE|JEE|NEET|CUET|Indian Army|Indian Navy|Air Force|Coast Guard|CISF|CRPF|BSF|ITBP|SSB|Agniveer|India Post|LIC|SBI|RBI|NABARD|Supreme Court|All India)\b")


def guess_state(text):
    if _ALL_INDIA.search(text or ""):
        return None
    for st, rx in _CITY_RE:
        if rx.search(text or ""):
            return st
    return None


# words that start the post name / exam stage – an organisation name taken from a title ends before them
_POST_WORDS = re.compile(r"\s+(?:(?:Senior|Junior|Chief|Deputy|Assistant|Associate|Additional|Principal|Guest|Project|Research|Field|Lab|Laboratory|Medical|Staff|Nursing|Non|Teaching|Technical|Sports|Lift|Security|Contract(?:ual)?)\b.*"
                         r"|(?:Officer|Officers|Operator|Technician|Scientist|Engineer|Analyst|Driver|Clerk|Stenographer|Steno|Peon|Constable|Nurse|Teacher|Faculty|Professor|Lecturer|Fellow|JRF|SRF|PGT|TGT|PRT|MTS|Apprentice|Trainee|Manager|Consultant|Intern|RO|ARO|SI|ASI|Final|Pre|Prelims|Mains|City|Exam|Result|Results|Admit|Score|Merit|Cut|Answer|Syllabus|Date|Time|Routine|Eligible|Provisional|Interview|Walk-?in|Recruitment|Notification|Vacancy|Bharti)\b.*"
                         r"|\s*\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b.*|\s*\b20\d\d\b.*|\s+[–—-]\s+.*|\s*:.*)$")


def org_from_title(org, title):
    """Only for organisation names that were cut from the start of the title (no real name was found):
    'MBMC Medical Officer' → 'MBMC', 'Indian Army Final' → 'Indian Army', 'CTET December 2026 City…' → 'CTET'."""
    if not org or not title or not title.startswith(org):
        return org
    o = org
    for _ in range(3):
        n = _POST_WORDS.sub("", o).strip(" ,–-:(")
        if not n or n == o:
            break
        o = n
    return o if len(o) >= 2 else org


def clean_org(org):
    """'X Recruitment 2026-27: South Eastern Railway (SER)' → 'South Eastern Railway (SER)';
    'CMAAA 3.0 – Apply Online for …' → 'CMAAA 3.0'; 'Employment News Pdf Download: …' → 'Employment News'."""
    if not isinstance(org, str) or not org:
        return org
    o = org.strip()
    m = re.match(r"^.{2,120}?\b(?:Recruitment|Notification|Vacancy|Vacancies|Jobs?)\s+20\d\d(?:\s*[-–]\s*\d{2,4})?\s*[:–-]\s*(.{3,})$", o, re.I)
    if m:
        o = m.group(1).strip()
    o = re.split(r"\s+[–—-]\s+(?=(?:apply|download|check|notification|out\b|released))|\s+pdf\s+download\b|\s+download\b", o, maxsplit=1, flags=re.I)[0]
    o = o.strip(" :,-–")
    return o if len(o) >= 2 else org


def heal_jobs(jobs, log=print, rep=None):
    """Fixes small mistakes in the job list. Never touches the owner's own (pinned) posts except safe clean-ups."""
    own_rep = rep is None
    rep = rep or Report()
    out, seen_ids, removed = [], set(), []
    today = now().date().isoformat()
    for j in jobs:
        if not isinstance(j, dict) or not j.get("title"):
            continue
        jid = j.get("id")
        if jid in seen_ids:
            removed.append(f"same post twice: {str(j.get('title'))[:60]}")
            continue
        seen_ids.add(jid)
        # clean title / organisation
        for k in ("title", "org"):
            v = j.get(k)
            if isinstance(v, str):
                c = html.unescape(re.sub(r"<[^>]{1,80}>", " ", v))
                c = re.sub(r"\s+", " ", c).strip()
                c = re.sub(r"\s*\bNEW!?\s*$", "", c)
                if len(c) > 260:
                    c = c[:250].rsplit(" ", 1)[0] + "…"
                if c != v:
                    j[k] = c
        if j.get("auto") and not j.get("pinned"):
            o = org_from_title(clean_org(j.get("org")), j.get("title", ""))
            if o and o != j.get("org"):
                j["org"] = o
            if j.get("location") in (None, "", "India", "All India"):
                st = guess_state(j.get("title", "") + " " + str(j.get("org", "")))
                if st:
                    j["location"] = st
            t = j["title"]
            if len(t) < 12 or JUNK_TITLE.search(t):
                removed.append(f"junk title removed: {t[:70]}")
                continue
            if j.get("category") not in CATS:
                j["category"] = "notify"
        # dates
        ld, sd = j.get("lastDate"), j.get("startDate")
        if ld not in (None, "", "—") and not _iso(ld):
            m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)\s*", str(ld))
            if m:                                           # 14/12/2026 → 2026-12-14
                j["lastDate"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
            elif j.get("auto") and not j.get("pinned"):
                j["lastDate"] = "—"
        if sd is not None and not _iso(sd):
            j.pop("startDate", None)
        elif _iso(sd) and _iso(j.get("lastDate")) and sd > j["lastDate"]:
            j.pop("startDate", None)                        # start after the last date = impossible
        if _iso(j.get("posted")) and j["posted"] > today:
            j["posted"] = today
        out.append(j)
    if removed:
        for r in removed[:20]:
            rep.fixed(r)
        log(f"  🩺 Auto doctor: {len(removed)} post problem(s) fixed")
    if own_rep and removed:
        rep.save(rep.data.get("stage", "jobs"))
    return out


# ----------------------------------------------------------------------------- 3. official websites
FIND_PAGE = re.compile(r"recruit|career|vacanc|\bjobs?\b|employment|advertis|notice|notification|walk.?in", re.I)


def _same_site(a, b):
    ha, hb = (urlparse(a).hostname or "").lower(), (urlparse(b).hostname or "").lower()
    strip = lambda h: h[4:] if h.startswith("www.") else h
    ha, hb = strip(ha), strip(hb)
    return ha == hb or ha.endswith("." + hb) or hb.endswith("." + ha)


def find_new_page(site, log=print):
    """Opens the home page of an official website and looks for its (new) recruitment page.
    Returns (pages, count) of the best working page, or (None, 0)."""
    import official_sources as O
    when = now()
    first = site["pages"][0]
    home = "{0.scheme}://{0.netloc}/".format(urlparse(first))
    cands = []
    try:
        body, final = O._get(home, timeout=15)
    except Exception as e:
        log(f"  🩺 {site['name']}: home page does not open ({str(e)[:50]})")
        return None, 0
    for m in re.finditer(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', body, re.S | re.I):
        href, txt = m.group(1).strip(), O._clean(m.group(2))
        url = urljoin(final, href)
        if not url.startswith("http") or not _same_site(url, home) or re.search(r"\.(pdf|jpe?g|png|docx?)$", url, re.I):
            continue
        if FIND_PAGE.search(txt) or FIND_PAGE.search(urlparse(url).path):
            if url not in cands and url.rstrip("/") != home.rstrip("/"):
                cands.append(url)
    # strongest words first (recruitment / career pages before general notice pages)
    cands.sort(key=lambda u: 0 if re.search(r"recruit|career|vacanc|advertis", u, re.I) else 1)

    def test(url):
        try:
            b, f = O._get(url, timeout=12)
            return url, len(O.notices_from_page(b, f, when))
        except Exception:
            return url, 0
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(test, cands[:12]))
    best, best_n = max(results, key=lambda r: r[1], default=(None, 0))
    return ([best], best_n) if best and best_n >= 2 else (None, 0)


def check_official(rep, log=print):
    try:
        import official_sources as O
    except Exception as e:
        log("  🩺 official_sources not loaded:", e)
        return
    seen = _load(os.path.join(HERE, "official_seen.json"), {}).get("sites", {})
    st = _load(STATE, {})
    over = _load(OVERRIDES, {})
    t = now()
    for site in O.sites_with_overrides() if hasattr(O, "sites_with_overrides") else O.OFFICIAL_SITES:
        name = site["name"]
        info = seen.get(name, {})
        s = st.setdefault(name, {"zero": 0, "best": 0})
        if info.get("lastTry") and info.get("lastTry") == s.get("lastSeenTry"):
            continue                                   # nothing new since the last doctor visit
        s["lastSeenTry"] = info.get("lastTry")
        count = info.get("count", 0) if not info.get("fail") else 0
        s["best"] = max(s.get("best", 0), count)
        s["zero"] = 0 if count > 0 else s.get("zero", 0) + 1
        broken = s["zero"] >= 3 and (s["best"] > 0 or info.get("fail", 0) >= 3)
        if not broken:
            continue
        last = s.get("lastFix")
        if last and (t - datetime.fromisoformat(last)).total_seconds() < 24 * 3600:
            continue                                   # tried today already
        s["lastFix"] = t.isoformat(timespec="seconds")
        log(f"  🩺 {name}: no notices for {s['zero']} runs – looking for its new recruitment page…")
        pages, n = find_new_page(site, log)
        if pages and pages != site["pages"]:
            over[name] = {"pages": pages, "found": t.date().isoformat(), "notices": n}
            s["zero"] = 0
            rep.fixed(f"{name}: website changed – switched to its new page {pages[0]} ({n} notices)")
            log(f"  🩺 {name}: fixed → {pages[0]} ({n} notices)")
        elif info.get("fail", 0) >= 3:
            rep.need(f"{name}: official website blocks computers outside India – it is read through the India helper / India proxy when set up (see INDIA_HELPER_GUIDE), and its jobs still come from the job websites")
        else:
            rep.need(f"{name}: official website gives no job notices and no new page was found – it may have no vacancies now")
    _save(STATE, st)
    if over != _load(OVERRIDES, {}):
        _save(OVERRIDES, over)


# ----------------------------------------------------------------------------- main
def before(log=print):
    rep = Report()
    try:
        check_files(rep, log)
    except Exception as e:
        log("  🩺 file check failed:", e)
    rep.save("before")
    return rep


def write_offline_copy(log=print):
    """offline-data.js = jobs.json + schemes.json as a script, so index.html also works when it is
    opened straight from the folder / zip (browsers block reading .json files there)."""
    try:
        files = {}
        for name in ("jobs.json", "schemes.json"):
            p = os.path.join(HERE, name)
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    files[name] = json.load(f)
        if not files:
            return
        body = "window.__JN_FILES=" + json.dumps(files, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"
        tmp = os.path.join(HERE, "offline-data.js.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp, os.path.join(HERE, "offline-data.js"))
    except Exception as e:
        log("  ! offline copy failed:", e)


def after(log=print):
    rep = Report()
    try:
        check_files(rep, log)
    except Exception as e:
        log("  🩺 file check failed:", e)
    try:
        check_official(rep, log)
    except Exception as e:
        log("  🩺 official site check failed:", e)
    write_offline_copy(log)
    try:
        backup_files(log)
    except Exception as e:
        log("  🩺 backup failed:", e)
    rep.save("after")
    msg = f"Auto doctor: {len(rep.new_fixed)} fixed, {len(rep.needs)} need the owner"
    log(msg)
    return rep


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "after"
    try:
        (before if stage == "before" else after)()
    except Exception as e:                      # the doctor must never stop the update
        print("Auto doctor error (ignored):", e)
    sys.exit(0)
