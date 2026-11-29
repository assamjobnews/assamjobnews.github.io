# JobNews — Automatic Job Updates

## ⭐ সহজ উপায়: এবাৰ 10 মিনিট সময় দিলে website সদায় খোলা থাকিব আৰু job নিজে নিজে আহিব (₹0)

কেৱল এটা GitHub account লাগিব। Setup এবাৰ কৰিলেই হ'ল, তাৰ পিছত আপুনি একো কৰিব নালাগে।

1. **github.com**-লৈ যাওক আৰু **Sign up** টিপক। "Continue with Google"-ৰে Gmail দি account খুলিব পাৰে।
2. ওপৰৰ সোঁফালে থকা **+** টিপি **New repository** বাছক।
   - Name-ত `jobnews` লিখক।
   - **Public** বাছক।
   - **Create repository** টিপক।
3. নতুন page-ত **"uploading an existing file"** link-টো টিপক।
   - Zip খুলি `jobnews` folder-ৰ **ভিতৰৰ সকলো file** drag কৰি দিয়ক।
   - তাৰ পিছত **Commit changes** টিপক।
   - ⚠️ `.github` folder-টো লুকুৱাই থোৱা থাকে। Computer-ত "show hidden files" অন কৰি এই folder-টোও upload কৰিব লাগিব। নহ'লে `.github/workflows/update-jobs.yml` file-টো হাতেৰে বনাব লাগিব: **Add file → Create new file**-ত নামটো লিখি file-টোৰ ভিতৰৰ লেখা paste কৰক।
4. **Settings → Pages**-লৈ যাওক। "Source"-ত **GitHub Actions** বাছক।
5. **Actions** tab-লৈ যাওক।
   - Workflow-বোৰ অন কৰাৰ button দেখা পালে টিপক।
   - **Auto-update jobs → Run workflow** টিপক।
6. 2–3 মিনিট পিছত website এই link-ত খোল খাব: **https://<আপোনাৰ-github-নাম>.github.io/jobnews/**

তাৰ পিছত GitHub-এ প্ৰতি 30 মিনিটত নিজে নিজে নতুন job আনি website update কৰিব, দিনে-ৰাতিয়ে। আপোনাৰ computer বা phone অন ৰাখিব নালাগে।

(খুব বেছি traffic-ৰ বাবে পিছত Cloudflare যোগ কৰিব পাৰে। তলৰ "BIG TRAFFIC" অংশ চাওক।)

---

নতুন job ওলালে website-ত **নিজে নিজে** যোগ হয়। কোনো code edit কৰিব নালাগে।

## কেনেকৈ কাম কৰে

```
Job websites (RSS feed)  →  update_jobs.py  →  jobs.json  →  index.html (website)
     প্ৰতি 30 মিনিটত              job details উলিয়ায়         website-এ প্ৰতি 5 মিনিটত check কৰে
```

| File | কাম |
|---|---|
| `index.html` | মূল website (jobs, results, admit card, upcoming, photo tools, PDF, age calculator, bio-data maker) |
| `update_jobs.py` | Job feed-ৰ পৰা নতুন job আনি `jobs.json` বনায় |
| `server.py` | Website চলায় আৰু প্ৰতি 30 মিনিটত update কৰে |
| `jobs.json` | সকলো live job (নিজে নিজে update হয়, edit নকৰিব) |
| `manual_jobs.json` | নিজে যোগ কৰা job (📌 FEATURED হৈ ওপৰত থাকে) |
| `.github/workflows/update-jobs.yml` | GitHub-ত বিনামূলীয়া auto-update |

## Option 1: নিজৰ computer বা server-ত চলাওক

```bash
cd jobnews
python3 server.py            # http://localhost:8001, প্ৰতি 30 মিনিটত update
python3 server.py 8080 15    # port 8080, প্ৰতি 15 মিনিটত update
```
Python 3 থাকিলেই হ'ব। কোনো package install কৰিব নালাগে।

## Option 2: GitHub-ত বিনামূলীয়াকৈ online (পৰামৰ্শ দিয়া হৈছে)

