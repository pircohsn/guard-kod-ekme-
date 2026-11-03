import requests
import json
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# SENİN VERDİĞİN ÇEREZLER
# ==========================================
COOKIE_STRING = "ga=GA1.1.1773488409.1789474363; _ga_LXGY5BS5Z6=GS2.1.s1792171679$o26$g1$t1792172135$j60$l0$h0; auth_token=uRUSVQ8enf49JoMOxJXcHZ-qaQCOwmNjCQvaZ7mSjiQ"
APP_ID = "12210" # ETS 2 (JSON'da bu vardı)

BASE_URL = "https://paylasimlihesap.com/api"

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://paylasimlihesap.com",
    "Referer": "https://paylasimlihesap.com/kutuphane",
    "Cookie": COOKIE_STRING
}

def get_guard_code(app_id):
    print(f"[{app_id}] ID'li oyun için işlemler başlatılıyor...\n")

    # 1. ADIM: Kütüphaneyi çek (Çerez çalışıyor mu test et)
    print("1. Kütüphane kontrol ediliyor...")
    r_lib = requests.get(f"{BASE_URL}/library", headers=headers, verify=False)
    
    if r_lib.status_code == 401 or r_lib.status_code == 403:
        print("❌ HATA: Çerezler geçersiz veya süresi dolmuş.")
        return
    
    if r_lib.status_code == 200:
        print("✅ Çerezler ÇALIŞIYOR! Kütüphane başarıyla alındı.")
    else:
        print(f"⚠️ Kütüphane alınamadı. HTTP {r_lib.status_code}: {r_lib.text[:200]}")
        return

    # 2. ADIM: Hesap bilgilerini çek (POST /account)
    print("\n2. Hesap bilgileri isteniyor...")
    account_url = f"{BASE_URL}/library/{app_id}/account"
    r_account = requests.post(account_url, headers=headers, json={}, verify=False)
    
    if r_account.status_code == 200:
        print(f"✅ Hesap Bilgisi Alındı:\n{json.dumps(r_account.json(), indent=2, ensure_ascii=False)}")
    else:
        print(f"❌ Hesap bilgisi alınamadı. HTTP {r_account.status_code}: {r_account.text[:200]}")
        # Devam etmeyelim, hesap bilgisi olmadan kod çalışmaz genelde
        return

    # 3. ADIM: Guard kodunu al (POST /code)
    print("\n3. Guard kodu isteniyor...")
    code_url = f"{BASE_URL}/library/{app_id}/code"
    r_code = requests.post(code_url, headers=headers, json={}, verify=False)
    
    if r_code.status_code == 200:
        code_data = r_code.json()
        print(f"\n🎉🎉🎉 BAŞARILI! GELEN GUARD KODU YANITI:")
        print(json.dumps(code_data, indent=2, ensure_ascii=False))
    else:
        print(f"❌ Guard kodu alınamadı. HTTP {r_code.status_code}: {r_code.text[:200]}")


if __name__ == "__main__":
    get_guard_code(APP_ID)