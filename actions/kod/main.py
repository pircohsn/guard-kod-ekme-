"""Paylaşımlı Hesap'tan guard kodu alıp Supabase'e kaydeder.

Akış:
  1. Hesap bilgileri (kullanıcı, şifre, 2FA anahtarı, çerez) Supabase'deki
     `paylasimli_hesaplar` tablosundan okunur (HESAP_NO ile seçilir).
  2. Kayıtlı çerezle kod istenir (POST /api/library/{APP_ID}/code).
  3. Çerez kesin geçersizse (401 veya açık Unauthorized): ana sayfadan Turnstile sitekey'i alınır,
     Peak (https://api.peak.fo) ile çözülür, /api/auth/login yapılır, 2FA
     gerekiyorsa pyotp ile üretilen kod gönderilir ve dönen çerez
     `paylasimli_hesaplar.cookie` alanına geri yazılır. Sonra kod tekrar istenir.
  4. Gelen kod `ayarlar` tablosuna `kod_<urun_id>` anahtarıyla yazılır.

GitHub Secrets: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, PEAK_API_KEY_KOD
(PEAK_API_KEY yoksa admin panelden kaydedilen `ayarlar.peak_api_key` kullanılır).
"""

import os
import re
import sys
import time
from datetime import datetime, timezone

import requests

