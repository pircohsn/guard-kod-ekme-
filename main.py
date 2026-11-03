import os
import requests
import json
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# ÇEVRESEL DEĞİŞKENLER (GitHub Secrets'tan gelecek)
# ==========================================
COOKIE_STRING = os.environ.get("PAYLASIMLI_COOKIE")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL") # Lovable linki
WEBHOOK_SECRET = os.environ.get("WEBHOOK_AL_SECRET") # Lovable'da ürettiğin şifre

APP_ID = os.environ.get("APP_ID", "12210") # Paylasimlihesap.com'daki oyun ID'si (Örn: 12210)
URUN_ID = os.environ.get("URUN_ID", "12")  # Lovable sitendeki ürün ID'si (Lovable "12" dedi)

BASE_URL = "https://paylasimlihesap.com/api"

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://paylasimlihesap.com",
    "Referer": "https://paylasimlihesap.com/kutuphane",
    "Cookie": COOKIE_STRING if COOKIE_STRING else ""
}

def send_to_lovable(code_data, account_data):
    if not WEBHOOK_URL or not WEBHOOK_SECRET:
        print("⚠️ WEBHOOK_URL veya WEBHOOK_SECRET eksik, veri gönderilemedi.")
        return

    # Lovable'ın istediği formatta gövdeyi hazırlıyoruz
    payload = {
        "urun_id": int(URUN_ID),
        "code": code_data.get("code"),
        "remaining_time": code_data.get("remaining"),
        "usage": code_data.get("usage", {})
    }

    # Lovable'ın istediği yetki başlığı (Header)
    webhook_headers = {
        "Content-Type": "application/json",
        "x-webhook-secret": WEBHOOK_SECRET
    }

    try:
        print(f"Veri Lovable'a gönderiliyor: {WEBHOOK_URL}")
        r = requests.post(WEBHOOK_URL, json=payload, headers=webhook_headers, timeout=10)
        if r.status_code in [200, 201, 204]:
            print("✅ Veri başarıyla Lovable sitesine iletildi.")
        else:
            print(f"❌ Lovable'a gönderim hatası: HTTP {r.status_code} - {r.text}")
    except Exception as e:
        print(f"❌ Lovable'a bağlanırken hata: {e}")

def get_guard_code(app_id):
    print(f"[{app_id}] ID'li oyun için işlemler başlatılıyor...\n")

    if not COOKIE_STRING:
        print("❌ HATA: PAYLASIMLI_COOKIE bulunamadı!")
        return

    # 1. ADIM: Hesap bilgilerini çek (Kod alma hakkı var mı kontrolü için)
    account_url = f"{BASE_URL}/library/{app_id}/account"
    r_account = requests.post(account_url, headers=headers, json={}, verify=False)
    
    if r_account.status_code in [401, 403]:
        print("❌ HATA: Çerezler geçersiz veya süresi dolmuş.")
        return
    elif r_account.status_code != 200:
        print(f"❌ Hesap bilgisi alınamadı. HTTP {r_account.status_code}")
        return
        
    account_data = r_account.json()

    # 2. ADIM: Kodu çek
    code_url = f"{BASE_URL}/library/{app_id}/code"
    r_code = requests.post(code_url, headers=headers, json={}, verify=False)
    
    if r_code.status_code == 200:
        code_data = r_code.json()
        print(f"\n🎉 BAŞARILI! GELEN KOD: {code_data.get('code')}")
        
        # Lovable'a gönder
        send_to_lovable(code_data, account_data)
        
    else:
        print(f"❌ Kod alınamadı. HTTP {r_code.status_code}")

if __name__ == "__main__":
    get_guard_code(APP_ID)