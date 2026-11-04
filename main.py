import os
import time
import json
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# ÇEVRESEL DEĞİŞKENLER
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE", "")
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "")
USERNAME = os.environ.get("PAYLASIMLI_USER", "")
PASSWORD = os.environ.get("PAYLASIMLI_PASS", "")

SITE_WEBHOOK_URL = os.environ.get("SITE_WEBHOOK_URL", "https://steam-site-6.lovable.app/api/public/webhook-al")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")

APP_ID = str(os.environ.get("APP_ID", "1174180")).strip()
PLATFORM = os.environ.get("PLATFORM", "steam").strip().lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

# Paylaşımlı Hesap'ın 403 vermemesi için zorunlu başlıklar
COMMON_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Origin": BASE_URL,
    "Referer": f"{BASE_URL}/kutuphane",
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

def kodu_siteye_gonder(kod_verisi):
    """Kodu hem site webhook'una hem de varsa Supabase fonksiyonuna iletir."""
    kod = kod_verisi.get("code")
    if not kod:
        print("❌ Gönderilecek kod bulunamadı.")
        return False

    payload = {
        "urun_id": URUN_ID,
        "code": kod,
        "platform": PLATFORM,
        "remaining_time": int(kod_verisi.get("remaining") or kod_verisi.get("remaining_time") or 30),
        "usage": kod_verisi.get("usage")
    }

    # 1. Sitenin webhook'una gönder (Öncelikli)
    if SITE_WEBHOOK_URL:
        try:
            h = {"Content-Type": "application/json", "x-webhook-secret": WEBHOOK_SECRET}
            r = requests.post(SITE_WEBHOOK_URL, json=payload, headers=h, timeout=20)
            print(f"📡 Sitenin webhook yanıtı: HTTP {r.status_code}")
        except Exception as e:
            print(f"⚠️ Site webhook iletim hatası: {e}")

    # 2. Varsa Supabase Edge Function'a gönder
    if SUPABASE_URL and SUPABASE_KEY:
        try:
            h = {"Content-Type": "application/json", "Authorization": f"Bearer {SUPABASE_KEY}"}
            r = requests.post(SUPABASE_URL, json=payload, headers=h, timeout=20)
            print(f"📡 Supabase yanıtı: HTTP {r.status_code}")
        except Exception as e:
            print(f"⚠️ Supabase iletim hatası: {e}")

    return True

def turnstile_coz():
    """Peak API ile Cloudflare Turnstile tokenı alır."""
    if not PEAK_API_KEY:
        return None
    try:
        from peak import Peak
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=f"{BASE_URL}/giris-yap", sitekey=TURNSTILE_SITEKEY)
            return res.get("token")
    except Exception:
        pass

    # REST fallback
    try:
        r = requests.post(
            "https://api.peak.fo/solve",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={"type": "turnstile", "url": f"{BASE_URL}/giris-yap", "sitekey": TURNSTILE_SITEKEY},
            timeout=40
        )
        return r.json().get("token")
    except Exception as e:
        print(f"❌ Turnstile çözülemedi: {e}")
        return None

def giris_ve_kod_al_selenium():
    """Selenium ile giriş yapar ve kodu doğrudan oturum içinden (fetch ile) çeker."""
    print("🔄 Selenium ile giriş yapılıyor ve kod oturum içinden talep ediliyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument(f"user-agent={COMMON_HEADERS['User-Agent']}")

    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(f"{BASE_URL}/giris-yap")
        time.sleep(4)

        token = turnstile_coz()
        if not token:
            print("❌ Turnstile token alınamadı.")
            return None

        # Formu doldur
        driver.execute_script("""
            let u = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(u) { u.value = arguments[0]; u.dispatchEvent(new Event('input', { bubbles: true })); }
            let p = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(p) { p.value = arguments[1]; p.dispatchEvent(new Event('input', { bubbles: true })); }
        """, USERNAME, PASSWORD)

        driver.execute_script(f"""
            let t = document.querySelector('[name="cf-turnstile-response"]');
            if(t) t.value = '{token}';
        """)

        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let f = document.querySelector('form'); if(f) f.submit(); }
        """)
        time.sleep(6)

        # Kodu doğrudan açık tarayıcı oturumundan fetch ile çek
        endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
        kod_sonucu = driver.execute_async_script("""
            let endpoint = arguments[0];
            let done = arguments[1];
            fetch(endpoint, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json, text/plain, */*'
                },
                body: JSON.stringify({})
            })
            .then(res => res.json())
            .then(data => done(data))
            .catch(err => done({success: false, message: err.toString()}));
        """, endpoint)

        return kod_sonucu
    except Exception as e:
        print(f"❌ Selenium akış hatası: {e}")
        return None
    finally:
        driver.quit()

def main():
    print(f"🚀 İşlem Başladı | Oyun AppID: {APP_ID} | Platform: {PLATFORM.upper()} | Ürün ID: {URUN_ID}")

    headers = dict(COMMON_HEADERS)
    if COOKIE_STRING:
        headers["Cookie"] = COOKIE_STRING

    endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"

    # 1. Mevcut çerez varsa doğrudan doğru Origin ile dene
    if COOKIE_STRING:
        try:
            r = requests.post(f"{BASE_URL}{endpoint}", headers=headers, json={}, timeout=15)
            if r.status_code == 200:
                veri = r.json()
                if veri.get("code"):
                    print(f"🎉 KOD MEVCUT ÇEREZLE ALINDI: {veri.get('code')}")
                    kodu_siteye_gonder(veri)
                    return
        except Exception as e:
            print(f"⚠️ Mevcut çerez denemesi başarısız: {e}")

    # 2. Çerez geçersiz veya yoksa: Selenium ile giriş yap ve kodu oturumdan çek
    veri = giris_ve_kod_al_selenium()
    if veri and veri.get("code"):
        print(f"🎉 KOD SELENIUM İLE ALINDI: {veri.get('code')}")
        kodu_siteye_gonder(veri)
    else:
        mesaj = (veri or {}).get("message", "Bilinmeyen hata")
        print(f"❌ Kod çekme başarısız: {mesaj}")
        exit(1)

if __name__ == "__main__":
    main()
