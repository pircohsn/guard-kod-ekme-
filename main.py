"""Paylaşımlı Hesap'tan guard kodu alıp Supabase'e kaydeder.
Çoklu hesap (HESAP_NO = 1, 2, 3...) desteği ve hesap başına 2FA (TOTP) entegrasyonu içerir.
Çerez geçersizse Selenium + PeakAPI ile Turnstile çözülür,
o hesaba ait 2FA kodu otomatik üretilip girilir ve yeni çerez Supabase'e kaydedilir.
"""

import base64
import hashlib
import hmac
import os
import re
import struct
import sys
import time
from datetime import datetime, timezone

import requests

BASE_URL = "https://paylasimlihesap.com"
PLATFORMLAR = {"steam", "rockstar", "ea", "epic", "ubisoft", "microsoft"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# 2FA (TOTP) Kod Üretimi (Yerel RFC 6238 + pyotp + 2fa.live Fallback)
# ---------------------------------------------------------------------------

def totp_kodu_uret(secret_key: str) -> str | None:
    """Verilen 2FA Secret anahtarından anlık 6 haneli doğrulama kodunu üretir."""
    if not secret_key:
        return None

    temiz_key = secret_key.strip().replace(" ", "").upper()

    # 1. YÖNTEM: Saf Python Standart Kütüphane (0 gecikme, internetsiz)
    try:
        eksik_padding = len(temiz_key) % 8
        temiz_key_pad = temiz_key + ("=" * (8 - eksik_padding) if eksik_padding != 0 else "")
        anahtar_bytes = base64.b32decode(temiz_key_pad, casefold=True)
        sayac = struct.pack(">Q", int(time.time()) // 30)
        hmac_hash = hmac.new(anahtar_bytes, sayac, hashlib.sha1).digest()
        ofset = hmac_hash[-1] & 0x0F
        ikili = struct.unpack(">I", hmac_hash[ofset : ofset + 4])[0] & 0x7FFFFFFF
        kod = str(ikili % 1000000).zfill(6)
        print(f"2FA kodu yerel olarak üretildi: {kod}")
        return kod
    except Exception as e:
        print(f"Yerel TOTP üretimi başarısız: {e}, pyotp deneniyor...", file=sys.stderr)

    # 2. YÖNTEM: pyotp Kütüphanesi
    try:
        import pyotp
        kod = pyotp.TOTP(temiz_key).now()
        if kod:
            print(f"2FA kodu pyotp ile üretildi: {kod}")
            return kod
    except Exception:
        pass

    # 3. YÖNTEM: 2fa.live API Fallback
    try:
        res = requests.get(
            f"https://2fa.live/tok/{temiz_key}",
            headers={"User-Agent": USER_AGENT},
            timeout=10,
        )
        if res.ok:
            data = res.json()
            kod = data.get("token")
            if kod:
                print(f"2FA kodu 2fa.live üzerinden alındı: {kod}")
                return str(kod)
    except Exception as e:
        print(f"2fa.live bağlantı hatası: {e}", file=sys.stderr)

    return None


# ---------------------------------------------------------------------------
# Çoklu Hesap Bilgilerini Okuma
# ---------------------------------------------------------------------------

def hesap_bilgilerini_al() -> tuple[str, str, str, str, str]:
    """Seçilen hesap numarasına göre (1, 2, 3...) bilgileri döndürür."""
    hesap_no = os.environ.get("HESAP_NO", "1").strip() or "1"

    cookie = os.environ.get(f"PAYLASIMLI_COOKIE_{hesap_no}", "").strip()
    if not cookie and hesap_no == "1":
        cookie = os.environ.get("PAYLASIMLI_COOKIE", "").strip()

    kullanici = os.environ.get(f"PAYLASIMLI_USERNAME_{hesap_no}", "").strip()
    if not kullanici and hesap_no == "1":
        kullanici = os.environ.get("PAYLASIMLI_USERNAME", "").strip()

    sifre = os.environ.get(f"PAYLASIMLI_PASSWORD_{hesap_no}", "").strip()
    if not sifre and hesap_no == "1":
        sifre = os.environ.get("PAYLASIMLI_PASSWORD", "").strip()

    iki_fa = os.environ.get(f"PAYLASIMLI_2FA_SECRET_{hesap_no}", "").strip()
    if not iki_fa and hesap_no == "1":
        iki_fa = os.environ.get("PAYLASIMLI_2FA_SECRET", "").strip()

    return hesap_no, cookie, kullanici, sifre, iki_fa


def supabase_yaz(urun_id: int, deger: dict) -> None:
    supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    service_key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    )
    if not supabase_url or not service_key:
        raise RuntimeError("SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY tanımlı değil.")

    response = requests.post(
        f"{supabase_url}/rest/v1/ayarlar",
        params={"on_conflict": "anahtar"},
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        json=[
            {
                "anahtar": f"kod_{urun_id}",
                "deger": {**deger, "updated_at": datetime.now(timezone.utc).isoformat()},
            }
        ],
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Supabase kayıt isteği başarısız (HTTP {response.status_code}).")


def supabase_cerez_kaydet(hesap_no: str, yeni_cookie: str) -> None:
    """Yenilenen çerezi Supabase ayarlar tablosuna yazar."""
    supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    service_key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    )
    if not supabase_url or not service_key or not yeni_cookie:
        return
    try:
        requests.post(
            f"{supabase_url}/rest/v1/ayarlar",
            params={"on_conflict": "anahtar"},
            headers={
                "apikey": service_key,
                "Authorization": f"Bearer {service_key}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
            json=[
                {
                    "anahtar": f"paylasimli_cookie_{hesap_no}",
                    "deger": {
                        "cookie": yeni_cookie,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    },
                }
            ],
            timeout=15,
        )
        print(f"Hesap {hesap_no} yeni çerezi Supabase'e kaydedildi.")
    except Exception as e:
        print(f"Çerez Supabase'e kaydedilemedi: {e}", file=sys.stderr)


def kullanim_al(veri: object) -> dict | None:
    if not isinstance(veri, dict):
        return None
    usage = veri.get("usage")
    if not isinstance(usage, dict):
        return None
    sonuc: dict = {}
    for alan in ("max", "used", "hours"):
        deger = usage.get(alan)
        if isinstance(deger, (int, float)) and not isinstance(deger, bool):
            sonuc[alan] = deger
        elif isinstance(deger, str) and deger.strip().replace(".", "", 1).isdigit():
            sonuc[alan] = float(deger) if "." in deger else int(deger)
    return sonuc if "max" in sonuc and "used" in sonuc else None


def json_oku(response: requests.Response) -> object:
    try:
        return response.json()
    except requests.exceptions.JSONDecodeError:
        return None


def limit_doldu_yaz(urun_id: int, response: requests.Response) -> int:
    veri = json_oku(response)
    usage = kullanim_al(veri)
    saat = usage.get("hours") if usage else None
    if saat is None and isinstance(veri, dict):
        eslesme = re.search(r"(\d+)\s*saat", str(veri.get("message") or ""))
        if eslesme:
            saat = int(eslesme.group(1))
    mesaj = (
        f"Kod hakkınız doldu, {saat} saat sonra tekrar deneyin"
        if saat
        else "Kod hakkınız doldu, daha sonra tekrar deneyin"
    )
    print(mesaj, file=sys.stderr)
    kayit: dict = {"error": mesaj, "status": 429, "limit_doldu": True}
    if usage:
        kayit["usage"] = usage
    elif saat:
        kayit["usage"] = {"hours": saat}
    try:
        supabase_yaz(urun_id, kayit)
    except (requests.RequestException, RuntimeError) as error:
        print(f"Hata Supabase'e kaydedilemedi: {error}", file=sys.stderr)
    return 1


def hata_yaz(urun_id: int, mesaj: str) -> int:
    print(mesaj, file=sys.stderr)
    if urun_id > 0:
        try:
            supabase_yaz(urun_id, {"error": mesaj})
        except (requests.RequestException, RuntimeError) as error:
            print(f"Hata Supabase'e kaydedilemedi: {error}", file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------
# Otomatik Çerez Yenileme: Selenium + Turnstile + 2FA
# ---------------------------------------------------------------------------

def turnstile_coz(sitekey: str) -> str | None:
    peak_key = os.environ.get("PEAK_API_KEY", "").strip()
    peak_url = os.environ.get("PEAK_API_URL", "https://api.peakapi.com").strip().rstrip("/")
    if not peak_key:
        print("PEAK_API_KEY tanımlı değil.", file=sys.stderr)
        return None
    try:
        olustur = requests.post(
            f"{peak_url}/createTask",
            json={
                "clientKey": peak_key,
                "task": {
                    "type": "TurnstileTaskProxyless",
                    "websiteURL": BASE_URL,
                    "websiteKey": sitekey,
                },
            },
            timeout=30,
        ).json()
        task_id = olustur.get("taskId")
        if not task_id:
            return None
        for _ in range(40):
            time.sleep(5)
            sonuc = requests.post(
                f"{peak_url}/getTaskResult",
                json={"clientKey": peak_key, "taskId": task_id},
                timeout=30,
            ).json()
            if sonuc.get("status") == "ready":
                return (sonuc.get("solution") or {}).get("token")
            if sonuc.get("status") not in ("processing", "idle"):
                return None
    except requests.RequestException:
        pass
    return None


def yeni_cerez_al(kullanici: str, sifre: str, iki_fa_secret: str, hesap_no: str) -> str | None:
    """Selenium ile giriş yapar, Turnstile çözer. 2FA çıkarsa o hesaba ait
    gizli anahtarla kodu anında üretip doğrular ve yeni çerezi döndürür.
    """
    if not kullanici or not sifre:
        print("Kullanıcı adı veya şifre tanımlı değil.", file=sys.stderr)
        return None

    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.support.ui import WebDriverWait
    except ImportError:
        print("Selenium kütüphanesi eksik.", file=sys.stderr)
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

        sitekey = surucu.execute_script(
            "const el = document.querySelector('.cf-turnstile[data-sitekey], [data-sitekey]');"
            "return el ? el.getAttribute('data-sitekey') : null;"
        )
        if not sitekey:
            print("Turnstile sitekey bulunamadı.", file=sys.stderr)
            return None

        token = turnstile_coz(sitekey)
        if not token:
            print("Turnstile çözülemedi.", file=sys.stderr)
            return None

        surucu.execute_script(
            "let el = document.querySelector('[name=\"cf-turnstile-response\"]');"
            "if (!el) {"
            "  el = document.createElement('input');"
            "  el.type = 'hidden'; el.name = 'cf-turnstile-response';"
            "  document.body.appendChild(el);"
            "}"
            "el.value = arguments[0];",
            token,
        )

        bekle = WebDriverWait(surucu, 15)
        kullanici_alani = bekle.until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="username"], input[type="text"]'))
        )
        sifre_alani = surucu.find_element(By.CSS_SELECTOR, 'input[name="password"], input[type="password"]')

        kullanici_alani.clear()
        kullanici_alani.send_keys(kullanici)
        sifre_alani.clear()
        sifre_alani.send_keys(sifre)

        totp_kodu = totp_kodu_uret(iki_fa_secret) if iki_fa_secret else None

        login_payload = {
            "username": kullanici,
            "password": sifre,
            "remember": True,
            "turnstile": token,
        }
        if totp_kodu:
            login_payload["code"] = totp_kodu
            login_payload["two_factor_code"] = totp_kodu

        giris = requests.post(
            f"{BASE_URL}/api/auth/login",
            headers={
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
                "Origin": BASE_URL,
                "Referer": f"{BASE_URL}/giris",
            },
            json=login_payload,
            timeout=30,
            allow_redirects=False,
        )

        # Tarayıcı formunu gönder ve 2FA kutusunu bekle
        try:
            submit_btn = surucu.find_element(By.CSS_SELECTOR, 'button[type="submit"], input[type="submit"]')
            submit_btn.click()
            time.sleep(2)

            iki_fa_kutusu = surucu.find_elements(
                By.CSS_SELECTOR,
                'input[name="code"], input[name="two_factor"], input[name="otp"], input[type="tel"]',
            )
            if iki_fa_kutusu and iki_fa_kutusu[0].is_displayed():
                print(f"Hesap {hesap_no} için 2FA ekranı belirdi, kod giriliyor...")
                if not totp_kodu and iki_fa_secret:
                    totp_kodu = totp_kodu_uret(iki_fa_secret)
                if totp_kodu:
                    iki_fa_kutusu[0].clear()
                    iki_fa_kutusu[0].send_keys(totp_kodu)
                    time.sleep(0.5)
                    onay_btn = surucu.find_elements(By.CSS_SELECTOR, 'button[type="submit"]')
                    if onay_btn:
                        onay_btn[0].click()
                    time.sleep(3)
        except Exception as e:
            print(f"Tarayıcı form adımı: {e}", file=sys.stderr)

        parcalar: dict[str, str] = {}
        if giris.ok:
            for c in giris.cookies:
                parcalar[c.name] = c.value
        for c in surucu.get_cookies():
            parcalar.setdefault(c["name"], c["value"])

        if not parcalar:
            return None

        yeni_cookie = "; ".join(f"{k}={v}" for k, v in parcalar.items())
        supabase_cerez_kaydet(hesap_no, yeni_cookie)
        return yeni_cookie

    except Exception as error:
        print(f"Çerez yenileme hatası: {error}", file=sys.stderr)
        return None
    finally:
        if surucu is not None:
            surucu.quit()


# ---------------------------------------------------------------------------
# Oturum ve Kod İsteme
# ---------------------------------------------------------------------------

def oturum_olustur(cookie: str) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/kutuphane",
            "Cookie": cookie,
        }
    )
    return session


