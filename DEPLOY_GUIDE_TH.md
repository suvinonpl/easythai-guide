# คู่มือเอา ThaiSnap AI ขึ้นเว็บขายจริงใน 15 นาที (งบ ฿0 – ฿400 / ไม่ต้องมี Database / ไม่ต้องทำหน้า Admin)

โครงสร้างโปรเจกต์นี้ออกแบบมาให้ใช้ **Cloudflare Pages + Pages Functions (ฟรี 100%)** โดยที่ไฟล์หน้าเว็บ (`index.html`) และโค้ดหลังบ้านซ่อนคีย์ (`functions/api/*.js`) จะทำงานอยู่บนโดเมนเดียวกันอัตโนมัติ

---

## ภาพรวมการทำงานอัตโนมัติ (0% Human Contact)

```
นักท่องเที่ยวเข้าเว็บ -> สแกนฟรี 3 รูป (นับโควตาด้วย Signed Cookie ฝั่งหลังบ้าน)
       │
       ▼ (สแกนรูปที่ 4 -> เด้งหน้าต่าง Tourist Pass $5.99)
กดจ่ายเงินผ่าน Apple Pay / Google Pay (Stripe Payment Link หรือ Lemon Squeezy)
       │
       ▼ (จ่ายสำเร็จ -> เด้งกลับมาหน้าเว็บพร้อม ?session_id=... หรือกรอก License Key)
หลังบ้าน (/api/verify-pass) ตรวจสถานะจ่ายเงินจริง -> ออกรหัสเข้ารหัสลับ TS1.<วันหมดอายุ>.14d.<ลายเซ็น>
       │
       ▼
ปลดล็อกสแกนไม่จำกัด 14 วันทันที + ลูกค้ากด Copy รหัส TS1... เก็บไว้ใช้ข้ามเครื่องได้เอง!
```

---

## ขั้นตอนที่ 1: ขอคีย์ Gemini Vision API (2 นาที)
1. เข้าเว็บ https://aistudio.google.com/apikey
2. กด **Create API Key** แล้วคัดลอกคีย์ (`AIzaSy...`) เก็บไว้
3. ผูก Billing ใน Google Cloud เป็น Pay-as-you-go (เรท `gemini-2.5-flash` ตกรูปละ **~฿0.04** หรือสแกน 1,000 รูป จ่ายแค่ ~40 บาท)

---

## ขั้นตอนที่ 2: สร้างลิงก์รับเงิน $5.99 อัตโนมัติ (เลือกเจ้าใดเจ้าหนึ่ง — 5 นาที)

### ทางเลือก A: Stripe Payment Link (แนะนำถ้ายืนยันบัญชีง่าย รองรับ Apple Pay / Google Pay ทันที)
1. สมัคร https://dashboard.stripe.com -> ไปที่เมนู **Payment Links** -> **+ New**
2. สร้างสินค้าชื่อ `ThaiSnap AI — 14-Day Thailand Trip Pass` ราคา **$5.99 USD (One-time)**
3. แท็บ **After payment** -> เลือก *"Don't show confirmation page — Redirect customers to your website"* แล้วใส่ URL:
   ```
   https://ชื่อเว็บของคุณ.pages.dev/?session_id={CHECKOUT_SESSION_ID}
   ```
4. คัดลอกลิงก์ `https://buy.stripe.com/...` มาใส่ในตัวแปร `PAYMENT_CONFIG.stripe14dUrl` ในไฟล์ [index.html](file:///Users/suvinonpluckwattanachai/.gemini/antigravity/scratch/thaisnap-ai/index.html)
5. ไปที่เมนู **Developers -> API keys** คัดลอก `Secret key` (`sk_live_...`) เก็บไว้ใส่ใน Cloudflare ขั้นตอนถัดไป

### ทางเลือก B: Lemon Squeezy (เหมาะถ้าไม่อยากจดบริษัท ระบบจัดการภาษีทั่วโลกให้เอง)
1. สมัคร https://www.lemonsqueezy.com -> สร้าง Product ราคา **$5.99** และติ๊กเปิด **Generate License Keys**
2. นำลิงก์ Checkout มาใส่ใน `PAYMENT_CONFIG.stripe14dUrl` ในไฟล์ [index.html](file:///Users/suvinonpluckwattanachai/.gemini/antigravity/scratch/thaisnap-ai/index.html)
3. พอลูกค้าจ่ายเสร็จ ลูกค้าจะได้รหัส License Key ทางหน้าจอและอีเมล นำมากรอกในช่อง **Activate Pass Code** บนหน้าเว็บเราเพื่อปลดล็อก 14 วันได้ทันที (ไฟล์ `functions/api/verify-pass.js` เขียนเชื่อม API ของ Lemon Squeezy ไว้ให้แล้ว ไม่ต้องตั้งค่า Webhook เลย!)

---

## ขั้นตอนที่ 3: เอาเว็บ + หลังบ้านขึ้น Cloudflare Pages ฟรี (5 นาที)
1. อัปโหลดโฟลเดอร์ `thaisnap-ai` ทั้งโฟลเดอร์ขึ้น **GitHub Repository** (แบบ Private ได้เลย)
2. สมัคร https://dash.cloudflare.com -> เมนู **Workers & Pages** -> **Create** -> แท็บ **Pages** -> **Connect to Git**
3. เลือก Repo `thaisnap-ai` -> ช่อง Build command เว้นว่างไว้ -> ช่อง Build output directory ใส่ `.` -> กด **Save and Deploy**
4. เข้าไปที่โปรเจกต์ที่เพิ่งสร้าง -> แท็บ **Settings** -> **Variables and Secrets** -> กดเพิ่มตัวแปรลับ (Encrypt):
   - `GEMINI_API_KEY` = คีย์ `AIzaSy...` จากขั้นตอนที่ 1
   - `PASS_SIGNING_SECRET` = ตั้งรหัสลับยาวๆ อะไรก็ได้ เช่น `ThaiSnap_SuperSecret_2026_x98z!`
   - `STRIPE_SECRET_KEY` = คีย์ `sk_live_...` *(เฉพาะถ้าใช้ Stripe)*
   - `PROMO_PASS_CODE` = รหัสแจกฟรีให้เพื่อนหรือ Influencer เอาไปถ่ายคลิป เช่น `CREATORVIP`
5. กด **Redeploy** 1 ครั้ง — เว็บของคุณจะออนไลน์พร้อมใช้งานทั่วโลกทันที! (ถ้าต้องการชื่อสวยๆ เช่น `thaisnap.app` ไปกดซื้อในเมนู Custom Domains ของ Cloudflare ได้ในราคา ~฿380/ปี)

---

## วิธีทดสอบครบวงจรในเครื่องตอนนี้เลย
รันคำสั่งใน Terminal:
```bash
GEMINI_API_KEY="ใส่คีย์ถ้ามี_หรือเว้นว่างก็ได้" python3 /Users/suvinonpluckwattanachai/.gemini/antigravity/scratch/thaisnap-ai/server.py
```
- ลองอัปโหลดรูปครบ 3 ครั้ง -> ครั้งที่ 4 ระบบหลังบ้านจะบล็อกและเด้งหน้าต่างจ่ายเงิน **$5.99**
- ลองกดปุ่มจ่ายเงินจำลอง หรือพิมพ์รหัส `THAI-VIP-2026` ในช่อง **Activate Pass Code** -> หลังบ้านจะออกรหัสจริง `TS1...` ปลดล็อก VIP 14 วันให้เห็นครบทุกขั้นตอนครับ!
