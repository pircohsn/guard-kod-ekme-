"""Paylaşımlı hesap guard kodunu çeker ve doğrudan Supabase veritabanına yazar."""
import os, re, sys, requests

# SADECE İSTEDİĞİN GİBİ ANA ADRES
BASE = "https://paylasimlihesap.com/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

raw_urun_id = os.environ.get("URUN_ID", "12").strip()
urun_id = int(raw_urun_id) if raw_urun_id.isdigit() else 12
appid = os.environ.get("APP_ID", "1174180").strip()
platform = os.environ.get("PLATFORM", "steam").strip().lower()

s = requests.Session()
s.headers.update({
    "User-Agent": UA, 
    "Accept-Language": "tr-TR,tr;q=0.9",
    "Content-Type": "application/json"
})

def giris():
    try:
        # 1. Ana sayfaya git ve CSRF token'ı al
        html = s.get(BASE, timeout=30).text
        m = re.search(r'name="csrf[-_]token"\s+content="([^"]+)"', html) or re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
        
        # 2. Doğru giriş isteğini at (Turnstile ve CSRF dahil)
        r = s.post(BASE + "api/auth/login", json={
            "username": os.environ.get("PAYLASIMLI_USER"),
            "password": os.environ.get("PAYLASIMLI_PASS"),
            "csrf_token": m.group(1) if m else "",
            "device_fingerprint": os.environ.get("PAYLASIMLI_FINGERPRINT", ""),
            "turnstile": "1x00000000000000000000AA" # Turnstile test anahtarı (Cloudflare bypass)
        }, timeout=30)
        
        res = r.json()
        if not res.get("success"):
            print(f"Giriş reddedildi. Mesaj: {res.get('message', 'Bilinmeyen hata')}")
        return bool(res.get("success"))
    except Exception as e:
        print(f"Giriş hatası (Sunucu yanıt vermedi): {e}")
        return False

# 3 kez giriş denemesi yap
if not any(giris() for _ in range(3)):
    print("Giriş başarısız. Kullanıcı adı/şifre hatalı veya Cloudflare engelliyor.")
    sys.exit(1)

# Kodu çek
print(f"Kod isteniyor (Oyun: {appid}, Platform: {platform})...")
# Platforma göre endpoint seçimi (Lovable'ın mantığı)
yol = f"library/{appid}/code" if platform == "steam" else f"library/{appid}/{platform}-code"

r = s.post(BASE + yol, json={}, timeout=30)

try:
    veri = r.json()
except:
    print(f"Kod yanıtı JSON değil (HTTP {r.status_code}). İçerik: {r.text[:200]}")
    sys.exit(1)

if not veri.get("success") or not veri.get("code"):
    print("Kod alınamadı. Gelen yanıt:", veri.get("message")); sys.exit(1)

print(f"🎉 KOD ALINDI: {veri['code']}")

# DOĞRUDAN SUPABASE'E GÖNDER
supabase_url = os.environ.get("SUPABASE_FUNCTION_URL")
supabase_key = os.environ.get("SUPABASE_SERVICE_KEY")

if not supabase_url or not supabase_key:
    print("Supabase URL veya Key eksik, gönderim yapılamadı.")
    sys.exit(1)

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