1. github.com-ত এটা নতুন **public** repository বনাওক (যেনে `jobnews`)।
2. এই folder-ৰ সকলো file upload কৰক (`.github` folder-টোও লাগিব)।
3. **Settings → Pages → Source: Deploy from a branch → `main` / root → Save**।
4. **Actions** tab খুলি workflow-টো enable কৰক, তাৰ পিছত **Run workflow** টিপক।
5. আপোনাৰ website: `https://<username>.github.io/jobnews/`

এতিয়াৰ পৰা GitHub-এ প্ৰতি 30 মিনিটত নতুন job নিজে নিজে যোগ কৰিব।
(GitHub-এ কেতিয়াবা schedule-টো কিছু মিনিট পলমকৈ চলায়। এইটো স্বাভাৱিক।)

## আপোনাৰ WhatsApp / Telegram link দিয়া

`index.html` খুলি `const SITE = {` বিচাৰক আৰু নিজৰ link দিয়ক:

```js
const SITE = {
  whatsapp: "https://whatsapp.com/channel/XXXX",
  telegram: "https://t.me/yourchannel",
  youtube:  "",
  facebook: "",
  email:    "you@gmail.com",
};
```
খালী (`""`) থকা button-বোৰ website-ত নেদেখুৱায়।

## নিজে job যোগ কৰা (Featured)

`manual_jobs.json` file-ত এনেকৈ লিখক:

```json
[
  {
    "title": "Manipur Police Constable Recruitment 2026",
    "org": "Manipur Police",
    "location": "Manipur",
    "posts": "2,000",
    "lastDate": "2026-12-10",
    "category": "govt",
    "applyLink": "https://manipurpolice.gov.in",
    "details": { "Qualification": "10th Pass", "Age Limit": "18–27 Years" }
  }
]
```
`category` হ'ব পাৰে: `govt`, `private`, `result`, `admit`, `notify`, `admission`, `scholarship`।
পৰৱৰ্তী update-ৰ পিছত এই job-টো 📌 FEATURED হৈ ওপৰত দেখা যাব।

## নতুন job source যোগ কৰা

`update_jobs.py`-ৰ ওপৰৰ অংশত থকা `SOURCES` list-ত RSS feed যোগ কৰক:

```python
SOURCES = [
    {"name": "FreeJobAlert", "url": "https://www.freejobalert.com/feed/"},
    {"name": "MySite",       "url": "https://example.com/feed"},
]
```

## মন কৰিব লগা কথা
- Auto job-ৰ **Read & Apply** button-এ source website-ৰ notification page খোলে। তাত official apply link থাকে।
- Apply কৰাৰ আগতে official website-ত details মিলাই চাব।
- **Upcoming Jobs** অংশটো এতিয়াও `index.html`-ৰ `UPCOMING` list-ৰ পৰা নিজে edit কৰিব লাগে।


## 🟢 Assam Corner (নতুন)

- **Assam Jobs / Admit Card-Exam / Results**: এই তিনিটা column আপোনা-আপুনি update হয়।
  - Source: NENow Assam Career, DailyAssamJob, GyaanJob, AssamJobAlert, FreeJobAlert আৰু আন feed।
  - Location "Assam" বা নামত APSC, SLPRB, SLRC, ADRE, SEBA, AHSEC, Guwahati, Dibrugarh, BTC আদি থকা post ইয়াত আহে।
- **Assam Exam & Admit Card Tracker**: এই table-খন হাতেৰে update কৰিব লাগে।
  - `index.html`-ত `ASSAM_TRACKER` list-খন সলনি কৰক।
  - `ASSAM_TRACKER_DATE`-ত শেষবাৰ check কৰা তাৰিখ লিখক।
  - status হ'ব পাৰে: `out`, `open`, `wait`, `soon`, `closed`।
