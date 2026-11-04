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
# ÇEVRESEL DEĞİŞKENLER
# ==========================================
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "")
USERNAME = os.environ.get("PAYLASIMLI_USER", "")
PASSWORD = os.environ.get("PAYLASIMLI_PASS", "")
SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")

APP_ID = os.environ.get("APP_ID", "1174180")
PLATFORM = os.environ.get("PLATFORM", "steam").lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

def send_to_supabase(payload):
    if not SUPABASE_URL or not SUPABASE_KEY: return
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {SUPABASE_KEY}"}
    try:
        requests.post(SUPABASE_URL, json=payload, headers=headers, timeout=15)
        print("📡 Supabase'e gönderildi.")
    except Exception as e:
        print(f"❌ Supabase hatası: {e}")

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
        
        print("🧠 Peak API ile Turnstile çözülüyor...")
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=BASE_URL, sitekey=TURNSTILE_SITEKEY)
            token = res['token']
            print("✅ peak-client ile token alındı.")
            
        print("Form dolduruluyor...")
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
        
        print("Giriş yapılıyor...")
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let f = document.querySelector('form'); if(f) f.submit(); }
        """)
        
        # Giriş işleminin bitmesini bekle (10 saniye)
        print("Girişin tamamlanması bekleniyor...")
        time.sleep(10) 
        
        # Girişin başarılı olup olmadığını kontrol et (URL değişti mi?)
        if "login" in driver.current_url.lower() or len(driver.find_elements(By.CSS_SELECTOR, "input[type='password']")) > 0:
            print("❌ Giriş başarısız! Kullanıcı adı veya şifre hatalı olabilir.")
            return

        print("✅ Giriş başarılı! Kütüphaneye gidiliyor...")
        driver.get(BASE_URL + "/kutuphane")
        time.sleep(3)
        
        print("🔑 Guard kodu talep ediliyor (Selenium içinden)...")
        endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
        
        code_data = driver.execute_script(f"""
            return fetch('{BASE_URL}{endpoint}', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{}})
            }}).then(res => res.json()).catch(err => ({{ error: err.toString() }}));
        """)
        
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
