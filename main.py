"""Paylaşımlı Hesap guard kodunu alıp ayarlar tablosuna yazar."""

import os
import re
import sys

import requests

BASE_URL = "https://paylasimlihesap.com"
PLATFORMLAR = {"steam", "rockstar", "ea", "epic", "ubisoft", "microsoft"}
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def supabase_yaz(urun_id, deger):
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    anahtar = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not anahtar:
        raise RuntimeError("SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY tanımlı değil.")

    yanit = requests.post(
        f"{url}/rest/v1/ayarlar",
        params={"on_conflict": "anahtar"},
        headers={
            "apikey": anahtar,
            "Authorization": f"Bearer {anahtar}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        json=[{"anahtar": f"kod_{urun_id}", "deger": deger}],
        timeout=30,
    )
    if not yanit.ok:
        raise RuntimeError(f"Supabase kayıt isteği başarısız (HTTP {yanit.status_code}).")


def hata_yaz(mesaj, urun_id):
    print(mesaj, file=sys.stderr)
    if urun_id > 0:
        try:
            supabase_yaz(urun_id, {"error": mesaj})
        except (requests.RequestException, RuntimeError) as error:
            print(f"Hata Supabase'e yazılamadı: {error}", file=sys.stderr)


def api_hata(yanit, islem):
    if yanit.status_code == 429:
        return "Paylaşımlı Hesap çok fazla istek aldı (HTTP 429). Biraz sonra tekrar deneyin."
    if yanit.status_code in (401, 403):
        return "Paylaşımlı Hesap oturumu geçersiz veya süresi dolmuş. PAYLASIMLI_COOKIE değerini yenileyin."
    return f"{islem} başarısız (HTTP {yanit.status_code})."


def api_basarisiz_mi(yanit):
    try:
        veri = yanit.json()
    except requests.exceptions.JSONDecodeError:
        return False
    return isinstance(veri, dict) and veri.get("success") is False


def main():
    urun_metni = os.environ.get("URUN_ID", "").strip()
    app_id = os.environ.get("APP_ID", "").strip()
    platform = os.environ.get("PLATFORM", "steam").strip().lower()
    cookie = os.environ.get("PAYLASIMLI_COOKIE", "").strip()

    try:
        urun_id = int(urun_metni)
    except ValueError:
        urun_id = 0

    if urun_id <= 0 or not app_id.isdigit() or platform not in PLATFORMLAR:
        hata_yaz("Ürün, AppID veya platform bilgisi geçersiz.", urun_id)
        return 1
    if not cookie:
        hata_yaz("PAYLASIMLI_COOKIE tanımlı değil.", urun_id)
        return 1

    oturum = requests.Session()
    oturum.headers.update(
        {
            "User-Agent": UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/",
            "Cookie": cookie,
        }
    )

    try:
        kutuphane = oturum.get(f"{BASE_URL}/api/library", timeout=30, allow_redirects=False)
        if not kutuphane.ok:
            hata_yaz(api_hata(kutuphane, "Kütüphane kontrolü"), urun_id)
            return 1

        hesap = oturum.post(
            f"{BASE_URL}/api/library/{app_id}/account",
            json={},
            timeout=30,
            allow_redirects=False,
        )
        if not hesap.ok:
            hata_yaz(api_hata(hesap, "Hesap kontrolü"), urun_id)
            return 1
        if api_basarisiz_mi(hesap):
            hata_yaz("Paylaşımlı Hesap bu AppID için hesap bilgisi vermedi.", urun_id)
            return 1

        yanit = oturum.post(
            f"{BASE_URL}/api/library/{app_id}/code",
            json={},
            timeout=30,
            allow_redirects=False,
        )
        if not yanit.ok:
            hata_yaz(api_hata(yanit, "Guard kodu alma"), urun_id)
            return 1

        try:
            veri = yanit.json()
        except requests.exceptions.JSONDecodeError:
            hata_yaz("Paylaşımlı Hesap geçersiz JSON yanıtı verdi.", urun_id)
            return 1

        if not isinstance(veri, dict) or veri.get("success") is not True:
            mesaj = veri.get("message") if isinstance(veri, dict) else None
            hata_yaz(str(mesaj or "Paylaşımlı Hesap guard kodu veremedi."), urun_id)
            return 1

        kod = str(veri.get("code") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9-]{3,32}", kod):
            hata_yaz("Paylaşımlı Hesap yanıtında geçerli guard kodu bulunamadı.", urun_id)
            return 1

        supabase_yaz(urun_id, {"code": kod})
    except requests.RequestException:
        hata_yaz("Paylaşımlı Hesap veya Supabase bağlantı hatası.", urun_id)
        return 1
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1

    print("Guard kodu Supabase'e kaydedildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
