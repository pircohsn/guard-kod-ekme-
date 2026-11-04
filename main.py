import os
import re
import sys
import time
from datetime import datetime, timezone
import requests

BASE_URL = "https://paylasimlihesap.com"
PLATFORMLAR = {"steam", "rockstar", "ea", "epic", "ubisoft", "microsoft"}
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def supabase_yaz(urun_id: int, deger: dict) -> None:
    supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not supabase_url or not service_key:
        raise RuntimeError("SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY tanimli degil.")

    response = requests.post(
        f"{supabase_url}/rest/v1/ayarlar",
        params={"on_conflict": "anahtar"},
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        json=[{"anahtar": f"kod_{urun_id}", "deger": {**deger, "updated_at": datetime.now(timezone.utc).isoformat()}}],
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Supabase kayit basarisiz (HTTP {response.status_code}).")

def hata_yaz(urun_id: int, mesaj: str) -> int:
    print(mesaj, file=sys.stderr)
    if urun_id > 0:
        try:
            supabase_yaz(urun_id, {"error": mesaj})
        except Exception as e:
            print(f"Hata Supabase'e kaydedilemedi: {e}", file=sys.stderr)
    return 1

def turnstile_coz(sitekey: str) -> str | None:
    peak_key = os.environ.get("PEAK_API_KEY", "").strip()
    peak_url = "https://api.peak.fo/solve"
    
    if not peak_key:
        print("PEAK_API_KEY tanimli degil.", file=sys.stderr)
        return None
    
    print(f"Peak API istegi atiliyor: {peak_url}")
    try:
        payload = {
            "task_type": "turnstiletask",
            "url": f"{BASE_URL}/",
            "sitekey": sitekey,
            "proxy": ""
        }
        
        response = requests.post(
            peak_url,
            headers={
                "X-API-Key": peak_key,
                "Content-Type": "application/json"
            },
            json=payload,
            timeout=60,
        )
        
        print(f"Peak API Yaniti (HTTP {response.status_code}): {response.text[:500]}")

        data = response.json()

        if data.get("success"):
            token = data.get("data")
            if token and isinstance(token, str):
                print("Peak API token basariyla alindi.")
                return token
            else:
                print(f"Peak API'den token donmedi. Donen veri: {data}", file=sys.stderr)
                return None
        else:
            print(f"Peak API basarisiz: {data.get('error', 'Bilinmeyen hata')}", file=sys.stderr)
            return None
            
    except Exception as error:
        print(f"Peak API Hatasi: {error}", file=sys.stderr)
    return None

def yeni_cerez_al() -> str | None:
    kullanici = os.environ.get("PAYLASIMLI_USERNAME") or os.environ.get("PAYLASIMLI_USER", "").strip()
    sifre = os.environ.get("PAYLASIMLI_PASSWORD") or os.environ.get("PAYLASIMLI_PASS", "").strip()
    if not kullanici or not sifre:
        print("Giris bilgileri eksik.", file=sys.stderr)
        return None

    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
    except ImportError:
        print("Selenium yuklu degil.", file=sys.stderr)
        return None

    secenekler = Options()
    secenekler.add_argument("--headless=new")
    secenekler.add_argument("--no-sandbox")
    secenekler.add_argument("--disable-dev-shm-usage")
    secenekler.add_argument(f"--user-agent={USER_AGENT}")

    surucu = None
    try:
        surucu = webdriver.Chrome(options=secenekler)
        surucu.get(f"{BASE_URL}/giris")
        
        sitekey = surucu.execute_script("const el = document.querySelector('[data-sitekey]'); return el ? el.getAttribute('data-sitekey') : null;")
        if not sitekey:
            print("Turnstile sitekey bulunamadi.", file=sys.stderr)
            return None
        
        token = turnstile_coz(sitekey)
        if not token:
            return None

        surucu.execute_script("let el = document.querySelector('[name=\"cf-turnstile-response\"]'); if (!el) { el = document.createElement('input'); el.type = 'hidden'; el.name = 'cf-turnstile-response'; document.body.appendChild(el); } el.value = arguments[0];", token)
        
        bekle = WebDriverWait(surucu, 15)
        kullanici_alani = bekle.until(EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="username"], input[type="text"]')))
        sifre_alani = surucu.find_element(By.CSS_SELECTOR, 'input[name="password"], input[type="password"]')
        kullanici_alani.clear()
        kullanici_alani.send_keys(kullanici)
        sifre_alani.clear()
        sifre_alani.send_keys(sifre)

        giris = requests.post(
            f"{BASE_URL}/api/auth/login",
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/json", "Origin": BASE_URL, "Referer": f"{BASE_URL}/giris"},
            json={"username": kullanici, "password": sifre, "remember": True, "turnstile": token},
            timeout=30,
        )
        if not giris.ok:
            print(f"Giris basarisiz: HTTP {giris.status_code}", file=sys.stderr)
            return None

        parcalar = {c.name: c.value for c in giris.cookies}
        for c in surucu.get_cookies():
            parcalar.setdefault(c["name"], c["value"])
        return "; ".join(f"{k}={v}" for k, v in parcalar.items())
    except Exception as e:
        print(f"Cerez yenileme hatasi: {e}", file=sys.stderr)
        return None
    finally:
        if surucu is not None:
            surucu.quit()

def kod_iste(session, app_id):
    library = session.get(f"{BASE_URL}/api/library", timeout=30)
    if not library.ok: return library
    account = session.post(f"{BASE_URL}/api/library/{app_id}/account", json={}, timeout=30)
    if not account.ok: return account
    return session.post(f"{BASE_URL}/api/library/{app_id}/code", json={}, timeout=30)

def main() -> int:
    try:
        urun_id = int(os.environ.get("URUN_ID", "").strip())
    except ValueError:
        urun_id = 0

    app_id = os.environ.get("APP_ID", "").strip()
    platform = os.environ.get("PLATFORM", "steam").strip().lower()
    cookie = os.environ.get("PAYLASIMLI_COOKIE", "").strip()

    if urun_id <= 0 or not app_id or platform not in PLATFORMLAR:
        return hata_yaz(urun_id, "Urun, AppID veya platform gecersiz.")

    session = requests.Session()
    if cookie:
        session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json", "Content-Type": "application/json", "Origin": BASE_URL, "Referer": f"{BASE_URL}/kutuphane", "Cookie": cookie})

    try:
        response = kod_iste(session, app_id) if cookie else None
        
        if response is None or response.status_code in (401, 403):
            print("Cerez gecersiz, otomatik yenileme deneniyor...", file=sys.stderr)
            yeni_cookie = yeni_cerez_al()
            if not yeni_cookie:
                return hata_yaz(urun_id, "Oturum yenilenemedi. Lutfen Secret'lari kontrol edin.")
            session.headers["Cookie"] = yeni_cookie
            response = kod_iste(session, app_id)

        if not response.ok:
            if response.status_code == 429:
                try:
                    hata_verisi = response.json()
                    hata_mesaji = hata_verisi.get("message", "Bu oyun için kod hakkınız doldu. Yeni kod için beklemeniz gerekiyor.")
                    return hata_yaz(urun_id, hata_mesaji) # API'den gelen mesaji yaz
                except:
                    return hata_yaz(urun_id, "Bu oyun için kod hakkınız doldu. Yeni kod için beklemeniz gerekiyor.")
            else:
                return hata_yaz(urun_id, f"API Hatasi (HTTP {response.status_code}).")

        veri = response.json()
        if not veri.get("success") or not veri.get("code"):
            return hata_yaz(urun_id, str(veri.get("message", "Kod alinamadi."))[:300])

        kod = str(veri.get("code")).strip()
        supabase_yaz(urun_id, {
            "code": kod,
            "usage": veri.get("usage")
        })
        print(f"KOD ALINDI: {kod}")

    except Exception as e:
        return hata_yaz(urun_id, f"Beklenmeyen hata: {e}")

    return 0

if __name__ == "__main__":
    sys.exit(main())
