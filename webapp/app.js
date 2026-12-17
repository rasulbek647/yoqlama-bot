/* Xodimlar yo'qlamasi — Telegram Mini App (v4)
 *
 * Tezlik uchun:
 *  - yuzni tanish kutubxonasi sahifani to'xtatmasdan, orqa fonda yuklanadi va oldindan "qizdiriladi";
 *  - kutubxona va modellar botning o'z serveridan keladi (topilmasa — CDN);
 *  - kuzatish (qarash, bosh burish) uchun yengil model, yuz izi faqat oxirgi kadrlarda olinadi;
 *  - kadrlar soniyasiga ~10 ta bilan cheklangan, eski telefonlar qizib qotmaydi;
 *  - joylashuv kamera bilan bir vaqtda aniqlanadi.
 * Ishonchlilik uchun: bir nechta sifatli kadr yuboriladi, server eng yaxshi moslikni oladi.
 */
const tg = window.Telegram && window.Telegram.WebApp;
const FACE_VER = "1.7.15";
const CDN = `https://cdn.jsdelivr.net/npm/@vladmandic/face-api@${FACE_VER}`;
const MODEL_BASES = ["/vendor/models", `${CDN}/model`];
const MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
  "sentabr", "oktabr", "noyabr", "dekabr"];
const MON_SHORT = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"];
const WEEKDAYS = ["Yakshanba", "Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"];
const WD_SHORT = ["Ya", "Du", "Se", "Ch", "Pa", "Ju", "Sh"];
const HERO_COLOR = { oddiy: "#107d98", qish: "#0a1a2f", yoz: "#f08c1a" };

const LOW_END = (navigator.hardwareConcurrency || 4) <= 4 || (navigator.deviceMemory || 4) <= 2;
const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

let ME = null;
let stream = null;
let cancelled = false;

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ================================================================ UI yordamchilari
function show(id) {
  document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("active", s.id === id));
  const cam = id === "s-camera";
  document.body.classList.toggle("cam-mode", cam);
  if (cam) Snow.stop(); else Snow.start();
}

function loading() { show("s-loading"); }

function message({ icon = "ℹ️", title = "", text = "", btn = null, onBtn = null, btn2 = null, onBtn2 = null }) {
  $("msg-icon").textContent = icon;
  // animatsiya qayta ishlashi uchun
  $("msg-icon").style.animation = "none"; void $("msg-icon").offsetWidth; $("msg-icon").style.animation = "";
  $("msg-title").textContent = title;
  $("msg-text").textContent = text;
  const b = $("msg-btn"), b2 = $("msg-btn2");
  b.hidden = !btn; if (btn) { b.textContent = btn; b.onclick = onBtn; }
  b2.hidden = !btn2; if (btn2) { b2.textContent = btn2; b2.onclick = onBtn2; }
  show("s-message");
}

function haptic(type) { try { tg && tg.HapticFeedback.notificationOccurred(type); } catch (_) {} }
function closeApp() { if (tg) tg.close(); else window.close(); }

// ================================================================ API
async function api(path, body = {}) {
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ initData: (tg && tg.initData) || "", ...body }),
    });
    return await res.json();
  } catch (_) {
    return { ok: false, error: "Internet bilan aloqa yo'q. Qaytadan urinib ko'ring." };
  }
}

// ================================================================ Mavzu (Qish / Yoz / Oddiy)
function applyTheme(mavzu) {
  const m = ["qish", "yoz"].includes(mavzu) ? mavzu : "oddiy";
  document.body.classList.remove("mavzu-oddiy", "mavzu-qish", "mavzu-yoz");
  document.body.classList.add("mavzu-" + m);
  $("season").textContent = m === "yoz" ? "☀️ Yoqimli yoz kunlari!" : "";
  try {
    if (tg && tg.isVersionAtLeast && tg.isVersionAtLeast("6.1")) tg.setHeaderColor(HERO_COLOR[m]);
  } catch (_) {}
  Snow.enabled = m === "qish" && !REDUCED;
  Snow.start();
}

