"""Paylaşımlı Hesap guard kodunu alır ve Supabase ayarlar tablosuna yazar."""
import json
import os
import re
import sys
from typing import Any

import requests

BASE_URL = "https://paylasimlihesap.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
TIMEOUT = (10, 30)


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Eksik GitHub Secret/environment: {name}")
    return value


def supabase_write(value: dict[str, Any]) -> None:
    """Write {code: ...} or {error: ...} to public.ayarlar / kod_<urun_id>."""
    supabase_url = required_env("SUPABASE_URL").rstrip("/")
    service_key = required_env("SUPABASE_SERVICE_ROLE_KEY")
    urun_id = int(required_env("URUN_ID"))

    url = f"{supabase_url}/rest/v1/ayarlar"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    response = requests.post(
        url,
        params={"on_conflict": "anahtar"},
        headers=headers,
        json=[{"anahtar": f"kod_{urun_id}", "deger": value}],
        timeout=TIMEOUT,
    )
    if not response.ok:
        # Response body may contain infrastructure details; don't print secrets.
        raise RuntimeError(f"Supabase kayıt işlemi başarısız (HTTP {response.status_code}).")


def get_csrf_token(session: requests.Session) -> str:
    response = session.get(f"{BASE_URL}/", timeout=TIMEOUT)
    response.raise_for_status()
    html = response.text
    match = (
        re.search(r'name=["\']csrf[-_]token["\']\s+content=["\']([^"\']+)["\']', html, re.I)
        or re.search(r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']', html, re.I)
    )
    return match.group(1) if match else ""


def fetch_code() -> str:
    username = required_env("PAYLASIMLI_USER")
    password = required_env("PAYLASIMLI_PASS")
    appid = required_env("APP_ID")
    platform = os.environ.get("PLATFORM", "steam").strip().lower()

    if not re.fullmatch(r"\d+", appid):
        raise RuntimeError("APP_ID geçersiz.")
    if platform not in {"steam", "rockstar", "ea", "epic", "ubisoft", "microsoft"}:
        raise RuntimeError("Desteklenmeyen platform.")

    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "tr-TR,tr;q=0.9",
    })

    csrf = get_csrf_token(session)
    login_response = session.post(
        f"{BASE_URL}/api/auth/login",
        json={
            "username": username,
            "password": password,
            "csrf_token": csrf,
            "device_fingerprint": os.environ.get("PAYLASIMLI_FINGERPRINT", ""),
        },
        headers={
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/",
            "Accept": "application/json",
        },
        timeout=TIMEOUT,
    )
    login_response.raise_for_status()
    try:
