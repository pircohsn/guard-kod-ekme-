import os
import time
import json
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from peak import Peak

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# SABİT BİLGİLER (Giriş Bilgileri)
# ==========================================
KULLANICI_ADI = os.environ.get("PAYLASIMLI_USER") or "pircohsn"
SIFRE = os.environ.get("PAYLASIMLI_PASS") or "526526hsnHSN"
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()

# ==========================================
# SUPABASE BAĞLANTISI (Veritabanı ve Hata Bildirimi)
# ==========================================
SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()

# ==========================================
# GITHUB'DAN GELEN DİNAMİK DEĞERLER
# ==========================================
APP_ID = os.environ.get("APP_ID", "1174180")
PLATFORM = os.environ.get("PLATFORM", "steam").lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

def send_to_supabase(payload):
    """Kodu veya hatayı Supabase'e gönderir."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("⚠️ Supabase URL veya Key eksik.")
        return
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {SUPABASE_KEY}"}
    try:
        r = requests.post(SUPABASE_URL, json=payload, headers=headers, timeout=15)
        print(f"📡 Supabase yanıtı: HTTP {r.status_code}")
    except Exception as e:
        print(f"❌ Supabase hatası: {e}")

def get_peak_token():
    """Peak API ile Turnstile token'ı alır."""
    if not PEAK_API_KEY:
        return None
    try:
        print("🧠 Peak API ile Turnstile çözülüyor...")
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=f"{BASE_URL}/", sitekey=TURNSTILE_SITEKEY)
            token = res.get("token") if isinstance(res, dict) else getattr(res, "token", None)
            if token:
                print("✅ Peak API Token Alındı.")
                return token
    except Exception as e:
        print(f"⚠️ Peak API Hatası: {e}")
    return None

def main():
    print(f"🚀 İşlem Başladı | Oyun: {APP_ID} | Platform: {PLATFORM.upper()}")

    # 1. Token Al
    token = get_peak_token()
    if not token:
        hata = "Turnstile token alınamadı."
        print(f"❌ {hata}")
        send_to_supabase({"urun_id": URUN_ID, "error": hata})
        exit(1)

    # 2. Selenium Başlat
    print("🌐 Selenium Chrome başlatılıyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")

    driver = webdriver.Chrome(options=opts)
    try:
        print("🌐 Siteye gidiliyor...")
        driver.get(BASE_URL)
        time.sleep(5)

        print("🔓 Sayfa içi API ile giriş yapılıyor...")
        login_data = driver.execute_async_script("""
            let user = arguments[0];
            let pass = arguments[1];
            let token = arguments[2];
            let done = arguments[3];

            fetch('/api/auth/login', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                },
                body: JSON.stringify({
                    username: user,
                    password: pass,
                    remember: true,
                    turnstile: token
                })
            })
            .then(res => res.json())
            .then(data => done(data))
            .catch(err => done({success: false, message: err.toString()}));
        """, KULLANICI_ADI, SIFRE, token)

        print(f"Giriş Yanıtı: {login_data}")

        if not login_data or not login_data.get("success"):
            hata = login_data.get("message", "Giriş başarısız.")
            print(f"❌ {hata}")
            send_to_supabase({"urun_id": URUN_ID, "error": hata})
            exit(1)

        print("✅ Giriş başarılı! Kodu çekiyor...")
        time.sleep(2)

        # 3. Platforma Göre Endpoint Seç ve İstek At
        if PLATFORM == "steam":
            endpoint = f"/api/library/{APP_ID}/code"
        elif PLATFORM == "rockstar":
            endpoint = f"/api/library/{APP_ID}/rockstar-code"
        elif PLATFORM == "ea":
            endpoint = f"/api/library/{APP_ID}/ea-code"
        elif PLATFORM == "epic":
            endpoint = f"/api/library/{APP_ID}/epic-code"
        elif PLATFORM == "ubisoft":
            endpoint = f"/api/library/{APP_ID}/ubisoft-code"
        elif PLATFORM == "microsoft":
            endpoint = f"/api/library/{APP_ID}/microsoft-code"
        else:
            endpoint = f"/api/library/{APP_ID}/code"

        code_data = driver.execute_async_script("""
            let endpoint = arguments[0];
            let done = arguments[1];
            fetch(endpoint, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            })
            .then(res => res.json())
            .then(data => done(data))
            .catch(err => done({success: false, message: err.toString()}));
        """, endpoint)

        print(f"Kod Yanıtı: {code_data}")

        # 4. Sonuç Kontrolü ve Siteye İletim
        if code_data and code_data.get("code"):
            print(f"🎉 KOD ALINDI: {code_data.get('code')}")
            send_to_supabase({
                "urun_id": URUN_ID,
                "code": code_data.get("code"),
                "platform": PLATFORM,
                "remaining_time": int(code_data.get("remaining_time") or 30),
                "usage": code_data.get("usage")
            })
        else:
            hata = code_data.get("message", "Kod alınamadı.")
            print(f"❌ {hata}")
            # HATA BİLDİRİMİ (Lovable'ın istediği kısım)
            send_to_supabase({"urun_id": URUN_ID, "error": hata})
            exit(1)

    except Exception as e:
        hata = f"Selenium Hatası: {str(e)}"
        print(f"❌ {hata}")
        send_to_supabase({"urun_id": URUN_ID, "error": hata})
        exit(1)
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
