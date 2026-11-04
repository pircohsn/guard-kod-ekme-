"""
Paylaşımlı Hesap Guard botu:
Hesaba giriş yapar, kodu alır ve doğrudan Supabase 'ayarlar' tablosundaki 'kod_<urun_id>' alanına yazar.
Hata olursa arayüzde gösterilmek üzere 'hata' bilgisini kaydeder.
"""
import os
import re
import sys
from datetime import datetime, timezone
import requests

BASE = "https://guard.paylasimlihesap.com/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

urun_id = os.environ.get("URUN_ID", "").strip()
appid = os.environ.get("APP_ID", "").strip()
platform = os.environ.get("PLATFORM", "steam").strip().lower()

supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

if not urun_id or not supabase_url or not service_key:
    print("Eksik çevre değişkenleri: URUN_ID, SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY tanımlı değil.")
    sys.exit(1)


def supabase_ayara_yaz(deger: dict):
    """Supabase REST API üzerinden 'ayarlar' tablosuna UPSERT yapar."""
    url = f"{supabase_url}/rest/v1/ayarlar"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates",
    }
    payload = {
        "anahtar": f"kod_{urun_id}",
        "deger": deger,
    }
    res = requests.post(url, headers=headers, json=payload, timeout=20)
    if not res.ok:
        print(f"Supabase yazma hatası ({res.status_code}):", res.text)
    else:
        print("Supabase ayarlar tablosu güncellendi:", f"kod_{urun_id}")
    return res.ok


s = requests.Session()
s.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})


def giris_yap():
    try:
        html = s.get(BASE, timeout=25).text
        m = re.search(r'name="csrf[-_]token"\s+content="([^"]+)"', html) or re.search(
            r'name="csrf_token"[^>]*value="([^"]+)"', html
        )
        csrf = m.group(1) if m else ""

        res = s.post(
            BASE + "login",
            json={
                "username": os.environ.get("PAYLASIMLI_USER", ""),
                "password": os.environ.get("PAYLASIMLI_PASS", ""),
                "csrf_token": csrf,
                "device_fingerprint": os.environ.get("PAYLASIMLI_FINGERPRINT", ""),
            },
            headers={"Origin": BASE.rstrip("/"), "Referer": BASE},
            timeout=25,
        )
        return bool(res.json().get("success"))
    except Exception as e:
        print("Giriş denemesinde hata:", e)
        return False


# 3 kez giriş denemesi
giris_basarili = False
for deneme in range(1, 4):
    if giris_yap():
        giris_basarili = True
        break
    print(f"Giriş denemesi {deneme} başarısız.")

if not giris_basarili:
    hata_msg = "Paylaşımlı Hesap botu giriş yapamadı. Lütfen sağlayıcı şifresini kontrol edin."
    supabase_ayara_yaz({"hata": hata_msg, "at": datetime.now(timezone.utc).isoformat()})
    sys.exit(1)

# Guard kodunu çek
yol = (
    f"library/account/get-guard/{appid}"
    if platform == "steam"
    else f"library/account/get-guard/{appid}?platform={platform}"
)

try:
    r = s.get(
        BASE + yol,
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Referer": BASE + "library",
        },
        timeout=25,
    )
    veri = r.json()
except Exception as e:
    hata_msg = f"Kod isteğinde ağ hatası: {e}"
    supabase_ayara_yaz({"hata": hata_msg, "at": datetime.now(timezone.utc).isoformat()})
    sys.exit(1)

if not veri.get("success") or not veri.get("code"):
    mesaj = veri.get("message") or "Kod alınamadı."
    supabase_ayara_yaz({"hata": mesaj, "at": datetime.now(timezone.utc).isoformat()})
    print("Kod alınamadı:", mesaj)
    sys.exit(1)

# Başarılı kodu yaz: Frontend { code } anahtarını yakalayıp kopyalama butonunu açar
kod = str(veri["code"]).strip()
supabase_ayara_yaz({
    "code": kod,
    "remaining_time": int(veri.get("remaining_time") or 30),
    "usage": veri.get("usage"),
    "at": datetime.now(timezone.utc).isoformat(),
})

print(f"İşlem tamamlandı, kod başarıyla iletildi: {kod}")
sys.exit(0)
