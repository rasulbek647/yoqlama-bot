/* Xodimlar yo'qlamasi — Telegram Mini App
 * 1) Joylashuv (Telegram LocationManager yoki brauzer GPS)
 * 2) Kamera + yuzni aniqlash (face-api.js) + bosh burish tekshiruvi (jonlilik)
 * 3) Serverga yuz "izi" (128 son), joylashuv va kichik rasm yuboriladi — tekshiruv serverda.
 */
const tg = window.Telegram && window.Telegram.WebApp;
const MODEL_URL = "https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1/model/";
const MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
  "sentabr", "oktabr", "noyabr", "dekabr"];
const WEEKDAYS = ["Yakshanba", "Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"];

let ME = null;
let stream = null;
let cancelled = false;
let modelsPromise = null;

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- UI
function show(id) {
  document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("active", s.id === id));
}

function loading(text) {
  $("s-loading").querySelector("p").textContent = text || "Yuklanmoqda...";
  show("s-loading");
}

function message({ icon = "ℹ️", title = "", text = "", btn = null, onBtn = null }) {
  $("msg-icon").textContent = icon;
  $("msg-title").textContent = title;
  $("msg-text").textContent = text;
  const b = $("msg-btn");
  if (btn) {
    b.hidden = false;
    b.textContent = btn;
    b.onclick = onBtn;
  } else {
    b.hidden = true;
  }
  show("s-message");
}

function haptic(type) {
  try { tg && tg.HapticFeedback.notificationOccurred(type); } catch (_) {}
}

function closeApp() {
  if (tg) tg.close(); else window.close();
}

// ---------------------------------------------------------------- API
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

// ---------------------------------------------------------------- Boshlash
async function init() {
  loading();
  const r = await api("/api/me");
  if (!r.ok) {
    return message({ icon: "📱", title: "Telegram orqali oching", text: r.error || "Botdagi «Yo'qlama» tugmasini bosing." });
  }
  ME = r;
  switch (r.state) {
    case "unregistered":
      return message({ icon: "👋", title: "Ro'yxatdan o'tmagansiz",
        text: "Botga qaytib /start bosing va telefon raqamingizni yuboring.", btn: "Botga qaytish", onBtn: closeApp });
    case "blocked":
      return message({ icon: "🚫", title: "Siz bloklangansiz", text: "Adminga murojaat qiling." });
    case "need_face":
      return show("s-enroll");
    case "pending":
      return message({ icon: "⏳", title: "Admin tasdiqlashini kuting",
        text: "Yuzingiz saqlangan. Tasdiqlangach botga xabar keladi.", btn: "Yopish", onBtn: closeApp });
    default:
      return renderMain();
  }
}

function renderMain() {
  $("hello").textContent = `Salom, ${ME.name}!`;
  $("t-in").textContent = (ME.today && ME.today.in) || "—";
  $("t-out").textContent = (ME.today && ME.today.out) || "—";
  const hasIn = !!(ME.today && ME.today.in);
  $("btn-in").disabled = hasIn;
  $("btn-out").disabled = !hasIn;
  $("radius-hint").textContent =
    `Yo'qlama filialdan ${ME.radius} m ichida qilinadi.`;
  show("s-main");
}

function tickClock() {
  const d = new Date();
  $("clock").textContent = d.toTimeString().slice(0, 5);
  $("date").textContent = `${WEEKDAYS[d.getDay()]}, ${d.getDate()}-${MONTHS[d.getMonth()]}`;
}

// ---------------------------------------------------------------- Joylashuv
function getLocation() {
  return new Promise((resolve, reject) => {
    const viaBrowser = () => {
      if (!navigator.geolocation) return reject(new Error("Telefoningiz joylashuvni bermadi."));
      navigator.geolocation.getCurrentPosition(
        (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy }),
        () => reject(new Error("LOC_DENIED")),
        { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 }
      );
    };
    const lm = tg && tg.LocationManager;
    if (lm && tg.isVersionAtLeast && tg.isVersionAtLeast("8.0")) {
      const go = () => {
        if (!lm.isLocationAvailable) return viaBrowser();
        lm.getLocation((data) => {
          if (data) resolve({ lat: data.latitude, lon: data.longitude, acc: data.horizontal_accuracy });
          else reject(new Error("LOC_DENIED"));
        });
      };
      lm.isInited ? go() : lm.init(go);
    } else {
      viaBrowser();
    }
  });
}

