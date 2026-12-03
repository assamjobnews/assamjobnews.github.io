#!/usr/bin/env python3
"""
Website health check — run by .github/workflows/health-check.yml every 30 minutes.

It opens your live website like a visitor would and checks:
  • the home page, tools page, jobs data, settings file and AI model all load
  • the job list is still being updated (an early sign that something stopped)
  • pages are not too slow
  • the HTTPS certificate is not about to expire (useful after you add your own domain)

If something is wrong it marks the run as FAILED, and GitHub sends an e-mail to
your GitHub e-mail address (your Gmail). While the problem continues it reminds
you every 6 hours, not every 30 minutes.

Optional: add repository secrets GMAIL_USER and GMAIL_APP_PASSWORD (a Gmail
"App password") to get a more detailed e-mail, including a "website is back" e-mail.

The result is saved in health.json so the owner panel (admin.html) can show it.
"""
import net_guard  # noqa: F401  – blocks links to internal addresses (SSRF)
import json, os, re, socket, ssl, smtplib, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

IST = timezone(timedelta(hours=5, minutes=30))
STATE_FILE = "health.json"
REMIND_HOURS = 6          # remind again while still broken
STALE_HOURS = 3           # jobs not updated for this long = problem
SLOW_SECONDS = 5


def site_url():
    url = (os.environ.get("SITE_URL") or "").strip()
    if not url:
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        if "/" not in repo:
            sys.exit("Set SITE_URL or run inside GitHub Actions")
        owner, name = repo.split("/", 1)
        owner = owner.lower()
        url = f"https://{owner}.github.io/" if name.lower() == f"{owner}.github.io" else f"https://{owner}.github.io/{name}/"
    return url if url.endswith("/") else url + "/"


