"""Paylasimli Hesap guard kod botu (Peak API + Selenium + Coklu Hesap)."""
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

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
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
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{tablo}?{sorgu}", headers=SB, timeout=20)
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
    # Veritabanindaki 'etiket' sutununda "hesap 1" yaziyorsa onu bulur.
    # Bosluk karakteri (space) URL'de hataya yol acmasin diye urllib ile encode ediyoruz.
    hedef_etiket = f"hesap {HESAP_NO}"
    etiket_encoded = urllib.parse.quote(hedef_etiket)
    
    sorgu = f"etiket=eq.{etiket_encoded}&select=id,kullanici,sifre,cookie"
    satirlar = sb_get("paylasimli_hesaplar", sorgu)
    
    if not satirlar:
        # Eger "hesap 1" olarak bulunamazsa (örn. sadece "1" yazdiysa), rakamla aramayi dener
        sorgu_rakam = f"etiket=eq.{HESAP_NO}&select=id,kullanici,sifre,cookie"
        satirlar = sb_get("paylasimli_hesaplar", sorgu_rakam)
        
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

# ================= TURNSTILE + SELENIUM =================
def turnstile_coz(sitekey: str) -> str | None:
    if not PEAK_API_KEY:
        print("PEAK_API_KEY tanimli degil.", file=sys.stderr)
        return None
    try:
        r = requests.post(
            "https://api.peak.fo/solve",
            headers={"X-API-Key": PEAK_API_KEY, "Content-Type": "application/json"},
            json={
                "task_type": "turnstiletask",
                "url": f"{SITE}/",
                "sitekey": sitekey,
                "proxy": ""
            },
            timeout=60,
        )
        data = r.json()
        if data.get("success"):
            print("Peak API token basariyla alindi.")
            return data.get("data")
        else:
            print(f"Peak API basarisiz: {data.get('error')}", file=sys.stderr)
            return None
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
        
        sitekey = d.execute_script("const el = document.querySelector('[data-sitekey]'); return el ? el.getAttribute('data-sitekey') : null;")
        if not sitekey:
            print("Turnstile sitekey bulunamadi.", file=sys.stderr)
            return None
            
        token = turnstile_coz(sitekey)
        if not token:
            return None
            
        d.execute_script("let el = document.querySelector('[name=\"cf-turnstile-response\"]'); if (!el) { el = document.createElement('input'); el.type = 'hidden'; el.name = 'cf-turnstile-response'; document.body.appendChild(el); } el.value = arguments[0];", token)
        
        w = WebDriverWait(d, 15)
        k = w.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[name=username], input[type=text]")))
        k.clear(); k.send_keys(kullanici)
        s = d.find_element(By.CSS_SELECTOR, "input[type=password]")
        s.clear(); s.send_keys(sifre)
        
        d.find_element(By.CSS_SELECTOR, "button[type=submit], form button").click()
        time.sleep(8)
        
        return "; ".join(f"{c['name']}={c['value']}" for c in d.get_cookies())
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
        return hata_yaz(f"Veritabaninda 'hesap {HESAP_NO}' etiketli hesap bulunamadi.")
        
    cookie = (os.environ.get(f"PAYLASIMLI_COOKIE_{HESAP_NO}") or "").strip() or hesap.get("cookie") or ""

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
