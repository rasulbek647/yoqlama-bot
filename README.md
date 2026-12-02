# Xodimlar yo'qlamasi — Telegram bot + Face ID

Xodim botdagi **📍 Yo'qlama** tugmasini bosadi va bot ichida kichik oyna (Mini App) ochiladi. Oyna quyidagilarni tekshiradi:

1. **Joylashuv** — xodim filialdan **500 m** ichida turibdimi;
2. **Yuz** — oldindan ro'yxatdan o'tkazilgan yuzga mosmi;
3. **Jonlilik** — xodim boshini biroz yonga burib qaytaradi, shuning uchun rasm ko'rsatib aldab bo'lmaydi;
4. **Telegram akkaunt** — har bir xodim o'z akkauntiga bog'langan.

Hammasi to'g'ri chiqsa, «Keldi 08:57» yoki «Ketdi 18:03» deb yoziladi.

Admin uchun bot quyidagilarni beradi:

- **📊 Bugungi holat** — kim soat nechada keldi va ketdi;
- **📄 Oylik hisobot** — Excel fayl: umumiy (kelgan kunlar, jami soat), kunlik jadval va batafsil ro'yxat;
- **👥 Xodimlar** — ismni o'zgartirish, yuzni qayta olish, bloklash, o'chirish;
- **🏢 Filiallar** — filial qo'shish yoki o'chirish (joylashuvi bilan).

Ish vaqti va kechikish tushunchasi yo'q: ustozlar har xil vaqtda keladi, tizim faqat kelgan va ketgan vaqtni yozadi.

---

## 1. Bot yaratish

1. Telegram'da **@BotFather** → `/newbot` → nom bering → **token**ni nusxalang.
2. O'zingizning Telegram ID'ingizni **@userinfobot** dan bilib oling. Bu raqam `ADMIN_IDS` ga yoziladi.

## 2. GitHub'ga yuklash

Papkani yangi GitHub repoga yuklang. `.env` faylini **yuklamang**.

## 3. Railway'ga qo'yish

1. railway.app → **New Project** → **Deploy from GitHub repo** → repo'ni tanlang.
2. **Settings → Networking → Generate Domain** — sizga `https://....up.railway.app` manzil beriladi.
3. **Volume** qo'shing: servisga o'ng tugma bilan bosing → *Attach Volume* → Mount path: `/data`.
   Volume bo'lmasa, har deploy'da baza o'chib ketadi.
4. **Variables** bo'limiga quyidagilarni yozing:

| O'zgaruvchi | Qiymat |
|---|---|
| `BOT_TOKEN` | BotFather bergan token |
| `ADMIN_IDS` | Admin ID'lari, vergul bilan: `123456789,987654321` |
| `WEBAPP_URL` | 2-qadamdagi manzil, masalan `https://yoqlama-production.up.railway.app` |
| `DB_PATH` | `/data/yoqlama.db` |
| `RADIUS_M` | `500` |

5. Deploy tugagach, loglarda `Mini App serveri ... portda ishga tushdi` yozuvi chiqishi kerak.

## 4. Birinchi sozlash (admin)

1. Botga `/start` yozing — admin menyusi chiqadi.
2. **🏢 Filiallar → ➕ Filial qo'shish** → nomini yozing → joylashuvini yuboring.
   - Filial ichida bo'lsangiz «📍 Hozirgi joylashuvimni yuborish» tugmasini bosing.
   - Boshqa joyda bo'lsangiz 📎 → **Joylashuv** → xaritadan filialni belgilang.
   - Markaz va boshqa filiallarning har birini alohida qo'shing.
3. Xodimlarga bot havolasini yuboring.

## 5. Xodim ro'yxatdan o'tishi

1. Xodim `/start` bosadi → telefon raqamini yuboradi → ism-familiyasini yozadi.
2. **📸 Yuzni ro'yxatdan o'tkazish** tugmasini bosadi → kameraga qaraydi → boshini biroz yonga burib qaytaradi.
3. Adminga xodimning rasmi bilan **✅ Tasdiqlash / ❌ Rad etish** tugmalari keladi.
4. Tasdiqlangandan keyin xodim har kuni **📍 Yo'qlama → ✅ Keldim / 🏁 Ketdim** ni bosadi.

