"""
Owner's own corrections from the ⚙️ Dashboard → "📋 All posts" (settings.json → "postEdits").

The owner can open ANY post and correct it himself – title, start / last date, official link, apply link,
the short details table and the full details page. This runs as the LAST step of every robot run,
so the owner's correction always wins and is never overwritten by the automatic checks.

settings.json:
  "postEdits": {
     "<id>": {"title": "...", "loc": "Nangal, Punjab", "org": "...", "start": "YYYY-MM-DD", "last": "YYYY-MM-DD",
              "off": "https://official notice", "ap": "https://apply page", "apk": "online" | "form",
              "details": {"Key": "Value", ...},          # replaces the short details table
              "rich": "text of the full details page",   # simple text format, see text_to_blocks()
              "at": "YYYY-MM-DD"}
  }
(Showing / hiding a post uses the existing lists "allowedJobs" / "hiddenJobs".)

Full details text format (one item per line, empty line = new block):
  ## Heading            ### Small heading
  Key :: Value          (table row)   –  a link:  Click Here -> https://...
  Key ::: Value         (bold key + text, no table)
  - list item           1. numbered item
  || Col 1 | Col 2      (table head)  /  | a | b   (table row)  /  |* a | b  (bold row, e.g. Total)
  >> text               (short summary paragraph)
  any other line = a paragraph
"""
import json
import os
import re
from datetime import datetime

ISO = re.compile(r"^\d{4}-\d\d-\d\d$")
URL = re.compile(r"^https?://[^\s\"'<>]+$", re.I)
LINK_CELL = re.compile(r"^(.*?)\s*->\s*(https?://\S+)$", re.I)
APPLY_ROW = re.compile(r"(?i)apply\s*online|application\s*form|registration|register|login|apply\s*link|apply\s*now")
NOTICE_ROW = re.compile(r"(?i)notification|advertisement|notice|advt")