- **Upcoming list**: `index.html`-ৰ `UPCOMING` list-ত আছে।
- **manual_jobs.json**: `"expires": "2026-12-11"` দিলে সেই তাৰিখৰ পিছত entry-টো নিজে নিজে আঁতৰি যায়। `"pinned": true` দিলে 📌 FEATURED হৈ ওপৰত থাকে।

⚠️ এই তাৰিখবোৰ unofficial job site-ৰ পৰা লোৱা। Apply কৰাৰ আগতে official website-ত নিশ্চিত কৰক।


## 🚀 BIG TRAFFIC: লাখ লাখ মানুহ একেলগে খুলিলেও চলিবৰ বাবে

`server.py` testing আৰু কম/মধ্যম traffic-ৰ বাবেহে।
- Test-ত 1,000 জন মানুহ একেলগে খোলোঁতে 0 error হৈছিল, প্ৰায় 2,000 req/sec।
- 10 লাখ মানুহৰ বাবে site-টো **Cloudflare CDN**-ত ৰাখক। ইয়াত static file-ৰ request **free আৰু unlimited**, আৰু সমগ্ৰ পৃথিৱীত 300-তকৈ বেছি data center-ৰ পৰা file যায়।

### Setup (এবাৰ কৰিলেই হ'ব, প্ৰায় 20 মিনিট)
1. **GitHub**-ত account খোলক আৰু নতুন repository বনাওক। `jobnews` folder-ৰ সকলো file upload কৰক, `.github` folder-টোও লাগিব।
2. **Cloudflare**-ত free account খোলক (dash.cloudflare.com)।
3. Cloudflare-ত **My Profile → API Tokens → Create Token → "Edit Cloudflare Workers"** template বাছি token বনাওক।
4. Cloudflare dashboard-ৰ **Workers & Pages** page-ৰ সোঁফালে থকা **Account ID** copy কৰক।
5. GitHub repo-ত **Settings → Secrets and variables → Actions → New repository secret** লৈ যাওক আৰু দুটা secret যোগ কৰক:
   - `CLOUDFLARE_API_TOKEN`
   - `CLOUDFLARE_ACCOUNT_ID`
6. GitHub-ৰ **Actions** tab-লৈ যাওক, তাত **Auto-update jobs** বাছি **Run workflow** টিপক।
7. Site-টো `https://jobnews.<আপোনাৰ-নাম>.workers.dev`-ত খোল খাব।
   - নিজৰ domain লগাব বিচাৰিলে Cloudflare-ৰ Worker settings-ত **Domains & Routes**-ৰ পৰা যোগ কৰক।

ইয়াৰ পিছত প্ৰতি 30 মিনিটত GitHub-এ নতুন job আনিব। নতুন job থাকিলেহে Cloudflare-ত publish কৰিব।

### Site-টো দ্ৰুত কৰিবলৈ code-ত কি কি কৰা হৈছে
- `jobs.json` compact আৰু gzip কৰি পঠিওৱা হয় (প্ৰায় 35 KB)। 2 মিনিটলৈকে সকলোৱে একে URL পায়, সেয়ে CDN-ৰ cache-ৰ পৰাই উত্তৰ যায়।
- PDF tool (jsPDF, 360 KB) কেৱল PDF বনোৱাৰ সময়তহে load হয়।
- Browser-এ শেষবাৰৰ job list মনত ৰাখে, সেয়ে network লেহেমীয়া হ'লেও job লগে লগে দেখা যায়।
- Tab বন্ধ বা background-ত থাকিলে নতুন job check কৰা বন্ধ থাকে। আন সময়ত প্ৰতি 5 মিনিটৰ লগত 0–60 second random সময় যোগ কৰা হয়, যাতে সকলোৱে একে মুহূৰ্তত server-লৈ request নপঠায়।
- Server-লৈ যাব নোৱাৰিলে ক্ৰমান্বয়ে বেছি সময় ৰৈ আকৌ চেষ্টা কৰে।
- নতুন job নাথাকিলে `jobs.json` আকৌ লিখা নহয়, সেয়ে অদৰকাৰী deploy নহয়।
- `server.py`-ত memory cache, gzip, ETag/304 আৰু 2048-ৰ request queue আছে। `.py` আদি private file বাহিৰলৈ নিদিয়ে।