// ---------------------------------------------------------------- Yuz
function loadModels() {
  if (!modelsPromise) {
    modelsPromise = (async () => {
      try { await faceapi.tf.setBackend("webgl"); } catch (_) {}
      await faceapi.tf.ready();
      await Promise.all([
        faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL),
        faceapi.nets.faceLandmark68Net.loadFromUri(MODEL_URL),
        faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL),
      ]);
    })().catch((e) => { modelsPromise = null; throw e; });
  }
  return modelsPromise;
}

const median = (arr) => { const s = [...arr].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; };
const center = (pts) => ({
  x: pts.reduce((a, p) => a + p.x, 0) / pts.length,
  y: pts.reduce((a, p) => a + p.y, 0) / pts.length,
});
// Bosh burilishi: burun uchi ikki ko'z o'rtasining qayerida turibdi.
// To'g'ri qaralganda ~0.5, bosh yonga burilganda 0.5 dan uzoqlashadi.
// Tekis rasmni (qog'oz yoki ekran) bunday "burib" bo'lmaydi.
function yaw(lm) {
  const l = center(lm.getLeftEye());
  const r = center(lm.getRightEye());
  const nose = lm.getNose()[3]; // burun uchi
  return (nose.x - l.x) / (r.x - l.x || 1);
}
const TURN_NEED = 0.15; // qancha burilishi kerak
const FRONT_OK = 0.07;  // markazga qaytdi deb hisoblash chegarasi

function setStep(title, sub, pct) {
  $("cam-step").textContent = title;
  if (sub !== undefined) $("cam-sub").textContent = sub;
  if (pct !== undefined) $("cam-progress").style.width = `${pct}%`;
}

function ring(cls) {
  $("ring").className = "ring " + (cls || "");
}

function stopCamera() {
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null;
  $("video").srcObject = null;
}

function snapshot(video) {
  const c = $("snap");
  const w = 360;
  const h = Math.round((video.videoHeight / video.videoWidth) * w) || 270;
  c.width = w;
  c.height = h;
  c.getContext("2d").drawImage(video, 0, 0, w, h);
  return c.toDataURL("image/jpeg", 0.7);
}

async function captureFace(count) {
  cancelled = false;
  show("s-camera");
  ring("");
  setStep("Kamera ochilmoqda...", "", 0);
  const video = $("video");
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
      audio: false,
    });
  } catch (_) {
    throw new Error("Kameraga ruxsat berilmadi. Telegram'ga kamera ruxsatini bering va qayta urining.");
  }
  video.srcObject = stream;
  try { await video.play(); } catch (_) {}
  if (video.readyState < 2) await new Promise((r) => (video.onloadeddata = r));

  setStep("Tayyorlanmoqda...", "Birinchi marta 10–20 soniya vaqt olishi mumkin", 5);
  try {
    await loadModels();
  } catch (_) {
    stopCamera();
    throw new Error("Yuzni aniqlash dasturi yuklanmadi. Internetni tekshirib qayta urining.");
  }

  const opts = new faceapi.TinyFaceDetectorOptions({ inputSize: 416, scoreThreshold: 0.4 });
  let phase = "look";
  const frontYaws = [];
  let base = 0.5;
  let turned = false;
  let phaseStart = Date.now();
  const started = Date.now();
  const descriptors = [];
  let photo = null;
  const TURN_TEXT = "↔️ Boshingizni sekin bir tomonga burib, qaytaring";

  try {
    while (true) {
      if (cancelled) throw new Error("CANCEL");
      if (Date.now() - started > 60000) throw new Error("Vaqt tugadi. Yorug' joyda qaytadan urinib ko'ring.");

      const det = await faceapi
        .detectSingleFace(video, opts)
        .withFaceLandmarks()
        .withFaceDescriptor();

      if (!det) {
        ring("warn");
        setStep(phase === "turn" ? TURN_TEXT : "Kameraga qarang", "Yuz ko'rinmayapti");
        await sleep(60);
        continue;
      }
      if (det.detection.box.width < video.videoWidth * 0.22) {
        ring("warn");
        setStep("Yaqinroq keling", "Kamerani yuzingizga yaqinroq tuting");
        await sleep(60);
        continue;
      }
      ring("ok");
      const y = yaw(det.landmarks);

      if (phase === "look") {
        if (Math.abs(y - 0.5) > 0.15) {
          setStep("Kameraga to'g'ri qarang", "", 15);
          frontYaws.length = 0;
        } else {
          frontYaws.push(y);
          setStep("Kameraga to'g'ri qarang", "", 15 + frontYaws.length * 4);
          if (frontYaws.length >= 5) {
            base = median(frontYaws);
            phase = "turn";
            phaseStart = Date.now();
            haptic("success");
          }
        }
      } else if (phase === "turn") {
        const d = Math.abs(y - base);
        if (!turned) {
          setStep(TURN_TEXT, "", 40 + Math.min(1, d / TURN_NEED) * 15);
          if (d > TURN_NEED) {
            turned = true;
            haptic("success");
          }
        } else {
          setStep("Endi kameraga to'g'ri qarang", "", 60);
          if (d < FRONT_OK) phase = "collect";
        }
        if (Date.now() - phaseStart > 25000) {
          throw new Error("Bosh burilishi aniqlanmadi. Boshingizni sekin yonga burib, keyin to'g'ri qarang.");
        }
      } else {
        setStep("Qimirlamang...", "", 65 + (35 * descriptors.length) / count);
        if (Math.abs(y - base) < FRONT_OK && det.detection.score > 0.6) {
          descriptors.push(Array.from(det.descriptor));
          if (!photo) photo = snapshot(video);
          if (descriptors.length >= count) break;
          await sleep(250);
        }
      }
      await sleep(20);
    }
  } finally {
    stopCamera();
  }
  setStep("Tayyor ✅", "", 100);
  return { descriptors, photo };
}

