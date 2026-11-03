import os
import requests
import json
import urllib3
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from peak import Peak

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# ÇEVRESEL DEĞİŞKENLER
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE")
PEAK_API_KEY = os.environ.get("PEAK_API_KEY")
USERNAME = os.environ.get("PAYLASIMLI_USER")
PASSWORD = os.environ.get("PAYLASIMLI_PASS")

SUPABASE_FUNCTION_URL = os.environ.get("SUPABASE_FUNCTION_URL")
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")

APP_ID = os.environ.get("APP_ID") # Oyunun gerçek Steam ID'si (örnek: 1174180)
PLATFORM = os.environ.get("PLATFORM", "steam").lower() # "steam" veya "rockstar"

BASE_URL = "https://paylasimlihesap.com/api"
LOGIN_URL = "https://paylasimlihesap.com/"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55" 

def send_to_supabase(payload):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}"
    }
    try:
        r = requests.post(SUPABASE_FUNCTION_URL, json=payload, headers=headers, timeout=10)
        print(f"Supabase yanıtı: {r.status_code}")
    except Exception as e:
        print(f"Supabase bağlantı hatası: {e}")

def get_code_with_selenium():
    """Çerez öldüğünde Selenium ile giriş yapıp kodu çeker."""
    print("⚠️ Selenium ile Tam Otomatik Mod başlatılıyor...")
    
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    
    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(LOGIN_URL)
        time.sleep(6) 
        
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=LOGIN_URL, sitekey=TURNSTILE_SITEKEY)
            token = res['token']
            print("✅ Peak API Token Alındı.")
            
        # Formu doldur
        driver.execute_script("""
            let userInput = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(userInput) { userInput.value = arguments[0]; userInput.dispatchEvent(new Event('input', { bubbles: true })); }
        """, USERNAME)
        driver.execute_script("""
            let passInput = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(passInput) { passInput.value = arguments[0]; passInput.dispatchEvent(new Event('input', { bubbles: true })); }
        """, PASSWORD)
        driver.execute_script(f"""
            let tokenInput = document.querySelector('[name="cf-turnstile-response"]');
            if(tokenInput) tokenInput.value = '{token}';
        """)
        
        # Giriş yap
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let form = document.querySelector('form'); if(form) form.submit(); }
        """)
        time.sleep(8)
        
        # Platforma göre doğru endpoint'e istek at
        if PLATFORM == "steam":
            print(f"Kod çekiliyor (Selenium): Oyun ID {APP_ID} (Steam)")
            code_data = driver.execute_script(f"""
                return fetch('{BASE_URL}/library/{APP_ID}/code', {{
                    method: 'POST',
                    headers: {{ 'Content-Type': 'application/json' }},
                    body: JSON.stringify({{}})
                }}).then(res => res.json());
            """)
        elif PLATFORM == "rockstar":
            print(f"Kod çekiliyor (Selenium): Oyun ID {APP_ID} (Rockstar)")
            # Buraya Rockstar'ın gerçek endpoint'ini yazmalısın (Örn: /library/{APP_ID}/rockstar-code)
            code_data = {"error": "Rockstar API endpoint'i henüz kodda tanımlı değil."}
        else:
            code_data = {"error": f"{PLATFORM} için API endpoint'i tanımlı değil."}

        return code_data
    except Exception as e:
        print(f"Selenium Hatası: {e}")
        return None
    finally:
        driver.quit()

def main():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING if COOKIE_STRING else ""
    }
    
    print(f"İşlem Başlıyor | Oyun ID: {APP_ID} | Platform: {PLATFORM.upper()}")
    
    # 1. Çerez ile dene (Sadece Steam için)
    if PLATFORM == "steam":
        try:
            r_account = requests.post(f"{BASE_URL}/library/{APP_ID}/account", headers=headers, json={}, verify=False)
            if r_account.status_code == 200:
                print("✅ Çerez canlı, kodu çekiyor...")
                r_code = requests.post(f"{BASE_URL}/library/{APP_ID}/code", headers=headers, json={}, verify=False)
                if r_code.status_code == 200:
                    code_data = r_code.json()
                    if code_data.get("code"):
                        print(f"🎉 KOD ALINDI: {code_data.get('code')}")
                        send_to_supabase({
                            "urun_id": int(APP_ID),
                            "code": code_data.get("code"),
                            "remaining_time": code_data.get("remaining"),
                            "platform": PLATFORM
                        })
                        return
        except Exception:
            pass # Hata olursa Selenium'a geç
        
    # 2. Çerez öldüyse veya platform Steam değilse Selenium'a geç
    code_data = get_code_with_selenium()
    
    if code_data and code_data.get("code"):
        print(f"🎉 KOD ALINDI: {code_data.get('code')}")
        send_to_supabase({
            "urun_id": int(APP_ID),
            "code": code_data.get("code"),
            "remaining_time": code_data.get("remaining"),
            "platform": PLATFORM
        })
    else:
        hata = code_data.get("error") if code_data else "Bilinmeyen hata"
        print(f"❌ Kod alınamadı: {hata}")

if __name__ == "__main__":
    main()
