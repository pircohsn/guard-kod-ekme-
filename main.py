"""Paylaşımlı hesap guard kodunu çeker ve siteye gönderir. Kodu GitHub'da saklamaz."""
import os, re, sys, requests

BASE = "https://guard.paylasimlihesap.com/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

urun_id = os.environ["URUN_ID"].strip()
appid = os.environ["APP_ID"].strip()
platform = os.environ.get("PLATFORM", "steam").strip().lower()

s = requests.Session()
s.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})

def giris():
    html = s.get(BASE, timeout=30).text
    m = re.search(r'name="csrf[-_]token"\s+content="([^"]+)"', html) or re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    r = s.post(BASE + "login", json={
        "username": os.environ["PAYLASIMLI_USER"],
        "password": os.environ["PAYLASIMLI_PASS"],
        "csrf_token": m.group(1) if m else "",
        "device_fingerprint": os.environ.get("PAYLASIMLI_FINGERPRINT", ""),
    }, headers={"Origin": BASE.rstrip("/"), "Referer": BASE}, timeout=30)
    try:
        return bool(r.json().get("success"))
    except Exception:
        return False

if not any(giris() for _ in range(3)):
    print("Giriş başarısız"); sys.exit(1)

yol = f"library/account/get-guard/{appid}" if platform == "steam" else f"library/account/get-guard/{appid}?platform={platform}"
r = s.get(BASE + yol, headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json", "Referer": BASE + "library"}, timeout=30)
veri = r.json()
if not veri.get("success") or not veri.get("code"):
    print("Kod alınamadı:", veri.get("message")); sys.exit(1)

g = requests.post(os.environ["SITE_WEBHOOK_URL"], json={
    "urun_id": int(urun_id), "code": veri["code"], "platform": platform,
    "remaining_time": int(veri.get("remaining_time") or 30), "usage": veri.get("usage"),
}, headers={"x-webhook-secret": os.environ.get("WEBHOOK_SECRET", "")}, timeout=30)
print("Siteye gönderildi:", g.status_code)
sys.exit(0 if g.ok else 1)
