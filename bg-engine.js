/* JobNews background-removal engine (runs 100% in the browser, photos never leave the device)
   - FAST engine : MODNet portrait model (13 MB, kept in this website: models/modnet.onnx)
                   ~0.3–1.5 s per photo, best for people / passport / ID photos.
   - HD engine   : @imgly/background-removal (44 MB quantized model from its CDN)
                   slower, works for any object (products, documents, animals…).
   The model is downloaded once and saved in the browser (Cache Storage) → next visits start instantly. */

const ORT_VER = "1.20.1";
const ORT_URL = `https://cdn.jsdelivr.net/npm/onnxruntime-web@${ORT_VER}/dist/ort.wasm.min.mjs`;
const ORT_WASM = `https://cdn.jsdelivr.net/npm/onnxruntime-web@${ORT_VER}/dist/`;
const MODEL_URL = new URL("models/modnet.onnx?v=1", import.meta.url).href;
const MODEL_CACHE = "jobnews-models-v1";
const REF = 512;                 // MODNet input size (longest side), multiple of 32

let fastP = null;                // Promise<{ort, session}>
let fastIsReady = false;
const listeners = new Set();     // progress listeners while model is downloading

export function onFastProgress(fn){ listeners.add(fn); return () => listeners.delete(fn); }
export function fastReady(){ return fastIsReady; }

async function fetchModel(){
  let cache = null;
  try{ cache = await caches.open(MODEL_CACHE); const hit = await cache.match(MODEL_URL); if(hit) return await hit.arrayBuffer(); }catch(e){ cache = null; }
  const res = await fetch(MODEL_URL);
  if(!res.ok) throw new Error("model download failed: " + res.status);
  const total = +res.headers.get("content-length") || 12984781;
  let buf;
  if(res.body && res.body.getReader){
    const reader = res.body.getReader(); const parts = []; let got = 0;
    for(;;){
      const {done, value} = await reader.read();
      if(done) break;
      parts.push(value); got += value.length;
      listeners.forEach(fn => { try{ fn(Math.min(99, Math.round(got / total * 100)), got, total); }catch(e){} });
    }
    const all = new Uint8Array(got); let o = 0; for(const p of parts){ all.set(p, o); o += p.length; }
    buf = all.buffer;
  }else buf = await res.arrayBuffer();
  if(cache){ try{ await cache.put(MODEL_URL, new Response(buf.slice(0), {headers:{"Content-Type":"application/octet-stream"}})); }catch(e){} }
  return buf;
}

/** Start loading the fast engine (safe to call many times). */
export function warmFast(){
  if(fastP) return fastP;
  fastP = (async () => {
    const [ort, buf] = await Promise.all([import(ORT_URL), fetchModel()]);
    ort.env.wasm.wasmPaths = ORT_WASM;
    ort.env.wasm.numThreads = self.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 2) : 1;
    const session = await ort.InferenceSession.create(buf, {executionProviders:["wasm"], graphOptimizationLevel:"all"});
    fastIsReady = true;
    listeners.forEach(fn => { try{ fn(100); }catch(e){} });
    return {ort, session};
  })().catch(e => { fastP = null; throw e; });
  return fastP;
}

/** Apply a small alpha mask (canvas) to a full-size source canvas → new transparent canvas. */
function applyMask(src, mask){
  const out = document.createElement("canvas");
  out.width = src.width; out.height = src.height;
  const ctx = out.getContext("2d");
  ctx.drawImage(src, 0, 0);
  ctx.globalCompositeOperation = "destination-in";
  ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
  ctx.drawImage(mask, 0, 0, out.width, out.height);
  ctx.globalCompositeOperation = "source-over";
  return out;
}

/** FAST: returns a transparent-background canvas the same size as `src`. */
export async function fastCutout(src){
  const {ort, session} = await warmFast();
  const w = src.width, h = src.height;
  const sc = REF / Math.max(w, h);
  const W = Math.max(32, Math.round(w * sc / 32) * 32), H = Math.max(32, Math.round(h * sc / 32) * 32);
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const cx = c.getContext("2d", {willReadFrequently:true});
  cx.fillStyle = "#fff"; cx.fillRect(0, 0, W, H);
  cx.imageSmoothingQuality = "high";
  cx.drawImage(src, 0, 0, W, H);
  const px = cx.getImageData(0, 0, W, H).data;
  const n = W * H, input = new Float32Array(3 * n);
  for(let i = 0, j = 0; i < n; i++, j += 4){
    input[i] = px[j] / 127.5 - 1; input[i + n] = px[j + 1] / 127.5 - 1; input[i + 2 * n] = px[j + 2] / 127.5 - 1;
  }
  const feeds = {}; feeds[session.inputNames[0]] = new ort.Tensor("float32", input, [1, 3, H, W]);
  const res = await session.run(feeds);
  const matte = res[session.outputNames[0]].data;
  const m = cx.createImageData(W, H), d = m.data;
  for(let i = 0, j = 0; i < n; i++, j += 4){
    let a = (matte[i] - 0.04) / 0.92;          // clean faint halo + make body fully solid
    a = a < 0 ? 0 : a > 1 ? 1 : a;
    d[j] = d[j + 1] = d[j + 2] = 0; d[j + 3] = a * 255;
  }
  cx.putImageData(m, 0, 0);
  return applyMask(src, c);
}

/* ---------- HD engine (@imgly) ---------- */
const IMGLY = "https://cdn.jsdelivr.net/npm/@imgly/background-removal@1.7.0/+esm";
let hdModP = null, hdDevice = (navigator.gpu ? "gpu" : "cpu");
function hdLib(){ return hdModP || (hdModP = import(IMGLY).catch(e => { hdModP = null; throw e; })); }
function hdCfg(progress){ const c = {model:"isnet_quint8", device:hdDevice, output:{format:"image/png"}}; if(progress) c.progress = progress; return c; }
export function warmHd(){ return hdLib().then(m => m.preload(hdCfg())).catch(() => {}); }

/** HD: works for any object. onProgress(text) */
export async function hdCutout(src, onProgress){
  const mod = await hdLib();
  const sc = Math.min(1, 1024 / Math.max(src.width, src.height));
  const small = document.createElement("canvas");
  small.width = Math.round(src.width * sc); small.height = Math.round(src.height * sc);
  small.getContext("2d").drawImage(src, 0, 0, small.width, small.height);
  const blob = await new Promise(r => small.toBlob(r, "image/png"));
  const prog = (key, cur, total) => onProgress && onProgress(key.startsWith("fetch")
    ? `Downloading HD model (first time only, ~44MB): ${Math.round(cur / total * 100)}%`
    : `HD AI working… ${Math.round(cur / total * 100)}%`);
  let out;
  try{ out = await mod.removeBackground(blob, hdCfg(prog)); }
  catch(e){ if(hdDevice !== "gpu") throw e; hdDevice = "cpu"; out = await mod.removeBackground(blob, hdCfg(prog)); }
  const url = URL.createObjectURL(out);
  const img = new Image(); img.src = url; await img.decode(); URL.revokeObjectURL(url);
  return applyMask(src, img);
}
