#!/usr/bin/env python3
"""
JobNews India helper  –  run this on any computer, phone or free cloud computer that is IN INDIA.

Why: many government websites (APSC, Gauhati High Court, DHS, NHM, DME, DEE, Assam Rifles, AIIMS Guwahati,
colleges …) do not open from outside India. The website's robot runs on GitHub (USA). This helper opens those
pages from India every 30 minutes and uploads them to your GitHub repository (folder india_cache/). The robot
reads them from there. Nothing else is changed.

Needs only Python 3 (no extra packages). Optional: "pip install pypdf" → PDF notices are read too.

First start:   python3 india_helper.py          (it asks for the GitHub token + repository once, then keeps running)
Run once:      python3 india_helper.py --once   (for Task Scheduler / cron)
Test only:     python3 india_helper.py --test   (checks that this computer can open the blocked websites)
"""
import base64
import hashlib
import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, "india_helper_config.json")
EVERY_MIN = 30
MAX_PAGES = 80                   # per round
MAX_BYTES = 3_000_000
HEARTBEAT_H = 6                  # upload at least every 6 hours (so the robot knows the helper is alive)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
DEFAULT = ["https://apsc.nic.in/", "https://ghconline.gov.in/index.php/recruitment/", "https://dhs.assam.gov.in/",
           "https://nhm.assam.gov.in/", "https://dme.assam.gov.in/", "https://dee.assam.gov.in/",
           "https://assamrifles.gov.in/", "https://aiimsguwahati.ac.in/"]
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def key(url):
    return hashlib.sha1(url.encode("utf-8", "ignore")).hexdigest()[:20]


def now():
    return datetime.now(IST)


def say(*a):
    print(now().strftime("%d %b %H:%M"), *a, flush=True)


# ------------------------------------------------------------------ settings
def settings():
    try:
        with open(CONF, encoding="utf-8") as f:
            c = json.load(f)
    except Exception:
        c = {}
    c["token"] = os.environ.get("JN_GITHUB_TOKEN") or c.get("token", "")
    c["repo"] = os.environ.get("JN_REPO") or c.get("repo", "")
    c["branch"] = os.environ.get("JN_BRANCH") or c.get("branch", "")
    if not c["token"] or not c["repo"]:
        print("\nJobNews India helper – first start\n")
        c["repo"] = c["repo"] or input("GitHub repository (example: myname/jobnews): ").strip().strip("/")
        c["token"] = c["token"] or input("GitHub token (fine-grained, 'Contents: Read and write' for that repository): ").strip()
        with open(CONF, "w", encoding="utf-8") as f:
            json.dump({"repo": c["repo"], "token": c["token"], "branch": c["branch"]}, f)
        try:
            os.chmod(CONF, 0o600)
        except OSError:
            pass
        print("Saved in india_helper_config.json (keep this file private).\n")
    return c


# ------------------------------------------------------------------ GitHub (stdlib only)
def gh(c, method, path, body=None):
    req = urllib.request.Request("https://api.github.com/repos/" + c["repo"] + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + c["token"], "Accept": "application/vnd.github+json",
                                          "User-Agent": "jobnews-india-helper", "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def gh_file(c, path):
    try:
        d = gh(c, "GET", f"/contents/{path}?ref={c['branch']}")
        if d.get("content"):
            return base64.b64decode(d["content"]).decode("utf-8", "replace")
        if d.get("download_url"):
            with urllib.request.urlopen(d["download_url"], timeout=60) as r:
                return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    return None


def gh_commit(c, files, message):
    """files: {path: text or None (delete)} → ONE commit (git data API). Retries when the robot pushed meanwhile."""
    for attempt in range(4):
        try:
            ref = gh(c, "GET", f"/git/ref/heads/{c['branch']}")
            head = ref["object"]["sha"]
            base_tree = gh(c, "GET", f"/git/commits/{head}")["tree"]["sha"]
            tree = []
            for p, text in files.items():
                if text is None:
                    tree.append({"path": p, "mode": "100644", "type": "blob", "sha": None})
                else:
                    b = gh(c, "POST", "/git/blobs", {"content": text, "encoding": "utf-8"})
                    tree.append({"path": p, "mode": "100644", "type": "blob", "sha": b["sha"]})
            t = gh(c, "POST", "/git/trees", {"base_tree": base_tree, "tree": tree})
            cm = gh(c, "POST", "/git/commits", {"message": message, "tree": t["sha"], "parents": [head]})
            gh(c, "PATCH", f"/git/refs/heads/{c['branch']}", {"sha": cm["sha"], "force": False})
            return True
        except urllib.error.HTTPError as e:
            if e.code in (409, 422) and attempt < 3:
                time.sleep(5)
                continue
            raise
    return False


# ------------------------------------------------------------------ reading pages from India
def tidy_html(s):
    """smaller + stable: no scripts / styles / hidden tokens, so an unchanged page is not uploaded again"""
    s = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", s)
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r'(?i)<input[^>]*type=["\']?hidden[^>]*>', " ", s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def pdf_to_text(b):
    try:
        import io
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(b))
        return "\n".join((p.extract_text() or "") for p in r.pages[:12])[:200_000]
    except Exception:
        return None