BASE_URL = "https://paylasimlihesap.com"
PEAK_URL = "https://api.peak.fo"
PLATFORMLAR = {"steam", "rockstar", "ea", "epic", "ubisoft", "microsoft"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# Sitekey ana sayfadan okunamazsa kullanılabilecek isteğe bağlı yedek (workflow'da tanımlı değilse boş).
YEDEK_SITEKEY = os.environ.get("TURNSTILE_SITEKEY", "").strip()
# 2FA doğrulama uç noktası adayları (site paneli sırayla dener; ilk 404 olmayan kullanılır).
IKI_FA_YOLLARI = ("/api/auth/2fa/verify", "/api/auth/verify-2fa", "/api/auth/2fa")


def supabase_baglanti() -> tuple[str, dict]:
    supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not supabase_url or not service_key:
        raise RuntimeError("SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY tanımlı değil.")
    return supabase_url, {
        "apikey": service_key,
        **({"Authorization": f"Bearer {service_key}"} if not service_key.startswith("sb_") else {}),
        "Content-Type": "application/json",
    }


def supabase_yaz(urun_id: int, deger: dict) -> None:
    supabase_url, basliklar = supabase_baglanti()
    response = requests.post(
        f"{supabase_url}/rest/v1/ayarlar",
        params={"on_conflict": "anahtar"},
        headers={**basliklar, "Prefer": "resolution=merge-duplicates,return=minimal"},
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


def hesap_bilgilerini_al(hesap_no: int) -> dict | None:
    """paylasimli_hesaplar tablosundan kullanıcı, şifre, 2FA anahtarı ve çerezi okur."""
    supabase_url, basliklar = supabase_baglanti()
    response = requests.get(
        f"{supabase_url}/rest/v1/paylasimli_hesaplar",
        params={
            "select": "id,kullanici,sifre,totp_secret,cookie",
            "hesap_no": f"eq.{hesap_no}",
            "limit": "1",
        },
        headers=basliklar,
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Hesap bilgileri okunamadı (HTTP {response.status_code}).")
    satirlar = response.json()
    return satirlar[0] if isinstance(satirlar, list) and satirlar else None


def cerez_yaz(hesap_no: int, cookie: str) -> None:
    """Yenilenen çerezi paylasimli_hesaplar.cookie alanına geri yazar."""
    supabase_url, basliklar = supabase_baglanti()
    response = requests.patch(
        f"{supabase_url}/rest/v1/paylasimli_hesaplar",
        params={"hesap_no": f"eq.{hesap_no}"},
        headers={**basliklar, "Prefer": "return=minimal"},
        json={"cookie": cookie},
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Yeni çerez tabloya yazılamadı (HTTP {response.status_code}).")


def peak_anahtari_al() -> str:
    """PEAK_API_KEY ortam değişkeni; yoksa admin panelden kaydedilen ayarlar.peak_api_key."""
    anahtar = os.environ.get("PEAK_API_KEY", "").strip()
    if anahtar:
        return anahtar
    try:
        supabase_url, basliklar = supabase_baglanti()
        response = requests.get(
            f"{supabase_url}/rest/v1/ayarlar",
            params={"select": "deger", "anahtar": "eq.phpeak:ayar", "limit": "1"},
            headers=basliklar,
            timeout=30,
        )
        satirlar = response.json() if response.ok else []
        if satirlar:
            deger = satirlar[0].get("deger")
            if isinstance(deger, dict):
                return str(deger.get(os.environ.get("PEAK_FLOW", "kod")) or "").strip()
            if isinstance(deger, str):
                return deger.strip()
    except (requests.RequestException, RuntimeError, ValueError):
        pass
    return ""


def kullanim_al(veri: object) -> dict | None:
    """Yanıttaki `usage` nesnesini {max, used, hours} olarak döndürür."""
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
    """HTTP 429: kod hakkı doldu. Kalan hak / yenilenme süresini de kaydeder."""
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


def api_hata(response: requests.Response, islem: str) -> str:
    if response.status_code == 429:
        try:
            mesaj = response.json().get("message")
            if mesaj:
                return str(mesaj)[:300]
        except requests.exceptions.JSONDecodeError:
            pass
        return "Paylaşımlı Hesap çok fazla istek aldı (HTTP 429). Biraz sonra tekrar deneyin."
    if response.status_code == 403:
        return "Sağlayıcı erişimi engelledi (403). Çerez yenilenmedi; Peak kullanılmadı."
    if response.status_code == 401:
        return "Paylaşımlı Hesap oturumu geçersiz. Hesap çerezi yenilenemedi."
    return f"{islem} başarısız (HTTP {response.status_code})."


def cerez_normalize(cookie: str) -> str:
    value = str(cookie or "").strip()
    if not value:
        return ""
    token = re.search(r"(?:^|;\s*)auth_token=([^;]+)", value)
    if token:
        return f"auth_token={token.group(1).strip()}"
    if ";" in value or "\n" in value or "\r" in value:
        raise RuntimeError("Çerezde auth_token bulunamadı.")
    return f"auth_token={value}"


def yetkisiz(response: requests.Response) -> bool:
    # 403 her durumda WAF/geçici hata; hiçbir zaman ücretli yenileme yok.
    if response.status_code == 403:
        return False
    body = json_oku(response)
    return response.status_code == 401 or (
        response.status_code == 200 and isinstance(body, dict)
        and body.get("success") is False
        and str(body.get("message") or "").strip().lower() == "unauthorized"
    )


class SifreHatali(RuntimeError):
    pass


def sifre_hatali(status: int, body: object) -> bool:
    if status not in (200, 400, 401, 422) or not isinstance(body, dict):
        return False
    return bool(re.search(r"invalid (password|credentials)|incorrect password|wrong password|şifre (yanlış|hatalı)|yanlış şifre", str(body.get("message") or body.get("error") or ""), re.I))


def api_basarisiz(response: requests.Response) -> bool:
    try:
        veri = response.json()
    except requests.exceptions.JSONDecodeError:
        return False
    return isinstance(veri, dict) and veri.get("success") is False


# ---------------------------------------------------------------------------
# Otomatik çerez yenileme: requests + Peak (Cloudflare Turnstile) + pyotp (2FA)
# ---------------------------------------------------------------------------

SITEKEY_DESENLERI = (
    r'data-sitekey=["\']([0-9A-Za-z_-]{10,})["\']',
    r'sitekey["\']?\s*[:=]\s*["\'](0x[0-9A-Za-z_-]{8,})["\']',
    r'["\'](0x4[0-9A-Za-z_-]{15,})["\']',
)


def sitekey_cek(session: requests.Session) -> str | None:
    """Ana sayfadan Turnstile sitekey'ini requests + regex ile çeker."""
    for yol in ("/", "/giris"):
        try:
            sayfa = session.get(f"{BASE_URL}{yol}", timeout=30)
        except requests.RequestException:
            continue
        for desen in SITEKEY_DESENLERI:
            eslesme = re.search(desen, sayfa.text or "")
            if eslesme:
                return eslesme.group(1)
    return YEDEK_SITEKEY or None


def turnstile_coz(sitekey: str, peak_key: str) -> str | None:
    """Peak (https://api.peak.fo) ile Turnstile token'ı üretir. Sonuç aynı yanıtta gelir."""
    try:
        yanit = requests.post(
            f"{PEAK_URL}/solve",
            headers={"X-API-Key": peak_key, "Content-Type": "application/json"},
            json={
                "task_type": "turnstiletaskproxyless",
                "url": f"{BASE_URL}/",
                "sitekey": sitekey,
            },
            timeout=120,
        )
        veri = json_oku(yanit)
    except requests.RequestException as error:
        print("Peak bağlantı hatası.", file=sys.stderr)
        return None
    if isinstance(veri, dict) and veri.get("success") is True:
        token = (veri.get("data") or {}).get("token")
        if token:
            return str(token)
    hata = veri.get("error") if isinstance(veri, dict) else None
    print(f"Peak işlemi başarısız (HTTP {yanit.status_code}).", file=sys.stderr)
    return None


def iki_fa_gerekli(veri: object) -> bool:
    if not isinstance(veri, dict):
        return False
    for alan in ("requires_2fa", "requires2fa", "two_factor", "twoFactor", "need_2fa", "totp_required", "2fa_required"):
        if veri.get(alan):
            return True
    metin = str(veri.get("message") or veri.get("error") or "").lower()
    return any(k in metin for k in ("2fa", "iki adım", "iki aşamalı", "doğrulama kodu", "two-factor", "authenticator"))


def iki_fa_gonder(session: requests.Session, giris_verisi: dict, totp_secret: str) -> bool:
    try:
        import pyotp
    except ImportError:
        print("pyotp paketi kurulu değil (pip install pyotp).", file=sys.stderr)
        return False
    try:
        kod = pyotp.TOTP(totp_secret).now()
    except Exception:
        print("2FA gizli anahtarı (TOTP secret) geçersiz.", file=sys.stderr)
        return False
    govde: dict = {"code": kod, "otp": kod, "totp": kod}
    for alan in ("token", "temp_token", "twofa_token", "session_token"):
        if giris_verisi.get(alan):
            govde["token"] = giris_verisi[alan]
            break
    for yol in IKI_FA_YOLLARI:
        yanit = session.post(f"{BASE_URL}{yol}", json=govde, timeout=30, allow_redirects=False)
        if yanit.status_code in (404, 405):
            continue
        veri = json_oku(yanit)
        if yanit.ok and not (isinstance(veri, dict) and veri.get("success") is False):
            return True
        print(f"2FA doğrulaması reddedildi (HTTP {yanit.status_code}).", file=sys.stderr)
        return False
    print("2FA doğrulama uç noktası bulunamadı.", file=sys.stderr)
    return False


def yeni_cerez_al(hesap: dict) -> str | None:
    """Turnstile'ı Peak ile çözer, /api/auth/login yapar, gerekirse 2FA kodunu gönderir
    ve yeni oturum çerezini 'ad=değer; ...' biçiminde döndürür."""
    kullanici = str(hesap.get("kullanici") or "").strip()
    sifre = str(hesap.get("sifre") or "").strip()
    totp_secret = str(hesap.get("totp_secret") or "").strip()
    if not kullanici or not sifre:
        print("Hesapta kullanıcı adı veya şifre kayıtlı değil.", file=sys.stderr)
        return None
    peak_key = peak_anahtari_al()
    if not peak_key:
        print("Peak API anahtarı yok (PEAK_API_KEY veya admin panel).", file=sys.stderr)
        return None

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json, text/html"})
    sitekey = sitekey_cek(session)
    if not sitekey:
        print("Ana sayfada Turnstile sitekey bulunamadı.", file=sys.stderr)
        return None
    token = turnstile_coz(sitekey, peak_key)
    if not token:
        return None

    try:
        giris = session.post(
            f"{BASE_URL}/api/auth/login",
            headers={"Content-Type": "application/json", "Origin": BASE_URL, "Referer": f"{BASE_URL}/giris"},
            json={
                "username": kullanici,
                "password": sifre,
                "remember": True,
                "turnstile": token,
                "cf-turnstile-response": token,
            },
            timeout=30,
            allow_redirects=False,
        )
        veri = json_oku(giris)
        if sifre_hatali(giris.status_code, veri):
            raise SifreHatali("Giriş bilgileri sağlayıcı tarafından reddedildi.")
        if iki_fa_gerekli(veri) or giris.status_code in (202, 206):
            if not totp_secret:
                print("Giriş için 2FA gerekiyor ama hesapta TOTP secret yok.", file=sys.stderr)
                return None
            if not iki_fa_gonder(session, veri if isinstance(veri, dict) else {}, totp_secret):
                return None
        elif not giris.ok or (isinstance(veri, dict) and veri.get("success") is False):
            mesaj = veri.get("message") if isinstance(veri, dict) else None
            print(f"Otomatik giriş başarısız (HTTP {giris.status_code}).", file=sys.stderr)
            return None
    except requests.RequestException as error:
        print("Giriş isteği bağlantı hatası.", file=sys.stderr)
        return None

    cerezler = {c.name: c.value for c in session.cookies}
    if not cerezler.get("auth_token"):
        print("Giriş sonrası çerez alınamadı.", file=sys.stderr)
        return None
    return cerez_normalize(cerezler["auth_token"])


# ---------------------------------------------------------------------------
# Ana akış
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
            "Cookie": cerez_normalize(cookie),
        }
    )
    return session


def kod_iste(session: requests.Session, app_id: str) -> requests.Response:
    return session.post(
        f"{BASE_URL}/api/library/{app_id}/code",
        json={}, timeout=15, allow_redirects=False,
    )


def main() -> int:
    try:
        urun_id = int(os.environ.get("URUN_ID", "").strip())
    except ValueError:
        urun_id = 0
    try:
        hesap_no = int(os.environ.get("HESAP_NO", "1").strip() or "1")
    except ValueError:
        hesap_no = 1

    app_id = os.environ.get("APP_ID", "").strip()
    platform = os.environ.get("PLATFORM", "steam").strip().lower()

    if urun_id <= 0 or not app_id or platform not in PLATFORMLAR:
        return hata_yaz(urun_id, "Ürün, AppID veya platform bilgisi geçersiz.")

    try:
        hesap = hesap_bilgilerini_al(hesap_no)
    except (requests.RequestException, RuntimeError) as error:
        return hata_yaz(urun_id, f"Hesap bilgileri okunamadı: {error}")
    if not hesap:
        return hata_yaz(urun_id, f"Hesap{hesap_no} paylasimli_hesaplar tablosunda bulunamadı.")

    cookie = str(hesap.get("cookie") or "").strip()

    try:
        response = kod_iste(oturum_olustur(cookie), app_id)

        # Çerez yok/geçersizse: Peak + 2FA ile otomatik yenile, tabloya yaz, tekrar dene
        if yetkisiz(response):
            print("Çerez geçersiz, otomatik yenileme deneniyor...", file=sys.stderr)
            yeni_cookie = yeni_cerez_al(hesap)
            if not yeni_cookie:
                return hata_yaz(
                    urun_id,
                    "Oturum yenilenemedi. Admin panelden hesap bilgilerini, 2FA anahtarını ve Peak API anahtarını kontrol edin.",
                )
            cerez_yaz(hesap_no, yeni_cookie)
            response = kod_iste(oturum_olustur(yeni_cookie), app_id)

        if response.status_code == 429:
            return limit_doldu_yaz(urun_id, response)
        if not response.ok:
            return hata_yaz(urun_id, api_hata(response, "Guard kodu alma"))

        try:
            veri = response.json()
        except requests.exceptions.JSONDecodeError:
            return hata_yaz(urun_id, "Paylaşımlı Hesap geçersiz JSON yanıtı verdi.")

        if not isinstance(veri, dict) or veri.get("success") is not True:
            mesaj = veri.get("message") if isinstance(veri, dict) else None
            return hata_yaz(urun_id, str(mesaj or "Paylaşımlı Hesap guard kodu veremedi.")[:300])

        kod = str(veri.get("code") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9-]{3,32}", kod):
            return hata_yaz(urun_id, "Paylaşımlı Hesap yanıtında geçerli guard kodu bulunamadı.")

        kayit: dict = {"code": kod}
        usage = kullanim_al(veri)
        if usage:
            kayit["usage"] = usage
        supabase_yaz(urun_id, kayit)
    except requests.RequestException:
        return hata_yaz(urun_id, "Paylaşımlı Hesap veya Supabase bağlantı hatası.")
    except RuntimeError:
        return hata_yaz(urun_id, "İşlem tamamlanamadı. Hesap ve gizli ayarları kontrol edin.")

    print("Guard kodu Supabase'e kaydedildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
