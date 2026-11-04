import os
import sys
import time
import json
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# AYARLAR VE ÇEVRESEL DEĞİŞKENLER
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE", "").strip()
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()
USERNAME = os.environ.get("PAYLASIMLI_USER", "").strip()
PASSWORD = os.environ.get("PAYLASIMLI_PASS", "").strip()

SITE_WEBHOOK_URL = os.environ.get("SITE_WEBHOOK_URL", "https://steam-site-6.lovable.app/api/public/webhook-al").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()

APP_ID = os.environ.get("APP_ID", "1174180").strip()
PLATFORM = os.environ.get("PLATFORM", "steam").strip().lower()

try:
    URUN_ID = int(os.environ.get("URUN_ID", "12"))
except ValueError:
    URUN_ID = 12

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

# ==========================================
# 1. TURNSTILE ÇÖZÜCÜ (Peak API)
# ==========================================
def solve_turnstile() -> str:
    if not PEAK_API_KEY:
        print("⚠️ PEAK_API_KEY secret değeri eksik!")
        return ""
    
    print("🧠 Peak API ile Turnstile çözülüyor...")
    # 1. Doğrudan Peak REST API dene (en hızlı ve garantili)
    try:
        resp = requests.post(
            "https://api.peak.fo/solve",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={
                "task_type": "turnstiletask",
                "sitekey": TURNSTILE_SITEKEY,
                "url": f"{BASE_URL}/"
            },
            timeout=30
        )
        if resp.ok:
            data = resp.json()
            token = data.get("data", {}).get("token") or data.get("token")
            if token:
                print("✅ Peak API Turnstile token alındı.")
                return token
            print(f"⚠️ Peak API yanıtında token yok: {data}")
    except Exception as e:
        print(f"⚠️ Peak REST çağrısı hatası: {e}")

    # 2. peak-client kütüphanesi ile dene (yedek)
    try:
        from peak import Peak
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=f"{BASE_URL}/", sitekey=TURNSTILE_SITEKEY)
            token = res.get("token") or res.get("data", {}).get("token")
            if token:
                print("✅ peak-client ile token alındı.")
                return token
    except Exception as e:
        print(f"⚠️ peak-client çağrısı hatası: {e}")

    return ""

# ==========================================
# 2. OTOMATİK ÇEREZ YENİLEME
# ==========================================
def refresh_cookie() -> str:
    print("🔄 Çerez yenileme süreci başlatılıyor...")
    token = solve_turnstile()
    
    # 1. Aşama: Doğrudan HTTP API ile giriş (2-3 saniye)
    if token and USERNAME and PASSWORD:
        try:
            print("⚡ Hızlı API girişi deneniyor (/api/auth/login)...")
            s = requests.Session()
            s.headers.update({
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Referer": f"{BASE_URL}/"
            })
            r = s.post(
                f"{BASE_URL}/api/auth/login",
                json={
                    "username": USERNAME,
                    "password": PASSWORD,
                    "remember": True,
                    "turnstile": token
                },
                timeout=15
            )
            if r.status_code == 200:
                res_data = r.json()
                if res_data.get("success", False) or s.cookies:
                    new_cookies = "; ".join([f"{k}={v}" for k, v in s.cookies.get_dict().items()])
                    if new_cookies:
                        print("🎉 Hızlı API girişi başarılı, yeni çerez alındı!")
                        return new_cookies
            print(f"⚠️ Hızlı API girişi olmadı: {r.status_code} - {r.text[:120]}")
        except Exception as e:
            print(f"⚠️ Hızlı giriş hatası: {e}")

    # 2. Aşama: Selenium ile tarayıcı üzerinden giriş (Yedek)
    print("🌐 Selenium Chrome ile giriş deneniyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36")

    driver = None
    try:
        driver = webdriver.Chrome(options=opts)
        driver.get(BASE_URL)
        time.sleep(5)

        # Formu doldur
        driver.execute_script("""
            let u = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(u) { u.value = arguments[0]; u.dispatchEvent(new Event('input', { bubbles: true })); }
            let p = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(p) { p.value = arguments[1]; p.dispatchEvent(new Event('input', { bubbles: true })); }
        """, USERNAME, PASSWORD)

        # Turnstile token'ını yerleştir
        if not token:
            token = solve_turnstile()
        if token:
            driver.execute_script(f"""
                let t = document.querySelector('[name="cf-turnstile-response"]');
                if(t) t.value = '{token}';
            """)

        # Giriş butonuna tıkla
        driver.execute_script("""
            let btn = document.querySelector('.auth-submit') || document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let f = document.querySelector('form'); if(f) f.submit(); }
        """)
        time.sleep(8)

        cookies = driver.get_cookies()
        new_cookie = "; ".join([f"{c['name']}={c['value']}" for c in cookies if c.get('name')])
        if new_cookie:
            print("🎉 Selenium ile yeni çerez başarıyla alındı!")
            return new_cookie
    except Exception as e:
        print(f"❌ Selenium giriş hatası: {e}")
    finally:
        if driver:
            driver.quit()

    return ""