// Qor: uch qatlam (uzoq — mayda va sekin, yaqin — katta, ba'zilari aylanuvchi qor parchasi).
// Faqat yuqori qismda chiziladi, kamera ochilganda to'xtaydi, kuchsiz telefonlarda kamroq.
const Snow = {
  enabled: false, raf: 0, flakes: [], last: 0, w: 0, h: 0, dpr: 1,
  start() {
    if (!this.enabled || this.raf || document.hidden || document.body.classList.contains("cam-mode")
        || document.body.classList.contains("report-mode")) return;
    const c = $("snow"), hero = $("hero");
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.w = c.width = hero.clientWidth * this.dpr;
    this.h = c.height = hero.clientHeight * this.dpr;
    const ctx = c.getContext("2d");
    if (!this.flakes.length) {
      const n = LOW_END ? 22 : 46;
      for (let i = 0; i < n; i++) this.flakes.push(this.mk(true));
    }
    const step = (ts) => {
      this.raf = requestAnimationFrame(step);
      if (ts - this.last < 33) return; // ~30 kadr/s
      this.last = ts;
      const wind = Math.sin(ts / 3800) * 0.45 * this.dpr;
      ctx.clearRect(0, 0, this.w, this.h);
      for (const f of this.flakes) {
        f.y += f.v;
        f.x += wind * f.z + Math.sin((f.y + f.p) / (26 * this.dpr)) * 0.4 * f.z;
        f.a += f.spin;
        if (f.y > this.h + 10) Object.assign(f, this.mk(false));
        if (f.x > this.w + 10) f.x = -10; else if (f.x < -10) f.x = this.w + 10;
        ctx.globalAlpha = f.o;
        if (f.crystal) this.crystal(ctx, f); else {
          ctx.fillStyle = "#ffffff";
          ctx.beginPath(); ctx.arc(f.x, f.y, f.r, 0, 6.283); ctx.fill();
        }
      }
      ctx.globalAlpha = 1;
    };
    this.raf = requestAnimationFrame(step);
  },
  mk(anywhere) {
    const d = this.dpr, layer = Math.random();
    const z = layer < 0.45 ? 0.5 : layer < 0.85 ? 0.8 : 1.15;   // uzoq / o'rta / yaqin
    const crystal = z > 1 && Math.random() < (LOW_END ? 0.3 : 0.5);
    return {
      x: Math.random() * this.w, y: anywhere ? Math.random() * this.h : -8 * d,
      z, crystal,
      r: (crystal ? 3.2 + Math.random() * 2.2 : 0.7 + Math.random() * 1.4 * z) * d,
      v: (0.25 + Math.random() * 0.45) * z * d,
      o: z < 0.6 ? 0.45 : z < 1 ? 0.75 : 0.95,
      p: Math.random() * 100, a: Math.random() * 6.283, spin: (Math.random() - 0.5) * 0.04,
    };
  },
  crystal(ctx, f) {
    ctx.save();
    ctx.translate(f.x, f.y); ctx.rotate(f.a);
    ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 0.9 * this.dpr; ctx.lineCap = "round";
    ctx.beginPath();
    for (let i = 0; i < 6; i++) {
      ctx.moveTo(0, 0); ctx.lineTo(0, -f.r);
      ctx.moveTo(0, -f.r * 0.55); ctx.lineTo(f.r * 0.28, -f.r * 0.8);
      ctx.moveTo(0, -f.r * 0.55); ctx.lineTo(-f.r * 0.28, -f.r * 0.8);
      ctx.rotate(Math.PI / 3);
    }
    ctx.stroke();
    ctx.restore();
  },
  stop() { if (this.raf) cancelAnimationFrame(this.raf); this.raf = 0; },
};
document.addEventListener("visibilitychange", () => (document.hidden ? Snow.stop() : Snow.start()));

