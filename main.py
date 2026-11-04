import os
import time
import json
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

try:
    from peak import Peak
except ImportError:
    Peak = None

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# ÇEVRESEL DEĞİŞKENLER (GitHub Secrets & Inputs)
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE", "").strip()
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()
USERNAME = os.environ.get("PAYLASIMLI_USER", "").strip()
PASSWORD = os.environ.get("PAYLASIMLI_PASS", "").strip()

SUPABASE_FUNCTION_URL = os.environ.get("SUPABASE_FUNCTION_URL", "").strip()
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()

APP_ID = os.environ.get("APP_ID", "").strip()
PLATFORM = os.environ.get("PLATFORM", "steam").strip().lower()

BASE_URL = "https://paylasimlihesap.com/api"
LOGIN_URL = "https://paylasimlihesap.com/"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

def send_to_supabase(payload):
    """Bulunan Guard kodunu Supabase webhook endpoint'ine post eder."""
    if not SUPABASE_FUNCTION_URL or not SUPABASE_SERVICE_KEY:
        print("⚠️ Supabase URL veya Service Key tanımlı değil, bildirim atlanıyor.")
        return False
        
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}"
    }
    try:
        r = requests.post(SUPABASE_FUNCTION_URL, json=payload, headers=headers, timeout=15)
        print(f"📡 Supabase yanıtı: HTTP {r.status_code} - {r.text[:120]}")
        return r.status_code in [200, 201]
    except Exception as e:
        print(f"❌ Supabase bağlantı hatası: {e}")
        return False

def solve_turnstile():
    """Peak API ile Cloudflare Turnstile tokenini çözer."""
    if not PEAK_API_KEY:
        print("⚠️ PEAK_API_KEY eksik, Turnstile çözülemiyor.")
        return None
    if Peak is None:
        print("⚠️ 'peak' kütüphanesi yüklü değil.")
        return None
        
    try:
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=LOGIN_URL, sitekey=TURNSTILE_SITEKEY)
            token = res.get('token') or res.get('solution', {}).get('token')
            print("✅ Peak API Turnstile Token başarıyla alındı.")
            return token
    except Exception as e:
        print(f"❌ Turnstile çözme hatası: {e}")
        return None

def get_code_with_selenium():
    """Çerez geçersiz olduğunda Selenium ile giriş yapıp kodu çeker."""
    print("⚠️ Selenium ile Otomatik Tarayıcı Modu başlatılıyor...")
    
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    
    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(LOGIN_URL)
        time.sleep(5)
        
        token = solve_turnstile()
        if not token:
            print("⚠️ Turnstile token alınamadı, normal form doldurma deneniyor...")

        # Kullanıcı adı ve şifre doldur
        driver.execute_script("""
            let u = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(u) { u.value = arguments[0]; u.dispatchEvent(new Event('input', { bubbles: true })); }
            let p = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(p) { p.value = arguments[1]; p.dispatchEvent(new Event('input', { bubbles: true })); }
        """, USERNAME, PASSWORD)
        
        if token:
            driver.execute_script(f"""
                let t = document.querySelector('[name="cf-turnstile-response"]');
                if(t) t.value = '{token}';
            """)
            
        # Giriş butonuna tıkla
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let f = document.querySelector('form'); if(f) f.submit(); }
        """)
        time.sleep(7)
        
        # Platform endpoint'ini seç
        endpoint = f"{BASE_URL}/library/{APP_ID}/code"
        if PLATFORM == "rockstar":
            endpoint = f"{BASE_URL}/library/{APP_ID}/rockstar-code"
            
        print(f"📡 API İstek atılıyor: {endpoint} ({PLATFORM.upper()})")
        code_data = driver.execute_script(f"""
            return fetch('{endpoint}', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{}})
            }}).then(res => res.json()).catch(err => ({{ error: err.toString() }}));
        """)
        
        return code_data
    except Exception as e:
        print(f"❌ Selenium Çalışma Hatası: {e}")
        return None
    finally:
        driver.quit()

def main():
    if not APP_ID:
        print("❌ HATA: APP_ID (Oyun/Ürün ID) belirtilmedi.")
        return

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Content-Type": "application/json",
        "Cookie": COOKIE_STRING
    }
    
    print(f"🚀 İşlem Başlatıldı | App/Ürün ID: {APP_ID} | Platform: {PLATFORM.upper()}")
    
    # 1. Aşama: Canlı çerez (cookie) varsa hızlı API denemesi
    if COOKIE_STRING:
        try:
            endpoint = f"{BASE_URL}/library/{APP_ID}/code" if PLATFORM != "rockstar" else f"{BASE_URL}/library/{APP_ID}/rockstar-code"
            r = requests.post(endpoint, headers=headers, json={}, verify=False, timeout=10)
            if r.status_code == 200:
                data = r.json()
                kod = data.get("code") or data.get("guard_code")
                if kod:
                    print(f"🎉 KOD ÇEREZ İLE ALINDI: {kod}")
                    send_to_supabase({
                        "urun_id": APP_ID,
                        "code": kod,
                        "remaining_time": data.get("remaining") or data.get("expires_in"),
                        "platform": PLATFORM
                    })
                    return
        except Exception as e:
            print(f"Çerez ile kod alma başarısız, Selenium'a geçiliyor: {e}")

    # 2. Aşama: Çerez yoksa veya yanıt vermediyse Selenium + Turnstile çözümü
    code_data = get_code_with_selenium()
    if code_data and (code_data.get("code") or code_data.get("guard_code")):
        kod = code_data.get("code") or code_data.get("guard_code")
        print(f"🎉 KOD SELENIUM İLE ALINDI: {kod}")
        send_to_supabase({
            "urun_id": APP_ID,
            "code": kod,
            "remaining_time": code_data.get("remaining") or code_data.get("expires_in"),
            "platform": PLATFORM
        })
    else:
        hata = code_data.get("error") if isinstance(code_data, dict) else "Kod alınamadı"
        print(f"❌ Başarısız: {hata}")

if __name__ == "__main__":
    main()