def get(url, method="GET", tries=3):
    """Fetch with retries so one slow moment does not cause a false alarm."""
    last = None
    for i in range(tries):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, method=method, headers={
                "User-Agent": "JobNews-HealthCheck/1.0", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read() if method == "GET" else b""
                return {"ok": True, "status": r.status, "ms": int((time.time() - t0) * 1000),
                        "body": body, "length": int(r.headers.get("Content-Length") or len(body))}
        except urllib.error.HTTPError as e:
            last = {"ok": False, "status": e.code, "ms": int((time.time() - t0) * 1000), "error": f"HTTP {e.code}"}
        except Exception as e:
            last = {"ok": False, "status": 0, "ms": int((time.time() - t0) * 1000), "error": str(e)[:120]}
        if i < tries - 1:
            time.sleep(10)
    return last


def cert_days_left(host):
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=15) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as s:
            exp = datetime.strptime(s.getpeercert()["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    return (exp - datetime.now(timezone.utc)).days


DATE_ISSUES = []          # filled from quality.json (date_check.py)


def run_checks(base):
    down, problems, warnings, checks = [], [], [], []

    home = get(base)
    checks.append({"name": "Home page", "ok": home["ok"], "ms": home["ms"], "info": home.get("error", "")})
    if not home["ok"]:
        down.append(f"Home page does not open ({home.get('error')})")
    elif b"<html" not in home["body"][:3000].lower():
        down.append("Home page opens but looks empty / wrong")
    elif home["ms"] > SLOW_SECONDS * 1000:
        warnings.append(f"Home page is slow ({home['ms'] / 1000:.1f} s)")

    tries = 3 if home["ok"] else 1          # site is down: no need to wait on every file
    for path, label in (("tools.html", "Photo tools page"), ("config.js", "Settings file"), ("guides.html", "Guides page")):
        r = get(base + path, tries=tries)
        checks.append({"name": label, "ok": r["ok"], "ms": r["ms"], "info": r.get("error", "")})
        if not r["ok"]:
            problems.append(f"{label} does not open ({r.get('error')})")

    r = get(base + "models/modnet.onnx", method="HEAD", tries=tries)
    ok = r["ok"] and r.get("length", 0) > 5_000_000
    checks.append({"name": "Background-remover AI file", "ok": ok, "ms": r["ms"], "info": r.get("error", "")})
    if not ok:
        problems.append("Background remover AI file is missing (models/modnet.onnx) — the remover will not work")

    jobs_info = {}
    r = get(base + "jobs.json", tries=tries)
    if not r["ok"]:
        checks.append({"name": "Job list", "ok": False, "ms": r["ms"], "info": r.get("error", "")})
        problems.append(f"Job list (jobs.json) does not open ({r.get('error')})")
    else:
        try:
            data = json.loads(r["body"])
            upd = datetime.fromisoformat(data["updatedAt"])
            if upd.tzinfo is None:
                upd = upd.replace(tzinfo=IST)
            age_h = (datetime.now(timezone.utc) - upd).total_seconds() / 3600
            n = len(data.get("jobs", []))
            srcs = data.get("sources", [])
            try:                       # the public copy hides source names → read the real names from the repo copy
                full = json.load(open("jobs.json", encoding="utf-8"))
                if isinstance(full.get("sources"), list):
                    srcs = full["sources"]
            except Exception:
                pass
            jobs_info = {"count": n, "updatedAt": data["updatedAt"], "ageHours": round(age_h, 1), "sources": srcs}
            auto = data.get("auto") or {}
            auto_on = auto.get("enabled", True) is not False and auto.get("sourcesOn", 1) > 0
            src_on = auto.get("sourcesOn", 7)
            stale_limit = STALE_HOURS if src_on >= 3 else 24      # few sources → fewer changes
            if not auto_on:
                age_h_check = 0                                       # owner turned auto jobs OFF
            else:
                age_h_check = age_h
            fine = (n > 0 or not auto_on) and age_h_check < stale_limit
            checks.append({"name": "Job list", "ok": fine, "ms": r["ms"],
                           "info": f"{n} jobs, updated {age_h:.1f} h ago, {len(srcs)} sources working"})
            if n == 0 and auto_on:
                problems.append("Job list is empty")
            if auto_on and src_on > 0 and len(srcs) == 0:
                problems.append("No job source is working right now (all job websites failed)")
            if age_h_check >= stale_limit:
                problems.append(f"Jobs have not been updated for {age_h:.0f} hours — the auto-update has stopped "
                                "(open GitHub → Actions → 'Auto-update jobs' and press 'Run workflow' / 'Enable workflow')")
            if auto_on and 0 < len(srcs) < min(4, src_on):
                warnings.append(f"Only {len(srcs)} job sources are working: {', '.join(srcs)}")
        except Exception as e:
            checks.append({"name": "Job list", "ok": False, "ms": r["ms"], "info": "broken file"})
            problems.append(f"Job list file is broken ({str(e)[:80]})")

    # accuracy guard results (quality.json, written by accuracy_check.py with each job update)
    try:
        q = json.load(open("quality.json", encoding="utf-8"))
        st = q.get("stats", {})
        checks.append({"name": "Accuracy check", "ok": not q.get("own"), "ms": 0,
                       "info": f"{st.get('checked', 0)} posts checked, {st.get('fixed', 0)} corrected, {st.get('hidden', 0)} taken off, {st.get('linksOk', 0)} links open"})
        for x in q.get("own", [])[:10]:
            line = f"Your post “{x.get('title', '')[:70]}”: {x.get('why', '')}"
            # a wrong link / impossible date in the owner's own post can hurt visitors → e-mail
            (problems if re.search(r"DOES NOT OPEN|BEFORE the posted date|missing", x.get("why", "")) else warnings).append(line)
        for x in q.get("warnings", [])[:5]:
            warnings.append(x.get("why", ""))
        di = q.get("dateIssues") or []
        checks.append({"name": "Date check", "ok": not di, "ms": 0,
                       "info": f"{q.get('dateOk', 0)} last dates confirmed, {len(di)} need checking"})
        DATE_ISSUES[:] = di
    except FileNotFoundError:
        pass
    except Exception as e:
        warnings.append(f"Could not read the accuracy check ({str(e)[:60]})")

    # 🩺 Auto Doctor (auto_doctor.py): what it repaired by itself, and what it could not repair
    try:
        doc = json.load(open("doctor.json", encoding="utf-8"))
        fixed_today = [x for x in doc.get("fixed", []) if str(x.get("at", ""))[:10] == datetime.now(IST).date().isoformat()]
        needs = doc.get("needsOwner") or []
        checks.append({"name": "Auto doctor", "ok": not needs, "ms": 0,
                       "info": f"{len(fixed_today)} problem(s) repaired automatically today, {len(needs)} need you"})
        for x in needs[:8]:
            (problems if re.search(r"is broken and no good copy", x) else warnings).append("🩺 " + x)
    except FileNotFoundError:
        pass
    except Exception as e:
        warnings.append(f"Could not read the auto doctor report ({str(e)[:60]})")

    try:                     # posts of the trusted Assam website that are not on our site (coverage.json, made by update_jobs.py)
        cov = json.load(open("coverage.json", encoding="utf-8"))
        miss = cov.get("missing") or []
        checks.append({"name": "Coverage check", "ok": not miss, "ms": 0,
                       "info": f"{len(miss)} recent posts of the trusted Assam website missing" if miss else "all recent posts are on the site"})
        for m in miss[:8]:
            warnings.append(f"Not on the site yet: “{m.get('title', '')[:80]}” – {m.get('why', '')}")
    except Exception:
        pass
    try:                     # India helper (reads Indian govt websites that block computers outside India)
        ind = (json.load(open("quality.json", encoding="utf-8")) or {}).get("india") or {}
        age = ind.get("helperAge")
        if age is not None:
            checks.append({"name": "India helper", "ok": age < 7, "ms": 0,
                           "info": f"last upload {age:.1f} h ago · {ind.get('helperPages', 0)} official pages"})
            if age >= 7:
                warnings.append(f"🇮🇳 India helper stopped {age:.0f} hours ago – start india_helper.py again on the computer / phone in India "
                                f"({ind.get('want', 0)} blocked official pages are waiting)")
    except Exception:
        pass
    host = base.split("/")[2].split(":")[0]
    if not base.startswith("https://"):
        return down, problems, warnings, checks, jobs_info
    try:
        days = cert_days_left(host)
        checks.append({"name": "HTTPS certificate", "ok": days > 7, "ms": 0, "info": f"{days} days left"})
        if days <= 7:
            problems.append(f"HTTPS certificate of {host} expires in {days} days")
        elif days <= 14:
            warnings.append(f"HTTPS certificate of {host} expires in {days} days")
    except Exception as e:
        checks.append({"name": "HTTPS certificate", "ok": False, "ms": 0, "info": str(e)[:80]})
        if home["ok"]:
            warnings.append(f"Could not check the HTTPS certificate ({str(e)[:60]})")

    return down, problems, warnings, checks, jobs_info


def send_mail(subject, text):
    user, pw = os.environ.get("GMAIL_USER", "").strip(), os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not user or not pw:
        return False
    to = os.environ.get("ALERT_TO", "").strip() or user
    msg = MIMEText(text, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
            s.login(user, pw)
            s.send_message(msg)
        print("E-mail sent to", to)
        return True
    except Exception as e:
        print("Could not send e-mail:", e)
        return False


def output(key, val):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"{key}={val}\n")


def summary(md):
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")


def main():
    base = site_url()
    now = datetime.now(IST)
    print("Checking", base)
    down, problems, warnings, checks, jobs_info = run_checks(base)
    status = "down" if down else "problem" if problems else "ok"
    issues = down + problems

    try:
        old = json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:
        old = {}
    old_status = old.get("status", "ok")

    alert = False
    if status != "ok":
        last_alert = old.get("lastAlert")
        if old_status == "ok" or not last_alert or \
           now - datetime.fromisoformat(last_alert) > timedelta(hours=REMIND_HOURS):
            alert = True

    state = {
        "site": base,
        "status": status,
        "since": old.get("since") if old_status == status and old.get("since") else now.isoformat(timespec="seconds"),
        "lastAlert": now.isoformat(timespec="seconds") if alert else old.get("lastAlert"),
        "lastChange": now.isoformat(timespec="seconds") if old_status != status else old.get("lastChange"),
        "issues": issues,
        "warnings": warnings,
        "checks": checks,
        "jobs": jobs_info,
        "dateMailed": old.get("dateMailed") or [],
    }
    # 📅 dates that could not be confirmed → ONE e-mail per new post (the website itself already shows
    #    "⚠️ Date not confirmed" on those posts, so this is a gentle note, not a "website is down" alarm)
    new_dates = [x for x in DATE_ISSUES if str(x.get("id")) not in set(map(str, state["dateMailed"]))]
    if new_dates:
        body = ["These posts have a start / last date that could not be confirmed.",
                "On the website they show “⚠️ Date not confirmed – check the notice” (never a wrong “Closed”).",
                "Please open ⚙️ Dashboard → 📅 Dates, look at the official notice and press the right date.", ""]
        for x in new_dates[:25]:
            body.append(f"• {x.get('title', '')[:110]}\n   Problem: {x.get('why', '')}\n" + (f"   Second opinion: {x['wit']}\n" if x.get('wit') else "") + f"   Notice: {x.get('link') or x.get('page') or '-'}")
        if send_mail(f"📅 JobNews: {len(new_dates)} post date(s) need your check", "\n".join(body)):
            state["dateMailed"] = (state["dateMailed"] + [str(x.get("id")) for x in new_dates])[-400:]
    # only save (and commit) when something important changed, to keep the repo clean
    important = lambda s: {k: s.get(k) for k in ("status", "since", "lastAlert", "issues", "dateMailed")}
    if important(state) != important(old):
        json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        output("changed", "true")

    icon = {"ok": "✅", "problem": "⚠️", "down": "🚨"}[status]
    lines = [f"## {icon} Website status: {status.upper()}", f"Site: {base}", f"Checked: {now:%d %b %Y %I:%M %p} IST", ""]
    lines += [f"- {'✅' if c['ok'] else '❌'} **{c['name']}** {c['info']} {'(' + str(c['ms']) + ' ms)' if c['ms'] else ''}" for c in checks]
    if issues:
        lines += ["", "### Problems"] + [f"- {x}" for x in issues]
    if warnings:
        lines += ["", "### Early warnings"] + [f"- {x}" for x in warnings]
    report = "\n".join(lines)
    print(report)
    summary(report)

    mailed = False
    if alert:
        mailed = send_mail(f"{icon} JobNews website {'is DOWN' if status == 'down' else 'has a problem'}",
                           report.replace("**", "").replace("## ", "").replace("### ", "\n"))
    elif status == "ok" and old_status != "ok":
        send_mail("✅ JobNews website is working again", report.replace("**", "").replace("## ", ""))

    # if no Gmail app password is set, a FAILED run makes GitHub e-mail you instead
    output("alert", "true" if alert and not mailed else "false")
    output("status", status)
    output("issues", " | ".join(issues)[:900].replace("\n", " "))


if __name__ == "__main__":
    main()
