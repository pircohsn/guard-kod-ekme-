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
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE", "")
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
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("⚠️ Supabase URL veya Key eksik.")
        return
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {SUPABASE_KEY}"}
    try:
        r = requests.post(SUPABASE_URL, json=payload, headers=headers, timeout=15)
        print(f"📡 Supabase yanıtı: HTTP {r.status_code}")
    except Exception as e:
        print(f"❌ Supabase hatası: {e}")

def get_new_cookie_with_selenium():
    print("🔄 Çerez ölmüş! Otomatik yenileme (Selenium + Peak) başlıyor...")
    
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    
    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(BASE_URL)
        time.sleep(6)
        
        # Peak API ile Turnstile çözümü
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=BASE_URL, sitekey=TURNSTILE_SITEKEY)
            token = res['token']
            print("✅ Peak API Token Alındı.")
            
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
        
        # Giriş yap
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let f = document.querySelector('form'); if(f) f.submit(); }
        """)
        time.sleep(8)
        
        # Yeni çerezleri al
        cookies = driver.get_cookies()
        new_cookie = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
        return new_cookie
    except Exception as e:
        print(f"❌ Selenium giriş hatası: {e}")
        return None
    finally:
        driver.quit()

def main():
    global COOKIE_STRING
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING
    }
    
    print(f"🚀 İşlem Başladı | Oyun: {APP_ID} | Platform: {PLATFORM.upper()}")
    
    # 1. Mevcut çerezle dene
    try:
        r_acc = requests.post(f"{BASE_URL}/api/library/{APP_ID}/account", headers=headers, json={}, timeout=15)
        if r_acc.status_code in [401, 403]:
            print("⚠️ Çerez ölmüş!")
            COOKIE_STRING = get_new_cookie_with_selenium()
            if not COOKIE_STRING:
                print("❌ Yeni çerez alınamadı.")
                return
            headers["Cookie"] = COOKIE_STRING
            print("✅ Yeni çerez alındı, koda geçiliyor...")
    except Exception as e:
        print(f"⚠️ Çerez kontrol hatası: {e}")
        
    # 2. Kodu çek (Selenium'dan aldıysak veya mevcut çerezle)
    endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
    r_code = requests.post(f"{BASE_URL}{endpoint}", headers=headers, json={}, timeout=15)
    
    if r_code.status_code == 200:
        data = r_code.json()
        if data.get("code"):
            print(f"🎉 KOD ALINDI: {data.get('code')}")
            send_to_supabase({
                "urun_id": URUN_ID,
                "code": data.get("code"),
                "platform": PLATFORM,
                "remaining_time": data.get("remaining") or 30,
                "usage": data.get("usage")
            })
        else:
            print(f"❌ Kod alınamadı: {data.get('message')}")
    else:
        print(f"❌ Kod hatası: {r_code.status_code} - {r_code.text[:100]}")

if __name__ == "__main__":
    main()