def read(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-IN,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        b = r.read(MAX_BYTES)
        ct = (r.headers.get("Content-Type") or "").lower()
        final = r.geturl()
    if "pdf" in ct or b[:5] == b"%PDF-":
        t = pdf_to_text(b)
        if t is None:
            return None, "PDF (install pypdf to read PDFs)", final
        return ("text", t), "", final
    cs = "utf-8"
    m = re.search(r"charset=([\w-]+)", ct)
    if m:
        cs = m.group(1)
    return ("html", tidy_html(b.decode(cs, "replace"))), "", final


def one_round(c, state):
    if not c.get("branch"):
        c["branch"] = gh(c, "GET", "")["default_branch"]
    want = gh_file(c, "india_urls.json")
    urls = list((json.loads(want).get("urls") or {}).keys()) if want else []
    urls = list(dict.fromkeys(urls + DEFAULT))[:MAX_PAGES]
    old_idx = json.loads(gh_file(c, "india_cache/_index.json") or "{}")
    items = old_idx.get("items") or {}
    files, ok, bad = {}, 0, 0
    for u in urls:
        try:
            res, err, final = read(u)
        except Exception as e:
            res, err, final = None, str(e)[:120], u
        k = key(u)
        if not res:
            bad += 1
            prev = items.get(u) or {}
            items[u] = {**prev, "err": err, "tried": now().isoformat(timespec="seconds")}
            continue
        kind, text = res
        h = hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()
        prev = items.get(u) or {}
        if prev.get("h") != h:
            files[f"india_cache/{k}.txt"] = text
        items[u] = {"f": f"{k}.txt", "t": now().isoformat(timespec="seconds"), "kind": kind, "h": h, "final": final}
        ok += 1
    # pages nobody needs any more → removed (only files that really exist in the repository)
    keep = set(urls)
    existing = {v.get("f") for v in (old_idx.get("items") or {}).values() if v.get("f")}
    for u in list(items):
        if u not in keep:
            f = items.pop(u).get("f")
            if f and f in existing:
                files[f"india_cache/{f}"] = None
    last_up = state.get("lastUpload", "")
    heartbeat = not last_up or now() - datetime.fromisoformat(last_up) > timedelta(hours=HEARTBEAT_H)
    if files or heartbeat:
        idx = {"updatedAt": now().isoformat(timespec="seconds"), "helper": "india_helper.py",
               "ok": ok, "failed": bad, "items": items}
        files["india_cache/_index.json"] = json.dumps(idx, ensure_ascii=False, indent=0)
        gh_commit(c, files, f"India helper: {ok} official pages read from India [skip ci]")
        state["lastUpload"] = now().isoformat(timespec="seconds")
        say(f"✔ {ok} pages opened from India, {bad} failed, {len(files) - 1} files uploaded")
    else:
        say(f"✔ {ok} pages opened from India, {bad} failed – nothing changed, nothing uploaded")
    if ok == 0 and urls:
        say("⚠ Not one page opened. Is this computer really in India and online?")


def test():
    print("Testing the websites that block computers outside India …")
    from concurrent.futures import ThreadPoolExecutor

    def one(u):
        try:
            res, err, _ = read(u, timeout=20)
            return u, bool(res), err
        except Exception as e:
            return u, False, str(e)[:80]
    good = 0
    with ThreadPoolExecutor(8) as ex:
        for u, ok, err in ex.map(one, DEFAULT):
            print(("  ✔ " if ok else "  ✖ ") + u + ("" if ok else "  " + err), flush=True)
            good += 1 if ok else 0
    print(f"\n{good} of {len(DEFAULT)} opened." + (" This computer works as the India helper." if good >= 4 else
          " This computer cannot open them either – use a computer / phone / cloud computer in India."))
    return good


def main():
    if "--test" in sys.argv:
        test()
        return
    c = settings()
    state = {}
    while True:
        try:
            one_round(c, state)
        except urllib.error.HTTPError as e:
            say("✖ GitHub refused:", e.code, "– check the token (Contents: Read and write) and the repository name")
        except Exception as e:
            say("✖ round failed:", str(e)[:160])
        if "--once" in sys.argv:
            break
        time.sleep(EVERY_MIN * 60)


if __name__ == "__main__":
    main()
