/* ============================================================
   YOUR SITE SETTINGS — change only this file
   Every page (index, tools, guides, about, privacy …) reads it.
   Leave "" to hide a button.
   ============================================================ */
window.SITE_CONFIG = {
  name:     "JobNews",
  siteUrl:  "",   // your website address, e.g. "https://www.assamjobnews.in" (empty = automatic on GitHub Pages)
  owner:    "",                          // your name (shown on About / Contact pages)
  email:    "mahiray127@gmail.com",      // your email (Report-a-mistake button, Contact page, footer)
  whatsapp: "",   // e.g. "https://whatsapp.com/channel/XXXX"
  telegram: "",   // e.g. "https://t.me/yourchannel"
  youtube:  "",   // e.g. "https://youtube.com/@yourchannel"
  facebook: "",   // e.g. "https://facebook.com/yourpage"

  // Google AdSense — after you sign up, paste your publisher id here,
  // e.g. "ca-pub-1234567890123456". Ads stay OFF while this is "".
  adsenseClient: "",

  // Visitor counter (only YOU can see the numbers, in admin.html).
  // Make a free account at goatcounter.com and put your code here,
  // e.g. "rahuljobs" for https://rahuljobs.goatcounter.com
  goatcounter: "",
};

/* ---- do not edit below ---- */
(function () {
  var c = window.SITE_CONFIG || {};
  if (/^ca-pub-\d{10,20}$/.test(c.adsenseClient || "")) {
    var s = document.createElement("script");
    s.async = true;
    s.crossOrigin = "anonymous";
    s.src = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=" + c.adsenseClient;
    document.head.appendChild(s);              // Google "Auto ads" places the ads itself
  }
  // visitor counter — not on the admin page, and not on the owner's own device
  var gc = (c.goatcounter || "").replace(/[^a-z0-9-]/gi, "");
  var isAdmin = /admin\.html$/.test(location.pathname);
  var owner = false; try { owner = localStorage.getItem("jn_owner_nocount") === "1"; } catch (e) {}
  if (gc && !isAdmin && !owner) {
    var g = document.createElement("script");
    g.async = true;
    g.src = "https://gc.zgo.at/count.js";
    g.setAttribute("data-goatcounter", "https://" + gc + ".goatcounter.com/count");
    document.head.appendChild(g);
  }
  // speed: keep pages in the phone's memory for instant opening next time (sw.js)
  try {
    var me = document.currentScript && document.currentScript.src;
    if (me && "serviceWorker" in navigator && !isAdmin && (location.protocol === "https:" || location.hostname === "localhost")) {
      var swUrl = new URL("sw.js", me);
      window.addEventListener("load", function () { navigator.serviceWorker.register(swUrl.href, { scope: new URL("./", me).pathname }).catch(function () {}); });
    }
  } catch (e) {}
})();