### Cloudflare-ৰ বাহিৰৰ বিকল্প
- **GitHub Pages**: free, কিন্তু মাহত প্ৰায় 100 GB bandwidth-ৰ soft limit আছে। ইয়াৰে প্ৰায় 15 লাখ বাৰ page খুলিব পাৰি।
- **Netlify**: `_headers` file-টো ইয়াতো কাম কৰে। Free plan-ৰ bandwidth সীমিত।

---

## 💰 Earning money (Google AdSense) — checklist

Already built for you:
- `about.html`, `contact.html`, `privacy.html` (includes the Google ads/cookie wording), `disclaimer.html`, `terms.html`
- `guides.html` with 4 original guides (`guide-*.html`) — **read them, correct anything, and add your own experience**
- Auto-collected jobs show only facts with our own short summary and **always credit and link the source** (no copied article text)
- The fake email "Subscribe" box has been removed (it now shows WhatsApp/Telegram links from `config.js`)

You do:
1. Buy your own domain (e.g. `yourname.in`) and connect it to GitHub Pages. AdSense does **not** accept `github.io` addresses.
2. Edit `config.js`: put your real `email`, `owner` name and channel links.
3. Write your own posts regularly (Assam jobs explained: who can apply, how to apply, documents). Add them as new `guide-*.html` files (copy one and change the text) and link them from `guides.html`.
4. After 1–2 months, apply at adsense.google.com.
5. After approval: paste `ca-pub-…` into `adsenseClient` in `config.js`, and put Google's line into `ads.txt`.
6. Never click your own ads or ask friends to click them.


## 🔐 Owner Panel + 🚨 Gmail alert (কেৱল মালিকৰ বাবে)

**Owner panel:** `https://<username>.github.io/jobnews/admin.html`
(এই link কাকো নিদিব; Google-তো নাহে — `robots.txt` আৰু `noindex`।)

Panel-ত:
- 📊 **Visitors** — আজি / 7 দিন / 30 দিন: কিমান মানুহ, কোন state/দেশৰ পৰা, কেতিয়া (ঘণ্টা অনুসৰি chart), Mobile নে Computer, কোন page, ক'ৰ পৰা আহিছে (Google, WhatsApp …)।
- 🩺 **Website health** — এতিয়া website ঠিকে চলিছে নে, job list কেতিয়া update হ'ল, "Update jobs now" button।
- 📝 **My jobs** — নিজে job যোগ / edit / delete (`manual_jobs.json`)। Website-ৰ ওপৰত দেখুৱায়।
- ⚙️ **Settings & contacts** — e-mail, নাম, WhatsApp, Telegram, YouTube, Facebook, AdSense id, GoatCounter code সলনি (`config.js`)।

### এবাৰ কৰিব লগা setup
1. **GoatCounter (visitor count, free):** goatcounter.com → sign up → code (যেনে `rahuljobs`) → panel-ৰ Settings বা `config.js`-ত `goatcounter: "rahuljobs"`।
   তাৰ পিছত GoatCounter → আপোনাৰ নাম → **API** → new key → ✔ *Read statistics* → key টো panel login-ত দিয়ক।
2. **GitHub key:** GitHub → Settings → Developer settings → *Fine-grained tokens* → Generate →
   Repository access: *Only select repositories* → `jobnews` → Permissions: **Contents: Read and write**, **Actions: Read and write**.
3. `admin.html` খোলক → GitHub username + key (+ GoatCounter key) → Log in। Key কেৱল আপোনাৰ নিজৰ browser-ত থাকে।

### 🚨 Website বন্ধ হ'লে Gmail alert
- `.github/workflows/health-check.yml` প্ৰতি 30 মিনিটত website পৰীক্ষা কৰে (home page, tools, config, AI model, job list পুৰণি হৈছে নে)।
- কিবা ভুল হ'লে run টো **fail** হয় → GitHub-এ আপোনাৰ GitHub account-ৰ Gmail-লৈ নিজে e-mail পঠায়
  (GitHub → Settings → Notifications → Actions → "Send notifications for failed workflows only" ✔)। বন্ধ থাকিলে প্ৰতি 6 ঘণ্টাত মনত পেলাই দিয়ে।
