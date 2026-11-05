"""Paylasimli Hesap guard kod botu (Hiz Odakli + Coklu Hesap)."""
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
import requests

# ================= AYARLAR =================
SITE = "https://paylasimlihesap.com"
API = f"{SITE}/api"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# SENIN BULDUGUN SITEKEY
TURNSTILE_SITEKEY = "0x4AAAAAACerp2EXb9B5yC55" 

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
URUN_ID = int(os.environ.get("URUN_ID", "0"))
APP_ID = os.environ.get("APP_ID", "").strip()
PLATFORM = (os.environ.get("PLATFORM") or "steam").strip()
HESAP_NO = int(os.environ.get("HESAP_NO") or "1")
PEAK_API_KEY = os.environ.get("PEAK_API_KEY", "").strip()

SB = {
    "apikey": SERVICE_KEY,
    "Authorization": f"Bearer {SERVICE_KEY}",
    "Content-Type": "application/json",
}

def simdi():
    return datetime.now(timezone.utc)

# ================= SUPABASE =================
def sb_get(tablo, sorgu):
    url = f"{SUPABASE_URL}/rest/v1/{tablo}?{sorgu}"
    r = requests.get(url, headers=SB, timeout=20)
    if not r.ok:
        print(f"Supabase GET Hatasi: HTTP {r.status_code} - {r.text}", file=sys.stderr)
    r.raise_for_status()
    return r.json()

def sb_ayar_yaz(anahtar, deger):
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/ayarlar?on_conflict=anahtar",
        headers={**SB, "Prefer": "resolution=merge-duplicates"},
        data=json.dumps({"anahtar": anahtar, "deger": deger}),
        timeout=20,
    )
    r.raise_for_status()

def hesap_getir():
    sorgu = f"hesap_no=eq.{HESAP_NO}&select=id,kullanici,sifre,cookie"
    satirlar = sb_get("paylasimli_hesaplar", sorgu)
    return satirlar[0] if satirlar else None

def hesap_cookie_kaydet(hesap_id, cookie):
    requests.patch(
        f"{SUPABASE_URL}/rest/v1/paylasimli_hesaplar?id=eq.{hesap_id}",
        headers=SB, data=json.dumps({"cookie": cookie}), timeout=20,
    )

def hata_yaz(mesaj):
    zaman = simdi().isoformat()
    sb_ayar_yaz(f"webhookhata:{URUN_ID}", {"hata": mesaj, "alindi_at": zaman})
    sb_ayar_yaz(f"kod_{URUN_ID}", {"error": mesaj, "updated_at": zaman})
    print("HATA:", mesaj)

# ================= API ISTEKLERI =================
def basliklar(cookie):
    return {
        "User-Agent": UA,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": SITE,
        "Referer": f"{SITE}/",
        "Cookie": cookie,
    }

def kod_iste(cookie):
    h = basliklar(cookie)
    r1 = requests.post(f"{API}/library/{APP_ID}/account", headers=h, data="{}", timeout=30)
    if r1.status_code in (401, 403):
        return "olu", None
    r2 = requests.post(f"{API}/library/{APP_ID}/code", headers=h, data="{}", timeout=30)
    if r2.status_code in (401, 403):
        return "olu", None
    try:
        veri = r2.json()
    except ValueError:
        veri = {"message": r2.text[:200]}
    return ("ok" if r2.ok else "hata"), veri

# ================= TURNSTILE + SELENIUM (DUZELTILDI) =================
def turnstile_coz() -> str | None:
    if not PEAK_API_KEY:
        print("PEAK_API_KEY eksik.", file=sys.stderr)
        return None
    
    peak_url = "https://api.peak.fo"
    try:
        # ONCE GOREV OLUSTUR (createTask) - Peak API'nin resmi formati
        olustur = requests.post(
            f"{peak_url}/createTask",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={
                "clientKey": PEAK_API_KEY,
                "task": {
                    "type": "TurnstileTaskProxyless",
                    "websiteURL": f"{SITE}/",
                    "websiteKey": TURNSTILE_SITEKEY
                }
            },
            timeout=30,
        ).json()

        task_id = olustur.get("taskId")
        if not task_id:
            print(f"Peak API gorev olusturamadi: {olustur}", file=sys.stderr)
            return None

        # SONRA SONUCU BEKLE (getTaskResult)
        for _ in range(30):
            time.sleep(2)
            sonuc = requests.post(
                f"{peak_url}/getTaskResult",
                headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
                json={"clientKey": PEAK_API_KEY, "taskId": task_id},
                timeout=30,
            ).json()
            
            if sonuc.get("status") == "ready":
                return (sonuc.get("solution") or {}).get("token")
            elif sonuc.get("status") not in ("processing", "idle"):
                print(f"Peak API basarisiz: {sonuc}", file=sys.stderr)
                return None

        print("Peak API zaman asimi.", file=sys.stderr)
    except Exception as e:
        print(f"Peak API Hatasi: {e}", file=sys.stderr)
    return None

