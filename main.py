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
# BİLGİLER
# ==========================================
KULLANICI_ADI = os.environ.get("PAYLASIMLI_USER") or "pircohsn"
SIFRE = os.environ.get("PAYLASIMLI_PASS") or "526526hsnHSN"
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()

SITE_WEBHOOK_URL = os.environ.get("SITE_WEBHOOK_URL", "https://steam-site-6.lovable.app/api/public/webhook-al").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()

APP_ID = str(os.environ.get("APP_ID", "1174180")).strip()
PLATFORM = os.environ.get("PLATFORM", "steam").strip().lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

def kodu_siteye_gonder(kod_verisi):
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

    # 1. Sitenin webhook'una gönder (Sitede kodun ekranda görünmesini sağlar)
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
    """Turnstile çözümünü önce peak-client SDK, sonra REST API ile dener."""
    if not PEAK_API_KEY:
        print("❌ PEAK_API_KEY GitHub Secret olarak tanımlı değil!")
        return None

    # 1. Öncelik: Resmi peak-client kütüphanesi
    try:
        from peak import Peak
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=f"{BASE_URL}/", sitekey=TURNSTILE_SITEKEY)
            token = res.get("token") if isinstance(res, dict) else getattr(res, "token", None)
            if token:
                print("✅ peak-client SDK ile Turnstile tokenı başarıyla alındı.")
                return token
    except Exception as e:
        print(f"⚠️ peak-client SDK denemesi: {e}")

    # 2. Öncelik: Doğrudan Peak REST API (Peak'in gerçek JSON yanıt yapısı)
    try:
        r = requests.post(
            "https://api.peak.fo/solve",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={"type": "turnstile", "url": f"{BASE_URL}/", "sitekey": TURNSTILE_SITEKEY},
            timeout=45
        )
        j = r.json()
        token = (
            (j.get("data") or {}).get("token")
            or j.get("token")
            or (j.get("solution") or {}).get("token")
        )
        if token:
            print("✅ Peak REST API ile Turnstile tokenı başarıyla alındı.")
            return token
        else:
            print(f"❌ Peak API token döndürmedi. Gelen yanıt: {j}")
    except Exception as e:
        print(f"❌ Peak REST hatası: {e}")

    return None

def main():
    print(f"🚀 İşlem Başladı | Oyun: {APP_ID} | Platform: {PLATFORM.upper()} | Ürün ID: {URUN_ID}")

    token = turnstile_coz()
    if not token:
        print("❌ Turnstile token alınamadığı için işlem durduruldu.")
        exit(1)

    print("🌐 Selenium Chrome başlatılıyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

    driver = webdriver.Chrome(options=opts)
    try:
        print("🌐 Paylaşımlı Hesap ana sayfasına gidiliyor...")
        driver.get(BASE_URL)
        time.sleep(5)

        # 1. Giriş modalını aç
        driver.execute_script("""
            let btn = document.querySelector('[data-auth-open="giris"]') || document.querySelector('button.login');
            if (btn) btn.click();
        """)
        time.sleep(2)

        # 2. Formu doldur
        print("📝 Giriş bilgileri dolduruluyor...")
        driver.execute_script("""
            let u = document.querySelector('#m-login-user') || document.querySelector('input[name="username"]');
            if (u) {
                u.value = arguments[0];
                u.dispatchEvent(new Event('input', { bubbles: true }));
                u.dispatchEvent(new Event('change', { bubbles: true }));
            }
            let p = document.querySelector('#m-login-pass') || document.querySelector('input[name="password"]');
            if (p) {
                p.value = arguments[1];
                p.dispatchEvent(new Event('input', { bubbles: true }));
                p.dispatchEvent(new Event('change', { bubbles: true }));
            }
            let t = document.querySelector('[name="cf-turnstile-response"]');
            if (t) t.value = arguments[2];
        """, KULLANICI_ADI, SIFRE, token)

        # 3. Giriş butonuna tıkla
        print("🔓 Giriş yapılıyor...")
        driver.execute_script("""
            let btn = document.querySelector('.auth-submit') || document.querySelector('button[type="submit"]');
            if (btn) btn.click();
        """)
        time.sleep(8)

        # 4. Kütüphaneye geç
        print("📚 Kütüphane sayfasına gidiliyor...")
        driver.get(f"{BASE_URL}/kutuphane")
        time.sleep(4)

        # 5. Kodu çek
        print(f"🔑 Guard kodu isteniyor ({PLATFORM})...")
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

        print(f"Gelen Yanıt: {kod_sonucu}")

        if kod_sonucu and kod_sonucu.get("code"):
            print(f"🎉 KOD BAŞARIYLA ALINDI: {kod_sonucu.get('code')}")
            kodu_siteye_gonder(kod_sonucu)
        else:
            mesaj = (kod_sonucu or {}).get("message", "Kod alınamadı")
            print(f"❌ Kod çekme başarısız: {mesaj}")
            exit(1)

    except Exception as e:
        print(f"❌ Selenium Hatası: {e}")
        exit(1)
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
