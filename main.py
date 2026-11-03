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
# ÇEVRESEL DEĞİŞKENLER (GitHub Secrets)
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_AL_SECRET")
PEAK_API_KEY = os.environ.get("PEAK_API_KEY")
USERNAME = os.environ.get("PAYLASIMLI_USER")
PASSWORD = os.environ.get("PAYLASIMLI_PASS")

# Lovable'dan veya GitHub'dan gelen değerler. 
# GitHub'dan değer gelmezse varsayılan olarak RDR2 (1174180) ve Ürün 12 kullanılır.
APP_ID = os.environ.get("APP_ID", "1174180") 
URUN_ID = os.environ.get("URUN_ID", "12")   

BASE_URL = "https://paylasimlihesap.com/api"
LOGIN_URL = "https://paylasimlihesap.com/"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55" 

def send_to_lovable(payload):
    if not WEBHOOK_URL or not WEBHOOK_SECRET:
        print("⚠️ Webhook URL veya Secret eksik!")
        return
    headers = {"Content-Type": "application/json", "x-webhook-secret": WEBHOOK_SECRET}
    try:
        r = requests.post(WEBHOOK_URL, json=payload, headers=headers, timeout=10)
        if r.status_code in [200, 201, 204]:
            print("✅ Lovable'a başarıyla gönderildi.")
        else:
            print(f"❌ Lovable hatası: HTTP {r.status_code} - {r.text}")
    except Exception as e:
        print(f"❌ Webhook hatası: {e}")

def main():
    global COOKIE_STRING
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING if COOKIE_STRING else ""
    }
    
    print(f"İşlem Başlıyor: Oyun ID: {APP_ID} | Ürün ID: {URUN_ID}")
    print("1. Mevcut çerez ile hesap kontrol ediliyor...")
    
    try:
        r_account = requests.post(f"{BASE_URL}/library/{APP_ID}/account", headers=headers, json={}, verify=False)
        status_code = r_account.status_code
    except Exception as e:
        print(f"⚠️ Ağ hatası: {e}")
        status_code = 403

    if status_code in [401, 403]:
        print("⚠️ Çerez ölmüş! Selenium ile Tam Otomatik Mod başlatılıyor...")
        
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
                
            print("Form JavaScript ile dolduruluyor...")
            driver.execute_script("""
                let userInput = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
                if(userInput) {
                    userInput.value = arguments[0];
                    userInput.dispatchEvent(new Event('input', { bubbles: true }));
                }
            """, USERNAME)
            
            driver.execute_script("""
                let passInput = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
                if(passInput) {
                    passInput.value = arguments[0];
                    passInput.dispatchEvent(new Event('input', { bubbles: true }));
                }
            """, PASSWORD)
            
            driver.execute_script(f"""
                let tokenInput = document.querySelector('[name="cf-turnstile-response"]');
                if(tokenInput) tokenInput.value = '{token}';
            """)
            
            driver.execute_script("""
                let btn = document.querySelector('button[type="submit"]');
                if(btn) {
                    btn.click();
                } else {
                    let form = document.querySelector('form');
                    if(form) form.submit();
                }
            """)
            print("✅ Giriş butonuna basıldı.")
            
            time.sleep(8)
            
            print(f"Kod çekiliyor (Selenium içinden): Oyun ID {APP_ID}...")
            code_data = driver.execute_script(f"""
                return fetch('{BASE_URL}/library/{APP_ID}/code', {{
                    method: 'POST',
                    headers: {{
                        'Content-Type': 'application/json'
                    }},
                    body: JSON.stringify({{}})
                }}).then(res => res.json());
            """)
            
            if code_data and code_data.get("code"):
                print(f"🎉 KOD ALINDI: {code_data.get('code')}")
                payload = {
                    "urun_id": int(URUN_ID),
                    "code": code_data.get("code"),
                    "remaining_time": code_data.get("remaining"),
                    "usage": code_data.get("usage", {})
                }
                send_to_lovable(payload)
            else:
                print(f"❌ Kod alınamadı veya veri boş döndü. Gelen veri: {code_data}")
                send_to_lovable({"urun_id": int(URUN_ID), "error": "Kod verisi boş."})
                
        except Exception as e:
            print(f"❌ Selenium Hatası: {e}")
            driver.save_screenshot("hata_ekrani.png")
            send_to_lovable({"urun_id": int(URUN_ID), "error": f"Selenium hatası: {str(e)}"})
        finally:
            driver.quit()
            return
            
    print(f"2. Kodu çekme aşamasına geçiliyor (Normal requests): Oyun ID {APP_ID}...")
    r_code = requests.post(f"{BASE_URL}/library/{APP_ID}/code", headers=headers, json={}, verify=False)
    
    if r_code.status_code == 200:
        code_data = r_code.json()
        print(f"🎉 KOD ALINDI: {code_data.get('code')}")
        payload = {
            "urun_id": int(URUN_ID),
            "code": code_data.get("code"),
            "remaining_time": code_data.get("remaining"),
            "usage": code_data.get("usage", {})
        }
        send_to_lovable(payload)
    else:
        print(f"❌ Kod alınamadı: {r_code.status_code}")
        send_to_lovable({"urun_id": int(URUN_ID), "error": "Kod alınamadı."})

if __name__ == "__main__":
    main()