## Bosh admin va adminlar

- **Bosh admin** — `ADMIN_IDS` dagi **birinchi** ID (yoki alohida `OWNER_ID` o'zgaruvchisi).
  Unda qo'shimcha **👑 Adminlar** tugmasi bor.
- **👑 Adminlar** → **➕ Xodimlardan admin qilish** yoki **🆔 ID orqali qo'shish** — yangi admin qo'shish;
  **🗑** — adminlikdan olish. Yangi adminga bot o'zi xabar yuboradi.
- Har bir admin yonidagi **🕘 Vaqt: ✅ / ❌** tugmasi — yo'qlama vaqtini tahrirlash huquqini berish yoki olish.

## Yo'qlamani tahrirlash (bosh admin va u ruxsat bergan adminlar)

**👥 Xodimlar** → xodim → **🕘 Yo'qlamani tahrirlash** → kun (oxirgi 7 kun yoki «📅 Boshqa sana»).
Keldi/ketdi vaqtini o'zgartirish, belgilanmagan kunni qo'shish yoki yozuvni o'chirish mumkin.
Xodimga xabar bormaydi. Tahrirlangan vaqt oddiy yozuv kabi saqlanadi.

## Qo'shimcha sozlamalar

| O'zgaruvchi | Standart | Ma'nosi |
|---|---|---|
| `FACE_THRESHOLD` | `0.5` | Yuz o'xshashlik chegarasi: kichikroq qiymat qattiqroq tekshiradi. Boshqa odam o'tib ketsa `0.45` qiling, o'zi o'tolmasa `0.55` |
| `PHOTO_ALL` | `0` | `1` qilinsa, har bir «keldi/ketdi» rasm bilan adminga darhol boradi |
| `ADMIN_CHAT_ID` | — | Xabarlar alohida guruhga borsin desangiz: botni guruhga qo'shing va guruh ID'sini yozing |

## Bilish kerak bo'lgan narsalar

- **Yozma rozilik.** Yuz ma'lumoti biometrik shaxsiy ma'lumot hisoblanadi, shuning uchun har bir xodimdan yozma rozilik oling.
  Serverda yuz rasmi saqlanmaydi, faqat 128 ta sondan iborat «yuz izi» saqlanadi. Rasm faqat adminga Telegram orqali yuboriladi.
- **Aldash ehtimoli.** Soxta GPS dasturlari va boshqa telefonda qo'yilgan video bilan aldashga urinish mumkin.
  Yuz, joylashuv va bosh burish birga tekshirilgani uchun bu ancha qiyin. Qo'shimcha nazorat kerak bo'lsa `PHOTO_ALL=1` qiling.
- **Internet.** Mini App yuzni aniqlash modelini (~7 MB) birinchi marta internetdan yuklaydi, keyin telefon uni keshda saqlaydi.
- **Joylashuv tekshiruvi.** Telegram'ning yangi versiyalarida joylashuv Telegram orqali olinadi, eskilarida esa telefon brauzeri orqali.

## Lokal ishga tushirish (sinash uchun)

```bash
pip install -r requirements.txt
cp .env.example .env    # qiymatlarni to'ldiring
python main.py
```

Mini App faqat `https` manzilda ishlaydi. Lokal sinash uchun `ngrok http 8080` ishlating va bergan manzilni `WEBAPP_URL` ga yozing.

## Tuzilishi

```
main.py            — ishga tushirish (bot + server)
app/bot.py         — bot buyruqlari va admin menyusi
app/api.py         — Mini App uchun API (yuz, joylashuv tekshiruvi)
app/db.py          — SQLite baza
app/report.py      — oylik Excel hisobot
webapp/            — Mini App (kamera, yuzni aniqlash)
```
