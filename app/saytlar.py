"""Yo'qlamalarni saytlarga yuborish (ish haqi sayti, CRM va boshqalar).

Botning asosiy kodiga tegmaydi: har SINXRON_SEKUND soniyada bot bazasidagi `attendance` jadvalini
o'qiydi va o'zgargan kunlarni har bir saytning /api/davomat/ manziliga yuboradi:
  • yangi «keldi» / «ketdi» belgilashlar,
  • admin qo'lda tuzatgan vaqtlar,
  • o'chirilgan kunlar.
Sayt ishlamay qolsa (internet, deploy) — yuborilmagan kunlar keyingi safar qayta yuboriladi.

Railway → Variables:
  SAYTLAR = https://ishhaqi.up.railway.app/api/davomat/|KALIT1|312456789 ; https://crm.uz/api/davomat/|KALIT2
            (har bir sayt: manzil | kalit | STIR (ixtiyoriy); saytlar orasida «;»)
  SINXRON_SEKUND = 30        (ixtiyoriy)

Tekshirish (bir marta yuborib, natijani ko'rsatadi):
  python -m app.saytlar
"""
import json
import logging
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("saytlar")

try:                                   # bot sozlamalari (.env ni ham o'qiydi)
    from .config import DB_PATH
except ImportError:
    DB_PATH = os.environ.get("DB_PATH", "yoqlama.db")
SINXRON_SEKUND = int(os.environ.get("SINXRON_SEKUND", "30") or 30)
OYNA_KUN = 62            # qancha kun orqagacha tekshiriladi
BIR_SAFARDA = 300        # bir aylanishda eng ko'pi bilan nechta so'rov
QAYTA_SEKUND = 600       # saytda topilmagan xodimni necha soniyadan keyin qayta yuborish
_kutish = {}             # (sayt, att_id) → oxirgi «topilmadi» vaqti


def saytlar_royxati():
    natija = []
    for qism in os.environ.get("SAYTLAR", "").replace("\n", ";").split(";"):
        bolaklar = [b.strip() for b in qism.split("|")]
        if len(bolaklar) >= 2 and bolaklar[0].startswith("http") and bolaklar[1]:
            natija.append({"url": bolaklar[0], "kalit": bolaklar[1],
                           "stir": bolaklar[2] if len(bolaklar) > 2 else ""})
    return natija


