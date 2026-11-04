import os
import time
import json
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# ÇEVRESEL DEĞİŞKENLER
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE", "").strip()
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()
USERNAME = os.environ.get("PAYLASIMLI_USER", "").strip()
PASSWORD = os.environ.get("PAYLASIMLI_PASS", "").strip()

SITE_WEBHOOK_URL = os.environ.get("SITE_WEBHOOK_URL", "https://steam-site-6.lovable.app/api/public/webhook-al").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()

APP_ID = str(os.environ.get("APP_ID", "1174180")).strip()
PLATFORM = os.environ.get("PLATFORM", "steam").strip().lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

COMMON_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Origin": BASE_URL,
    "Referer": f"{BASE_URL}/kutuphane",
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

def kodu_siteye_gonder(kod_verisi):
    kod = kod_verisi.get("code")
    if not kod:
        print("❌ Gönderilecek kod bulunamadı.")
        return False

    payload = {
        "urun_id": URUN_ID,
        "code": kod,
        "platform": PLATFORM,
        "remaining_time": int(kod_verisi.get("remaining") or kod_verisi.get("remaining_time") or 30),
        "usage": kod_verisi.get("usage")
    }

    # 1. Sitenin webhook'una ilet
    if SITE_WEBHOOK_URL:
        try:
            h = {"Content-Type": "application/json", "x-webhook-secret": WEBHOOK_SECRET}
            r = requests.post(SITE_WEBHOOK_URL, json=payload, headers=h, timeout=20)
            print(f"📡 Site webhook iletimi: HTTP {r.status_code}")
        except Exception as e:
            print(f"⚠️ Site webhook hatası: {e}")

    # 2. Varsa Supabase Edge Function'a ilet
    if SUPABASE_URL and SUPABASE_KEY:
        try:
            h = {"Content-Type": "application/json", "Authorization": f"Bearer {SUPABASE_KEY}"}
            r = requests.post(SUPABASE_URL, json=payload, headers=h, timeout=20)
            print(f"📡 Supabase iletimi: HTTP {r.status_code}")
        except Exception as e:
            print(f"⚠️ Supabase hatası: {e}")

    return True

def turnstile_coz():
    """Peak API ile Cloudflare Turnstile tokenı alır."""
    if not PEAK_API_KEY:
        print("⚠️ PEAK_API_KEY tanımlı değil.")
        return None

    # 1. Doğrudan REST çağrısı (hızlı ve kütüphane bağımsız)
    try:
        r = requests.post(
            "https://api.peak.fo/solve",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={"type": "turnstile", "url": f"{BASE_URL}/", "sitekey": TURNSTILE_SITEKEY},
            timeout=45
        )
        data = r.json()
        token = data.get("token") or (data.get("solution") or {}).get("token")
        if token:
            print("✅ Peak REST API ile Turnstile çözüldü.")
            return token
    except Exception as e:
        print(f"⚠️ Peak REST denemesi: {e}")

    # 2. peak-client kütüphanesi fallback
    try:
        from peak import Peak
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=f"{BASE_URL}/", sitekey=TURNSTILE_SITEKEY)
            token = res.get("token")
            if token:
                print("✅ peak-client ile Turnstile çözüldü.")
                return token
    except Exception as e:
        print(f"⚠️ peak-client hatası: {e}")

    return None

def giris_ve_kod_al_api():
    """Önce hızlı API üzerinden giriş ve kod almayı dener."""
    print("⚡ Hızlı API girişi deneniyor (/api/auth/login)...")
    token = turnstile_coz()
    if not token:
        return None

    s = requests.Session()
    s.headers.update(COMMON_HEADERS)
    s.headers["Referer"] = f"{BASE_URL}/"

    r_login = s.post(
        f"{BASE_URL}/api/auth/login",
        json={"username": USERNAME, "password": PASSWORD, "remember": True, "turnstile": token},
        timeout=20
    )
    print(f"Giriş isteği sonucu: HTTP {r_login.status_code}")

    if r_login.status_code == 200:
        data = r_login.json()
        if data.get("success"):
            print("🎉 API girişi başarılı, kod çekiliyor...")
            endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
            s.headers["Referer"] = f"{BASE_URL}/kutuphane"
            r_kod = s.post(f"{BASE_URL}{endpoint}", json={}, timeout=20)
            if r_kod.status_code == 200:
                return r_kod.json()
    else:
        print(f"⚠️ Hızlı giriş başarısız ({r_login.status_code}): {r_login.text[:120]}")
    return None

