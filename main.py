import os
import requests
import json
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL") 
WEBHOOK_SECRET = os.environ.get("WEBHOOK_AL_SECRET")

APP_ID = "12210" # Paylasimlihesap.com'daki oyun ID'si
# Artik URUN_ID'yi dinamik aliyoruz (Lovable'dan veya Secret'tan)
URUN_ID = os.environ.get("URUN_ID", "12") 

BASE_URL = "https://paylasimlihesap.com/api"

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://paylasimlihesap.com",
    "Referer": "https://paylasimlihesap.com/kutuphane",
    "Cookie": COOKIE_STRING if COOKIE_STRING else ""
}

def send_to_lovable(code_data):
    if not WEBHOOK_URL or not WEBHOOK_SECRET:
        return

    payload = {
        "urun_id": int(URUN_ID), # Gelen ID'yi buraya koyuyoruz
        "code": code_data.get("code"),
        "remaining_time": code_data.get("remaining"),
        "usage": code_data.get("usage", {})
    }

    webhook_headers = {
        "Content-Type": "application/json",
        "x-webhook-secret": WEBHOOK_SECRET
    }

    try:
        r = requests.post(WEBHOOK_URL, json=payload, headers=webhook_headers, timeout=10)
        if r.status_code in [200, 201, 204]:
            print(f"✅ Veri başarıyla Lovable sitesine iletildi. (Ürün ID: {URUN_ID})")
    except Exception as e:
        print(f"❌ Lovable'a bağlanırken hata: {e}")

def get_guard_code():
    account_url = f"{BASE_URL}/library/{APP_ID}/account"
    r_account = requests.post(account_url, headers=headers, json={}, verify=False)
    
    if r_account.status_code in [401, 403]:
        print("❌ HATA: Çerezler geçersiz.")
        return

    code_url = f"{BASE_URL}/library/{APP_ID}/code"
    r_code = requests.post(code_url, headers=headers, json={}, verify=False)
    
    if r_code.status_code == 200:
        code_data = r_code.json()
        print(f"🎉 KOD ALINDI: {code_data.get('code')}")
        send_to_lovable(code_data)

if __name__ == "__main__":
    get_guard_code()
