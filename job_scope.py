"""
Which posts belong on JobNews (owner's rule, 29 Nov 2026):
    ✔ Assam  – every Assam post (state govt, central offices in Assam, private, results, admit cards …)
    ✔ Central Government – all India (SSC, UPSC, Railways, Banks, Defence, CAPF, PSUs, AIIMS/IIT/NIT,
      central universities, CSIR/ICAR/DRDO/ISRO, KVS/NVS, NTA exams …) – wherever in India the office is
    ✖ other states' own jobs/exams (state PSCs, state police, state boards, district courts, state
      universities, state health missions, municipal corporations …)

classify(job) -> "assam" | "central" | "other"
Owner's own posts are never touched (update_jobs only calls this for automatic posts).
"""
import re

# ---------------------------------------------------------------- central government bodies
_C = r"""
 ssc | staff\ selection\ commission | upsc | union\ public\ service | ibps | rrb | rrc | railway | railways | metro\ rail\ corporation\ \(central\)
 | indian\ army | indian\ navy | indian\ air\ force | air\ force | iaf | coast\ guard | agniveer | agnipath | territorial\ army | sainik\ school
 | assam\ rifles | crpf | bsf | cisf | itbp | ssb | sashastra\ seema | nsg | capf | intelligence\ bureau | \bib\b\ acio | cbi | nia | ncb | bro | border\ roads | mes
 | defence | ministry\ of | government\ of\ india | govt\.?\ of\ india | central\ govt | central\ government | union\ territory\ of\ ladakh\ \(mha\)
 | aiims | all\ india\ institute | jipmer | pgimer | nimhans | neigrihms | rims\ imphal | esic | cghs | safdarjung | ram\ manohar\ lohia | rml\ hospital
 | lady\ hardinge | kalawati | ccras | ccrh | ccrum | ccryn | aiia | icmr | nihfw | ayush\ ministry
 | central\ agricultural\ university | cau | central\ institute | iit | iiit(?=.{0,40}(ministry|moe|central)) | indian\ institute\ of | nit | national\ institute\ of | manit | mnnit | vnit | svnit | mnit | nitk | iiser | iisc | iim | niser
 | iiest | nift | nielit | c-?dac | spa | central\ university | central\ univ | nalanda\ university | pondicherry\ university | university\ of\ allahabad
 | allahabad\ university | banaras\ hindu | \bbhu\b | aligarh\ muslim | \bamu\b | jnu | jawaharlal\ nehru\ university | jamia\ millia | university\ of\ delhi
 | delhi\ university | \bdu\b | university\ of\ hyderabad | visva[-\ ]?bharati | tezpur\ university | nehu | north[-\ ]eastern\ hill | manipur\ university
 | mizoram\ university | nagaland\ university | tripura\ university | sikkim\ university | rajiv\ gandhi\ university | ignou | efl\ university | manuu
 | tiss | tata\ institute | kvs | kendriya\ vidyalaya | nvs | navodaya | cbse | ncert | ugc | aicte | nta | national\ testing | ctet | nios | ncs\ portal
 | csir | icar | drdo | isro | barc | bhabha | dae | tmc | tata\ memorial | hbch | hbchrc | homi\ bhabha | tifr | igcar | npcil | rrcat | vecc | iuac | aries | prl | ipr
 | nrsc | sac | ursc | lpsc | vssc | shar | sdsc | nipgr | nii | niper | nipgr | icfre | bsi | zsi | gsi | geological\ survey | survey\ of\ india | imd
 | archaeological\ survey | cgwb | cpwd | ncdc | nccs | ncl | semi-?conductor\ laboratory | scl | ccmb | cdri | nbri | iitr | ncl\ pune
 | bel | bharat\ electronics | beml | bhel | hal | hindustan\ aeronautics | bdl | bharat\ dynamics | midhani | avnl | yantra\ india | munitions\ india
 | ordnance | gun\ carriage | nmdc | sjvn | nhpc | ntpc | ongc | iocl | indian\ oil | gail | bpcl | hpcl | oil\ india | nrl | numaligarh | coal\ india | \bcil\b
 | secl | mcl | ccl | bccl | wcl | ecl | nlc | neyveli | sail | steel\ authority | rinl | nalco | hindustan\ copper | moil | dvc | damodar\ valley
 | bbmb | bhakra\ beas | power\ grid | powergrid | pgcil | rec\ limited | pfc | ireda | thdc | neepco | nhidcl | nhai | nbcc | eil | engineers\ india | hudco
 | ircon | rites | rvnl | irctc | concor | aai | airports\ authority | air\ india | aiahl | pawan\ hans | cochin\ shipyard | grse | mazagon | \bmdl\b | goa\ shipyard
 | hindustan\ shipyard | port\ authority | port\ trust | shipping\ corporation | bsnl | mtnl | ecil | itl | hll | bis | bureau\ of\ indian\ standards
 | fci | food\ corporation\ of\ india | cwc | central\ warehousing | lic | gic | new\ india\ assurance | niacl | uiic | united\ india\ insurance
 | oriental\ insurance | national\ insurance | nabard | sidbi | exim\ bank | rbi | reserve\ bank | sebi | irdai | pfrda | ippb | india\ post | postal
 | sbi | state\ bank\ of\ india | pnb | punjab\ national | bank\ of\ baroda | bob | canara\ bank | union\ bank | indian\ bank | iob | indian\ overseas
 | uco\ bank | bank\ of\ india | central\ bank | bank\ of\ maharashtra | punjab\ (&|and)\ sind | idbi | epfo | kvic | coconut\ development\ board
 | coffee\ board | tea\ board | rubber\ board | spices\ board | tobacco\ board | mpeda | apeda | nddb | cotton\ corporation | jute\ corporation
 | andrew\ yule | bridge\ (&|and)\ roof | hpcl | mecon | kiocl | hindustan\ salts | nfl | national\ fertilizers | rcf | brahmaputra\ valley\ fertilizer | bvfcl
 | hindustan\ urvarak | nfdc | prasar\ bharati | doordarshan | all\ india\ radio | nhm\ central | supreme\ court | election\ commission | cag | comptroller
 | cbic | cbdt | income\ tax | customs | gst | cgst | central\ excise | dgft | dgqa | mha | nhrc | lok\ sabha | rajya\ sabha | parliament
 | delhi\ police | jncasr | tribal\ university | igntu | garhwal\ university | hnbgu | harisingh\ gour | hindi\ vishwavidyalaya
 | guru\ ghasidas | babasaheb\ bhimrao\ ambedkar | bbau | maritime\ university | sanskrit\ university | mahatma\ gandhi\ central
 | central\ agricultural | south\ asian\ university | forensic\ sciences?\ university | nfsu | rashtriya\ raksha | gati\ shakti
 | national\ sports\ university | lnipe | gandhigram\ rural | university\ of\ hyderabad | hyderabad\ university | dic | digital\ india
 | edcil | bric | thsti | balmer\ lawrie | sports\ authority\ of\ india | rimc | icmai | icai | icsi | rcfl | cpcl | chennai\ petroleum | mahadayi | prawah | kv\ [a-z]+(?=\s+(?:recruitment|walk|teacher|vacanc|admission)) | nhsrcl | dfccil | nfr | northeast\ frontier\ railway | n\.?f\.?\ railway | nf\ railway | gate | cuet | jee | neet | ugc[-\ ]net | csir[-\ ]net | clat| cat\ 202\d
"""
CENTRAL = re.compile(r"(?<!-)\b(?:" + re.sub(r"\s*\|\s*", "|", _C.strip().replace("\n", " ")) + r")\b", re.I)

