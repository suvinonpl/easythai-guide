// Zero-Database Cryptographic HMAC-SHA256 Token & Quota Helpers (Cloudflare Workers WebCrypto)

const encoder = new TextEncoder();

async function hmacHex(secret, message) {
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sigBuf = await crypto.subtle.sign("HMAC", key, encoder.encode(message));
  return Array.from(new Uint8Array(sigBuf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, 20);
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function signPassToken(secret, plan = "14d", daysValid = 14) {
  const expUnix = Math.floor(Date.now() / 1000) + daysValid * 86400;
  const payload = `TS1.${expUnix}.${plan}`;
  const sig = await hmacHex(secret, payload);
  return `${payload}.${sig}`;
}

export async function verifyPassToken(secret, token) {
  if (!token || typeof token !== "string") return { valid: false };
  const parts = token.trim().split(".");
  if (parts.length !== 4 || parts[0] !== "TS1") return { valid: false };
  const expUnix = parseInt(parts[1], 10);
  const plan = parts[2];
  const givenSig = parts[3];
  if (!Number.isFinite(expUnix)) return { valid: false };

  const expectedSig = await hmacHex(secret, `TS1.${expUnix}.${plan}`);
  if (!timingSafeEqual(givenSig, expectedSig)) return { valid: false };

  const now = Math.floor(Date.now() / 1000);
  if (expUnix <= now) return { valid: false, expired: true };

  const daysLeft = Math.max(1, Math.ceil((expUnix - now) / 86400));
  return { valid: true, plan, expUnix, daysLeft };
}

export async function readFreeUsed(secret, cookieHeader) {
  if (!cookieHeader) return 0;
  const match = cookieHeader.match(/(?:^|;\s*)ts_free=([^;]+)/);
  if (!match) return 0;
  const raw = decodeURIComponent(match[1]);
  const [usedStr, sig] = raw.split(".");
  const used = parseInt(usedStr, 10);
  if (!Number.isFinite(used) || used < 0) return 0;
  const expected = await hmacHex(secret, `free:${used}`);
  return timingSafeEqual(sig || "", expected) ? used : 0;
}

export async function buildFreeCookie(secret, newUsed) {
  const sig = await hmacHex(secret, `free:${newUsed}`);
  const val = encodeURIComponent(`${newUsed}.${sig}`);
  return `ts_free=${val}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax`;
}

export function jsonResponse(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...extraHeaders,
    },
  });
}
