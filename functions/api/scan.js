// Cloudflare Pages Function: POST /api/scan
// Hides GEMINI_API_KEY on the server + enforces 3 Free Scans or Signed Tourist Pass

import { verifyPassToken, readFreeUsed, buildFreeCookie, jsonResponse } from "../_lib/auth.js";

const FREE_LIMIT = 3;

const SYSTEM_PROMPT = `You are ThaiSnap AI, a clinical-grade food, cosmetic, and pharmacy package decoder for foreign tourists shopping in Thailand (7-Eleven, Watsons, Boots, pharmacies, night markets).
Examine the package/label photo carefully (read all Thai text, FDA numbers, Halal marks, allergen warnings, and INCI ingredients).
Return ONLY valid JSON matching this exact schema:
{
  "thaiName": "Thai product name on package",
  "rawThai": "Key Thai ingredient/label text transcribed clearly",
  "fairPrice": "Typical Thai 7-11/pharmacy price in THB & USD, e.g. ฿45 (~$1.30)",
  "trapPrice": "Tourist souvenir shop markup warning or 'Fixed at 7-11'",
  "thaiStaffAction": "Polite 1-sentence Thai question/request to show store cashier or pharmacist",
  "enName": "Clear English product title",
  "enHow": "What it is & exact instructions (e.g. ask cashier to microwave, night use only, etc.)",
  "enIng": "Plain-English key ingredients summary",
  "zhName": "Simplified Chinese product title",
  "zhHow": "Simplified Chinese usage & tourist tips",
  "zhIng": "Simplified Chinese key ingredients",
  "tlName": "Tagalog/Filipino product title",
  "tlHow": "Tagalog usage & tourist tips",
  "tlIng": "Tagalog key ingredients",
  "thName": "Thai short title",
  "thHow": "Thai usage instructions",
  "thIng": "Thai key ingredients",
  "flags": {
    "halal": "Empty string if Halal-safe; otherwise clear warning (e.g. Contains Pork Gelatin / Lard / Alcohol)",
    "seafood": "Empty string if no crustaceans/fish sauce; otherwise warning (e.g. Contains Shrimp Powder / Fish Sauce)",
    "nuts": "Empty string if nut-free; otherwise warning",
    "dairy": "Empty string if dairy-free; otherwise warning",
    "pregnant": "Empty string if pregnancy-safe; otherwise warning (e.g. Contains Retinol / BHA / Camphor caution)",
    "spicy": "Empty string if non-spicy; otherwise spice note (e.g. Chili seasoning - Medium Hot)"
  }
}`;

export async function onRequestPost(context) {
  const { request, env } = context;
  const signingSecret = env.PASS_SIGNING_SECRET || "dev-change-this-secret-in-cloudflare";

  if (!env.GEMINI_API_KEY) {
    return jsonResponse(
      { ok: false, error: "SERVER_MISSING_GEMINI_KEY", message: "Set GEMINI_API_KEY in Cloudflare Pages environment variables." },
      503
    );
  }

  // 1. Check Pass Token or Free Scan Quota
  const authHeader = request.headers.get("Authorization") || "";
  const bearerToken = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  const passStatus = await verifyPassToken(signingSecret, bearerToken);

  let freeUsed = await readFreeUsed(signingSecret, request.headers.get("Cookie") || "");
  if (!passStatus.valid && freeUsed >= FREE_LIMIT) {
    return jsonResponse(
      { ok: false, error: "FREE_LIMIT_REACHED", isPro: false, freeLeft: 0 },
      402
    );
  }

  // 2. Parse image payload
  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "INVALID_JSON" }, 400);
  }

  const imageBase64 = (body.imageBase64 || "").trim();
  const mimeType = (body.mimeType || "image/jpeg").trim();
  if (!imageBase64 || imageBase64.length > 8_500_000) {
    return jsonResponse({ ok: false, error: "INVALID_IMAGE_SIZE" }, 400);
  }

  // 3. Call Gemini 2.5 Flash Vision securely from backend
  const geminiResp = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(env.GEMINI_API_KEY)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        contents: [
          {
            parts: [
              { text: SYSTEM_PROMPT },
              { inline_data: { mime_type: mimeType, data: imageBase64 } },
            ],
          },
        ],
        generationConfig: {
          responseMimeType: "application/json",
          temperature: 0.2,
        },
      }),
    }
  );

  if (!geminiResp.ok) {
    return jsonResponse({ ok: false, error: "UPSTREAM_AI_ERROR", status: geminiResp.status }, 502);
  }

  const geminiJson = await geminiResp.json();
  const rawText = geminiJson?.candidates?.[0]?.content?.parts?.[0]?.text || "{}";
  let parsed;
  try {
    parsed = JSON.parse(rawText);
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
    {
      ok: true,
      isPro: passStatus.valid,
      daysLeft: passStatus.daysLeft || 0,
      freeLeft,
      item: parsed,
    },
    200,
    extraHeaders
  );
}
