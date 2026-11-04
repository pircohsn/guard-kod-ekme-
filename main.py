import os
import time
import re
import sys
import requests
import urllib3
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from peak import Peak

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = "https://paylasimlihesap.com"
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55"

KULLANICI_ADI = os.environ.get("PAYLASIMLI_USER", "")
SIFRE = os.environ.get("PAYLASIMLI_PASS", "")
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

APP_ID = os.environ.get("APP_ID", "").strip()
PLATFORM = os.environ.get("PLATFORM", "steam").lower()
URUN_ID = int(os.environ.get("URUN_ID", "0"))

def supabase_yaz(urun_id, deger):
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("❌ SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY eksik!")
        return
    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/ayarlar",
            params={"on_conflict": "anahtar"},
            headers={
                "apikey": SUPABASE_KEY,
                "Authorization": f"Bearer {SUPABASE_KEY}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates",
            },
            json=[{"anahtar": f"kod_{urun_id}", "deger": deger}],
            timeout=15
        )
        print(f"📡 Supabase'e yazıldı: {r.status_code}")
    except Exception as e:
        print(f"❌ Supabase hatası: {e}")

def get_peak_token():
    if not PEAK_API_KEY:
        return None
    try:
        with Peak(api_key=PEAK_API_KEY) as client:
            res = client.solve_turnstile(url=f"{BASE_URL}/", sitekey=TURNSTILE_SITEKEY)
            return res.get("token") if isinstance(res, dict) else getattr(res, "token", None)
    except Exception as e:
        print(f"Peak API Hatası: {e}")
        return None

def kodu_cek(cookie):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/kutuphane",
        "Cookie": cookie
    }
    try:
        r_acc = requests.post(f"{BASE_URL}/api/library/{APP_ID}/account", headers=headers, json={}, timeout=15)
        if r_acc.status_code in [401, 403]:
            return None # Çerez ölmüş
            
        r_code = requests.post(f"{BASE_URL}/api/library/{APP_ID}/code", headers=headers, json={}, timeout=15)
        return r_code.json()
    except Exception as e:
        return {"error": f"Bağlantı hatası: {e}"}

def selenium_ile_giris():
    print("🔄 Selenium ile yeni çerez alınıyor...")
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    
    driver = webdriver.Chrome(options=opts)
    try:
        driver.get(BASE_URL)
        time.sleep(5)
        
        token = get_peak_token()
        if not token:
            return None
            
        driver.execute_script("""
            let u = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(u) { u.value = arguments[0]; u.dispatchEvent(new Event('input', { bubbles: true })); }
            let p = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(p) { p.value = arguments[1]; p.dispatchEvent(new Event('input', { bubbles: true })); }
            let t = document.querySelector('[name="cf-turnstile-response"]');
            if(t) t.value = arguments[2];
        """, KULLANICI_ADI, SIFRE, token)
        
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) btn.click();
        """)
        time.sleep(8)
        
        cookies = driver.get_cookies()
        return "; ".join([f"{c['name']}={c['value']}" for c in cookies])
    finally:
        driver.quit()

def main():
    if not URUN_ID or not APP_ID:
        print("Eksik parametreler.")
        return

    print(f"🚀 Başladı | Oyun: {APP_ID} | Platform: {PLATFORM.upper()}")
    
    # 1. Mevcut çerezle dene
    veri = None
    if COOKIE_STRING:
        veri = kodu_cek(COOKIE_STRING)
        
    # 2. Çerez öldüyse veya yoksa Selenium'a geç
    if veri is None:
        yeni_cookie = selenium_ile_giris()
        if yeni_cookie:
            veri = kodu_cek(yeni_cookie)
        else:
            supabase_yaz(URUN_ID, {"error": "Çerez yenilenemedi."})
            return

    # 3. Sonucu kontrol et ve yaz
    if veri and veri.get("success") and veri.get("code"):
        print(f"🎉 KOD ALINDI: {veri.get('code')}")
        supabase_yaz(URUN_ID, {"code": veri.get("code")})
    else:
        hata = veri.get("message", "Kod alınamadı.") if veri else "Bilinmeyen hata."
        print(f"❌ {hata}")
        supabase_yaz(URUN_ID, {"error": hata})

if __name__ == "__main__":
    main()
