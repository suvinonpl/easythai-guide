import hashlib
import hmac
import http.cookies
import http.server
import json
import os
import socket
import socketserver
import time
import urllib.error
import urllib.parse
import urllib.request

PORT = int(os.environ.get("PORT", "8787"))
WEB_DIR = os.path.dirname(os.path.abspath(__file__))
SIGNING_SECRET = os.environ.get("PASS_SIGNING_SECRET", "local-dev-thaisnap-secret-2026")
PROMO_CODE = os.environ.get("PROMO_PASS_CODE", "THAI-VIP-2026")
FREE_LIMIT = 3

SYSTEM_PROMPT = (
    "You are ThaiSnap AI, a clinical-grade food, cosmetic, and pharmacy package decoder "
    "for foreign tourists shopping in Thailand (7-Eleven, Watsons, pharmacies). "
    "Examine the package/label photo carefully and return ONLY valid JSON with keys: "
    '{"thaiName":"string","rawThai":"string","fairPrice":"string","trapPrice":"string",'
    '"thaiStaffAction":"string","enName":"string","enHow":"string","enIng":"string",'
    '"zhName":"string","zhHow":"string","zhIng":"string","tlName":"string","tlHow":"string","tlIng":"string",'
    '"thName":"string","thHow":"string","thIng":"string",'
    '"flags":{"halal":"string or empty","seafood":"string or empty","nuts":"string or empty",'
    '"dairy":"string or empty","pregnant":"string or empty","spicy":"string or empty"}}'
)


def hmac_hex(secret: str, message: str) -> str:
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()[:20]


def sign_pass_token(plan: str = "14d", days_valid: int = 14) -> str:
    exp_unix = int(time.time()) + days_valid * 86400
    payload = f"TS1.{exp_unix}.{plan}"
    sig = hmac_hex(SIGNING_SECRET, payload)
    return f"{payload}.{sig}"