# ---------------------------------------------------------------- other states' own bodies (location says "All India" by mistake)
OTHER_STATE = re.compile(r"""\b(?:
 hpsc|hssc|rpsc|rsmssb|rssb|uksssc|ukpsc|ossc|osssc|opsc|jpsc|jssc|cgpsc|vyapam|mppsc|mpesb|gpsc|gsssb|psssb|ppsc|hppsc|hprca|jkssb|jkpsc
 |slsmpc|appsc|tspsc|tgpsc|kea|kpsc|kerala\ psc|tnpsc|tnusrb|trb|wbssc|wbpsc|wbp|wbjee|bssc|bpssc|bpsc|csbc|uppsc|upprpb|upsssc|dsssb|tpsc|mpsc|bsem|mbose
 |nbse|msbshse|wbbse|wbchse|pseb|hbse|jac|cgbse|mpbse|gseb|kseab|rbse|bseb|upmsp|bse\ odisha|mht\ cet|kcet|ap\ eamcet|ts\ eamcet|ojee|bcece|upcet
 |zila\ panchayat|gram\ panchayat|panchayat\ secretary|district\ court|family\ court|civil\ court|municipal\ corporation|nagar\ nigam|zilla\ parishad
 |state\ health\ society|govt\.?\ medical\ college|government\ medical\ college|medical\ college|govt\.?\ iti|government\ (?:industrial\ training|iti)
 |directorate\ of|district|medical\ university|technological\ university|agricultural\ university|krishi\ vidyapeeth|vishwavidyalaya
 |ts\ ssc|ap\ ssc|tn\ ssc|ts\ inter|ap\ inter|bie\ ap|bse\ ap|bse\ telangana|tbse|tripura\ board|apssb|arunachal\ pradesh\ staff|up\ sainik\ school
 |pre[-\ ]?board|pspcl|pstcl|uppcl|tangedco|kseb|wbsedcl|mahadiscom|msedcl|mpez|bspcl|jbvnl|tgspdcl|apspdcl|hvpnl|dhbvn|uhbvn|rvunl|gsecl
 |osmania|kakatiya|andhra\ university|anna\ university|university\ of\ (?:mumbai|calcutta|madras|kerala|calicut|rajasthan|lucknow|jammu|kashmir|mysore|pune)
 |(?:mumbai|calcutta|madras|kerala|calicut|rajasthan|lucknow|patna|ranchi|gujarat|mysore|bangalore|pune)\ university|savitribai\ phule|utkal|sambalpur\ university
 |berhampur\ university|ccs\ university|ccsu|csjmu|rtmnu|vtu|aktu|jntu[hka]?|mdu\ rohtak|kurukshetra\ university|punjabi\ university|gndu
 |ssb\ odisha|odisha\ ssb|state\ selection\ board|upsmfac|up\ state\ medical|\bup\ state\b|\bmp\ state\b|\bap\ state\b
 |nssb|nagaland\ staff\ selection|staff\ selection\ board|kgbv|kasturba\ gandhi|vnsgu|veer\ narmad|mkbu|maharaja\ krishnakumarsinhji
 |cdpo|child\ development\ project\ officer|anganwadi|sahayika|icds|poshan\ project|u-?sac|mseb|msebhcl|mahagenco|mahatransco|mahavitaran
 |rmlims|ram\ manohar\ lohia\ institute|kgmu|king\ george'?s\ medical|sgpgi|ilbs|institute\ of\ liver
 |hpseb|hpsebl|hpsssb|cgssb|mprdc|vssut|veer\ surendra\ sai|iimtu|iimt\ university|cg\ vyapam|tg\ (?:special\ )?tet|ts\ tet|ap\ tet|htet|reet|mahatet|kohima\ (?:bench|high\ court)|itanagar\ bench|aizawl\ bench
 |nhm\ (?!assam)[a-z]+|(?<!gauhati\ )high\ court(?!.{0,20}gauhati)|state\ university|police\ (?:constable|si|sub[-\ ]inspector)(?!.{0,30}assam)
)\b""".replace("\n", ""), re.I | re.X)