- **বিস্তাৰিত Gmail (optional):** Google Account → Security → 2-Step Verification → *App passwords* → 16-অক্ষৰৰ password।
  Repo → Settings → Secrets and variables → Actions → **Secrets:** `GMAIL_USER` (আপোনাৰ gmail), `GMAIL_APP_PASSWORD`;
  **Variables:** `ALERT_TO` (যি gmail-লৈ alert যাব)। তেতিয়া "website DOWN" আৰু "website ঠিক হ'ল" দুয়োটা mail আহিব।
- নিজৰ domain ল'লে Variable `SITE_URL` = `https://yourdomain.in/` দিব।
- GitHub-এ 60 দিন repo-ত একো activity নহ'লে scheduled run বন্ধ কৰিব পাৰে — সেয়েহে **UptimeRobot** (free, 5 মিনিট) ও লগাই ৰাখক: uptimerobot.com → Add monitor → HTTP(s) → আপোনাৰ link → alert: আপোনাৰ Gmail।

> সৎ কথা: এইটো static website, server-ত login নাই। নিৰাপত্তা আহে আপোনাৰ GitHub key-ৰ পৰা — key নহ'লে কোনেও একো চাব বা সলনি কৰিব নোৱাৰে; website-ত কোনো গোপন কথা নাথাকে। Key কাকো নিদিব, আনৰ phone-ত "Remember me" নিদিব।


## 🏛️ Assam Govt Schemes (অসম চৰকাৰৰ আঁচনি)
- Website-ত Assam Corner-ৰ তলত **Assam Govt Schemes** অংশ আছে (menu: 🏛️ Schemes)।
- **📰 Latest scheme news** নিজে নিজে update হয়: `update_jobs.py`-এ প্ৰতি 30 মিনিটত SarkariYojana (Assam), Google News আৰু NENow-ৰ পৰা কেৱল Assam-ৰ আঁচনিৰ খবৰ বাছি `schemes.json`-ত ৰাখে। GitHub Actions-এ এই file নিজে save কৰে।
- **ডাঙৰ আঁচনিৰ card** (Orunodoi, Nijut Moina, Jibon Prerana, CMAAA, MMUA, Ayushman Asom, Scooty, Apun Ghar, Apun Bahan, Pension, MMLSAY) হাতেৰে পৰীক্ষা কৰা। টকাৰ পৰিমাণ বা নিয়ম সলনি হ'লে `index.html`-ত `ASSAM_SCHEMES` আৰু `SCHEMES_CHECKED` সলনি কৰক।
- নতুন খবৰৰ source যোগ কৰিবলৈ `update_jobs.py`-ত `SCHEME_SOURCES`।

## 🔄 Auto-update ON/OFF (Owner Panel → "🔄 Auto-update ON/OFF")
- **Automatic jobs** সকলো একেলগে ON/OFF। OFF কৰিলে কেৱল "My jobs"-ত দিয়া নিজৰ job দেখুৱায়।
- **Job types:** Govt, Private, Results, Admit cards, Notifications, Admissions, Scholarships — প্ৰত্যেকটো বেলেগে ON/OFF।
- **Job websites (sources):** প্ৰত্যেক website বেলেগে ON/OFF। **＋ Add a new source**-ত নতুন website-ৰ RSS link দি যোগ কৰিব পাৰি (সৰ্বাধিক 15টা)।
- **Assam scheme news** ON/OFF।
- Save কৰিলে `settings.json` সলনি হয় আৰু GitHub-এ নিজে update চলায় — 3–5 মিনিটত website সলনি হয়।

---

## 🛡️ ভুৱা (Fake) চাকৰিৰ খবৰ ধৰা ব্যৱস্থা