def selenium_giris(kullanici, sifre):
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    o = webdriver.ChromeOptions()
    for a in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
              "--window-size=1280,900", f"--user-agent={UA}"):
        o.add_argument(a)
    d = webdriver.Chrome(options=o)
    try:
        d.get(SITE)
        time.sleep(4)
        
        token = turnstile_coz()
        if not token:
            print("Turnstile token alinamadi.", file=sys.stderr)
            return None
            
        # Formu doldur ve token'i enjekte et
        d.execute_script("""
            let u = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(u) { u.value = arguments[0]; u.dispatchEvent(new Event('input', { bubbles: true })); }
            let p = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(p) { p.value = arguments[1]; p.dispatchEvent(new Event('input', { bubbles: true })); }
            let t = document.querySelector('[name="cf-turnstile-response"]');
            if(t) t.value = arguments[2];
        """, kullanici, sifre, token)
        
        # Giris butonuna bas
        d.execute_script("""
            let btn = document.querySelector('button[type="submit"], form button');
            if(btn) btn.click();
        """)
        
        time.sleep(8)
        
        cookies = d.get_cookies()
        if not cookies:
            return None
        return "; ".join(f"{c['name']}={c['value']}" for c in cookies)
    except Exception as e:
        print(f"Selenium Hatasi: {e}", file=sys.stderr)
        return None
    finally:
        d.quit()

# ================= YARDIMCILAR =================
def duzlestir(v, onek="", c=None):
    c = {} if c is None else c
    if isinstance(v, dict):
        for k, x in v.items():
            duzlestir(x, f"{onek}.{k}" if onek else k, c)
    else:
        c[onek] = v
    return c

def kod_bul(veri):
    for k, v in duzlestir(veri).items():
        if re.search(r"(^|\.)(code|guard_code|guardcode|guard|kod)$", k, re.I) and isinstance(v, (str, int)):
            s = str(v).strip()
            if 3 <= len(s) <= 12:
                return s
    return ""

def usage_bul(veri):
    u = veri.get("usage") if isinstance(veri, dict) else None
    if not isinstance(u, dict) and isinstance(veri, dict) and isinstance(veri.get("data"), dict):
        u = veri["data"].get("usage")
    if not isinstance(u, dict):
        return None
    return {"max": u.get("max"), "used": u.get("used"), "hours": u.get("hours"), "nextAt": u.get("nextAt")}

def hak_doldu_mesaji(usage, api_mesaji):
    if api_mesaji:
        return api_mesaji
    if usage and usage.get("nextAt"):
        try:
            hedef = datetime.fromisoformat(str(usage["nextAt"]).replace("Z", "+00:00"))
            kalan = max(0, int((hedef - simdi()).total_seconds()))
            return f"Kod hakkınız doldu. Yeni kod için kalan süre: {kalan // 3600} saat {(kalan % 3600) // 60} dakika."
        except ValueError:
            pass
    return "Kod hakkınız doldu."

# ================= ANA AKIS =================
def main():
    hesap = hesap_getir()
    if not hesap:
        return hata_yaz(f"Veritabaninda Hesap No: {HESAP_NO} olan hesap bulunamadi.")
        
    cookie = (os.environ.get(f"PAYLASIMLI_COOKIE_{HESAP_NO}") or "").strip()
    if not cookie:
        cookie = hesap.get("cookie") or ""

    durum, veri = ("olu", None) if not cookie else kod_iste(cookie)

    if durum == "olu":
        if not hesap.get("kullanici") or not hesap.get("sifre"):
            return hata_yaz(f"Hesap{HESAP_NO} cerezi gecersiz ve giris bilgisi yok.")
        print(f"Hesap{HESAP_NO} cerezi olu, Selenium ile giris yapiliyor...")
        try:
            cookie = selenium_giris(hesap["kullanici"], hesap["sifre"])
        except Exception as e:
            return hata_yaz(f"Otomatik giris basarisiz: {type(e).__name__}")
            
        if not cookie:
            return hata_yaz("Selenium ile giris yapilamadi (Cerez alinamadi).")
            
        hesap_cookie_kaydet(hesap["id"], cookie)
        durum, veri = kod_iste(cookie)
        if durum == "olu":
            return hata_yaz("Giris yapildi ama site kodu vermedi (yetki).")

    usage = usage_bul(veri)
    kod = kod_bul(veri) if durum == "ok" else ""
    
    if not kod:
        api_mesaji = (veri or {}).get("message") if isinstance(veri, dict) else None
        return hata_yaz(hak_doldu_mesaji(usage, api_mesaji))

    zaman = simdi()
    kayit = {
        "code": kod,
        "bitis_at": (zaman + timedelta(seconds=30)).isoformat(),
        "usage": usage,
        "alindi_at": zaman.isoformat(),
    }
    sb_ayar_yaz(f"webhookkod:{URUN_ID}", kayit)
    sb_ayar_yaz(f"kod_{URUN_ID}", {"code": kod, "usage": usage, "platform": PLATFORM,
                                   "hesap_no": HESAP_NO, "updated_at": zaman.isoformat()})
    print(f"OK: urun={URUN_ID} hesap={HESAP_NO} kod alindi")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        try:
            hata_yaz("Bot hatasi, tekrar dene.")
        finally:
            print(e, file=sys.stderr)
            sys.exit(1)