ASSAM = re.compile(r"\b(assam|guwahati|gauhati|dispur|dibrugarh|silchar|jorhat|tezpur|nagaon|kokrajhar|bodoland|btc|btr|dima hasao|haflong|karbi|"
                   r"diphu|tinsukia|sivasagar|golaghat|barpeta|nalbari|bongaigaon|dhubri|goalpara|karimganj|sribhumi|hailakandi|cachar|dhemaji|"
                   r"majuli|morigaon|hojai|kamrup|darrang|udalguri|baksa|chirang|biswanath|sonitpur|charaideo|digboi|duliajan|numaligarh|apsc|"
                   r"slprb(?![\s-]*(?:ap|ts|tn|andhra|telangana)\b)|slrc|adre|seba|asseb|ahsec|ssuhs|apdcl|aegcl|apgcl|kkhsou|astu|nlujaa|lakhimpur|jbu|jagannath barooah)\b", re.I)

# state names (any "location" that is one of these, except Assam, is another state)
NOT_STATES = {"", "All India", "India", "Assam", "Online", "See notification"}


STATE_NAMES = ["Andhra Pradesh", "Arunachal Pradesh", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
               "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
               "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
               "West Bengal", "Delhi", "Jammu", "Kashmir", "Ladakh", "Puducherry", "Chandigarh", "Andaman", "Lakshadweep",
               "Kolkata", "Chennai", "Mumbai", "Bengaluru", "Bangalore", "Hyderabad", "Lucknow", "Patna", "Bhopal", "Jaipur",
               "Bhubaneswar", "Ranchi", "Raipur", "Thiruvananthapuram", "Kochi", "Kakinada", "Visakhapatnam", "Imphal", "Shillong"]
