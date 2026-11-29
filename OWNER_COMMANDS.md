# 📜 Owner's standing commands (মালিকৰ স্থায়ী নিৰ্দেশ)

The robot (update_jobs.py and its helpers) and anyone who changes this website must follow these
rules. They are permanent until the owner changes them. Newest first.

## 🔎 00. FINAL CHECK on Google (29 Nov 2026)
> "Google r search barot search korile xokolu details powa hay … etu final check t thoi diya"

Every open post is also searched on Google (like a person in the search bar). Every result about the
SAME recruitment is opened and read to the end (PDFs inside it too). A website found this way that shows
**the same last date** counts as one more confirmation (it can bring a waiting post on to the site).
A result with a **different** date is only shown to the owner (Dashboard → Dates) – it never changes or
hides a post by itself (Google also finds older adverts of the same office). The post's own source never counts.
File: `google_check.py` (called from `cross_check.py`). Dashboard → Dates shows "🔎 Google final check".
Note: google.com itself shows robots a "not a robot" page and Google's search API is closed to new users
(ends 1 Jan 2027), so the robot uses Google News search – the same Google index, free, no key.
Gentle: max 45 searches per run, stops by itself if Google says "too many".

## 🚫 0. A job found on only ONE website is NOT shown (29 Nov 2026)
> "Nelage dukhabo"

The owner said no: do not show a job just because one more Assam job website is trusted.
A post stays waiting (⏳ Dashboard → Accuracy) until its date matches the official notice or
another job website. Only the owner can show it earlier (✅ button in the Dashboard).

## 🔬 1. Deep check EVERYTHING (29 Nov 2026)
> "xokolu check deep sek hobo lagibo, vitort goi sabo lagibo, website tur ketiya loi xekh nhoi vitort tetiya loi xumai jabo lagibo"

**What the owner said:** check everything deeply. Go inside every page and read it to the very end.

How the robot does it:
| What | Before | Now (deep) |
|---|---|---|
| Official notice PDFs | first 6 pages only | **every page to the end** (safety stop 300 pages, files up to 25 MB) |
| Official web page with no date | gave up | **opens the notice PDFs linked inside that page** and reads them |
| Search on other job websites | 2–6 results, first matching post only | **10 results, every matching post** |
| Search result is only a short excerpt | judged by the excerpt | **opens the post itself and reads it to the end** |
| Newest posts of other websites ("inside reading") | newest 100–150 per site (~1,500) | **page after page back 50 days** (≈4,700 posts, up to 10 pages per site) |
| Posts searched per run | fixed 45 | **no fixed limit**: batch after batch for 8 minutes, the rest first in the next run |
| Pages read for dates / details / official links per run | 150–160 | 300–400 |

Every post is searched deeply again every 24 hours while it is open (6 hours if no other website has it yet).
⚙️ Dashboard → Date Check shows "🔬 Deep check: X of Y open posts fully checked".

## 🇮🇳 2. Assam + Central Government jobs only (29 Nov 2026)
Every Assam post, plus Central Government jobs from all over India. Other states' own jobs and exams are left out
automatically (job_scope.py). The owner's own posts are never touched.

## 🌏 3. Blocked official websites must be read from India (28 Nov 2026)
APSC, Gauhati HC, DHS, NHM, DME, DEE, Assam Rifles and AIIMS Guwahati block computers outside India.
They are read through the India helper / India proxy (india_route.py, INDIA_HELPER_GUIDE.md).

## Earlier commands (still active)
- Only official website links are shown to visitors. Never show which website a post came from.
- No post goes online until it is confirmed (date matches the official notice or other job websites).
- Office notices are only an early signal. The post shown is the job website's post, with all its text copied.
- Show **Start Date** (above) and **Last Date** (below). Never show "Posted on".
- Dates: official notice first, then jobassam.in (most trusted), then the other job websites. Start dates too.
- Never answer "not found" from a quick look. Search inside the posts first, and give the real reason.
- Bugs must repair themselves (auto doctor). Everything keeps working after moving to a custom domain.
- The 30-minute auto-check text is shown only in the ⚙️ Dashboard, never to visitors.
