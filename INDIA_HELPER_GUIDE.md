# 🇮🇳 India Helper – বন্ধ চৰকাৰী ৱেবছাইটবোৰ সকলো ঠাইৰ পৰা খোলাৰ ব্যৱস্থা

## সমস্যাটো কি?
APSC, Gauhati High Court, DHS, NHM, DME, DEE, Assam Rifles, AIIMS Guwahati – এই ৱেবছাইটবোৰে
**ভাৰতৰ বাহিৰৰ কম্পিউটাৰ** বন্ধ কৰি ৰাখিছে। আমাৰ ৰবট (GitHub) আমেৰিকা/ইউৰোপৰ কম্পিউটাৰত চলে,
সেয়েহে খুলিব নোৱাৰে। আপোনাৰ ফোন/কম্পিউটাৰ ভাৰতত আছে – সেয়েহে আপুনি খুলিব পাৰে।

## সমাধান (স্বয়ংক্ৰিয়)
1. ৰবটে যিবোৰ পেজ খুলিব নোৱাৰে, সেইবোৰৰ তালিকা `india_urls.json` ত লিখি থয়।
2. ভাৰতত থকা এটা ফোন/কম্পিউটাৰত **india_helper.py** চলে – সি প্ৰতি ৩০ মিনিটত তালিকাখন পঢ়ে,
   পেজবোৰ খোলে, আৰু লেখাখিনি GitHub ৰ `india_cache/` ফোল্ডাৰত upload কৰে।
3. পিছৰ update ত ৰবটে সেই লেখা পঢ়ি official notice, তাৰিখ মিলায়।
4. Helper বন্ধ হ'লে কোনো ক্ষতি নহয় – আগৰ দৰে job website ৰ পৰা খবৰ আহি থাকিব,
   আৰু ⚙️ Dashboard / Gmail ত "India helper stopped" বুলি জনাব।

---

## ধাপ ১ – GitHub token বনাওক (এবাৰ মাত্ৰ)
1. github.com → ওপৰৰ সোঁফালে আপোনাৰ ফটো → **Settings**
2. একেবাৰে তলত **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**
3. Token name: `india-helper` · Expiration: **1 year**
4. Repository access: **Only select repositories** → আপোনাৰ jobnews repository
5. Permissions → Repository permissions → **Contents: Read and write**
6. **Generate token** → `github_pat_...` লেখাটো copy কৰি ৰাখক (কাকো নিদিব)

## ধাপ ২ – কোনোবা এটা উপায় বাছক

### উপায় A – Android ফোন (বিনামূলীয়া, আটাইতকৈ সহজ)
1. Play Store নহয় – **F-Droid** ৰ পৰা **Termux** app install কৰক।
2. Termux খুলি এইবোৰ এটা এটাকৈ লিখক:
   ```
   pkg install python -y
   termux-setup-storage
   cp /sdcard/Download/india_helper.py ~/
   python india_helper.py --test
   python india_helper.py
   ```
   (india_helper.py ফাইলটো আগতে ফোনৰ Download ফোল্ডাৰত ৰাখক)
3. প্ৰথমবাৰ repository নাম (যেনে `myname/jobnews`) আৰু token সুধিব – দিয়ক।
4. Termux খোলা থাকক (notification ত "Acquire wakelock" টিপক) – ফোন চাৰ্জত থাকিলে ভাল।

### উপায় B – Windows কম্পিউটাৰ
1. python.org ৰ পৰা Python install কৰক ("Add to PATH" ✔)।
2. `india_helper.py` আৰু `Start India Helper (Windows).bat` একেটা ফোল্ডাৰত ৰাখক।
3. `.bat` ফাইলটোত double-click কৰক – window খোলা থাকক।
4. সদায় চলিবলৈ: Windows Task Scheduler → "At log on" ত এই .bat ফাইল।

### উপায় C – Oracle Cloud বিনামূলীয়া কম্পিউটাৰ (Mumbai / Hyderabad) – ২৪ ঘণ্টা চলে
1. oracle.com/cloud/free ত account খোলক, Home region: **India West (Mumbai)**।
2. "Always Free" Ubuntu VM বনাওক, SSH কৰি:
   ```
   python3 india_helper.py --test
   nohup python3 india_helper.py > helper.log 2>&1 &
   ```

### উপায় D – টকা দি India proxy (কম্পিউটাৰ নালাগে)
GitHub repository → Settings → Secrets and variables → Actions → New repository secret:
- `INDIA_PROXY` = `http://user:pass@IP:PORT` (ভাৰতীয় IP থকা proxy), **নাইবা**
- `PROXY_API_URL` = `https://api.scraperapi.com/?api_key=KEY&country_code=in&url={url}`

---

## ঠিকমতে চলিছে নে নাই কেনেকৈ জানিম?
- ⚙️ Dashboard → Accuracy → "🇮🇳 India helper: ✅ working (last upload … h ago)"
- `python india_helper.py --test` → "8 of 8 opened" ৰ দৰে আহিব লাগে।
- GitHub ত `india_cache/` ফোল্ডাৰটো নতুনকৈ update হৈ থাকিব।

## সুৰক্ষা
- `india_helper_config.json` ত token থাকে – এই ফাইল কাকো নিদিব, upload নকৰিব (.gitignore ত আছে)।
- `india_cache/` আৰু `india_urls.json` ৱেবছাইটত publish নহয় (কেৱল ৰবটৰ বাবে)।