STATE_TEXT = re.compile(r"\b(" + "|".join(re.escape(x) for x in STATE_NAMES) + r")\b", re.I)
# state government web addresses: prd.kerala.gov.in, tn.gov.in, wb.gov.in, xyz.up.nic.in …
STATE_HOST = re.compile(r"(^|\.)(kerala|tn|tamilnadu|ap|aponline|telangana|ts|wb|wbgov|up|upsdc|mp|mponline|bihar|odisha|orissa|rajasthan|"
                        r"gujarat|maharashtra|mahaonline|karnataka|kar|punjab|haryana|hp|himachal|jk|jkgad|delhi|cg|chhattisgarh|jharkhand|"
                        r"goa|uk|uttarakhand|manipur|meghalaya|mizoram|nagaland|tripura|arunachal|sikkim|puducherry|py|chd|ladakh)\.(gov|nic)\.in$"
                        r"|(^|\.)(cgstate|mpstate|upstate|hpstate)\.gov\.in$"                       # cgssb.cgstate.gov.in …
                        r"|(^|\.)(aptonline|tgtet|tstet|hpseb|hpsebl|hpsssb|cgvyapam|vyapam)\.(in|org|nic\.in|gov\.in)$", re.I)   # 12 Dec check


def _host(u):
    m = re.match(r"(?:https?://)?([^/:?#\s]+)", (u or "").strip(), re.I)
    return (m.group(1) if m else "").lower().removeprefix("www.")


