"""
JobNews – SAFETY GUARD (the "never put a broken website online" check that big companies run before every release).

The GitHub workflow runs it twice every 30 minutes:

  python3 site_guard.py data     → after update_jobs.py, BEFORE saving jobs.json
        If the new job list looks broken (empty, half the posts suddenly gone, bad dates, posts without an
        official link, a portal name showing …) the OLD files are put back, so visitors keep seeing the last
        good version. Nothing broken is ever saved.

  python3 site_guard.py public   → after the public folder is built, BEFORE publishing
        Checks every page: all inside links open, the job list loads, important parts of the home page exist.
        If something is wrong the step fails → the website is NOT published and the last good version stays online.
        GitHub then e-mails the owner that the run failed.

Exit code 0 = safe.  Also usable by hand: python3 site_guard.py data --no-restore
"""
import json
import os
import re
import subprocess
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILES = ["jobs.json", "schemes.json", "quality.json", "flagged.json"]
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_JOBS = 30
MAX_DROP = 0.45            # more than 45 % of posts disappearing in one run = something broke


def _portal_rx():
    try:
        sys.path.insert(0, HERE)
        from official_link import PORTAL_WORDS
        return PORTAL_WORDS
    except Exception:
        return re.compile(r"\b(FreeJobAlert|GyaanJob|JobAssam|DailyAssamJob|IndGovtJobs|GovtJobsBlog)\b", re.I)


def _git_old(name):
    try:
        out = subprocess.run(["git", "show", "HEAD:" + name], cwd=HERE, capture_output=True, timeout=30)
        return out.stdout.decode("utf-8") if out.returncode == 0 else None
    except Exception:
        return None


