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

APP_ID = "12210"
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

# ==========================================
# PLAN A: Selenium'suz (Sadece Requests + Peak)
# ==========================================
def plan_a_get_cookie():
    print("🔄 PLAN A: Selenium'suz çerez alınıyor...")
    try:
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=LOGIN_URL, sitekey=TURNSTILE_SITEKEY)
            token = res['token']
            
        login_data = {"username": USERNAME, "password": PASSWORD, "remember": True, "turnstile": token}
        r = requests.post(f"{BASE_URL}/auth/login", json=login_data, verify=False)
        
        if r.status_code == 200:
            print("✅ PLAN A BAŞARILI!")
            return "; ".join([f"{k}={v}" for k, v in r.cookies.get_dict().items()])
        else:
            print(f"❌ PLAN A Başarısız. Kod: {r.status_code} - {r.text[:100]}")
            return None
    except Exception as e:
        print(f"❌ PLAN A Hatası: {e}")
        return None

# ==========================================
# PLAN B: Selenium ile (Garantili Yol)
# ==========================================
def plan_b_get_cookie():
    print("🔄 PLAN B: Selenium ile çerez alınıyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    
    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(LOGIN_URL)
        time.sleep(5) # Sitenin ve Cloudflare'in yüklenmesi için daha uzun bekle
        
        # Peak API'den token al
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=LOGIN_URL, sitekey=TURNSTILE_SITEKEY)
            token = res['token']
            print("✅ Peak API Token Alındı.")
            
        # Token'ı gizli input'a enjekte et
        driver.execute_script(f"""
            let input = document.querySelector('[name="cf-turnstile-response"]');
            if(input) {{ input.value = '{token}'; }}
        """)
        
        print("Form doldurulmaya çalışılıyor...")
        try:
            # Form elemanlarını bul (Name ile)
            username_input = driver.find_element(By.NAME, "username")
            password_input = driver.find_element(By.NAME, "password")
        except:
            try:
                # Bulunamazsa Type ile dene
                username_input = driver.find_element(By.CSS_SELECTOR, "input[type='text']")
                password_input = driver.find_element(By.CSS_SELECTOR, "input[type='password']")
            except:
                print("❌ Form elemanları (input) sayfada bulunamadı.")
                driver.save_screenshot("hata_form.png")
                return None
            
        # Elementlerin görünür ve tıklanabilir olduğundan emin olmak için JS ile odaklan
        driver.execute_script("arguments[0].scrollIntoView(true);", username_input)
        time.sleep(1)
        
        username_input.send_keys(USERNAME)
        password_input.send_keys(PASSWORD)
        
        # Giriş butonuna bas (Farklı seçiciler)
        try:
            submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
        except:
            submit_btn = driver.find_element(By.XPATH, "//button[contains(text(), 'Giriş')]")
            
        driver.execute_script("arguments[0].click();", submit_btn)
        
        time.sleep(6) # Giriş işleminin ve yönlendirmenin bitmesini bekle
        
        cookies = driver.get_cookies()
        if not cookies:
            print("⚠️ Çerez alınamadı, giriş başarısız olmuş olabilir.")
            driver.save_screenshot("hata_giris.png")
            return None
            
        print("✅ PLAN B BAŞARILI!")
        return "; ".join([f"{c['name']}={c['value']}" for c in cookies])
    except Exception as e:
        print(f"❌ PLAN B Hatası: {e}")
        # Hata anında ekran görüntüsü al (Hata ayıklama için)
        driver.save_screenshot("hata_ekrani.png")
        print("📸 Hata anı 'hata_ekrani.png' olarak kaydedildi.")
        return None
    finally:
        driver.quit()

# ==========================================
# ANA ÇALIŞMA MANTIĞI
# ==========================================
def main():
    global COOKIE_STRING
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING if COOKIE_STRING else ""
    }
    
    print("1. Mevcut çerez ile hesap kontrol ediliyor...")
    r_account = requests.post(f"{BASE_URL}/library/{APP_ID}/account", headers=headers, json={}, verify=False)
    
    if r_account.status_code in [401, 403]:
        print("⚠️ Çerez ölmüş! Otomatik yenileme başlıyor...")
        
        new_cookie = plan_a_get_cookie()
        
        if not new_cookie:
            new_cookie = plan_b_get_cookie()
            
        if new_cookie:
            COOKIE_STRING = new_cookie
            headers["Cookie"] = COOKIE_STRING
            print("✅ Yeni çerez alındı, sisteme devam ediliyor.")
        else:
            print("❌ Her iki plan da başarısız oldu.")
            send_to_lovable({"urun_id": int(URUN_ID), "error": "Otomatik çerez alınamadı."})
            return

    print("2. Kodu çekme aşamasına geçiliyor...")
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
