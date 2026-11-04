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
# SABİT BİLGİLER (Senin bilgilerin)
# ==========================================
KULLANICI_ADI = "pircohsn"
SIFRE = "526526hsnHSN"
APP_ID = os.environ.get("APP_ID", "1174180")
PLATFORM = os.environ.get("PLATFORM", "steam").lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "")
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

def get_peak_token():
    """Peak API ile Turnstile token'ı alır."""
    if not PEAK_API_KEY:
        print("⚠️ PEAK_API_KEY yok.")
        return None
    try:
        print("🧠 Peak API ile Turnstile çözülüyor...")
        with Peak(api_key=PEAK_API_KEY) as client:
            # Peak API'nin doğru kullanımı
            res = client.solve_turnstile(url=f"{BASE_URL}/", sitekey=TURNSTILE_SITEKEY)
            token = res.get("token")
            if token:
                print("✅ Peak API Token Alındı.")
                return token
    except Exception as e:
        print(f"⚠️ Peak API Hatası: {e}")
    return None

def main():
    print(f"🚀 İşlem Başladı | Oyun: {APP_ID} | Platform: {PLATFORM.upper()}")
    
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    
    driver = webdriver.Chrome(options=opts)
    try:
        print("🌐 Selenium Chrome başlatılıyor...")
        driver.get(BASE_URL)
        time.sleep(5)

        # Peak API'den token al
        token = get_peak_token()
        
        print("Form dolduruluyor...")
        # Formu doldur (Sabit gömülü bilgiler)
        driver.execute_script("""
            let u = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if (u) {
                u.value = arguments[0];
                u.dispatchEvent(new Event('input', { bubbles: true }));
            }
            let p = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if (p) {
                p.value = arguments[1];
                p.dispatchEvent(new Event('input', { bubbles: true }));
            }
        """, KULLANICI_ADI, SIFRE)

        # Turnstile token'ını forma yaz
        if token:
            driver.execute_script(f"""
                let t = document.querySelector('[name="cf-turnstile-response"]');
                if (t) t.value = '{token}';
            """)

        print("Giriş butonuna basılıyor...")
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if (btn) {
                btn.click();
            } else {
                let form = document.querySelector('form');
                if (form) form.submit();
            }
        """)
        
        # Girişin tamamlanması için bekle
        print("Girişin tamamlanması bekleniyor (10 saniye)...")
        time.sleep(10)

        # Girişin başarılı olup olmadığını kontrol et
        if driver.find_elements(By.CSS_SELECTOR, "input[type='password']"):
            print("❌ Giriş başarısız! Site bot olarak algıladı veya bilgiler hatalı.")
            driver.quit()
            return

        print("✅ Giriş başarılı! Kodu çekiyor...")
        
        # Kodu çek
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
        print(f"❌ Selenium Hatası: {e}")
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