def _ulanish():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS sayt_sinxron (
        sayt     TEXT NOT NULL,
        att_id   INTEGER NOT NULL,
        tg_id    INTEGER, phone TEXT, fio TEXT, day TEXT,
        in_time  TEXT, out_time TEXT,
        PRIMARY KEY (sayt, att_id))""")
    return c


def _yubor(sayt, malumot):
    """(holat, izoh): holat = "ok" | "topilmadi" | "kalit" | "xato" """
    if sayt["stir"]:
        malumot = dict(malumot, stir=sayt["stir"])
    sorov = urllib.request.Request(
        sayt["url"], data=json.dumps(malumot).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "X-Davomat-Kalit": sayt["kalit"]})
    try:
        with urllib.request.urlopen(sorov, timeout=15) as javob:
            return "ok", javob.read(200).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        matn = e.read(300).decode("utf-8", "replace")
        if e.code == 404:
            return "topilmadi", matn
        if e.code == 403:
            return "kalit", matn
        return "xato", f"{e.code} {matn}"
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return "xato", str(e)


def bir_aylanish():
    """Bitta tekshiruv: o'zgarganlarni yuboradi. Natija: {sayt: {"yuborildi", "topilmadi", "xato"}}."""
    saytlar = saytlar_royxati()
    if not saytlar:
        return {}
    c = _ulanish()
    try:
        qatorlar = c.execute(f"""
            SELECT a.id, a.day, a.in_time, a.out_time, s.tg_id, s.phone, s.full_name,
                   (SELECT name FROM branches b WHERE b.id = COALESCE(a.in_branch, a.out_branch)) AS filial
            FROM attendance a JOIN staff s ON s.id = a.staff_id
            WHERE a.day >= date('now', '-{OYNA_KUN} days')""").fetchall()
        hisobot = {}
        for sayt in saytlar:
            h = hisobot[sayt["url"]] = {"yuborildi": 0, "topilmadi": 0, "xato": 0, "topilmaganlar": set()}
            eski = {r["att_id"]: r for r in c.execute("SELECT * FROM sayt_sinxron WHERE sayt=?", (sayt["url"],))}
            sorovlar = 0
            for q in qatorlar:
                e = eski.get(q["id"])
                if e and (e["in_time"], e["out_time"], e["day"]) == (q["in_time"], q["out_time"], q["day"]):
                    continue
                kalit_k = (sayt["url"], q["id"])
                if time.time() - _kutish.get(kalit_k, 0) < QAYTA_SEKUND:
                    continue                    # yaqinda «topilmadi» bo'lgan — biroz kutamiz
                if sorovlar >= BIR_SAFARDA:
                    break
                sorovlar += 1
                holat, izoh = _yubor(sayt, {
                    "turi": "kun", "sana": q["day"], "keldi": q["in_time"], "ketdi": q["out_time"],
                    "telegram_id": q["tg_id"], "telefon": q["phone"] or "", "fio": q["full_name"],
                    "filial": q["filial"] or ""})
                if holat == "kalit":
                    log.error("%s: kalit noto'g'ri — SAYTLAR dagi kalitni tekshiring", sayt["url"])
                    h["xato"] += 1
                    break
                if holat == "xato":
                    log.warning("%s: yuborilmadi (%s) — keyinroq qayta urinadi", sayt["url"], izoh)
                    h["xato"] += 1
                    break                       # sayt ishlamayapti — keyingi aylanishda davom etadi
                if holat == "topilmadi":
                    # Saytda hali bu xodim yo'q (yoki ismi boshqacha) — 10 daqiqadan keyin qayta urinadi.
                    # Saytga xodim qo'shilsa yoki telefoni yozilsa, eski kunlari ham o'zi yetib boradi.
                    h["topilmadi"] += 1
                    h["topilmaganlar"].add(q["full_name"])
                    _kutish[kalit_k] = time.time()
                    continue
                h["yuborildi"] += 1
                _kutish.pop(kalit_k, None)
                c.execute("""INSERT OR REPLACE INTO sayt_sinxron
                             (sayt, att_id, tg_id, phone, fio, day, in_time, out_time) VALUES (?,?,?,?,?,?,?,?)""",
                          (sayt["url"], q["id"], q["tg_id"], q["phone"], q["full_name"], q["day"],
                           q["in_time"], q["out_time"]))
                c.commit()
            # Botda o'chirilgan kunlar
            borlar = {q["id"] for q in qatorlar}
            for att_id, e in eski.items():
                if att_id in borlar or (e["day"] or "") < time.strftime("%Y-%m-%d", time.localtime(time.time() - OYNA_KUN * 86400)):
                    continue
                holat, _ = _yubor(sayt, {"turi": "ochirish", "sana": e["day"], "telegram_id": e["tg_id"],
                                         "telefon": e["phone"] or "", "fio": e["fio"]})
                if holat in ("ok", "topilmadi"):
                    c.execute("DELETE FROM sayt_sinxron WHERE sayt=? AND att_id=?", (sayt["url"], att_id))
                    c.commit()
            if h["topilmaganlar"]:
                log.warning("%s: saytda topilmagan xodimlar: %s", sayt["url"], ", ".join(sorted(h["topilmaganlar"])))
        return hisobot
    finally:
        c.close()


def _ishla():
    time.sleep(5)
    while True:
        try:
            bir_aylanish()
        except Exception:                       # bot hech qachon shu sababli to'xtamasin
            log.exception("Saytlarga yuborishda kutilmagan xato")
        time.sleep(SINXRON_SEKUND)


_boshlandi = False


def boshlash():
    """Bot ishga tushganda bir marta chaqiriladi (app/__init__.py). SAYTLAR bo'sh bo'lsa — hech narsa qilmaydi."""
    global _boshlandi
    if _boshlandi or not saytlar_royxati():
        return
    _boshlandi = True
    threading.Thread(target=_ishla, name="saytlar", daemon=True).start()
    log.warning("Yo'qlamalar %d ta saytga yuboriladi (har %d soniyada)", len(saytlar_royxati()), SINXRON_SEKUND)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not saytlar_royxati():
        print("SAYTLAR o'zgaruvchisi bo'sh — Railway → Variables ga qo'shing.")
    for url, h in bir_aylanish().items():
        print(f"{url}\n  yuborildi: {h['yuborildi']}, saytda topilmadi: {h['topilmadi']}, xato: {h['xato']}")
        for ism in sorted(h["topilmaganlar"]):
            print(f"  ! topilmadi: {ism}")


# app/__init__.py da «from . import saytlar» qatori bo'lsa — bot ishga tushishi bilan o'zi boshlanadi
if __name__ != "__main__":
    boshlash()