প্ৰতি ৩০ মিনিটত প্ৰতিটো automatic খবৰ নিজে নিজে পৰীক্ষা কৰা হয় (`fake_check.py`):

| কি চোৱা হয় | ফল |
|---|---|
| Official website `.gov.in` / `.nic.in` / `.ac.in` নেকি | ✅ বিশ্বাসযোগ্য |
| একে খবৰ ২-৩টা job website-ত আছে নেকি | ✅ বিশ্বাসযোগ্য |
| Website কিমান পুৰণি (নতুন website = সন্দেহ) | ⚠️ |
| টকা খোজে (registration / joining fee, UPI, PhonePe) | 🚫 |
| WhatsApp / Telegram-ত apply, gmail-ত CV, bit.ly link | 🚫 |
| “ঘৰত বহি দিনে ₹৩০০০”, like-and-earn আদি | 🚫 |

- **✅ Official site** – website-ত সেউজীয়া চিন।
- **⚠️ Verify first** – সন্দেহ আছে; website-ত থাকে, কিন্তু Dashboard-ত আপোনাক দেখুৱায়।
- **🗑️ নিশ্চিত ভুৱা** – নিজে নিজে আঁতৰি যায়।

**আপুনি কি কৰিব:** ⚙️ Dashboard → **🛡️ Fake check**
1. “Please check these” – link খুলি চাওক → **🗑️ Remove** বা **✅ Genuine**।
2. “Remove any job quickly” – নাম লিখি যিকোনো খবৰ লগে লগে আঁতৰাওক।
3. ভুলতে আঁতৰিলে “Removed jobs” → **↩️ Bring back**।
4. Blocked words / Blocked websites লিখি ৰাখিব পাৰে।
5. Website-ত login কৰি থাকিলে job-ৰ details-ত **🗑️ Remove this job (owner)** বুটামো দেখিব।

সলনি কৰাৰ ৩–৫ মিনিটত website update হয়। ⚠️ কোনো যন্ত্ৰই ১০০% সঠিক নহয় – শেষ সিদ্ধান্ত সদায় আপোনাৰ।

---

## 🏛️ Official website-ৰ পৰা পোনপটীয়াকৈ খবৰ (`official_sources.py`)

প্ৰতি ৩০ মিনিটত ২২খন official website-ৰ notice page খুলি নতুন recruitment / result / admit card notice আনে:
SLPRB, SEBA/SLRC, APSC, Gauhati High Court, DHS, NHM, DME, DEE, Gauhati Univ, Dibrugarh Univ, Tezpur Univ, Cotton Univ, IIT Guwahati, NIT Silchar, AAU, AEGCL, Oil India, Assam Rifles, AIIMS Guwahati, MPSC Manipur, NEIGRIHMS, ISRO।

- এবাৰ পোৱা notice `official_seen.json`-ত মনত ৰাখে – একে খবৰ দুবাৰ নাহে।
- কাৰ্ডত **🏛️ … (official)** লিখা থাকে, safety check-ত ✅।
- বন্ধ কৰিব খুজিলে: Dashboard → 🔄 Auto-update → **Official websites** OFF।
- নতুন website যোগ কৰিবলৈ `official_sources.py`-ৰ `OFFICIAL_SITES` তালিকাত এটা শাৰী দিয়ক।
- কিছুমান *.assam.gov.in website-এ বিদেশৰ server বন্ধ কৰি ৰাখে; সেইবোৰ নাপালে চুপচাপ বাদ দিয়ে, পিছত আকৌ চেষ্টা কৰে।

## 🔍 Google-ৰ বাবে (SEO) – `seo_pages.py`

- প্ৰতিটো খবৰৰ নিজা page: `job/<নাম>-<id>.html` (title, description, key details, how to apply, dates, FAQ, related jobs)।
- খোলা চাকৰিত Google **JobPosting** data – Google-ৰ job search box-ত দেখা যাব পাৰে।
- `sitemap.xml` আৰু `robots.txt` নিজে বনায় (GitHub workflow-ত)।
- নিজৰ domain কিনিলে: Dashboard → ⚙️ Settings → **Website address**-ত লিখক।
- **Google Search Console** (search.google.com/search-console)-ত website যোগ কৰি `sitemap.xml` জমা দিয়ক – এইটো এবাৰ কৰিলেই হ'ব।