def verify_pass_token(token: str):
    if not token or not isinstance(token, str):
        return {"valid": False}
    parts = token.strip().split(".")
    if len(parts) != 4 or parts[0] != "TS1":
        return {"valid": False}
    try:
        exp_unix = int(parts[1])
    except ValueError:
        return {"valid": False}
    plan, given_sig = parts[2], parts[3]
    expected_sig = hmac_hex(SIGNING_SECRET, f"TS1.{exp_unix}.{plan}")
    if not hmac.compare_digest(given_sig, expected_sig):
        return {"valid": False}
    now = int(time.time())
    if exp_unix <= now:
        return {"valid": False, "expired": True}
    days_left = max(1, (exp_unix - now + 86399) // 86400)
    return {"valid": True, "plan": plan, "expUnix": exp_unix, "daysLeft": days_left}


def read_free_used(cookie_header: str) -> int:
    if not cookie_header:
        return 0
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:
        return 0
    if "ts_free" not in jar:
        return 0
    raw = urllib.parse.unquote(jar["ts_free"].value)
    if "." not in raw:
        return 0
    used_str, sig = raw.split(".", 1)
    try:
        used = int(used_str)
    except ValueError:
        return 0
    expected = hmac_hex(SIGNING_SECRET, f"free:{used}")
    return used if hmac.compare_digest(sig, expected) else 0


def build_free_cookie(new_used: int) -> str:
    sig = hmac_hex(SIGNING_SECRET, f"free:{new_used}")
    val = urllib.parse.quote(f"{new_used}.{sig}")
    return f"ts_free={val}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax"


class ThaiSnapHandler(http.server.SimpleHTTPRequestHandler):
    def send_json(self, payload: dict, status: int = 200, extra_headers=None):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def read_json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 12_000_000:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return None

    def do_GET(self):
        if self.path.startswith("/api/status"):
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            pstat = verify_pass_token(token)
            free_used = read_free_used(self.headers.get("Cookie", ""))
            return self.send_json(
                {
                    "ok": True,
                    "backendReady": True,
                    "geminiConfigured": bool(os.environ.get("GEMINI_API_KEY")),
                    "isPro": pstat.get("valid", False),
                    "daysLeft": pstat.get("daysLeft", 0),
                    "freeLeft": max(0, FREE_LIMIT - free_used),
                    "demoPassCode": PROMO_CODE,
                }
            )
        return super().do_GET()

    def do_POST(self):
        if self.path == "/api/verify-pass":
            body = self.read_json_body()
            if body is None:
                return self.send_json({"ok": False, "error": "INVALID_JSON"}, 400)
            code = (body.get("passCode") or "").strip()
            session_id = (body.get("stripeSessionId") or "").strip()

            # 1) Existing signed TS1.* backup code
            if code.startswith("TS1."):
                chk = verify_pass_token(code)
                if not chk.get("valid"):
                    return self.send_json({"ok": False, "error": "INVALID_OR_EXPIRED_CODE"}, 401)
                return self.send_json(
                    {"ok": True, "passToken": code, "plan": chk["plan"], "daysLeft": chk["daysLeft"]}
                )

            # 2) Local sandbox Stripe redirect simulation (cs_test_demo_14d / cs_test_demo_365d)
            if session_id.startswith("cs_test_demo"):
                is_annual = "365" in session_id
                plan = "365d" if is_annual else "14d"
                days = 365 if is_annual else 14
                tok = sign_pass_token(plan, days)
                return self.send_json({"ok": True, "passToken": tok, "plan": plan, "daysLeft": days})

            # 3) Promo / Test Code (default: THAI-VIP-2026)
            if code and code.upper() == PROMO_CODE.upper():
                tok = sign_pass_token("14d", 14)
                return self.send_json({"ok": True, "passToken": tok, "plan": "14d", "daysLeft": 14})

            return self.send_json({"ok": False, "error": "INVALID_PASS_CODE"}, 401)

        if self.path == "/api/scan":
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            pstat = verify_pass_token(token)
            free_used = read_free_used(self.headers.get("Cookie", ""))

            if not pstat.get("valid") and free_used >= FREE_LIMIT:
                return self.send_json(
                    {"ok": False, "error": "FREE_LIMIT_REACHED", "isPro": False, "freeLeft": 0},
                    402,
                )

            body = self.read_json_body()
            if not body or not body.get("imageBase64"):
                return self.send_json({"ok": False, "error": "MISSING_IMAGE"}, 400)

            api_key = os.environ.get("GEMINI_API_KEY") or (body.get("devApiKey") or "").strip()
            parsed_item = None

            if api_key:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"gemini-2.5-flash:generateContent?key={urllib.parse.quote(api_key)}"
                )
                req_payload = {
                    "contents": [
                        {
                            "parts": [
                                {"text": SYSTEM_PROMPT},
                                {
                                    "inline_data": {
                                        "mime_type": body.get("mimeType") or "image/jpeg",
                                        "data": body["imageBase64"],
                                    }
                                },
                            ]
                        }
                    ],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(req_payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        gjson = json.loads(resp.read().decode("utf-8"))
                        raw_txt = gjson["candidates"][0]["content"]["parts"][0]["text"]
                        parsed_item = json.loads(raw_txt)
                except Exception as exc:
                    return self.send_json({"ok": False, "error": f"GEMINI_ERROR: {exc}"}, 502)
            else:
                # Realistic backend simulation when GEMINI_API_KEY isn't exported yet
                parsed_item = {
                    "thaiName": "เลย์ รสเมี่ยงคำครบรส (สแกนผ่าน Backend Proxy สำเร็จ)",
                    "rawThai": "ส่วนประกอบโดยประมาณ: มันฝรั่ง 62%, น้ำมันรำข้าว 30%, เครื่องปรุงรสเมี่ยงคำ 8% (มีผงกุ้งแห้ง, น้ำปลาผง, ถั่วลิสง)",
                    "fairPrice": "฿32 (~$0.95)",
                    "trapPrice": "฿75+ Tourist Minimarts",
                    "thaiStaffAction": "รบกวนสอบถามค่ะ ขนมซองนี้มีส่วนผสมของกุ้งหรือถั่วลิสงไหมคะ?",
                    "enName": "Lay's Miang Kham (Thai Herb Wrap) Chips",
                    "enHow": " Thailand-exclusive flavor! Backend proxy (/api/scan) verified this upload. Set GEMINI_API_KEY env var on server to OCR real live photos.",
                    "enIng": "Potato (62%), rice bran oil (30%), Thai Miang Kham seasoning (dried shrimp powder, fish sauce powder, roasted peanuts, lime, chili).",
                    "zhName": "乐事泰式叶包小吃味薯片 (泰国限定)",
                    "zhHow": "已通过后端安全代理 (/api/scan) 返回结果！部署后配置 GEMINI_API_KEY 即可实时识别任意照片。",
                    "zhIng": "马铃薯 (62%)、米糠油、泰式调味粉（含虾粉、鱼露粉、花生、青柠、辣椒）。",
                    "tlName": "Lay's Miang Kham Thai Chips",
                    "tlHow": "Na-verify sa pamamagitan ng backend proxy (/api/scan)! Ilagay ang GEMINI_API_KEY sa server para sa live photo OCR.",
                    "tlIng": "Patatas (62%), rice bran oil, hipon powder, patis powder, mani, sili.",
                    "thName": "เลย์ รสเมี่ยงคำครบรส (จำลองจากหลังบ้าน /api/scan)",
                    "thHow": "ส่งรูปผ่านหลังบ้าน /api/scan สำเร็จ! เมื่อตั้งค่า GEMINI_API_KEY บน Cloudflare หรือเครื่องแล้ว AI จะอ่านฉลากจริงจากรูปที่คุณถ่ายทันที",
                    "thIng": "มันฝรั่ง 62%, น้ำมันรำข้าว 30%, ผงปรุงรสเมี่ยงคำ (มีผงกุ้งแห้ง น้ำปลา และถั่วลิสง)",
                    "flags": {
                        "halal": "",
                        "seafood": "Contains Dried Shrimp Powder & Fish Sauce Powder",
                        "nuts": "Contains Roasted Peanuts in Miang Kham Seasoning",
                        "dairy": "",
                        "pregnant": "",
                        "spicy": "Mild Thai Chili Kick (2/5)",
                    },
                }

            headers = {}
            free_left = max(0, FREE_LIMIT - free_used)
            if not pstat.get("valid"):
                free_used += 1
                free_left = max(0, FREE_LIMIT - free_used)
                headers["Set-Cookie"] = build_free_cookie(free_used)

            return self.send_json(
                {
                    "ok": True,
                    "isPro": pstat.get("valid", False),
                    "daysLeft": pstat.get("daysLeft", 0),
                    "freeLeft": free_left,
                    "liveAiUsed": bool(api_key),
                    "item": parsed_item,
                },
                200,
                headers,
            )

        if self.path == "/api/where-to-buy":
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            pstat = verify_pass_token(token)
            free_used = read_free_used(self.headers.get("Cookie", ""))

            if not pstat.get("valid") and free_used >= FREE_LIMIT:
                return self.send_json(
                    {"ok": False, "error": "FREE_LIMIT_REACHED", "isPro": False, "freeLeft": 0},
                    402,
                )

            body = self.read_json_body()
            query = ((body or {}).get("query") or "").strip()[:160]
            if not query:
                return self.send_json({"ok": False, "error": "EMPTY_QUERY"}, 400)

            api_key = os.environ.get("GEMINI_API_KEY") or ((body or {}).get("devApiKey") or "").strip()
            guide = None

            if api_key:
                where_prompt = (
                    "You are ThaiSnap Where-To-Buy, an insider Thailand shopping advisor for foreign tourists. "
                    "Return ONLY valid JSON with keys: "
                    '{"icon":"emoji","fairPrice":"string","trapPrice":"string","mapQuery":"string","thaiAsk":"string",'
                    '"en":{"title":"string","fastSpot":"string","bestHub":"string","proTip":"string"},'
                    '"zh":{"title":"string","fastSpot":"string","bestHub":"string","proTip":"string"},'
                    '"tl":{"title":"string","fastSpot":"string","bestHub":"string","proTip":"string"},'
                    '"th":{"title":"string","fastSpot":"string","bestHub":"string","proTip":"string"}}'
                    f'\nTourist wants to buy: "{query}"'
                )
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"gemini-2.5-flash:generateContent?key={urllib.parse.quote(api_key)}"
                )
                req = urllib.request.Request(
                    url,
                    data=json.dumps(
                        {
                            "contents": [{"parts": [{"text": where_prompt}]}],
                            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.25},
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        gjson = json.loads(resp.read().decode("utf-8"))
                        guide = json.loads(gjson["candidates"][0]["content"]["parts"][0]["text"])
                except Exception as exc:
                    return self.send_json({"ok": False, "error": f"GEMINI_ERROR: {exc}"}, 502)
            else:
                guide = {
                    "icon": "🛍️",
                    "fairPrice": "฿120–฿350",
                    "fairSource": "Official Big C / Boots / Watsons TH retail price (Nov 2026)",
                    "trapPrice": "฿390–฿890",
                    "trapSource": "Tourist street stalls & hotel lobby kiosks survey",
                    "onlineKeyword": query,
                    "onlinePrice": "฿115–฿320",
                    "mapQuery": f"{query} Boots Watsons Big C near me",
                    "thaiAsk": f"สวัสดีครับ/ค่ะ ที่ร้านมี {query} จำหน่ายไหมครับ/คะ?",
                    "stores": [
                        {
                            "mapQuery": "7-Eleven or Boots or Watsons near me",
                            "price": "฿120–฿250",
                            "payments": {
                                "en": ["💳 Visa/Mastercard (7-11 min ฿200)", "📱 Alipay+ / TrueMoney", "💵 Cash (THB)"],
                                "zh": ["📱 支付宝 / 微信支付", "💳 Visa/万事达 (7-11满฿200)", "💵 泰铢现金"],
                                "tl": ["💳 Visa/Mastercard (7-11 min ฿200)", "📱 Alipay+ / QR", "💵 Cash (THB)"],
                                "th": ["💵 เงินสด", "💳 บัตรเครดิต (7-11 ขั้นต่ำ ฿200)", "📱 TrueMoney / Alipay+"],
                            },
                            "en": {"name": "1. Nearest 7-Eleven / Boots / Watsons (5 mins)", "detail": "Walk-in convenience & pharmacy chains across every block."},
                            "zh": {"name": "1. 附近 7-11 / Boots / 屈臣氏 (步行5分钟)", "detail": "全城连锁明码标价，支持电子支付。"},
                            "tl": {"name": "1. Pinakamalapit na 7-Eleven / Boots / Watsons", "detail": "5 mins walk, fixed barcode price."},
                            "th": {"name": "1. ร้าน 7-Eleven / Boots / Watsons ใกล้ตัว", "detail": "เดิน 5 นาที ป้ายราคามาตรฐานชัดเจน"},
                        },
                        {
                            "mapQuery": "Big C Supercenter Ratchadamri Bangkok",
                            "price": "฿99–฿290",
                            "payments": {
                                "en": ["💳 All Cards (No Min)", "📱 Apple Pay / Google Pay", "📱 Alipay / WeChat", "🧾 7% VAT Refund"],
                                "zh": ["💳 信用卡无门槛", "📱 Apple Pay / 支付宝 / 微信", "🧾 满฿2,000退7%税"],
                                "tl": ["💳 Credit/Debit Card (No Min)", "📱 Apple Pay / Tap", "🧾 7% VAT Refund"],
                                "th": ["💳 บัตรเครดิตไม่มีขั้นต่ำ", "📱 Apple Pay / QR", "🧾 ขอคืนภาษี VAT 7%"],
                            },
                            "en": {"name": "2. Big C Supercenter Ratchadamri (BTS Chit Lom)", "detail": "Full supermarket selection at standard local Thai prices."},
                            "zh": {"name": "2. Big C Ratchadamri 大型超市 (BTS 奇隆站)", "detail": "品类最全本地超市价，支持退税。"},
                            "tl": {"name": "2. Big C Supercenter Ratchadamri (BTS Chit Lom)", "detail": "Kumpletong supermarket sa presyong lokal."},
                            "th": {"name": "2. Big C ราชดำริ (BTS ชิดลม)", "detail": "ครบทุกหมวดในราคาคนไทยแท้ รูดบัตรไม่มีขั้นต่ำ"},
                        },
                    ],
                    "en": {
                        "title": f"Where to Buy: {query}",
                        "fastSpot": "Nearest 7-Eleven, Boots, Watsons, or Mr.DIY (within 5 mins walk — tap Google Maps below).",
                        "bestHub": "Big C Ratchadamri (BTS Chit Lom) or CentralwOrld / MBK / Fortune Town depending on category.",
                        "proTip": "Simulated via /api/where-to-buy! Add GEMINI_API_KEY on server for live item-specific Bangkok floor & BTS directions.",
                    },
                    "zh": {
                        "title": f"购买指南：{query}",
                        "fastSpot": "步行5分钟内的 7-11、Boots、屈臣氏 (Watsons) 或 Mr.DIY。",
                        "bestHub": "Big C Ratchadamri（奇隆站 BTS Chit Lom）本地超市标准价。",
                        "proTip": "已通过后端 /api/where-to-buy 返回！配置 GEMINI_API_KEY 即可获取任意商品的精准曼谷楼层指南。",
                    },
                    "tl": {
                        "title": f"Saan Mabibili: {query}",
                        "fastSpot": "Pinakamalapit na 7-Eleven, Boots, Watsons, o Mr.DIY (5 mins).",
                        "bestHub": "Big C Ratchadamri (BTS Chit Lom) para sa presyong lokal.",
                        "proTip": "Galing sa /api/where-to-buy backend! Ilagay ang GEMINI_API_KEY para sa live AI directions.",
                    },
                    "th": {
                        "title": f"พิกัดซื้อ: {query}",
                        "fastSpot": "ร้าน 7-Eleven, Boots, Watsons หรือ Mr.DIY สาขาใกล้ตัวที่สุด (กดเปิดแผนที่ด้านล่าง)",
                        "bestHub": "Big C ราชดำริ (BTS ชิดลม) หรือห้างเฉพาะทางได้ราคามาตรฐานคนไทย",
                        "proTip": "ผลลัพธ์จากหลังบ้าน /api/where-to-buy! เมื่อใส่ GEMINI_API_KEY ระบบจะชี้เป้าชั้นและพิกัดเฉพาะของสินค้าทุกชนิดสดๆ",
                    },
                }

            headers = {}
            free_left = max(0, FREE_LIMIT - free_used)
            if not pstat.get("valid"):
                free_used += 1
                free_left = max(0, FREE_LIMIT - free_used)
                headers["Set-Cookie"] = build_free_cookie(free_used)

            return self.send_json(
                {
                    "ok": True,
                    "isPro": pstat.get("valid", False),
                    "daysLeft": pstat.get("daysLeft", 0),
                    "freeLeft": free_left,
                    "guide": guide,
                },
                200,
                headers,
            )

        return self.send_json({"ok": False, "error": "NOT_FOUND"}, 404)


def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    os.chdir(WEB_DIR)
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("0.0.0.0", PORT), ThaiSnapHandler) as httpd:
        lan_ip = get_lan_ip()
        has_key = "YES (Live Gemini 2.5 Flash ON)" if os.environ.get("GEMINI_API_KEY") else "NO (Using built-in /api/scan simulation)"
        print("=" * 62)
        print(f"ThaiSnap AI Full-Stack Server running!")
        print(f"  Desktop URL      : http://localhost:{PORT}")
        print(f"  Phone Wi-Fi URL  : http://{lan_ip}:{PORT}")
        print(f"  GEMINI_API_KEY   : {has_key}")
        print(f"  Test Pass Code   : {PROMO_CODE}")
        print("=" * 62)
        httpd.serve_forever()
