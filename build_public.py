"""
build_public.py – makes the folder that is put ONLINE  →  ./public
====================================================================
Only the files visitors need go online. Python scripts, caches, settings, the owner's
lists (flagged.json, quality.json, manual_jobs.json …) stay private in the repository.

    python3 build_public.py            # → ./public
    python3 build_public.py out_dir

Used by the GitHub workflow (every 30 min). For Cloudflare Pages connected to GitHub:
    Build command:  python3 build_public.py      Build output directory:  public

The public jobs.json is a light copy: only posts that are shown on the website, without
the names / links of the job websites the posts were collected from.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["index.html", "robots.txt", "_headers", "schemes.json", "tools.html", "bg-engine.js", "config.js", "ads.txt",
         "sw.js", "favicon.svg", "404.html", "manifest.webmanifest", "og-image.png", "CNAME", "about.html",
         "contact.html", "privacy.html", "disclaimer.html", "terms.html", "guides.html", "admin.html",
         "promo.mp4", "promo.jpg"]
DIRS = ["models", "icons"]
# fields only the robots / the owner need – never online
PRIVATE = {"applyLink", "source", "firstSeen", "dxw", "offH", "hold", "offPre", "lk", "dreg"}


def shown(j):
    return isinstance(j, dict) and j.get("title") and not (j.get("auto") and not j.get("off"))


def slim(j):
    out = {k: v for k, v in j.items() if k not in PRIVATE or not j.get("auto")}
    if j.get("auto"):
        if re.search(r"(?i)news|exam preparation", str(j.get("source") or "")):
            out["source"] = "news"                                     # the site shows "Official link" for news items
        det = dict(out.get("details") or {})
        det.pop("Source", None)
        out["details"] = det
    return out


def owner_layer(data):
    """The owner's own decisions from the ⚙️ Dashboard are put on again while building the website –
    so they go online even when the job robot (update_jobs.py) failed this time."""
    try:
        with open(os.path.join(HERE, "settings.json"), encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        return
    ids = lambda k: {int(x) for x in (st.get(k) or []) if str(x).isdigit()}
    hid, ok = ids("hiddenJobs"), ids("allowedJobs")
    try:
        import publish_gate
        ok |= publish_gate.owner_checked(st)                          # dates set by the owner = confirmed by the owner
    except Exception:
        pass
    jobs = [j for j in data.get("jobs", []) if not (isinstance(j, dict) and j.get("auto") and j.get("id") in hid)]
    for j in jobs:
        if isinstance(j, dict) and j.get("id") in ok and j.get("hold") and j.get("offH"):
            j["off"] = j.pop("offH")                                   # ✅ Show pressed by the owner
            j.pop("hold", None)
    data["jobs"] = jobs
    try:
        sys.path.insert(0, HERE)
        import owner_edits
        owner_edits.apply(jobs, HERE, st, log=lambda *a: None)
    except Exception as e:
        print("owner corrections not added:", e)


def main(out=None):
    out = os.path.abspath(out or os.path.join(HERE, "public"))
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    for f in FILES + glob.glob(os.path.join(HERE, "guide-*.html")):
        p = f if os.path.isabs(f) else os.path.join(HERE, f)
        if os.path.isfile(p):
            shutil.copy2(p, out)
    for d in DIRS:
        if os.path.isdir(os.path.join(HERE, d)):
            shutil.copytree(os.path.join(HERE, d), os.path.join(out, d))

    with open(os.path.join(HERE, "jobs.json"), encoding="utf-8") as f:
        data = json.load(f)
    before = json.dumps(data, sort_keys=True)
    owner_layer(data)
    if json.dumps(data, sort_keys=True) != before:                     # job pages (seo_pages.py) read this file too
        with open(os.path.join(HERE, "jobs.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    jobs = [slim(j) for j in data.get("jobs", []) if shown(j)]
    pub = dict(data)
    pub["jobs"] = jobs
    pub["count"] = len(jobs)
    pub["sources"] = [re.sub(r"^.*?(\(\d.*\))?$", lambda m: f"source {i + 1} {m.group(1) or ''}".strip(), s)
                      for i, s in enumerate(data.get("sources") or [])]   # only how many work, not their names
    with open(os.path.join(out, "jobs.json"), "w", encoding="utf-8") as f:
        json.dump(pub, f, ensure_ascii=False, separators=(",", ":"))

    os.makedirs(os.path.join(out, "d"))                                # full details – only of posts that are shown
    ids = {str(j.get("id")) for j in jobs}
    for p in glob.glob(os.path.join(HERE, "d", "*.json")):
        if os.path.basename(p)[:-5] in ids:
            shutil.copy2(p, os.path.join(out, "d"))

    r = subprocess.run([sys.executable, os.path.join(HERE, "seo_pages.py"), out], cwd=HERE)   # job pages + sitemap + robots
    open(os.path.join(out, ".nojekyll"), "w").close()
    n = sum(len(fs) for _, _, fs in os.walk(out))
    print(f"Public folder ready: {out} · {len(jobs)} posts in jobs.json ({os.path.getsize(os.path.join(out, 'jobs.json')) // 1024} KB) · {n} files")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