# ==========================================
# 3. KODU SİTEYE GÖNDERME
# ==========================================
def send_code_to_site(code_data: dict):
    payload = {
        "urun_id": URUN_ID,
        "code": code_data.get("code"),
        "platform": PLATFORM,
        "remaining_time": int(code_data.get("remaining") or code_data.get("remaining_time") or 30),
        "usage": code_data.get("usage")
    }

    # 1. Canlı site webhook'una gönder
    if SITE_WEBHOOK_URL:
        headers = {"Content-Type": "application/json"}
        if WEBHOOK_SECRET:
            headers["x-webhook-secret"] = WEBHOOK_SECRET
        try:
            r = requests.post(SITE_WEBHOOK_URL, json=payload, headers=headers, timeout=15)
            print(f"📡 Siteye gönderildi ({SITE_WEBHOOK_URL}): HTTP {r.status_code}")
        except Exception as e:
            print(f"❌ Site webhook hatası: {e}")

    # 2. Varsa Supabase Edge Function'a da gönder
    if SUPABASE_URL and SUPABASE_KEY:
        try:
            sb_headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {SUPABASE_KEY}"
            }
            r_sb = requests.post(SUPABASE_URL, json=payload, headers=sb_headers, timeout=15)
            print(f"📡 Supabase yanıtı: HTTP {r_sb.status_code}")
        except Exception as e:
            print(f"⚠️ Supabase iletim hatası: {e}")

# ==========================================
# 4. ANA ÇALIŞTIRMA AKIŞI
# ==========================================
def fetch_guard_code(cookie: str):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Cookie": cookie
    }
    endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
    return requests.post(f"{BASE_URL}{endpoint}", headers=headers, json={}, timeout=15)

def main():
    global COOKIE_STRING
    print(f"🚀 İşlem Başladı | Oyun AppID: {APP_ID} | Platform: {PLATFORM.upper()} | Ürün ID: {URUN_ID}")

    cookie_valid = False
    
    # 1. Mevcut çerez varsa kontrol et
    if COOKIE_STRING:
        try:
            r_check = requests.post(f"{BASE_URL}/api/library/{APP_ID}/account", headers={
                "User-Agent": "Mozilla/5.0",
                "Cookie": COOKIE_STRING
            }, json={}, timeout=15)
            if r_check.status_code in [200, 404]:
                cookie_valid = True
            elif r_check.status_code in [401, 403]:
                print("⚠️ Mevcut çerez ölmüş (HTTP 401/403)!")
        except Exception as e:
            print(f"⚠️ Çerez kontrol hatası: {e}")

    # 2. Çerez geçersiz veya yoksa yenile
    if not cookie_valid:
        new_c = refresh_cookie()
        if new_c:
            COOKIE_STRING = new_c
        else:
            print("❌ Yeni çerez üretilemedi, işlem durduruluyor.")
            sys.exit(1)

    # 3. Kodu çek
    print(f"🔑 Guard kodu talep ediliyor ({PLATFORM})...")
    r_code = fetch_guard_code(COOKIE_STRING)
    
    # Kod isteğinde de çerez hatası gelirse bir kez daha yenileyip dene
    if r_code.status_code in [401, 403]:
        print("⚠️ Kod isteğinde çerez reddedildi, yeniden alınıyor...")
        COOKIE_STRING = refresh_cookie()
        if COOKIE_STRING:
            r_code = fetch_guard_code(COOKIE_STRING)

    if r_code.status_code == 200:
        try:
            data = r_code.json()
        except Exception:
            data = {"code": r_code.text.strip()}

        code = data.get("code")
        if code:
            print(f"🎉 GUARD KODU ALINDI: {code}")
            send_code_to_site(data)
            sys.exit(0)
        else:
            print(f"❌ Kod alanı boş döndü: {data.get('message', r_code.text)}")
            sys.exit(1)
    else:
        print(f"❌ Kod çekme başarısız: HTTP {r_code.status_code} - {r_code.text[:150]}")
        sys.exit(1)

if __name__ == "__main__":
    main()
