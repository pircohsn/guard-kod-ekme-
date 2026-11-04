"""
Paylaşımlı Hesap Guard kodunu otomatik alır ve Supabase'e kaydeder.

GitHub Secrets:
PAYLASIMLI_USER
PAYLASIMLI_PASS
SUPABASE_URL
SUPABASE_SERVICE_ROLE_KEY

Opsiyonel:
PAYLASIMLI_FINGERPRINT
"""

import os
import re
import sys
import requests

BASE_URL = "https://paylasimlihesap.com"

TIMEOUT = (10, 30)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

ALLOWED_PLATFORMS = {
    "steam",
    "rockstar",
    "ea",
    "epic",
    "ubisoft",
    "microsoft",
}


def required_env(name):
    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(f"Eksik GitHub Secret: {name}")

    return value


def payload_env(name):
    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(f"GitHub isteğinde {name} bilgisi eksik.")

    return value


def supabase_write(urun_id, value):
    """
    Supabase public.ayarlar tablosuna:
    anahtar = kod_<urun_id>
    deger = {"code": "..."} veya {"error": "..."}
    """

    supabase_url = required_env("SUPABASE_URL").rstrip("/")
    service_key = required_env("SUPABASE_SERVICE_ROLE_KEY")

    response = requests.post(
        f"{supabase_url}/rest/v1/ayarlar",
        params={
            "on_conflict": "anahtar"
        },
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        json=[
            {
                "anahtar": f"kod_{urun_id}",
                "deger": value,
            }
        ],
        timeout=TIMEOUT,
    )

    if not response.ok:
        raise RuntimeError(
            f"Supabase kayıt hatası: HTTP {response.status_code}"
        )


def create_session():
    session = requests.Session()

    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "tr-TR,tr;q=0.9",
    })

    return session


def get_csrf_token(session):
    response = session.get(
        f"{BASE_URL}/",
        timeout=TIMEOUT,
    )

    response.raise_for_status()

    html = response.text

    patterns = [
        r'<meta[^>]+name=["\']csrf[-_]token["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']csrf[-_]token["\']',
        r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']',
    ]

    for pattern in patterns:
        match = re.search(
            pattern,
            html,
            re.IGNORECASE,
        )

        if match:
            return match.group(1)

    return ""


def login(session):
    username = required_env("PAYLASIMLI_USER")
    password = required_env("PAYLASIMLI_PASS")

    csrf = get_csrf_token(session)

    response = session.post(
        f"{BASE_URL}/api/auth/login",
        json={
            "username": username,
            "password": password,
            "csrf_token": csrf,
            "device_fingerprint": os.environ.get(
                "PAYLASIMLI_FINGERPRINT",
                "",
            ).strip(),
        },
        headers={
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/",
            "Accept": "application/json",
        },
        timeout=TIMEOUT,
    )

    response.raise_for_status()

    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("Giriş servisi geçerli JSON döndürmedi.")

    if not isinstance(data, dict) or not data.get("success"):
        message = (
            data.get("message")
            if isinstance(data, dict)
            else None
        )

        raise RuntimeError(
            str(message or "Paylaşımlı Hesap girişi başarısız.")[:250]
        )

    print("Paylaşımlı Hesap giriş başarılı.")


def session_expired(response):
    if response.status_code in (401, 419):
        return True

    try:
        data = response.json()
    except ValueError:
        return response.status_code == 403

    if isinstance(data, dict):
        message = " ".join(
            str(data.get(key, ""))
            for key in ("message", "error", "hata")
        ).lower()

        markers = [
            "unauthorized",
            "unauthenticated",
            "session",
            "oturum",
            "login",
            "giriş yap",
            "giris yap",
            "expired",
            "token",
        ]

        return any(marker in message for marker in markers)

    return False


def get_guard_code(session, appid, platform):
    return session.get(
        f"{BASE_URL}/api/library/{appid}/code",
        params={
            "platform": platform,
        },
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Referer": f"{BASE_URL}/library",
        },
        timeout=TIMEOUT,
    )


def fetch_code(appid, platform):
    # Her workflow çalışmasında yeni oturum oluştur.
    session = create_session()

    login(session)

    response = get_guard_code(
        session,
        appid,
        platform,
    )

    # Oturum geçersizse yeniden giriş yap ve tekrar dene.
    if session_expired(response):
        print("Oturum geçersiz. Yeniden giriş yapılıyor.")

        session.close()

        session = create_session()

        login(session)

        response = get_guard_code(
            session,
            appid,
            platform,
        )

    response.raise_for_status()

    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("Guard servisi geçerli JSON döndürmedi.")

    if not isinstance(data, dict) or not data.get("success"):
        message = (
            data.get("message")
            if isinstance(data, dict)
            else None
        )

        raise RuntimeError(
            str(message or "Guard kodu alınamadı.")[:250]
        )

    code = data.get("code")

    if not isinstance(code, str) or not code.strip():
        raise RuntimeError("Guard kodu boş döndü.")

    return code.strip()


def main():
    urun_id = 0

    try:
        # Ürün bilgileri GitHub repository_dispatch payload'ından gelir.
        urun_id_raw = payload_env("URUN_ID")
        appid = payload_env("APP_ID")
        platform = payload_env("PLATFORM").lower()

        if not urun_id_raw.isdigit():
            raise RuntimeError("Ürün ID geçersiz.")

        urun_id = int(urun_id_raw)

        if urun_id <= 0:
            raise RuntimeError("Ürün ID geçersiz.")

        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", appid):
            raise RuntimeError("App ID geçersiz.")

        if platform not in ALLOWED_PLATFORMS:
            raise RuntimeError("Desteklenmeyen platform.")

        print(f"Ürün ID: {urun_id}")
        print(f"App ID: {appid}")
        print(f"Platform: {platform}")

        code = fetch_code(
            appid,
            platform,
        )

        supabase_write(
            urun_id,
            {
                "code": code,
            },
        )

        print("Guard kodu Supabase'e kaydedildi.")

        return 0

    except Exception as exc:
        message = str(exc).strip()[:300] or "Bilinmeyen hata."

        print(
            f"İşlem başarısız: {message}",
            file=sys.stderr,
        )

        if urun_id > 0:
            try:
                supabase_write(
                    urun_id,
                    {
                        "error": message,
                    },
                )

                print("Hata bilgisi Supabase'e kaydedildi.")

            except Exception as write_error:
                print(
                    f"Hata Supabase'e yazılamadı: {str(write_error)[:200]}",
                    file=sys.stderr,
                )

        return 1


if __name__ == "__main__":
    sys.exit(main())
