# 🎮 UC Shop — bitta faylda to'liq tizim (v2)

Hammasi **bitta Python fayli** (`uc_shop.py`) ichida. Men bu faylni real ishga
tushirib, quyidagi butun oqimni sinovdan o'tkazdim: balans, savat, sandiq
o'yini, "Kartani ko'rsatish → To'lov qildim → Skrinshot yuklash → Admin
tasdiqlaydi → balans avtomatik to'ladi", 2 admin bilan yordam chati, admin
panel — barchasi ishlayapti.

---

## ✨ Bosh sahifa endi shunday tuzilgan (bitta oynada, pastga qarab)

1. **🛒 UC Do'kon** — Player ID kiriting, paketlarni ko'ring:

   | Paket | Narx |
   |---|---|
   | 60 UC | 10 000 so'm |
   | 120 UC | 18 000 so'm |
   | 180 UC | 25 000 so'm |
   | 240 UC | 30 000 so'm |
   | 325 UC | 45 000 so'm |
   | 660 UC | 95 000 so'm |

   Har bir paketda 2 tugma: **"🧺 Savatga"** yoki **"💳 Karta orqali"** (to'g'ridan-to'g'ri to'lovga o'tadi).

2. **🧺 Savat** — savatga qo'shilgan paketlar shu yerda ko'rinadi, "Balansdan to'lash" bilan bittada checkout.

3. **🎁 O'yinlar (sandiq ochish)** — bulldrop uslubidagi 3 sandiq, spinner-animatsiya bilan:
   - 🥉 11 UC sandiq — 2 000 so'm
   - 🥈 30 UC sandiq — 5 000 so'm
   - 🥇 325 UC sandiq — 45 000 so'm

Pastroqda: Bonus g'ildirak va Referal bo'limlariga tezkor o'tish tugmalari.

---

## 💳 To'lov oqimi — aynan siz so'raganday

1. "Hisobni to'ldirish" → summani kiritadi (**min 1 000 / max 300 000 so'm**)
2. **"Kartani ko'rsatish"** tugmasini bosadi → karta raqami va egasi ko'rinadi
3. Foydalanuvchi haqiqiy pulni o'tkazadi, keyin **"✅ To'lov qildim"** tugmasini bosadi
4. Shu zahoti skrinshot yuklash maydoni ochiladi (**majburiy**)
5. Skrinshot yuklaydi → sizga (admin(lar)ga) Telegram orqali rasm + "/approve <id>" boradi
6. **Siz** `/approve <id>` yozasiz (yoki veb-panelda "Tasdiqlash" tugmasini bosasiz)
7. Shu zahoti **avtomatik**: balans to'ladi, agar bu muayyan UC paketi uchun
   bo'lsa buyurtma ham avtomatik yaratiladi, referal bonusi (5%) beriladi,
   bepul bonus aylanish beriladi

⭐ Stars orqali to'lasa — bularning barchasi (admin tasdig'isiz) Telegram
tomonidan avtomatik amalga oshadi.

---

## 💬 Yordam — 2 admin bilan

Foydalanuvchi "Yordam" bo'limini ochganda, ikkita admin kartasi ko'radi
(ism + emoji-avatar bilan). Kimga yozmoqchi bo'lsa, o'shani tanlaydi — xabar
aynan o'sha adminning Telegram chatiga boradi. Agar `.env` da faqat
`ADMIN1_ID` to'ldirilgan bo'lsa, faqat 1 ta admin ko'rinadi.

Admin javob berish uchun: `/reply <user_id> <matn>`

---

## 🛠 ADMIN PANELI — qayerda va qanday tasdiqlaysiz?

### A) Veb-panel
```
https://SIZNING_DOMENINGIZ/admin?token=ADMIN_PANEL_TOKEN
```
Jadval ko'rinishida barcha kutilayotgan to'lovlar/buyurtmalar, har birining
yonida **"Tasdiqlash" / "Bajarildi"** tugmasi. Botga `/adminpanel` deb
yozsangiz, shu havolani darhol yuboradi.

### B) Bot orqali
| Buyruq | Vazifasi |
|---|---|
| `/pendingtopups` | Kutilayotgan to'lovlar |
| `/approve <id>` | To'lovni tasdiqlash (chek bo'lmasa rad etadi) |
| `/orders` | Kutilayotgan UC buyurtmalar |
| `/done <id>` | Buyurtmani yakunlash |
| `/addpromo KOD SUMMA SONI` | Promokod yaratish |
| `/addbalance <user_id> <summa>` | Qo'lda balans qo'shish |
| `/reply <user_id> <matn>` | Yordam xabariga javob |
| `/broadcast <matn>` | Hammaga xabar |
| `/stats` | Statistika |

---

## 🚀 O'rnatish

```bash
pip install -r requirements.txt
cp .env.example .env
# to'ldiring: BOT_TOKEN, ADMIN1_ID, ADMIN2_ID (ixtiyoriy), CARD_NUMBER, ADMIN_PANEL_TOKEN
python uc_shop.py
```
Shu bitta buyruq bilan ham bot, ham veb-server birga ishga tushadi.

### Railway'da bepul deploy qilish
1. Fayllarni GitHub repo'ga yuklang
2. [railway.app](https://railway.app) → New Project → Deploy from GitHub repo
3. **Start Command**: `python uc_shop.py`
4. **Variables** bo'limiga `.env.example` dagi hamma qatorlarni kiriting
5. **Settings → Networking → Generate Domain** — HTTPS manzil olasiz
6. Shu manzilni `WEBAPP_URL` ga qo'yib, qayta deploy qiling
7. @BotFather → botingiz → Bot Settings → Menu Button → shu manzilni kiriting

---

## 🎁 Sandiqlar / bonus g'ildirakni moslashtirish

Faylning yuqorisidagi `CASES` va `BONUS_WHEEL` ro'yxatlarini o'zgartiring.
Har birining `chance` (foiz) qiymatlari yig'indisi **100** bo'lishi kerak.

> ℹ️ Eslatma: bulldropning nomi/logotipi ishlatilmagan (mualliflik huquqi
> sabab), lekin sandiq ochish/drop mexanikasi o'sha janrda qurilgan.

## 📈 Keyingi qo'shimchalar

- Click/Payme rasmiy (to'liq avtomatik) integratsiyasi
- "Case battle" — bir nechta odam birga sandiq ochadigan rejim
- Haqiqiy UC avtomatik yetkazish (rasmiy reseller API topilsa)
- Ko'p tillilik (rus/ingliz)