def kod_iste(session: requests.Session, app_id: str) -> requests.Response:
    library = session.get(f"{BASE_URL}/api/library", timeout=30, allow_redirects=False)
    if not library.ok:
        return library
    account = session.post(
        f"{BASE_URL}/api/library/{app_id}/account",
        json={},
        timeout=30,
        allow_redirects=False,
    )
    if not account.ok:
        return account
    return session.post(
        f"{BASE_URL}/api/library/{app_id}/code",
        json={},
        timeout=30,
        allow_redirects=False,
    )


# ---------------------------------------------------------------------------
# Ana Akış
# ---------------------------------------------------------------------------

def main() -> int:
    try:
        urun_id = int(os.environ.get("URUN_ID", "").strip())
    except ValueError:
        urun_id = 0

    app_id = os.environ.get("APP_ID", "").strip()
    platform = os.environ.get("PLATFORM", "steam").strip().lower()

    hesap_no, cookie, kullanici, sifre, iki_fa_secret = hesap_bilgilerini_al()
    print(f"Hesap {hesap_no} üzerinden istek başlatılıyor...")

    if urun_id <= 0 or not app_id or platform not in PLATFORMLAR:
        return hata_yaz(urun_id, "Ürün, AppID veya platform bilgisi geçersiz.")

    session = oturum_olustur(cookie) if cookie else None

    try:
        response = kod_iste(session, app_id) if session else None

        # Çerez geçersiz veya boşsa otomatik 2FA + Turnstile ile yenile
        if response is None or response.status_code in (401, 403):
            print(f"Hesap {hesap_no} çerezi geçersiz, 2FA destekli otomatik yenileme başlatılıyor...", file=sys.stderr)
            yeni_cookie = yeni_cerez_al(kullanici, sifre, iki_fa_secret, hesap_no)
            if not yeni_cookie:
                return hata_yaz(
                    urun_id,
                    f"Hesap {hesap_no} oturumu yenilenemedi. Bilgileri ve 2FA secret anahtarını kontrol edin.",
                )
            session = oturum_olustur(yeni_cookie)
            response = kod_iste(session, app_id)

        if response.status_code == 429:
            return limit_doldu_yaz(urun_id, response)
        if not response.ok:
            return hata_yaz(urun_id, f"Guard kodu alma başarısız (HTTP {response.status_code}).")

        try:
            veri = response.json()
        except requests.exceptions.JSONDecodeError:
            return hata_yaz(urun_id, "Geçersiz JSON yanıtı.")

        if not isinstance(veri, dict) or veri.get("success") is not True:
            mesaj = veri.get("message") if isinstance(veri, dict) else None
            return hata_yaz(urun_id, str(mesaj or "Guard kodu verilemedi.")[:300])

        kod = str(veri.get("code") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9-]{3,32}", kod):
            return hata_yaz(urun_id, "Geçerli guard kodu bulunamadı.")

        kayit: dict = {"code": kod, "hesap_no": hesap_no}
        usage = kullanim_al(veri)
        if usage:
            kayit["usage"] = usage
        supabase_yaz(urun_id, kayit)

    except requests.RequestException:
        return hata_yaz(urun_id, "Bağlantı hatası oluştu.")
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1

    print(f"Hesap {hesap_no} guard kodu başarıyla Supabase'e kaydedildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