// ================================================================ Boshlash
async function init() {
  loading();
  const r = await api("/api/me");
  if (r.mavzu) applyTheme(r.mavzu);
  if (!r.ok) {
    $("chip").textContent = "Telegram orqali oching";
    return message({ icon: "📱", title: "Telegram orqali oching", text: r.error || "Botdagi «Yo'qlama» tugmasini bosing." });
  }
  ME = r;
  setHeader();
  // Asosiy ekran chiqqandan keyin yuzni tanishni orqa fonda tayyorlaymiz
  if (r.state === "active" || r.state === "need_face") setTimeout(() => Face.prepare().catch(() => {}), 50);
  Geo.init();
  switch (r.state) {
    case "unregistered":
      $("chip").textContent = "Ro'yxatdan o'tmagansiz";
      return message({ icon: "👋", title: "Ro'yxatdan o'tmagansiz",
        text: "Botga qaytib /start bosing va telefon raqamingizni yuboring.", btn: "Botga qaytish", onBtn: closeApp });
    case "blocked":
      $("chip").textContent = "Bloklangan";
      return message({ icon: "🚫", title: "Siz bloklangansiz", text: "Adminga murojaat qiling." });
    case "need_face":
      $("chip").textContent = "Yuzni ro'yxatdan o'tkazing";
      return show("s-enroll");
    case "pending":
      $("chip").textContent = "Tasdiqlash kutilmoqda";
      return message({ icon: "⏳", title: "Admin tasdiqlashini kuting",
        text: "Yuzingiz saqlangan. Tasdiqlangach botga xabar keladi.", btn: "Yopish", onBtn: closeApp });
    default:
      return renderMain();
  }
}

function setHeader() {
  const name = (ME && ME.name) || "";
  const first = name.split(" ").filter(Boolean);
  // "Familiya Ism" yoki "Ism Familiya" — ikkinchi so'z odatda ism
  const ism = first.length > 1 ? first[1] : first[0] || "";
  $("avatar").textContent = (first[0] || "•").charAt(0).toUpperCase() + (first[1] ? first[1].charAt(0).toUpperCase() : "");
  const h = new Date().getHours();
  const salom = h >= 5 && h < 11 ? "Xayrli tong" : h < 17 && h >= 11 ? "Xayrli kun" : h < 22 && h >= 17 ? "Xayrli kech" : "Xayrli tun";
  $("greet").textContent = ism ? `${salom}, ${ism}!` : `${salom}!`;
}

function renderMain() {
  const t = ME.today || {};
  const inB = $("btn-in"), outB = $("btn-out");
  inB.disabled = !!t.in; inB.classList.toggle("done", !!t.in);
  $("in-sub").textContent = t.in ? `✓ ${t.in}` : "Belgilash";
  outB.disabled = !t.in; outB.classList.toggle("done", !!t.out);
  $("out-sub").textContent = t.out ? `✓ ${t.out}` + (t.in ? " · qayta" : "") : t.in ? "Belgilash" : "Avval keling";
  $("chip").textContent = t.in ? (t.out ? `Bugun: ${t.in} → ${t.out}` : `Bugun keldingiz: ${t.in}`) : "Bugun hali belgilanmagan";
  $("radius-hint").textContent = `Yo'qlama filialdan ${ME.radius} m ichida qilinadi`;
  const hasHistory = Array.isArray(ME.tarix);
  $("history-card").hidden = !hasHistory;
  if (hasHistory) renderHistory(ME.tarix);
  show("s-main");
}

function renderHistory(rows) {
  const ul = $("history");
  if (!rows.length) { ul.innerHTML = `<li class="empty">Hali yozuv yo'q</li>`; return; }
  ul.innerHTML = rows.map((r) => {
    const d = new Date(r.sana + "T00:00:00");
    const label = `${d.getDate()}-${MON_SHORT[d.getMonth()]}, ${WD_SHORT[d.getDay()]}`;
    let hrs = "";
    if (r.keldi && r.ketdi) {
      const [a, b] = [r.keldi, r.ketdi].map((x) => +x.slice(0, 2) * 60 + +x.slice(3, 5));
      if (b > a) hrs = `<span class="h">${((b - a) / 60).toFixed(1)} soat</span>`;
    }
    return `<li><span class="d">${label}</span><span><span class="t">${r.keldi || "—"} → ${r.ketdi || "—"}</span>${hrs}</span></li>`;
  }).join("");
}

function tickClock() {
  const d = new Date();
  $("clock").textContent = d.toTimeString().slice(0, 5);
  $("date").textContent = `${WEEKDAYS[d.getDay()]}, ${d.getDate()}-${MONTHS[d.getMonth()]}`;
}