def check_data(folder=HERE):
    """→ list of problems in jobs.json (empty list = safe)."""
    bad = []
    try:
        with open(os.path.join(folder, "jobs.json"), encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return [f"jobs.json cannot be read: {e}"]
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return ["jobs.json has no job list"]
    shown = [j for j in jobs if isinstance(j, dict) and not (j.get("auto") and not j.get("off"))]
    if len(shown) < MIN_JOBS:
        bad.append(f"only {len(shown)} posts would be shown (minimum {MIN_JOBS})")
    old = _git_old("jobs.json")
    if old:
        try:
            oj = [j for j in json.loads(old).get("jobs", []) if not (j.get("auto") and not j.get("off"))]
            held = sum(1 for j in jobs if isinstance(j, dict) and j.get("hold"))   # waiting for confirmation = on purpose
            if len(oj) >= MIN_JOBS and len(shown) + held < len(oj) * (1 - MAX_DROP):
                bad.append(f"posts fell from {len(oj)} to {len(shown)} in one run")
        except Exception:
            pass
    ids, portal = set(), _portal_rx()
    n_bad_date = n_dup = n_portal = n_link = 0
    for j in shown:
        if j.get("id") in ids:
            n_dup += 1
        ids.add(j.get("id"))
        if not str(j.get("title", "")).strip():
            bad.append(f"post {j.get('id')} has no title")
        ld, sd = j.get("lastDate"), j.get("startDate")
        for d in (ld, sd):
            if d not in (None, "", "—") and (not ISO.match(str(d)) or not _real(d)):
                n_bad_date += 1
        if sd and ld and ISO.match(str(sd)) and ISO.match(str(ld)) and sd > ld:
            n_bad_date += 1
        if j.get("auto") and not str(j.get("off", "")).startswith(("http://", "https://")):
            n_link += 1
        vis = " ".join(str(x) for x in (j.get("title"), j.get("org"), j.get("off"), (j.get("details") or {}).get("Summary")))
        if portal.search(vis) or re.search(r"(?i)jobassam\.in|freejobalert\.com|gyaanjob\.com", str(j.get("off", ""))):
            n_portal += 1
    if n_dup:
        bad.append(f"{n_dup} posts share the same id")
    if n_bad_date > 3:
        bad.append(f"{n_bad_date} impossible dates (bad format or start after last date)")
    if n_link:
        bad.append(f"{n_link} auto posts without an official link would be shown")
    if n_portal > 3:
        bad.append(f"{n_portal} posts show a job-portal name or link")
    for name in ("schemes.json", "quality.json"):
        p = os.path.join(folder, name)
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    json.load(f)
            except Exception as e:
                bad.append(f"{name} is broken: {e}")
    return bad


def _real(d):
    try:
        date.fromisoformat(str(d))
        return True
    except ValueError:
        return False


LINK = re.compile(r'''(?:href|src)\s*=\s*["']([^"'#?]+)''', re.I)


def check_public(folder):
    """→ list of problems in the built website folder."""
    bad = []
    need = ["index.html", "jobs.json", "tools.html", "404.html", "sw.js", "manifest.webmanifest", "favicon.svg"]
    for n in need:
        if not os.path.exists(os.path.join(folder, n)):
            bad.append(f"missing file: {n}")
    bad += [f"[data] {x}" for x in check_data(folder) if "fell from" not in x]   # drop check was done before saving
    idx = ""
    try:
        with open(os.path.join(folder, "index.html"), encoding="utf-8") as f:
            idx = f.read()
    except Exception:
        pass
    for part in ('id="jobList"', 'id="mainNav"', "nav-admin", "config.js", "</html>"):
        if part not in idx:
            bad.append(f"home page is missing {part}")
    try:
        with open(os.path.join(folder, "manifest.webmanifest"), encoding="utf-8") as f:
            json.load(f)
    except Exception as e:
        bad.append(f"manifest broken: {e}")
    broken = []
    pages = 0
    for root, _, files in os.walk(folder):
        if "/models" in root or "doctor_backup" in root or "/.git" in root:
            continue
        for fn in files:
            if not fn.endswith(".html"):
                continue
            pages += 1
            path = os.path.join(root, fn)
            with open(path, encoding="utf-8", errors="ignore") as f:
                html = f.read()
            if fn != "admin.html" and "</html>" not in html[-400:]:
                bad.append(f"{os.path.relpath(path, folder)} is cut off")
            # older iPhones (iOS < 16.4) stop the WHOLE page script at a regex look-behind → nothing would show
            for sc in re.findall(r"(?is)<script\b(?![^>]*ld\+json)[^>]*>(.*?)</script>", html):
                if re.search(r"\(\?<[=!]", sc):
                    bad.append(f"{os.path.relpath(path, folder)}: regex look-behind (?<… in a script – breaks the page on older iPhones")
                    break
                if re.search(r"[\w\)\]]\s*\?\?\s*[\w\"'(\[-]|[\w\)\]]\?\.[A-Za-z_$\[(]", re.sub(r"(?m)//.*$", "", sc)):
                    print(f"::warning::{os.path.relpath(path, folder)}: uses ?? or ?. – very old phones (iOS < 13.4) cannot run it")
                    break
            if fn == "404.html":
                continue                                     # uses /… links on purpose
            html = re.sub(r"(?is)<script\b.*?</script>", "", html)   # links built by scripts are checked by QA
            for link in LINK.findall(html):
                if re.match(r"(?i)^(https?:|mailto:|tel:|data:|javascript:|//|whatsapp:)", link) or not link.strip():
                    continue
                target = os.path.normpath(os.path.join(root if not link.startswith("/") else folder, link.lstrip("/")))
                if link.endswith("/"):
                    target = os.path.join(target, "index.html")
                if not os.path.exists(target):
                    broken.append(f"{os.path.relpath(path, folder)} → {link}")
    if broken:
        bad.append(f"{len(broken)} broken inside links, e.g. " + " | ".join(broken[:3]))
    if pages < 10:
        bad.append(f"only {pages} pages built")
    return bad


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "data"
    if mode == "public":
        folder = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else os.path.join(HERE, "public")
        bad = check_public(folder)
        if bad:
            print("::error::SAFETY GUARD – website NOT published, the last good version stays online:")
            for b in bad:
                print("  ✘", b)
            sys.exit(1)
        print("✔ Safety guard: website checked – safe to publish")
        return
    bad = check_data(HERE)
    if not bad:
        print("✔ Safety guard: new job list checked – safe to save")
        return
    print("::warning::SAFETY GUARD – the new job list looks wrong, keeping the last good version:")
    for b in bad:
        print("  ✘", b)
    if "--no-restore" not in sys.argv:
        for name in DATA_FILES:
            old = _git_old(name)
            if old is not None:
                with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
                    f.write(old)
        print("  ↩ old jobs.json / schemes.json / quality.json put back")
        try:
            sys.path.insert(0, HERE)
            import seo_pages
            seo_pages.build()                                # job pages match the restored list
        except Exception:
            pass


if __name__ == "__main__":
    main()