def giris_ve_kod_al_selenium():
    """Tarayıcı ile ana sayfadan modal açıp giriş yapar ve kodu oturumdan çeker."""
    print("🌐 Selenium Chrome ile ana sayfadan giriş deneniyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument(f"user-agent={COMMON_HEADERS['User-Agent']}")

    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(BASE_URL)
        time.sleep(4)

        # Giriş modalı kapalıysa aç
        driver.execute_script("""
            let btn = document.querySelector('[data-auth-open="giris"]');
            if (btn) btn.click();
        """)
        time.sleep(1)

        token = turnstile_coz()
        if not token:
            print("❌ Turnstile token alınamadı.")
            return None

        # Formu doldur
        driver.execute_script("""
            let u = document.querySelector('#m-login-user') || document.querySelector('input[name="username"]');
            if (u) {
                u.value = arguments[0];
                u.dispatchEvent(new Event('input', { bubbles: true }));
                u.dispatchEvent(new Event('change', { bubbles: true }));
            }
            let p = document.querySelector('#m-login-pass') || document.querySelector('input[name="password"]');
            if (p) {
                p.value = arguments[1];
                p.dispatchEvent(new Event('input', { bubbles: true }));
                p.dispatchEvent(new Event('change', { bubbles: true }));
            }
            let t = document.querySelector('[name="cf-turnstile-response"]');
            if (t) t.value = arguments[2];
        """, USERNAME, PASSWORD, token)

        # Gönder butonuna tıkla
        driver.execute_script("""
            let btn = document.querySelector('.auth-submit') || document.querySelector('button[type="submit"]');
            if (btn) {
                btn.click();
            } else {
                let form = document.querySelector('form');
                if (form) form.submit();
            }
        """)
        time.sleep(6)

        # Kodu açık oturumdan çek
        endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
        kod_sonucu = driver.execute_async_script("""
            let endpoint = arguments[0];
            let done = arguments[1];
            fetch(endpoint, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json, text/plain, */*'
                },
                body: JSON.stringify({})
            })
            .then(res => res.json())
            .then(data => done(data))
            .catch(err => done({success: false, message: err.toString()}));
        """, endpoint)

        return kod_sonucu
    except Exception as e:
        print(f"❌ Selenium akış hatası: {e}")
        return None
    finally:
        driver.quit()

def main():
    print(f"🚀 İşlem Başladı | Oyun AppID: {APP_ID} | Platform: {PLATFORM.upper()} | Ürün ID: {URUN_ID}")

    # 1. Mevcut çerez varsa doğrudan dene
    if COOKIE_STRING:
        try:
            endpoint = f"/api/library/{APP_ID}/code" if PLATFORM == "steam" else f"/api/library/{APP_ID}/{PLATFORM}-code"
            headers = dict(COMMON_HEADERS)
            headers["Cookie"] = COOKIE_STRING
            r = requests.post(f"{BASE_URL}{endpoint}", headers=headers, json={}, timeout=15)
            if r.status_code == 200:
                veri = r.json()
                if veri.get("code"):
                    print(f"🎉 KOD MEVCUT ÇEREZLE ALINDI: {veri.get('code')}")
                    kodu_siteye_gonder(veri)
                    return
        except Exception:
            pass

    # 2. Hızlı API ile giriş dene
    sonuc = giris_ve_kod_al_api()
    if sonuc and sonuc.get("code"):
        print(f"🎉 KOD API İLE ALINDI: {sonuc.get('code')}")
        kodu_siteye_gonder(sonuc)
        return

    # 3. API yetersiz kalırsa Selenium ile dene
    sonuc = giris_ve_kod_al_selenium()
    if sonuc and sonuc.get("code"):
        print(f"🎉 KOD SELENIUM İLE ALINDI: {sonuc.get('code')}")
        kodu_siteye_gonder(sonuc)
        return

    mesaj = (sonuc or {}).get("message", "Kod alınamadı")
    print(f"❌ Kod çekme başarısız: {mesaj}")
    exit(1)

if __name__ == "__main__":
    main()