// ================================================================ Joylashuv
const Geo = {
  lm: null, inited: false,
  init() {
    if (this.lm) return;
    const lm = tg && tg.LocationManager;
    if (!(lm && tg.isVersionAtLeast && tg.isVersionAtLeast("8.0"))) return;
    this.lm = lm;
    try { lm.init(() => { this.inited = true; }); } catch (_) {}
  },
  // Ruxsat avval berilgan bo'lsa, so'rov oynasi chiqmaydi — kamera bilan parallel ishlatsa bo'ladi
  silent() { return !!this.lm && this.inited && !!this.lm.isAccessGranted; },
  get() {
    return new Promise((resolve, reject) => {
      const viaBrowser = () => {
        if (!navigator.geolocation) return reject(new Error("Telefoningiz joylashuvni bermadi."));
        navigator.geolocation.getCurrentPosition(
          (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy }),
          () => reject(new Error("LOC_DENIED")),
          { enableHighAccuracy: true, timeout: 20000, maximumAge: 15000 }
        );
      };
      const lm = this.lm;
      if (!lm) return viaBrowser();
      const go = () => {
        if (!lm.isLocationAvailable) return viaBrowser();
        lm.getLocation((data) => {
          if (data) resolve({ lat: data.latitude, lon: data.longitude, acc: data.horizontal_accuracy });
          else reject(new Error("LOC_DENIED"));
        });
      };
      lm.isInited ? go() : lm.init(go);
    });
  },
};

// ================================================================ Yuzni tanish
function loadScript(src) {
  return new Promise((res, rej) => {
    const s = document.createElement("script");
    s.src = src; s.async = true; s.onload = res; s.onerror = rej;
    document.head.appendChild(s);
  });
}

async function loadNets(nets) {
  let lastErr = null;
  for (const base of MODEL_BASES) {
    try {
      await Promise.all(nets.filter((n) => !n.isLoaded).map((n) => n.loadFromUri(base)));
      return;
    } catch (e) { lastErr = e; }
  }
  throw lastErr || new Error("model");
}

const Face = {
  lib: null, track: null, full: null,
  setReady(text, ok) {
    const el = $("ready");
    if (!el) return;
    $("ready-text").textContent = text;
    el.classList.toggle("ok", !!ok);
  },
  // 1) kutubxona  2) kuzatish modellari  3) yuz izi modellari — har biri bir marta
  loadLib() {
    if (!this.lib) {
      this.lib = (window.faceapi ? Promise.resolve() : loadScript("/vendor/face-api.js")
        .catch(() => loadScript(`${CDN}/dist/face-api.js`)))
        .then(async () => {
          try { await faceapi.tf.setBackend("webgl"); } catch (_) {}
          await faceapi.tf.ready();
        })
        .catch((e) => { this.lib = null; throw e; });
    }
    return this.lib;
  },
  loadTrack() {
    if (!this.track) {
      this.track = this.loadLib()
        .then(() => loadNets([faceapi.nets.tinyFaceDetector, faceapi.nets.faceLandmark68TinyNet]))
        .then(async () => { // shaderlarni oldindan tayyorlash: birinchi aniqlash tez bo'lsin
          const c = document.createElement("canvas"); c.width = 160; c.height = 120;
          await faceapi.detectSingleFace(c, new faceapi.TinyFaceDetectorOptions({ inputSize: 160 })).withFaceLandmarks(true);
        })
        .catch((e) => { this.track = null; throw e; });
    }
    return this.track;
  },
  loadFull() {
    if (!this.full) {
      this.full = this.loadTrack()
        .then(() => loadNets([faceapi.nets.faceLandmark68Net, faceapi.nets.faceRecognitionNet]))
        .then(async () => {
          const c = document.createElement("canvas"); c.width = 150; c.height = 150;
          await faceapi.computeFaceDescriptor(c);
        })
        .catch((e) => { this.full = null; throw e; });
    }
    return this.full;
  },
  async prepare() {
    this.setReady("Yuzni tanish tayyorlanmoqda…", false);
    try {
      await this.loadFull();
      this.setReady("Yuzni tanish tayyor", true);
    } catch (e) {
      this.setReady("Tayyorlanmadi — internetni tekshiring", false);
      throw e;
    }
  },
};