def classify(job):
    title = job.get("title") or ""
    org = job.get("org") or ""
    loc = (job.get("location") or "").strip()
    text = f"{title} {org}"
    # private outsourcing companies the owner asked to remove (13 Dec: A-1 Facility and Property Managers Pvt. Ltd.)
    if re.search(r"\ba-?1\s+facility", text, re.I):
        return "other"
    # the OFFICIAL website is another state's government site (slprb.ap.gov.in …) → that state's post,
    # even if a short name (SLPRB, PSC, TET …) looks like an Assam body
    _d = job.get("details") if isinstance(job.get("details"), dict) else {}
    _hosts = [h for h in (_host(job.get("off")), _host(job.get("offH")), _host(_d.get("Official Website"))) if h]
    if any(STATE_HOST.search(h) for h in _hosts) and not any(h.endswith("assam.gov.in") or "assam" in h for h in _hosts) \
            and not CENTRAL.search(text):
        return "other"
    if ASSAM.search(title):
        return "assam"
    # another state named in the TITLE and no central body in it ("Manipur Board HSLC Syllabus") → other state,
    # even when a wrong guess put an Assam office / location on it
    st = STATE_TEXT.search(title)
    if st and not CENTRAL.search(text):
        return "other"
    # Gauhati High Court's benches in other states (Kohima = Nagaland, Itanagar = Arunachal, Aizawl = Mizoram) hire for that state
    if re.search(r"\b(kohima|itanagar|naharlagun|aizawl)\b", text, re.I) and not CENTRAL.search(text):
        return "other"
    if loc == "Assam" or ASSAM.search(org):
        return "assam"
    if job.get("category") in ("result", "qpaper", "admit") and not CENTRAL.search(text) and \
            re.search(r"\b(b\.?\s?com|b\.?\s?sc|b\.?\s?a|m\.?\s?a|m\.?\s?com|m\.?\s?sc|b\.?\s?ed|bca|mca|ug|pg|\d(?:st|nd|rd|th)\s+sem|semester|nep)\b", title, re.I):
        return "other"
    # a state body named in the title wins over a central-looking word ("BPSC ... Railway Hospital")
    other = OTHER_STATE.search(title)
    central = CENTRAL.search(text)
    if central and not (other and other.start() <= central.start()):
        return "central"
    if other:
        return "other"
    # a university / college / school with no central word and not in Assam = another state's (or a private) institute
    det0 = job.get("details") if isinstance(job.get("details"), dict) else {}
    hosts0 = " ".join(h for h in (_host(job.get("off")), _host(job.get("offH")), _host(det0.get("Official Website"))) if h)
    if job.get("category") != "scholarship" and (re.search(r"universit|vishwa\s?vidyala|vidyapee?th|mahavidyala|\bcollege\b|\bschool\b", text, re.I)
                                                 or re.search(r"univ", hosts0, re.I)):
        return "other"
    if loc in NOT_STATES:
        # nothing in the title says central or state: look at the official web address and the summary
        det = job.get("details") if isinstance(job.get("details"), dict) else {}
        hosts = [_host(job.get("off")), _host(job.get("applyLink")), _host(det.get("Official Website"))]
        if any(h and STATE_HOST.search(h) for h in hosts):
            return "other"
        summ = f"{det.get('Summary', '')}"
        if OTHER_STATE.search(summ) or (STATE_TEXT.search(summ) and not CENTRAL.search(summ)):
            return "other"
        return "central"           # national posts (All India exams, scholarships, NCS …)
    return "other"                 # a post of another state with no central body in it


LAST_LEFT_OUT = None
LEFT_OUT_LIST = []          # the other-state posts of this run (Dashboard → All posts → "Other state")


def apply(jobs, log=print, again=False, allowed=None):
    """Drops automatic posts of other states (Assam + Central Government only). Marks central posts.
    allowed = post ids the owner pressed ✅ Show for in the Dashboard – always kept."""
    keep, dropped = [], []
    allowed = allowed or set()
    for j in jobs:
        if not j.get("auto") or j.get("id") in allowed:
            keep.append(j)
            continue
        s = classify(j)
        if s == "other":
            dropped.append(j)
            continue
        if s == "central":
            j["scope"] = "central"
        else:
            j.pop("scope", None)
        keep.append(j)
    global LAST_LEFT_OUT
    LAST_LEFT_OUT = (LAST_LEFT_OUT or 0) + len(dropped) if again else len(dropped)
    global LEFT_OUT_LIST
    small = [{"id": j.get("id"), "title": str(j.get("title", ""))[:140], "link": j.get("off") or j.get("offH") or "",
              "src": j.get("applyLink") or "", "last": j.get("lastDate") if j.get("lastDate") != "—" else "",
              "start": j.get("startDate") or "", "cat": j.get("category"), "loc": j.get("location") or ""} for j in dropped]
    LEFT_OUT_LIST = (LEFT_OUT_LIST + small) if again else small
    if again:
        if dropped and log:
            log(f"Assam + Central Govt only (2nd check after the location fix): {len(dropped)} more other-state posts left out")
        return keep, dropped
    if log:
        n_c = sum(1 for j in keep if j.get("scope") == "central")
        log(f"Assam + Central Govt only: {len(dropped)} other-state posts left out · {n_c} central govt (all India) posts kept")
    return keep, dropped
