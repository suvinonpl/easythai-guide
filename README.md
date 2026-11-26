# EasyThai Guide — Concept Prototype

Smart shopping, fair-price verification, hotel delivery & label safety companion for foreign visitors in Thailand.  
*(ต้นแบบแนวคิดคู่มือช้อปปิ้งและเช็กฉลากสินค้าในไทยสำหรับนักท่องเที่ยวต่างชาติ — 4 ภาษา: EN / 中文 / TL / ไทย)*

## What’s Inside (Preview Features)
1. **🏠 Quick Guide (First Screen):** Concise 3-step overview before jumping into the tools.
2. **📍 Buy Smart (`#1–#6` Ranked Directory + AI Search):**
   - Fair Thai local price vs. tourist-trap comparison with automatic dual-currency conversion (`THB + USD`, `THB + RMB`, `THB + PHP`).
   - Store-by-store list with accepted payment badges (`Cash`, `Card minimums`, `Apple Pay`, `Alipay+`, `Thai PromptPay QR`) and 1-tap Google Maps links.
   - Online Thai hotel-lobby/room delivery channels (`GrabMart Express`, `Shopee Mall TH`, `LazMall TH`).
3. **📷 Scan Label (7-Eleven & Pharmacy Safety Scanner):**
   - 1-tap safety filters (`Halal`, `No Shrimp/Fish Sauce`, `No Peanuts`, `No Dairy`, `Pregnancy Safe`).
   - Instant Green/Red safety verdicts, Thai label breakdown, and giant **Thai Ask-Card** to show store staff or pharmacists.

## How to Test This Preview (GitHub Pages Demo Mode)
- Switch languages at the **top-right (`EN / 中文 / TL / ไทย`)** to preview localized copy and dual currency.
- Tap **`🔑 Pass Code`** and enter **`THAI-VIP-2026`** (or click **`Pay $5.99`**) to preview the Pass unlock flow.
- *Note:* When hosted on GitHub Pages, the app runs purely in interactive demo mode (zero API keys exposed). Full live Gemini Vision scanning (`functions/api/*.js`) activates automatically when deployed to Cloudflare Pages — see [`DEPLOY_GUIDE_TH.md`](./DEPLOY_GUIDE_TH.md).