const median = (arr) => { const s = [...arr].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; };
const center = (pts) => ({
  x: pts.reduce((a, p) => a + p.x, 0) / pts.length,
  y: pts.reduce((a, p) => a + p.y, 0) / pts.length,
});
// Bosh burilishi: burun uchi ikki ko'z o'rtasining qayerida (to'g'ri qaralganda ~0.5)
function yaw(lm) {
  const l = center(lm.getLeftEye()), r = center(lm.getRightEye()), nose = lm.getNose()[3];
  return (nose.x - l.x) / (r.x - l.x || 1);
}
const TURN_NEED = 0.14;
const FRONT_OK = 0.07;
const FRAME_MS = 90;          // ~11 kadr/s
const RING_LEN = 358.1;

function setStep(title, sub, pct, stage) {
  $("cam-step").textContent = title;
  if (sub !== undefined) $("cam-sub").textContent = sub;
  if (pct !== undefined) $("ring-fg").style.strokeDashoffset = String(RING_LEN * (1 - Math.min(1, pct / 100)));
  if (stage) ["st1", "st2", "st3"].forEach((id, i) => {
    $(id).classList.toggle("on", i + 1 === stage);
    $(id).classList.toggle("done", i + 1 < stage);
  });
}
function ringWarn(on) { $("ring-fg").classList.toggle("warn", !!on); }

function stopCamera() {
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null;
  $("video").srcObject = null;
}

function snapshot(video) {
  const c = $("snap"), w = 360;
  const h = Math.round((video.videoHeight / video.videoWidth) * w) || 270;
  c.width = w; c.height = h;
  c.getContext("2d").drawImage(video, 0, 0, w, h);
  return c.toDataURL("image/jpeg", 0.7);
}

// Yorug'likni tekshirish (qorong'ida tanish qiyinlashadi)
const lightCanvas = document.createElement("canvas");
lightCanvas.width = 32; lightCanvas.height = 24;
function brightness(video) {
  try {
    const ctx = lightCanvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(video, 0, 0, 32, 24);
    const d = ctx.getImageData(0, 0, 32, 24).data;
    let s = 0;
    for (let i = 0; i < d.length; i += 4) s += d[i] * 0.299 + d[i + 1] * 0.587 + d[i + 2] * 0.114;
    return s / (d.length / 4);
  } catch (_) { return 128; }
}