def _nice(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%-d %B %Y")
    except Exception:
        return iso


def _cell(s):
    s = str(s).strip()
    m = LINK_CELL.match(s)
    return [m.group(1).strip() or "Click Here", m.group(2)] if m else s


def _cells(s):
    return [_cell(c) for c in s.strip().strip("|").split(" | ")]


def text_to_blocks(txt):
    blocks, cur = [], None

    def flush():
        nonlocal cur
        if cur:
            blocks.append(cur)
        cur = None

    for raw in str(txt or "")[:40000].splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if line.startswith("### "):
            flush(); blocks.append({"h": line[4:].strip(), "l": 3}); continue
        if line.startswith("## "):
            flush(); blocks.append({"h": line[3:].strip(), "l": 2}); continue
        if line.startswith("||"):
            flush(); cur = {"t": {"head": _cells(line[2:]), "rows": []}}; continue
        if line.startswith("|"):
            if not (cur and "t" in cur):
                flush(); cur = {"t": {"head": [], "rows": []}}
            if line.startswith("|*"):
                cur["t"].setdefault("b", []).append(len(cur["t"]["rows"]))
                line = line[1:]
            cur["t"]["rows"].append(_cells(line[1:])); continue
        if line.startswith(">> "):
            flush(); blocks.append({"p": line[3:].strip(), "ex": 1}); continue
        if " ::: " in line:
            k, v = line.split(" ::: ", 1)
            if not (cur and "kv" in cur and "tb" not in cur):
                flush(); cur = {"kv": []}
            cur["kv"].append([k.strip(), _cell(v)]); continue
        if " :: " in line:
            k, v = line.split(" :: ", 1)
            if not (cur and "kv" in cur and "tb" in cur):
                flush(); cur = {"kv": [], "tb": 1}
            cur["kv"].append([k.strip(), _cell(v)]); continue
        m = re.match(r"^[-•*]\s+(.*)", line)
        if m:
            if not (cur and "ul" in cur):
                flush(); cur = {"ul": []}
            cur["ul"].append(_cell(m.group(1))); continue
        m = re.match(r"^\d{1,2}[.)]\s+(.*)", line)
        if m:
            if not (cur and "ol" in cur):
                flush(); cur = {"ol": []}
            cur["ol"].append(_cell(m.group(1))); continue
        flush()
        blocks.append({"p": line})
    flush()
    return blocks


def _set_detail(det, pattern, label, value):
    hit = False
    for k in list(det):
        if re.search(pattern, k, re.I):
            det[k] = value
            hit = True
    if not hit:
        det[label] = value


def _patch_links(blocks, off, ap):
    """Important Links rows in the full details page get the owner's links."""
    changed = False
    for b in blocks:
        for row in b.get("kv") or []:
            if len(row) < 2 or not isinstance(row[1], list) or len(row[1]) < 2:
                continue
            if ap and APPLY_ROW.search(str(row[0])) and row[1][1] != ap:
                row[1] = [row[1][0] or "Click Here", ap]; changed = True
            elif off and NOTICE_ROW.search(str(row[0])) and not APPLY_ROW.search(str(row[0])) and row[1][1] != off:
                row[1] = [row[1][0] or "Click Here", off]; changed = True
    return changed


LOC_ROW = re.compile(r"(?i)^\s*((job|work)\s*location|location|place\s+of\s+posting|posting\s+place|job\s+place)\s*$")


def _patch_loc(blocks, loc):
    """Location rows of the full details page get the owner's place."""
    changed = False
    for b in blocks:
        for row in b.get("kv") or []:
            if len(row) >= 2 and LOC_ROW.match(str(row[0])) and row[1] != loc:
                row[1] = loc
                changed = True
    return changed


def apply(jobs, here, raw_settings=None, log=print):
    raw = raw_settings or {}
    edits = raw.get("postEdits") if isinstance(raw.get("postEdits"), dict) else {}
    if not edits:
        return 0
    by_id = {str(j.get("id")): j for j in jobs if isinstance(j, dict)}
    out_dir = os.path.join(here, "d")
    n = 0
    for jid, e in edits.items():
        j = by_id.get(str(jid))
        if not j or not isinstance(e, dict):
            continue
        n += 1
        det = j.get("details") if isinstance(j.get("details"), dict) else {}
        if isinstance(e.get("details"), dict) and e["details"]:
            det = {str(k)[:80]: str(v)[:600] for k, v in e["details"].items() if str(k).strip() and str(v).strip()}
        t = str(e.get("title") or "").strip()
        if t and t[:220] != j.get("title"):
            j["title"] = t[:220]
            if not j.get("news"):
                try:
                    import seo_pages
                    j["page"] = seo_pages.slug(j)            # the job page file is named from the title – keep the link right
                except Exception:
                    pass
        loc = str(e.get("loc") or "").strip()
        if loc:
            j["location"] = loc[:80]                      # the place shown on the card (📍)
            for k in list(det):
                if re.search(r"(?i)^(job\s*)?location$|place of posting", k):
                    det[k] = loc[:80]
        org = str(e.get("org") or "").strip()
        if org:
            j["org"] = org[:150]
        s = str(e.get("start") or "")
        if ISO.match(s):
            j["startDate"] = s
            j["dschk"] = 1
            j.pop("dsa", None)
            _set_detail(det, r"start|opening|begin", "Application Start", _nice(s))
        l = str(e.get("last") or "")
        if ISO.match(l):
            j["lastDate"] = l
            j["dv"] = 2                                   # the owner's date – shown as confirmed
            j.pop("dxw", None)
            _set_detail(det, r"last\s*date|closing|end\s*date", "Last Date", _nice(l))
        off = str(e.get("off") or "").strip()
        if URL.match(off):
            if j.get("hold"):
                j["offH"] = off                           # still waiting for confirmation – kept parked
            else:
                j["off"] = off
                j.pop("offH", None)
        ap = str(e.get("ap") or "").strip()
        if URL.match(ap):
            j["ap"] = ap
            j["apk"] = "form" if e.get("apk") == "form" else "online"
            j["apd"] = 1                                  # the owner checked it: a direct apply page
        if det:
            j["details"] = det
        fn = os.path.join(out_dir, re.sub(r"[^0-9A-Za-z_-]", "", str(jid)) + ".json")
        rich = str(e.get("rich") or "").strip()
        try:
            if rich:
                b = text_to_blocks(rich)
                if b:
                    os.makedirs(out_dir, exist_ok=True)
                    _patch_links(b, off if URL.match(off) else "", ap if URL.match(ap) else "")
                    if loc:
                        _patch_loc(b, loc[:80])
                    with open(fn, "w", encoding="utf-8") as f:
                        json.dump({"b": b}, f, ensure_ascii=False, separators=(",", ":"))
                    j["rx"] = len(b)
            elif (URL.match(off) or URL.match(ap) or loc) and os.path.isfile(fn):
                with open(fn, encoding="utf-8") as f:
                    d = json.load(f)
                c1 = _patch_links(d.get("b") or [], off if URL.match(off) else "", ap if URL.match(ap) else "")
                c2 = _patch_loc(d.get("b") or [], loc[:80]) if loc else False
                if c1 or c2:
                    with open(fn, "w", encoding="utf-8") as f:
                        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
        except Exception as ex:
            log(f"  ! owner edit of post {jid}: full details not saved ({ex})")
        j["oe"] = 1                                       # edited by the owner (Dashboard shows ✍️)
    if n:
        log(f"Owner's own corrections (Dashboard → All posts): {n} posts")
    return n
