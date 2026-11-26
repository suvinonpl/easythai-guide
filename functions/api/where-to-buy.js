// Cloudflare Pages Function: POST /api/where-to-buy
// Returns Store-by-Store List + Accepted Payment Methods + Price Sources + Hotel Delivery

import { verifyPassToken, readFreeUsed, buildFreeCookie, jsonResponse } from "../_lib/auth.js";

const FREE_LIMIT = 3;

const WHERE_PROMPT = `You are EasyThai Guide, an insider Thailand shopping & daily-life advisor for foreign tourists.
Given what the tourist wants to buy, return ONLY valid JSON matching this schema:
{
  "icon": "single emoji",
  "fairPrice": "฿low–฿high",
  "fairSource": "Official Thai retail source & year",
  "trapPrice": "฿low–฿high",
  "trapSource": "Tourist trap survey source",
  "onlineKeyword": "Best search keyword for Shopee Mall TH / LazMall / GrabMart",
  "onlinePrice": "฿low–฿high",
  "thaiAsk": "Polite 1-sentence Thai script to show store staff",
  "stores": [
    {
      "mapQuery": "Google Maps search query for this store",
      "price": "฿amount",
      "payments": {
        "en": ["💵 Cash (THB)", "💳 Visa/Mastercard", "📱 Apple Pay / Tourist QR"],
        "zh": ["💵 泰铢现金", "💳 Visa/万事达卡", "📱 支付宝 / 微信支付"],
        "tl": ["💵 Cash (THB)", "💳 Visa/Mastercard", "📱 Apple Pay / QR"],
        "th": ["💵 เงินสด", "💳 บัตรเครดิต/เดบิต", "📱 สแกน QR / Apple Pay"]
      },
      "en": { "name": "Store 1 Name (Nearest Chain)", "detail": "Aisle / distance / tip" },
      "zh": { "name": "门店1名称", "detail": "位置与购买提示" },
      "tl": { "name": "Pangalan ng Tindahan 1", "detail": "Detalye at lokasyon" },
      "th": { "name": "ชื่อร้านที่ 1", "detail": "พิกัดและคำแนะนำ" }
    }
  ],
  "en": { "title": "Item title in English", "proTip": "Insider tip" },
  "zh": { "title": "中文标题", "proTip": "防坑贴士" },
  "tl": { "title": "Tagalog title", "proTip": "Iwas-budol tip" },
  "th": { "title": "ชื่อภาษาไทย", "proTip": "ทริคแนะนำ" }
}
Include 3 distinct stores in "stores" (1 fastest nearby chain, 1 best-price mall/supermarket hub with BTS/MRT, 1 specialty option).`;

export async function onRequestPost(context) {
  const { request, env } = context;
  const signingSecret = env.PASS_SIGNING_SECRET || "dev-change-this-secret-in-cloudflare";

  if (!env.GEMINI_API_KEY) {
    return jsonResponse({ ok: false, error: "SERVER_MISSING_GEMINI_KEY" }, 503);
  }

  const authHeader = request.headers.get("Authorization") || "";
  const bearerToken = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  const passStatus = await verifyPassToken(signingSecret, bearerToken);

  let freeUsed = await readFreeUsed(signingSecret, request.headers.get("Cookie") || "");
  if (!passStatus.valid && freeUsed >= FREE_LIMIT) {
    return jsonResponse({ ok: false, error: "FREE_LIMIT_REACHED", isPro: false, freeLeft: 0 }, 402);
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "INVALID_JSON" }, 400);
  }

  const query = (body.query || "").trim().slice(0, 160);
  if (!query) {
    return jsonResponse({ ok: false, error: "EMPTY_QUERY" }, 400);
  }

  const geminiResp = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(env.GEMINI_API_KEY)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        contents: [{ parts: [{ text: `${WHERE_PROMPT}\n\nTourist wants to buy: "${query}"` }] }],
        generationConfig: { responseMimeType: "application/json", temperature: 0.25 },
      }),
    }
  );

  if (!geminiResp.ok) {
    return jsonResponse({ ok: false, error: "UPSTREAM_AI_ERROR" }, 502);
  }

  const gJson = await geminiResp.json();
  let parsed;
  try {
    parsed = JSON.parse(gJson?.candidates?.[0]?.content?.parts?.[0]?.text || "{}");
  } catch {
    return jsonResponse({ ok: false, error: "AI_PARSE_ERROR" }, 502);
  }

  const extraHeaders = {};
  let freeLeft = FREE_LIMIT - freeUsed;
  if (!passStatus.valid) {
    freeUsed += 1;
    freeLeft = Math.max(0, FREE_LIMIT - freeUsed);
    extraHeaders["Set-Cookie"] = await buildFreeCookie(signingSecret, freeUsed);
  }

  return jsonResponse(
    { ok: true, isPro: passStatus.valid, daysLeft: passStatus.daysLeft || 0, freeLeft, guide: parsed },
    200,
    extraHeaders
  );
}