async function captureFace(count) {
  cancelled = false;
  show("s-camera");
  ringWarn(false);
  setStep("Kamera ochilmoqda…", "", 0, 1);
  const video = $("video");
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "user", width: { ideal: 480 }, height: { ideal: 360 } },
      audio: false,
    });
  } catch (_) {
    throw new Error("Kameraga ruxsat berilmadi. Telegram'ga kamera ruxsatini bering va qayta urining.");
  }
  video.srcObject = stream;
  try { await video.play(); } catch (_) {}
  if (video.readyState < 2) await new Promise((r) => (video.onloadeddata = r));

  setStep("Tayyorlanmoqda…", "Bir necha soniya", 4, 1);
  try { await Face.loadTrack(); } catch (_) {
    stopCamera();
    throw new Error("Yuzni aniqlash dasturi yuklanmadi. Internetni tekshirib qayta urining.");
  }
  Face.loadFull().catch(() => {}); // orqa fonda — kerak bo'lguncha tayyor bo'ladi

  const trackOpts = new faceapi.TinyFaceDetectorOptions({ inputSize: LOW_END ? 160 : 224, scoreThreshold: 0.4 });
  const fullOpts = new faceapi.TinyFaceDetectorOptions({ inputSize: 320, scoreThreshold: 0.5 });
  let phase = "look", base = 0.5, turned = false;
  const front = [];
  let phaseStart = Date.now(), lastLight = 0, lightMsg = "";
  const started = Date.now();
  const descriptors = [];
  let photo = null, misses = 0;
  const TURN_TEXT = "↔️ Boshingizni sekin bir tomonga burib, qaytaring";

  try {
    while (true) {
      const t0 = performance.now();
      if (cancelled) throw new Error("CANCEL");
      if (Date.now() - started > 60000) throw new Error("Vaqt tugadi. Yorug' joyda qaytadan urinib ko'ring.");

      if (Date.now() - lastLight > 1000) {
        lastLight = Date.now();
        const b = brightness(video);
        lightMsg = b < 45 ? "💡 Juda qorong'i — yorug'roq joyga o'ting" : b > 225 ? "☀️ Yorug'lik juda kuchli — soyaroq joyga o'ting" : "";
      }

      if (phase !== "collect") {
        const det = await faceapi.detectSingleFace(video, trackOpts).withFaceLandmarks(true);
        if (!det) {
          misses++;
          ringWarn(true);
          setStep(phase === "turn" ? TURN_TEXT : "Kameraga qarang", lightMsg || (misses > 8 ? "Yuz ko'rinmayapti — telefonni yuz ro'parasida ushlang" : ""));
        } else if (det.detection.box.width < video.videoWidth * 0.2) {
          ringWarn(true);
          setStep("Yaqinroq keling", "Telefonni yuzingizga yaqinroq tuting");
        } else {
          misses = 0;
          ringWarn(false);
          const y = yaw(det.landmarks);
          if (phase === "look") {
            if (Math.abs(y - 0.5) > 0.15) { front.length = 0; setStep("Kameraga to'g'ri qarang", lightMsg, 10, 1); }
            else {
              front.push(y);
              setStep("Kameraga to'g'ri qarang", lightMsg, 10 + front.length * 6, 1);
              if (front.length >= 4) { base = median(front); phase = "turn"; phaseStart = Date.now(); haptic("success"); }
            }
          } else if (phase === "turn") {
            const d = Math.abs(y - base);
            if (!turned) {
              setStep(TURN_TEXT, lightMsg, 35 + Math.min(1, d / TURN_NEED) * 20, 2);
              if (d > TURN_NEED) { turned = true; haptic("success"); }
            } else {
              setStep("Endi kameraga to'g'ri qarang", lightMsg, 60, 2);
              if (d < FRONT_OK) { phase = "collect"; }
            }
            if (Date.now() - phaseStart > 25000) {
              throw new Error("Bosh burilishi aniqlanmadi. Boshingizni sekin yonga burib, keyin to'g'ri qarang.");
            }
          }
        }
      } else {
        setStep("Qimirlamang…", lightMsg, 65 + (35 * descriptors.length) / count, 3);
        try { await Face.loadFull(); } catch (_) {
          throw new Error("Yuzni aniqlash dasturi yuklanmadi. Internetni tekshirib qayta urining.");
        }
        const det = await faceapi.detectSingleFace(video, fullOpts).withFaceLandmarks().withFaceDescriptor();
        if (det && det.detection.score > 0.6 && det.detection.box.width >= video.videoWidth * 0.2
            && Math.abs(yaw(det.landmarks) - base) < FRONT_OK * 1.5) {
          descriptors.push(Array.from(det.descriptor));
          if (!photo) photo = snapshot(video);
          if (descriptors.length >= count) break;
        }
      }
      const spent = performance.now() - t0;
      await sleep(Math.max(15, FRAME_MS - spent));
    }
  } finally {
    stopCamera();
  }
  setStep("Tayyor ✅", "", 100, 4);
  return { descriptors, photo };
}

function averageDescriptor(list) {
  const out = new Array(128).fill(0);
  list.forEach((d) => d.forEach((v, i) => (out[i] += v / list.length)));
  return out;
}

// ================================================================ Amallar
function handleError(e, retry) {
  stopCamera();
  if (e && e.message === "CANCEL") return init();
  haptic("error");
  if (e && e.message === "LOC_DENIED") {
    const lm = tg && tg.LocationManager;
    const canOpen = lm && lm.isInited;
    return message({
      icon: "📍", title: "Joylashuvga ruxsat kerak",
      text: "Telefonda GPS'ni yoqing va Telegram'ga joylashuv ruxsatini bering.",
      btn: canOpen ? "Sozlamalarni ochish" : "Qayta urinish",
      onBtn: () => (canOpen ? lm.openSettings() : retry()),
      btn2: canOpen ? "Qayta urinish" : null, onBtn2: retry,
    });
  }
  message({ icon: "😕", title: "Bo'lmadi", text: (e && e.message) || "Xatolik yuz berdi",
    btn: "Qayta urinish", onBtn: retry, btn2: "Orqaga", onBtn2: init });
}

