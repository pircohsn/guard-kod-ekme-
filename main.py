"""Paylaşımlı hesap guard kodunu çeker ve Supabase ayarlar tablosuna yazar."""
import os, re, sys, requests

# Siteden gelen otomatik bilgiler (kodun içine elle oyun bilgisi yazılmaz)
urun_id = os.environ.get("URUN_ID", "1").strip()
appid = os.environ.get("APP_ID", "271590").strip()
platform = os.environ.get("PLATFORM", "steam").strip().lower()

supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
service_key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

if not supabase_url or not service_key:
    print(f"HATA: SUPABASE_URL ({bool(supabase_url)}) veya SUPABASE_SERVICE_KEY ({bool(service_key)}) eksik!")
    sys.exit(1)

BASE = "https://guard.paylasimlihesap.com/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

s = requests.Session()
s.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})

def siteye_yaz(veri):
    url = f"{supabase_url}/rest/v1/ayarlar"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates",
    }
    anahtar = f"kod_{urun_id}"
    try:
        res = requests.post(url, json={"anahtar": anahtar, "deger": veri}, headers=headers, timeout=15)
        print(f"Siteye yazildi ({anahtar}) Durum: {res.status_code}")
    except Exception as e:
        print(f"Siteye yazma hatasi: {e}")

def giris():
    html = s.get(BASE, timeout=30).text
    m = re.search(r'name="csrf[-_]token"\s+content="([^"]+)"', html) or re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    r = s.post(BASE + "login", json={
        "username": os.environ.get("PAYLASIMLI_USER", ""),
        "password": os.environ.get("PAYLASIMLI_PASS", ""),
        "csrf_token": m.group(1) if m else "",
        "device_fingerprint": os.environ.get("PAYLASIMLI_FINGERPRINT", ""),
    }, headers={"Origin": BASE.rstrip("/"), "Referer": BASE}, timeout=30)
    try:
        return bool(r.json().get("success"))
    except Exception:
        return False

print("Paylasimli Hesap'a giris yapiliyor...")
if not any(giris() for _ in range(3)):
    print("Giris basarisiz!")
    siteye_yaz({"hata": "Paylasimli Hesap hesabiniza giris yapilamadi. Kullanici adi/sifre kontrol edin."})
    sys.exit(1)

print(f"Guard kodu isteniyor -> Oyun AppID: {appid}, Platform: {platform}...")
yol = f"library/account/get-guard/{appid}" if platform == "steam" else f"library/account/get-guard/{appid}?platform={platform}"
r = s.get(BASE + yol, headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json", "Referer": BASE + "library"}, timeout=30)
veri = r.json()

if not veri.get("success") or not veri.get("code"):
    mesaj = veri.get("message") or "Kod saglayicidan alinamadi"
    print("Hata:", mesaj)
    siteye_yaz({"hata": mesaj})
    sys.exit(1)

kod = veri["code"]
print(f"Tebrikler! Kod alindi: {kod}")
siteye_yaz({
    "code": kod,
    "remaining_time": int(veri.get("remaining_time") or 30),
    "usage": veri.get("usage"),
})
sys.exit(0)
