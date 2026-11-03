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

SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://dcmqudwbotykavwfoemj.supabase.co").rstrip("/")
SUPABASE_FUNCTION_URL = f"{SUPABASE_URL}/functions/v1/webhook-al"
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
URUN_ID = "".join(ch for ch in os.environ.get("URUN_ID", "") if ch.isdigit())

BASE_URL = "https://paylasimlihesap.com/api"
LOGIN_URL = "https://paylasimlihesap.com/"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

def siteden_app_id():
    if not URUN_ID:
        raise SystemExit("Ürün ID gelmedi.")
    if not SUPABASE_SERVICE_KEY:
        raise SystemExit("SUPABASE_SERVICE_KEY secret tanımlı değil.")
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/urunler",
        params={"id": f"eq.{URUN_ID}", "select": "id,ad,appid"},
        headers={
            "apikey": SUPABASE_SERVICE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
            "Accept": "application/json",
        },
        timeout=15,
    )
    if r.status_code != 200:
        raise SystemExit(f"Ürün okunamadı: HTTP {r.status_code} - {r.text}")
    satirlar = r.json()
    if not satirlar:
        raise SystemExit(f"Ürün bulunamadı: {URUN_ID}")
    oyun = satirlar[0]
    app_id = "".join(ch for ch in str(oyun.get("appid") or "") if ch.isdigit())
    if not app_id:
        raise SystemExit(f"{oyun.get('ad') or URUN_ID} için sitede App ID yok. Ürünü düzenleyip Oyun AppID alanını kaydet.")
    print(f"Siteden bulundu: {oyun.get('ad')} | App ID {app_id} | Ürün ID {URUN_ID}")
    return app_id

def send_to_supabase(payload):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
    }
    r = requests.post(SUPABASE_FUNCTION_URL, json=payload, headers=headers, timeout=10)
    if r.status_code not in (200, 201):
        raise SystemExit(f"Supabase hatası: HTTP {r.status_code} - {r.text}")
    print("Kod Supabase veritabanına yazıldı.")

def kodu_kaydet(code_data):
    if not code_data or code_data.get("success") is False or not code_data.get("code"):
        raise SystemExit(f"Kod alınamadı. Gelen veri: {code_data}")
    print(f"KOD ALINDI: {code_data.get('code')}")
    send_to_supabase({
        "urun_id": int(URUN_ID),
        "code": code_data.get("code"),
        "remaining_time": code_data.get("remaining"),
        "usage": code_data.get("usage", {}),
    })

def selenium_ile_kod(app_id):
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
            token = client.solve_turnstile(url=LOGIN_URL, sitekey=TURNSTILE_SITEKEY)["token"]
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
        print(f"Kod çekiliyor: App ID {app_id}...")
        return driver.execute_script("""
            const appId = arguments[0];
            return fetch(arguments[1] + '/library/' + appId + '/code', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            }).then(res => res.json());
        """, app_id, BASE_URL)
    finally:
        driver.quit()

def main():
    app_id = siteden_app_id()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING or "",
    }
    print("1. Mevcut çerez ile hesap kontrol ediliyor...")
    try:
        status_code = requests.post(f"{BASE_URL}/library/{app_id}/account", headers=headers, json={}, verify=False).status_code
    except Exception as e:
        print(f"Ağ hatası: {e}")
        status_code = 403

    if status_code in (401, 403):
        print("Çerez ölmüş. Selenium ile giriş deneniyor...")
        kodu_kaydet(selenium_ile_kod(app_id))
        return

    print(f"2. Kod çekiliyor: App ID {app_id}...")
    r_code = requests.post(f"{BASE_URL}/library/{app_id}/code", headers=headers, json={}, verify=False)
    kodu_kaydet(r_code.json() if r_code.status_code == 200 else {"message": r_code.text, "success": False})

if __name__ == "__main__":
    main()