---

## ⚡ Speed (দ্ৰুত কৰাৰ ব্যৱস্থা)

- `sw.js` – দ্বিতীয়বাৰ খোলোঁতে page, logo, script ফোনৰ memory-ৰ পৰা লগে লগে খোল খায়; খবৰৰ তালিকা সদায় internet-ৰ পৰা নতুনকৈ আনে (৪ ছেকেণ্ডত নাপালে সংৰক্ষিত copy দেখুৱায়)। admin.html-ত ই কাম নকৰে।
- খবৰৰ তালিকা page load হোৱাৰ লগে লগে download আৰম্ভ হয়।
- `jobs.json` সৰু কৰা হৈছে (৫৬ KB → ৪৮ KB, compress কৰি)।
- তলৰ অংশবোৰ screen-লৈ অহাৰ পিছতহে আঁকে (`content-visibility`)।
- Photo Tools-ৰ ১৩ MB AI file mobile data-ত আগতীয়াকৈ download নহয়।
- Official website ৩ বাৰ নাপালে ৬ ঘণ্টালৈ বাদ দিয়ে – update দ্ৰুত হয়।

## ✅ সম্পূৰ্ণ পৰীক্ষা আৰু সংশোধন (27 Nov)
- **Job Alerts box:** আগতে email লৈ "Subscribed" দেখুৱাইছিল, কিন্তু কোনো email নাযায়। এতিয়া সঁচা কথা কয়: "Save JobNews on my phone"।
  WhatsApp / Telegram channel খুলিলে `config.js`-ত `whatsapp:` / `telegram:` link দিয়ক, তেতিয়া Join button নিজে ওলাব।
- **Location:** "Gauhati High Court Kohima / Aizawl / Itanagar Bench" এতিয়া Nagaland / Mizoram / Arunachal হিচাপে দেখুৱায় (Assam নহয়)।
- **Official titles:** "1.Advertisement 2.Terms Of Reference…" ধৰণৰ বেয়া title আঁতৰোৱা হয়; "ADVERTISEMENT NO. 14/2026" আগভাগ চুটি কৰা হয়; interview notice-ত "Interview Notice" লিখা হয়।
- **Job page:** "Last date" দুবাৰ নেদেখুৱায়।
- **নতুন file:** `favicon.svg` (browser tab-ৰ icon), `404.html` (ভুল link খুলিলে সুন্দৰ page)।
- Home page-ত Google/Facebook share-ৰ বাবে title/description (Open Graph) আৰু canonical link যোগ কৰা হ'ল।

---

## 📂 নতুন ভাগ (Categories) – 27 Nov

এতিয়া website-ত মুঠ **13 টা ভাগ** আছে। প্ৰতিটো নতুন post নিজে নিজে সঠিক ভাগত বহে।

| ভাগ | কি থাকে |
|---|---|
| 💼 Job | চৰকাৰী চাকৰি |
| 🏆 Results | Result, merit list |
| 🎫 Admit Card | Admit card, call letter |
| 📝 Entrance Exam | JEE, NEET, CUET, TET, UGC NET আদি |
| 🎓 Admission | Admission, counselling, seat allotment |
| 🏛️ Scheme | চৰকাৰী আঁচনিৰ খবৰ (Orunodoi, Nijut Moina …) |
| 📌 Miscellaneous | বাকী notice (extension, shortlist, form fill-up) |
| 💰 Scholarship | NSP, INSPIRE, NMMS, PM YASASVI আদি |
| 🏢 Private Job | Private চাকৰি |
| 📚 Competitive Exam (GK) | GK, প্ৰস্তুতিৰ notes |
| 📄 Question Paper / Answer Key | পুৰণা প্ৰশ্নকাকত, answer key |
| 📅 Exam Date | Exam routine, date sheet, interview schedule |
| 📖 Syllabus | Syllabus আৰু exam pattern |

