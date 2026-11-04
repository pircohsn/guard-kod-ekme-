"""Paylaşımlı hesap guard kodunu çeker ve doğrudan Supabase veritabanına yazar."""
import os, re, sys, requests

# Lovable'ın istediği gibi ana site adresini kullanıyoruz
BASE = "https://paylasimlihesap.com/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

raw_urun_id = os.environ.get("URUN_ID", "12").strip()
urun_id = int(raw_urun_id) if raw_urun_id.isdigit() else 12
appid = os.environ.get("APP_ID", "1174180").strip()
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
    print("Giriş başarısız: Kullanıcı adı veya şifre hatalı."); sys.exit(1)

yol = f"library/account/get-guard/{appid}" if platform == "steam" else f"library/account/get-guard/{appid}?platform={platform}"
r = s.get(BASE + yol, headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json", "Referer": BASE + "library"}, timeout=30)
veri = r.json()
if not veri.get("success") or not veri.get("code"):
    print("Kod alınamadı:", veri.get("message")); sys.exit(1)

# DOĞRUDAN SUPABASE'E GÖNDER (Lovable API'yi atla)
supabase_url = os.environ.get("SUPABASE_FUNCTION_URL")
supabase_key = os.environ.get("SUPABASE_SERVICE_KEY")

g = requests.post(supabase_url, json={
    "urun_id": urun_id,
    "code": veri["code"],
    "platform": platform,
    "remaining_time": int(veri.get("remaining_time") or 30),
    "usage": veri.get("usage"),
}, headers={
    "Authorization": f"Bearer {supabase_key}",
    "Content-Type": "application/json"
}, timeout=30)

print(f"Supabase'e gönderildi: {g.status_code}")
sys.exit(0 if g.ok else 1)