function averageDescriptor(list) {
  const out = new Array(128).fill(0);
  list.forEach((d) => d.forEach((v, i) => (out[i] += v / list.length)));
  return out;
}

// ---------------------------------------------------------------- Amallar
function handleError(e, retry) {
  stopCamera();
  if (e && e.message === "CANCEL") return init();
  haptic("error");
  if (e && e.message === "LOC_DENIED") {
    const lm = tg && tg.LocationManager;
    return message({
      icon: "📍",
      title: "Joylashuvga ruxsat kerak",
      text: "Telefonda GPS'ni yoqing va Telegram'ga joylashuv ruxsatini bering.",
      btn: lm && lm.isInited ? "Sozlamalarni ochish" : "Qayta urinish",
      onBtn: () => (lm && lm.isInited ? lm.openSettings() : retry()),
    });
  }
  message({ icon: "❌", title: "Bo'lmadi", text: (e && e.message) || "Xatolik yuz berdi", btn: "Qayta urinish", onBtn: retry });
}

async function doMark(type) {
  const retry = () => doMark(type);
  try {
    loading("📍 Joylashuv aniqlanmoqda...");
    const loc = await getLocation();
    const { descriptors, photo } = await captureFace(3);
    loading("Tekshirilmoqda...");
    const r = await api("/api/mark", {
      type,
      descriptor: averageDescriptor(descriptors),
      lat: loc.lat,
      lon: loc.lon,
      acc: loc.acc,
      photo,
    });
    if (!r.ok) {
      haptic("error");
      return message({ icon: "❌", title: "Qabul qilinmadi", text: r.error, btn: "Qayta urinish", onBtn: retry });
    }
    haptic("success");
    message({
      icon: type === "in" ? "✅" : "🏁",
      title: r.time,
      text: r.message,
      btn: "Yopish",
      onBtn: closeApp,
    });
  } catch (e) {
    handleError(e, retry);
  }
}

async function doEnroll() {
  const retry = () => doEnroll();
  try {
    const { descriptors, photo } = await captureFace(4);
    loading("Saqlanmoqda...");
    const r = await api("/api/enroll", { descriptors, photo });
    if (!r.ok) {
      haptic("error");
      return message({ icon: "❌", title: "Saqlanmadi", text: r.error, btn: "Qayta urinish", onBtn: retry });
    }
    haptic("success");
    message({ icon: "⏳", title: "Yuzingiz saqlandi", text: r.message, btn: "Yopish", onBtn: closeApp });
  } catch (e) {
    handleError(e, retry);
  }
}

// ---------------------------------------------------------------- Ishga tushirish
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
init();
// Modelni oldindan yuklab qo'yamiz — tugma bosilganda tezroq ishlaydi
setTimeout(() => { if (window.faceapi) loadModels().catch(() => {}); }, 300);