**ক'ত দেখা যায়:** home page-ৰ job list-ৰ ওপৰত বুটামবোৰ (প্ৰতিটোত সংখ্যা সহ), আৰু সোঁফালে "📂 Categories" বাকচ। Mobile-ত বুটামবোৰ আঙুলিৰে বাওঁ-সোঁ টানিব পাৰি।

**নতুন automatic source:** Education News (Assam), Education News India, Scholarship News, GK & Exam Preparation। Dashboard → Auto-update-ত এইবোৰ ON/OFF কৰিব পাৰি।

**নিজে post দিলে:** Dashboard → Add job-ত "Category" বাকচৰ পৰা 13 টাৰ যিকোনো এটা বাছক।

**মনত ৰাখিব:** Entrance, Admission, Scholarship-ৰ সংখ্যা খবৰৰ ওপৰত নিৰ্ভৰ কৰে; সময় অনুসৰি কম-বেছি হয়। GK, Syllabus, Question Paper বেছি দিনলৈ (200–400 দিন) থাকে।

---

## ✅ Accuracy guard (ভুল তথ্য ৰোধ) – প্ৰতি ৩০ মিনিটত নিজে নিজে

ফাইল: `accuracy_check.py`। প্ৰতিবাৰ job update হওঁতে (৩০ মিনিটত এবাৰ) ই প্ৰতিটো post পৰীক্ষা কৰে।

**নিজে নিজে শুধৰায়:**
- বানান ভুল (যেনে Recruitement → Recruitment, Guwahti → Guwahati)
- ভঙা আখৰ/চিন (â€™, &amp;), অতিৰিক্ত space, ভঙা bracket
- আধাতে কাটি যোৱা বা অতি দীঘল organisation-ৰ নাম
- Title-ত লিখা Last Date-ৰ লগত নিমিলা Last Date
- Title-ত লিখা post-ৰ সংখ্যাৰ লগত নিমিলা সংখ্যা
- Result/Admit Card-ত দেখুওৱা পুৰণি তাৰিখ
- ভৱিষ্যতৰ "posted" তাৰিখ

**Website-ৰ পৰা আঁতৰায় (মানুহে ভুল নুবুজিবলৈ):**
- Last date পাৰ হোৱা ৭ দিনতকৈ বেছি হ'লে (প্ৰথম ৭ দিন "⛔ Closed" দেখুৱায়)
- পুৰণি বছৰৰ (2024 বা আগৰ) notice
- একেটা খবৰ দুবাৰ
- নোখোলা link (404 / website নাই), দুবাৰ পৰীক্ষাত একেই ফলাফল পালে
  (চৰকাৰী site লেহেমীয়া বা বন্ধ থাকিলে "dead" বুলি নধৰে)

**আপোনাক জনায়:** Dashboard → "✅ Accuracy check"
- আপোনাৰ নিজৰ post-ত ভুল থাকিলে (আপোনাৰ ফাইল কেতিয়াও সলনি নকৰে)।
- Home page-ৰ scheme card / tracker-ৰ official link নোখোলা হ'লে।

নিজৰ post-ৰ link নোখোলা হ'লে বা last date posted date-ৰ আগৰ হ'লে health check-এ **email-ও পঠায়**।

**ভুলকৈ আঁতৰালে:** তাতেই "↩️ It is correct" টিপক। Post-টো ঘূৰি আহিব আৰু আৰু কেতিয়াও আঁতৰোৱা নহ'ব।

Visitor-এ প্ৰতিটো post খুলিলে "🔎 Accuracy check" লাইন দেখে, আৰু "🚩 Report a mistake" বুটামেৰে email কৰিব পাৰে।
এই বুটাম তেতিয়াহে দেখা যায় যেতিয়া `config.js`-ত আপোনাৰ আচল email দিয়া থাকে।

ফলাফলৰ ফাইল: `quality.json` আৰু `link_cache.json` (GitHub-এ নিজে save কৰে)।
