import os
import requests
import urllib3
import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from peak import Peak

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE")
PEAK_API_KEY = os.environ.get("PEAK_API_KEY")
USERNAME = os.environ.get("PAYLASIMLI_USER")
PASSWORD = os.environ.get("PAYLASIMLI_PASS")

SUPABASE_FUNCTION_URL = "https://dcmqudwbotykavwfoemj.supabase.co/functions/v1/webhook-al"
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")

APP_ID = "".join(ch for ch in os.environ.get("APP_ID", "") if ch.isdigit())
URUN_ID = "".join(ch for ch in os.environ.get("URUN_ID", "") if ch.isdigit())

BASE_URL = "https://paylasimlihesap.com/api"
LOGIN_URL = "https://paylasimlihesap.com/"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

def send_to_supabase(payload):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
    }
    r = requests.post(SUPABASE_FUNCTION_URL, json=payload, headers=headers, timeout=10)
    if r.status_code in (200, 201):
        print("Kod Supabase veritabanına yazıldı.")
    else:
        raise SystemExit(f"Supabase hatası: HTTP {r.status_code} - {r.text}")

def kodu_kaydet(code_data):
    if not code_data or not code_data.get("success", True) or not code_data.get("code"):
        raise SystemExit(f"Kod alınamadı. Gelen veri: {code_data}")
    print(f"KOD ALINDI: {code_data.get('code')}")
    send_to_supabase({
        "urun_id": int(URUN_ID),
        "code": code_data.get("code"),
        "remaining_time": code_data.get("remaining"),
        "usage": code_data.get("usage", {}),
    })

def selenium_ile_kod():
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
            token = res["token"]
            print("Peak API Token Alındı.")
        driver.execute_script("""
            let userInput = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if (userInput) {
                userInput.value = arguments[0];
                userInput.dispatchEvent(new Event('input', { bubbles: true }));
            }
        """, USERNAME)
        driver.execute_script("""
            let passInput = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if (passInput) {
                passInput.value = arguments[0];
                passInput.dispatchEvent(new Event('input', { bubbles: true }));
            }
        """, PASSWORD)
        driver.execute_script("""
            let tokenInput = document.querySelector('[name="cf-turnstile-response"]');
            if (tokenInput) tokenInput.value = arguments[0];
        """, token)
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if (btn) btn.click();
            else {
                let form = document.querySelector('form');
                if (form) form.submit();
            }
        """)
        print("Giriş butonuna basıldı.")
        time.sleep(8)
        print(f"Kod çekiliyor (Selenium içinden): Oyun ID {APP_ID}...")
        return driver.execute_script("""
            const appId = arguments[0];
            return fetch(arguments[1] + '/library/' + appId + '/code', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            }).then(res => res.json());
        """, APP_ID, BASE_URL)
    finally:
        driver.quit()

def main():
    if not APP_ID or not URUN_ID:
        raise SystemExit("APP_ID ve URUN_ID gerekli. Site oyunun App ID'sini workflow girdisi olarak göndermeli.")

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING or "",
    }
    print(f"İşlem Başlıyor: Oyun ID: {APP_ID} | Ürün ID: {URUN_ID}")
    print("1. Mevcut çerez ile hesap kontrol ediliyor...")
    try:
        r_account = requests.post(f"{BASE_URL}/library/{APP_ID}/account", headers=headers, json={}, verify=False)
        status_code = r_account.status_code
    except Exception as e:
        print(f"Ağ hatası: {e}")
        status_code = 403

    if status_code in (401, 403):
        print("Çerez ölmüş. Selenium ile giriş deneniyor...")
        kodu_kaydet(selenium_ile_kod())
        return

    print(f"2. Kodu çekme aşamasına geçiliyor: Oyun ID {APP_ID}...")
    r_code = requests.post(f"{BASE_URL}/library/{APP_ID}/code", headers=headers, json={}, verify=False)
    kodu_kaydet(r_code.json() if r_code.status_code == 200 else {"message": r_code.text, "success": False})

if __name__ == "__main__":
    main()
