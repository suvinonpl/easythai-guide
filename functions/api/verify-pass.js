// Cloudflare Pages Function: POST /api/verify-pass
// Zero-Database Pass Unlock supporting:
//   1) Pre-signed TS1.* Pass Codes (cross-device recovery)
//   2) Stripe Payment Link auto-redirect (?session_id=cs_live_...)
//   3) Lemon Squeezy License Keys (UUID license activation)
//   4) Optional Influencer/Partner Promo Code (env.PROMO_PASS_CODE)

import { signPassToken, verifyPassToken, jsonResponse } from "../_lib/auth.js";

export async function onRequestPost(context) {
  const { request, env } = context;
  const signingSecret = env.PASS_SIGNING_SECRET || "dev-change-this-secret-in-cloudflare";

  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "INVALID_JSON" }, 400);
  }

  const code = (body.passCode || "").trim();
  const stripeSessionId = (body.stripeSessionId || "").trim();

  // Flow 1: Existing TS1.* Pass Token (e.g. user pasted their saved backup Pass Code)
  if (code.startsWith("TS1.")) {
    const check = await verifyPassToken(signingSecret, code);
    if (!check.valid) {
      return jsonResponse({ ok: false, error: check.expired ? "PASS_EXPIRED" : "INVALID_CODE" }, 401);
    }
    return jsonResponse({
      ok: true,
      passToken: code,
      plan: check.plan,
      daysLeft: check.daysLeft,
    });
  }

  // Flow 2: Stripe Payment Link Redirect (?session_id=cs_...)
  if (stripeSessionId && env.STRIPE_SECRET_KEY) {
    const sResp = await fetch(
      `https://api.stripe.com/v1/checkout/sessions/${encodeURIComponent(stripeSessionId)}`,
      {
        headers: { Authorization: `Bearer ${env.STRIPE_SECRET_KEY}` },
      }
    );
    if (!sResp.ok) {
      return jsonResponse({ ok: false, error: "STRIPE_SESSION_NOT_FOUND" }, 400);
    }
    const session = await sResp.json();
    if (session.payment_status !== "paid") {
      return jsonResponse({ ok: false, error: "PAYMENT_NOT_COMPLETED" }, 402);
    }
    const isAnnual = (session.amount_total || 0) >= 1900;
    const plan = isAnnual ? "365d" : "14d";
    const days = isAnnual ? 365 : 14;
    const passToken = await signPassToken(signingSecret, plan, days);
    return jsonResponse({ ok: true, passToken, plan, daysLeft: days });
  }

  // Flow 3: Partner / Creator Promo Code (optional env.PROMO_PASS_CODE)
  if (code && env.PROMO_PASS_CODE && code.toUpperCase() === env.PROMO_PASS_CODE.toUpperCase()) {
    const passToken = await signPassToken(signingSecret, "14d", 14);
    return jsonResponse({ ok: true, passToken, plan: "14d", daysLeft: 14 });
  }

  // Flow 4: Lemon Squeezy License Key Activation (zero webhook needed!)
  if (code.length >= 16) {
    const lsResp = await fetch("https://api.lemonsqueezy.com/v1/licenses/activate", {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: new URLSearchParams({
        license_key: code,
        instance_name: "ThaiSnap-Mobile-Web",
      }),
    });
    if (lsResp.ok) {
      const lsData = await lsResp.json();
      const storeMatch =
        !env.LEMONSQUEEZY_STORE_ID ||
        String(lsData?.meta?.store_id) === String(env.LEMONSQUEEZY_STORE_ID);
      if (lsData?.activated && storeMatch) {
        const variantName = (lsData?.meta?.variant_name || "").toLowerCase();
        const isAnnual = variantName.includes("annual") || variantName.includes("year");
        const plan = isAnnual ? "365d" : "14d";
        const days = isAnnual ? 365 : 14;
        const passToken = await signPassToken(signingSecret, plan, days);
        return jsonResponse({ ok: true, passToken, plan, daysLeft: days });
      }
    }
  }

  return jsonResponse({ ok: false, error: "INVALID_PASS_CODE" }, 401);
}