async function doMark(type) {
  const retry = () => doMark(type);
  try {
    // Ruxsat oldin berilgan bo'lsa — joylashuv kamera bilan bir vaqtda aniqlanadi
    let locP;
    if (Geo.silent()) { locP = Geo.get(); locP.catch(() => {}); }
    else { loading(); $("chip").textContent = "📍 Joylashuv aniqlanmoqda…"; locP = Promise.resolve(await Geo.get()); }

    const { descriptors, photo } = await captureFace(4);
    loading();
    $("chip").textContent = "📍 Joylashuv aniqlanmoqda…";
    const loc = await locP;
    $("chip").textContent = "Tekshirilmoqda…";
    const r = await api("/api/mark", {
      type,
      descriptors: [...descriptors, averageDescriptor(descriptors)],
      lat: loc.lat, lon: loc.lon, acc: loc.acc, photo,
    });
    if (!r.ok) {
      haptic("error");
      return message({ icon: "😕", title: "Qabul qilinmadi", text: r.error,
        btn: "Qayta urinish", onBtn: retry, btn2: "Orqaga", onBtn2: init });
    }
    haptic("success");
    message({ icon: type === "in" ? "✅" : "🏁", title: r.time, text: r.message,
      btn: "Yopish", onBtn: closeApp, btn2: "Bosh sahifa", onBtn2: init });
  } catch (e) {
    handleError(e, retry);
  }
}

async function doEnroll() {
  const retry = () => doEnroll();
  try {
    const { descriptors, photo } = await captureFace(5);
    loading();
    const r = await api("/api/enroll", { descriptors, photo });
    if (!r.ok) {
      haptic("error");
      return message({ icon: "😕", title: "Saqlanmadi", text: r.error, btn: "Qayta urinish", onBtn: retry });
    }
    haptic("success");
    message({ icon: "⏳", title: "Yuzingiz saqlandi", text: r.message, btn: "Yopish", onBtn: closeApp });
  } catch (e) {
    handleError(e, retry);
  }
}

