import os
import time
import json
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# SABİT GÖMÜLÜ BİLGİLER (Senin bilgilerin)
# ==========================================
KULLANICI_ADI = "pircohsn"  # Buraya kendi kullanıcı adını yaz
SIFRE = "526526hsnHSN"      # Buraya kendi şifreni yaz
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "") # Bunu GitHub Secret'tan alıyoruz

APP_ID = os.environ.get("APP_ID", "1174180")
PLATFORM = os.environ.get("PLATFORM", "steam").lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")

def send_to_supabase(payload):
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("⚠️ Supabase URL veya Key eksik.")
        return
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {SUPABASE_KEY}"}
    try:
        r = requests.post(SUPABASE_URL, json=payload, headers=headers, timeout=15)
        print(f"📡 Supabase yanıtı: HTTP {r.status_code}")
    except Exception as e:
        print(f"❌ Supabase hatası: {e}")

def turnstile_coz():
    if not PEAK_API_KEY:
        print("⚠️ PEAK_API_KEY yok.")
        return None
    try:
        # Peak REST API ile çöz
        r = requests.post(
            "https://api.peak.fo/solve",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={"type": "turnstile", "url": f"{BASE_URL}/", "sitekey": TURNSTILE_SITEKEY},
            timeout=45
        )
        data = r.json()
        token = data.get("token") or (data.get("solution") or {}).get("token")
        if token:
            print("✅ Turnstile çözüldü.")
            return token
    except Exception as e:
        print(f"⚠️ Turnstile hatası: {e}")
    return None

def main():
    print(f"🚀 İşlem Başladı | Oyun: {APP_ID} | Platform: {PLATFORM.upper()}")

    print("🌐 Selenium Chrome başlatılıyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    
    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(BASE_URL)
        time.sleep(5)
        
        # 1. Giriş modalını aç
        driver.execute_script("""
            let btn = document.querySelector('[data-auth-open="giris"]') || document.querySelector('a[href*="login"]');
            if (btn) btn.click();
        """)
        time.sleep(2)

        # 2. Turnstile token al
        token = turnstile_coz()
        if not token:
            print("❌ Turnstile token alınamadı.")
            return

        # 3. Formu doldur (Gömülü bilgilerle)
        print("Form dolduruluyor...")
        driver.execute_script("""
            let u = document.querySelector('#m-login-user') || document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if (u) {
                u.value = arguments[0];
                u.dispatchEvent(new Event('input', { bubbles: true }));
                u.dispatchEvent(new Event('change', { bubbles: true }));
            }
            let p = document.querySelector('#m-login-pass') || document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if (p) {
                p.value = arguments[1];
                p.dispatchEvent(new Event('input', { bubbles: true }));
                p.dispatchEvent(new Event('change', { bubbles: true }));
            }
            let t = document.querySelector('[name="cf-turnstile-response"]');
            if (t) t.value = arguments[2];
        """, KULLANICI_ADI, SIFRE, token)

        # 4. Giriş butonuna tıkla
        print("Giriş yapılıyor...")
        driver.execute_script("""
            let btn = document.querySelector('.auth-submit') || document.querySelector('button[type="submit"]');
            if (btn) {
                btn.click();
            } else {
                let form = document.querySelector('form');
                if (form) form.submit();
            }
        """)
        
        # 5. Girişin bitmesini bekle
        print("Girişin tamamlanması bekleniyor (10 saniye)...")
        time.sleep(10)

        # 6. Girişin başarılı olup olmadığını kontrol et
        if driver.find_elements(By.CSS_SELECTOR, "input[type='password']"):
            print("❌ Giriş başarısız! Şifre veya kullanıcı adı hatalı olabilir.")
            return

        print("✅ Giriş başarılı! Kütüphaneye gidiliyor...")
        driver.get(BASE_URL + "/kutuphane")
        time.sleep(3)

        # 7. Kodu çek
        print("🔑 Guard kodu talep ediliyor (Selenium içinden)...")
        endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
        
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
            print(f"❌ Kod alınamadı: {code_data}")
            
    except Exception as e:
        print(f"❌ Hata: {e}")
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