// ================================================================ Admin hisoboti (jonli)
const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const Report = {
  data: null, oy: null, open: new Set(), timer: 0, busy: false,
  async load(oy, quiet) {
    if (this.busy) return;
    this.busy = true;
    if (!quiet) $("rep-upd").textContent = "Yuklanmoqda…";
    const r = await api("/api/hisobot", oy ? { oy } : {});
    this.busy = false;
    if (!r.ok) {
      if (quiet && this.data) { $("rep-upd").textContent = r.error || "Yangilab bo'lmadi"; return; }
      this.stop();
      return message({ icon: "🔒", title: "Hisobot ochilmadi", text: r.error || "Xatolik", btn: "Yopish", onBtn: closeApp });
    }
    if (r.mavzu) applyTheme(r.mavzu);
    this.data = r; this.oy = r.oy;
    this.render();
    if (!$("s-report").classList.contains("active")) show("s-report");
  },
  shift(delta) {
    const [y, m] = this.oy.split("-").map(Number);
    const d = new Date(y, m - 1 + delta, 1);
    this.load(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
  },
  render() {
    const r = this.data, q = $("rep-search").value.trim().toLowerCase();
    $("rep-month").textContent = r.oy_nomi;
    $("rep-upd").textContent = r.joriy ? `Yangilandi: ${r.vaqt.slice(0, 5)} · o'zi yangilanadi` : `${r.vaqt.slice(0, 5)} holati`;
    $("rep-next").disabled = r.joriy;
    const xs = r.xodimlar;
    $("sum-staff").textContent = xs.length;
    $("sum-today").textContent = r.joriy ? xs.filter((x) => x.bugun).length : "—";
    $("sum-open").textContent = xs.reduce((a, x) => a + x.ketmagan, 0);
    const list = xs.filter((x) => !q || x.ism.toLowerCase().includes(q));
    if (!list.length) { $("rep-list").innerHTML = `<li class="rep-empty">Hech kim topilmadi</li>`; return; }
    $("rep-list").innerHTML = list.map((x) => {
      let today = "";
      if (r.joriy) {
        today = x.bugun
          ? `<div class="tday ${x.bugun.ketdi ? "" : "on"}">${esc(x.bugun.keldi)} → ${esc(x.bugun.ketdi || "…")}</div>`
          : `<div class="tday">bugun yo'q</div>`;
      }
      const days = x.kunlar.slice().reverse().map((k) => {
        const d = new Date(k.sana + "T00:00:00");
        const label = `${d.getDate()}-${MON_SHORT[d.getMonth()]}, ${WD_SHORT[d.getDay()]}`;
        let out = esc(k.ketdi), cls = "";
        if (!k.ketdi) {
          if (k.sana === r.bugun) { out = "ishda"; cls = "now"; }
          else { out = "«Ketdim» yo'q"; cls = "miss"; }
        }
        return `<div class="${cls}"><span>${label}</span><span>${esc(k.keldi)} → ${out}${k.soat ? ` · ${k.soat} soat` : ""}</span></div>`;
      }).join("") || `<div><span>Bu oyda yozuv yo'q</span></div>`;
      return `<li class="rep-item ${this.open.has(x.id) ? "open" : ""}" data-id="${x.id}">
        <div class="rep-row">
          <div class="nm"><b>${esc(x.ism)}</b><small>${x.kelgan} kun · ${x.soat} soat · o'rtacha ${x.ortacha}</small></div>
          ${x.ketmagan ? `<span class="badge">⚠ ${x.ketmagan}</span>` : ""}
          ${today}
        </div>
        <div class="rep-days">${days}</div>
      </li>`;
    }).join("");
  },
  start() {
    this.stop();
    this.timer = setInterval(() => {
      if (this.data && this.data.joriy && !document.hidden && $("s-report").classList.contains("active")) {
        this.load(this.oy, true);
      }
    }, 30000);
  },
  stop() { if (this.timer) clearInterval(this.timer); this.timer = 0; },
  async excel() {
    const b = $("rep-excel");
    b.disabled = true; b.textContent = "Tayyorlanmoqda…";
    const r = await api("/api/hisobot/excel", { oy: this.oy });
    if (r.ok) { haptic("success"); b.textContent = "✅ Chatga yuborildi"; }
    else { haptic("error"); b.textContent = "😕 " + (r.error || "Yuborilmadi"); }
    setTimeout(() => { b.disabled = false; b.textContent = "⬇️ Excel'ni chatga yuborish"; }, 3500);
  },
};

function initReport() {
  document.body.classList.add("report-mode");
  try { tg && tg.BackButton && tg.BackButton.hide(); } catch (_) {}
  $("rep-prev").onclick = () => Report.shift(-1);
  $("rep-next").onclick = () => Report.shift(1);
  $("rep-excel").onclick = () => Report.excel();
  $("rep-search").oninput = () => Report.data && Report.render();
  $("rep-list").onclick = (e) => {
    const li = e.target.closest(".rep-item");
    if (!li) return;
    const id = Number(li.dataset.id);
    Report.open.has(id) ? Report.open.delete(id) : Report.open.add(id);
    li.classList.toggle("open");
  };
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && Report.data && Report.data.joriy) Report.load(Report.oy, true);
  });
  loading();
  Report.load(null);
  Report.start();
}

// ================================================================ Ishga tushirish
$("btn-in").onclick = () => doMark("in");
$("btn-out").onclick = () => doMark("out");
$("btn-enroll").onclick = () => doEnroll();
$("btn-cancel").onclick = () => { cancelled = true; };

if (tg) {
  tg.ready();
  tg.expand();
}
tickClock();
setInterval(tickClock, 1000);
if (new URLSearchParams(location.search).get("sahifa") === "hisobot") initReport();
else init();
